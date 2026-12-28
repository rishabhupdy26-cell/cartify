import hashlib
import logging
import os
from datetime import datetime
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

from django.contrib import admin
from django.contrib.auth.decorators import permission_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from shopping_assistant.gemini import api_error_type, public_error
from shopping_assistant.history import ChatLimit, enforce_rate

from .exports import EXPORTS, FORMATS, WRITERS
from .filters import ReportFilters
from .insights import answer_question
from .reports import NOTES, SECTIONS, group, make_reports


PERMISSION = 'orders.view_business_analytics'
FILTER_KEYS = ('period', 'start', 'end', 'grain', 'category', 'product', 'brand', 'status', 'method')
logger = logging.getLogger(__name__)


def seconds(name, default, minimum, maximum):
    try:
        return min(maximum, max(minimum, int(os.environ.get(name, default))))
    except ValueError:
        return default


def filters(request):
    values = request.GET.copy()
    values.setdefault('period', '30')
    return ReportFilters(values)


def report_data(selection, force=False):
    raw_key = repr((selection, timezone.get_current_timezone_name(), timezone.localdate(),
                    os.environ.get('CARTIFY_SALES_FORECAST_PROVIDER', '')))
    key = 'business-analytics:' + hashlib.sha256(raw_key.encode()).hexdigest()
    ttl = seconds('ANALYTICS_CACHE_SECONDS', 90, 15, 900)
    if not force:
        existing = cache.get(key)
        if existing is not None:
            return existing
    value = make_reports(selection)
    cache.set(key, value, timeout=ttl)
    return value


def url_for(request, *, changes=None, keep_state=True, endpoint='overview'):
    allowed = FILTER_KEYS + (('report', 'table', 'row_query', 'sort_column', 'direction', 'page') if keep_state else ())
    query = request.GET.copy()
    for key in tuple(query):
        if key not in allowed:
            query.pop(key)
    for key, value in (changes or {}).items():
        if value is None:
            query.pop(key, None)
        else:
            query[key] = value
    path = reverse(f'business_analytics:{endpoint}')
    return f'{path}?{query.urlencode()}' if query else path


def drilldown_url(request, url):
    if not url:
        return ''
    if urlsplit(url).path != reverse('business_analytics:overview'):
        return url
    data = dict(parse_qsl(urlsplit(url).query))
    return url_for(request, changes=data, keep_state=False)


def display(value, kind=''):
    if value is None:
        return 'Unavailable'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if kind == 'money':
        return f'₹{value:,.2f}'
    if kind == 'percent':
        return f'{value:,.2f}%'
    if isinstance(value, Decimal):
        return f'{value:,.2f}'
    if isinstance(value, int):
        return f'{value:,}'
    return str(value)


def index(value, length, default=0):
    if value and value.isascii() and value.isdecimal() and len(value) <= 4 and int(value) < length:
        return int(value)
    return default


def sort_key(value):
    return (0, value) if isinstance(value, (int, Decimal)) else (1, str(value).casefold())


def table_context(request, tables):
    if not tables:
        return {}
    active = index(request.GET.get('table'), len(tables))
    item = tables[active]
    query = request.GET.get('row_query', '').strip()[:80]
    column = index(request.GET.get('sort_column'), len(item['columns']), None)
    direction = 'desc' if request.GET.get('direction') == 'desc' else 'asc'
    rows = [row for row in item['rows'] if not query or any(query.casefold() in str(value).casefold() for value in row)]
    if column is not None:
        present = [row for row in rows if row[column] is not None]
        excluded = [row for row in rows if row[column] is None]
        rows = sorted(present, key=lambda row: sort_key(row[column]),
                      reverse=direction == 'desc') + excluded
    page = Paginator(rows, 15).get_page(request.GET.get('page'))
    matrix = []
    for row in page:
        link = item['links'].get(row[0], {})
        matrix.append([{'text': display(value, item['types'][idx] if idx < len(item['types']) else ''),
                        'url': drilldown_url(request, link.get('url')) if idx == 0 else '',
                        'image': link.get('image') if idx == 0 else ''}
                       for idx, value in enumerate(row)])
    return {
        'table_active': active, 'table_name': item['title'], 'row_query': query,
        'table_links': [(entry['title'], url_for(request, changes={'table': i, 'page': None, 'sort_column': None}), i == active)
                        for i, entry in enumerate(tables)],
        'table_headers': [(label, url_for(request, changes={'sort_column': i, 'page': None,
                           'direction': 'desc' if column == i and direction == 'asc' else 'asc'}),
                           ('descending' if direction == 'desc' else 'ascending') if i == column else None)
                          for i, label in enumerate(item['columns'])],
        'table_rows': matrix, 'row_page': page,
        'next_page': url_for(request, changes={'page': page.next_page_number()}) if page.has_next() else '',
        'previous_page': url_for(request, changes={'page': page.previous_page_number()}) if page.has_previous() else '',
        'table_inputs': [(key, request.GET[key]) for key in (*FILTER_KEYS, 'report', 'table', 'sort_column', 'direction')
                         if key in request.GET],
    }


def dashboard_context(request, form, data):
    key = request.GET.get('report', 'overview')
    if key not in SECTIONS:
        key = 'overview'
    section = data['sections'].get(key, group(SECTIONS[key])) if data else group(SECTIONS[key])
    metrics = [{
        **metric, 'display': display(metric['value'], metric['type']),
        'baseline': display(metric['previous'], metric['type']),
        'change': change_label(metric),
        'url': url_for(request, changes={'report': metric['section']}, keep_state=False),
    } for metric in data['metrics']] if data else []
    charts = [{**item, 'links': [drilldown_url(request, url) for url in item['links']]}
              for item in section['charts'] if item['labels'] and (
                  item['kind'] == 'forecast' or any(any(series['values']) for series in item['series']))]
    by_label = {m['label']: m for m in metrics}
    primary_labels = ('Total Revenue', 'Total Sales', 'Total Orders', 'Average Order Value')
    summary = dict(data['summary']) if data else {}
    if data and key == 'overview':
        summary.update({
            'low': by_label['Low Stock Products']['value'],
            'out': by_label['Out-of-Stock Products']['value'],
            'product_url': url_for(request, changes={'report': 'products'}, keep_state=False),
            'customer_url': url_for(request, changes={'report': 'customers'}, keep_state=False),
            'stock_url': url_for(request, changes={'report': 'inventory', 'table': 1}, keep_state=False),
        })
    return {
        **admin.site.each_context(request), 'title': 'Advanced reports and analytics', 'form': form,
        'report_key': key, 'section': section, 'section_note': NOTES[key], 'charts': charts,
        'primary_metrics': [by_label[name] for name in primary_labels if name in by_label],
        'metrics': [m for m in metrics if m['label'] not in primary_labels], 'summary': summary,
        'no_orders': bool(data and not summary['orders']),
        'no_units': bool(data and not summary['units']),
        'more_filters': any(request.GET.get(k) for k in ('product', 'category', 'status', 'method', 'brand')) or bool(form.errors),
        'export_url': url_for(request, changes={'report': 'exports', 'kind': key}, keep_state=False)
                      if key in EXPORTS else '',
        'report_links': [(label, url_for(request, changes={'report': item}, keep_state=False), item == key)
                         for item, label in SECTIONS.items()],
        'format_choices': EXPORTS.items(),
        'current_report': request.GET.get('kind', key if key in EXPORTS else 'overview'),
        'filter_inputs': [(key, request.GET[key]) for key in FILTER_KEYS if key in request.GET],
        'generated_at': timezone.localtime(datetime.fromisoformat(data['generated'])) if data else None,
        'period': data['period'] if data else [], 'prior_period': data['previous'] if data else [],
        'data_url': url_for(request, endpoint='data'), 'insights_url': url_for(request, endpoint='insights'),
        'refresh_seconds': seconds('ANALYTICS_REFRESH_SECONDS', 90, 30, 900),
        **table_context(request, section['tables']),
    }


def change_label(metric):
    if metric['delta'] is None:
        return ''
    suffix = ' pp' if metric['type'] == 'percent' else '%'
    return f"{metric['delta']:+,.2f}{suffix}"


@require_GET
@permission_required(PERMISSION, raise_exception=True)
def dashboard(request):
    form = filters(request)
    valid = form.is_valid()
    data = report_data(form.selection) if valid else None
    return render(request, 'admin/business_analytics/dashboard.html', dashboard_context(request, form, data),
                  status=200 if valid else 400)


@require_GET
@permission_required(PERMISSION, raise_exception=True)
def refresh_data(request):
    form = filters(request)
    if not form.is_valid():
        return JsonResponse({'error': 'Correct the selected report filters before refreshing.'}, status=400)
    force = request.GET.get('force') == '1' and cache.add(f'analytics-refresh:{request.user.pk}', 1, 10)
    context = dashboard_context(request, form, report_data(form.selection, force=force))
    # The fragment contains only report data. Skip the admin navbar and storefront processors.
    html = render_to_string('admin/business_analytics/results.html', context)
    return JsonResponse({'html': html, 'updated': context['generated_at'].isoformat()})


@require_GET
@permission_required(PERMISSION, raise_exception=True)
def download(request, output):
    key = request.GET.get('kind', 'overview')
    if key not in EXPORTS or output not in FORMATS:
        raise Http404
    form = filters(request)
    if not form.is_valid():
        return HttpResponse('Correct the report filters before exporting.', status=400, content_type='text/plain')
    selection = form.selection
    fields = form.cleaned_data
    scope = ', '.join(str(fields[name]) for name in ('category', 'product', 'brand', 'status', 'method') if fields.get(name)) or 'All records'
    content = WRITERS[output](report_data(selection), key, scope)
    response = HttpResponse(content, content_type=FORMATS[output])
    response['Content-Disposition'] = f'attachment; filename="cartify-{key}-{selection.last.isoformat()}.{output}"'
    return response


@require_POST
@permission_required(PERMISSION, raise_exception=True)
def ask_insights(request):
    form = filters(request)
    question = request.POST.get('question', '').strip()
    if not form.is_valid() or not 5 <= len(question) <= 320:
        return JsonResponse({'error': 'Use valid filters and a question of 5 to 320 characters.'}, status=400)
    try:
        enforce_rate(request, 'business-insights', 3)
    except ChatLimit:
        return JsonResponse({'error': 'AI request limit reached. Try again next minute.'}, status=429)
    try:
        answer = answer_question(report_data(form.selection), question)
    except Exception as exc:
        reason = api_error_type(exc)
        logger.warning('Gemini business insights failed (%s)', reason)
        return JsonResponse({'error': public_error(reason)}, status=429 if reason in ('quota', 'daily_limit') else 503)
    return JsonResponse({'answer': answer})

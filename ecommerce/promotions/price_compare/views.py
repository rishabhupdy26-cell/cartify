from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from catalog.models import Product
from promotions.marketplace_models import PriceAlert, PriceAlertNotice, PriceSyncLog, ShoppingPlatform
from shopping_assistant.history import ChatLimit, enforce_rate

from .ai import analyse, comparison_facts
from .service import collect_offers, history_data, rank_offers
from .sync import queue_refresh


def get_product(slug):
    return get_object_or_404(Product.objects.filter(is_active=True).select_related('category').prefetch_related('images'),
                             slug=slug)


def page_mode(request):
    return 'demo' if settings.MARKET_ENABLE_DEMO and request.GET.get('mode') == 'demo' else 'live'


def price_page_url(product, mode):
    url = reverse('market_compare', args=[product.slug])
    return f'{url}?mode=demo' if mode == 'demo' else url


def detail_data(product, request):
    mode = page_mode(request)
    period = request.GET.get('period', 'daily')
    if period not in ('daily', 'weekly', 'monthly'):
        period = 'daily'
    days = {'30': 30, '90': 90, '365': 365}.get(request.GET.get('days'), 90)
    offers = collect_offers(product, mode)
    history = history_data(product, offers, days, period)
    return mode, period, days, offers, history


@require_GET
def comparison_page(request, slug):
    product = get_product(slug)
    mode, period, days, offers, history = detail_data(product, request)
    metrics = rank_offers(offers)
    chart = {'offers': [{'label': row.platform, 'price': row.price, 'total': row.total}
                        for row in offers if row.eligible], **history}
    enabled = ShoppingPlatform.objects.filter(enabled=True)
    last_sync = PriceSyncLog.objects.filter(platform_id__in=enabled, status__in=('succeeded', 'partial')).first()
    return render(request, 'price_compare/detail.html', {
        'product': product, 'mode': mode, 'period': period, 'days': days, 'offers': offers,
        'metrics': metrics, 'chart': chart, 'history': history,
        'demo_enabled': settings.MARKET_ENABLE_DEMO, 'ai_enabled': bool(settings.GEMINI_API_KEY),
        'latest_external': max((row.observed_at for row in offers if row.listing and not row.stale), default=None),
        'fresh_external': any(row.listing and not row.stale for row in offers),
        'next_sync': enabled.order_by('next_sync_at').values_list('next_sync_at', flat=True).first(),
        'last_sync': last_sync,
    })


@require_POST
def refresh_view(request, slug):
    product = get_product(slug)
    try:
        enforce_rate(request, 'market-refresh', 3)
    except ChatLimit:
        messages.error(request, 'Too many refresh requests. Try again in a minute.')
    else:
        if ShoppingPlatform.objects.filter(enabled=True).exists():
            queue_refresh(ShoppingPlatform.objects.all())
            messages.info(request, 'Prices are shown from the latest available observations. Eligible feeds will refresh on the next scheduled run.')
        else:
            messages.info(request, 'Cartify prices are current. No external feed is enabled.')
    return redirect(price_page_url(product, page_mode(request)))


@require_POST
def analysis_view(request, slug):
    from shopping_assistant.gemini import api_error_type, public_error

    if page_mode(request) != 'live':
        return JsonResponse({'error': 'Gemini analysis uses live price evidence.'}, status=400)
    try:
        enforce_rate(request, 'market-analysis', 3)
    except ChatLimit:
        return JsonResponse({'error': 'Too many requests. Try again in a minute.'}, status=429)
    question = request.POST.get('question', '').strip()
    if not 4 <= len(question) <= 280:
        return JsonResponse({'error': 'Enter a shopping question between 4 and 280 characters.'}, status=400)
    product = get_product(slug)
    evidence = comparison_facts(product, collect_offers(product, presentation=False))
    if not evidence['offers']:
        return JsonResponse({'error': 'No fresh, in-stock offers are available for analysis.'}, status=409)
    try:
        answer = analyse(evidence, question)
    except Exception as error:
        reason = api_error_type(error)
        status = 429 if reason in ('quota', 'daily_limit') else 503
        return JsonResponse({'error': public_error(reason)}, status=status)
    return JsonResponse({'answer': answer})


class AlertForm(forms.Form):
    target = forms.DecimalField(label='Target total (₹)', min_value=Decimal('.01'), max_digits=10, decimal_places=2)
    platform_slugs = forms.MultipleChoiceField(label='Stores', widget=forms.CheckboxSelectMultiple)
    in_app = forms.BooleanField(label='In-app notifications', required=False)
    email = forms.BooleanField(label='Email notifications', required=False)
    enabled = forms.BooleanField(label='Alert active', required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['platform_slugs'].choices = [('cartify', 'Cartify'), *ShoppingPlatform.objects.filter(
            enabled=True).order_by('name').values_list('slug', 'name')]
        self.fields['email'].disabled = not settings.MARKET_ALERT_EMAIL_ENABLED or not user.email
        if self.fields['email'].disabled:
            self.fields['email'].help_text = 'Email delivery is currently unavailable for this account.'

    def clean(self):
        values = super().clean()
        if self.fields['email'].disabled:
            values['email'] = False
        if not (values.get('in_app') or values.get('email')):
            self.add_error('in_app', 'Choose at least one notification channel.')
        return values


@login_required
@require_http_methods(['GET', 'POST'])
def alert_edit(request, slug):
    product = get_product(slug)
    owned = PriceAlert.objects.filter(user=request.user, product=product)
    alert = owned.first()
    initial = {'platform_slugs': ['cartify'], 'in_app': True, 'enabled': True}
    if alert:
        initial = {name: getattr(alert, name) for name in AlertForm.base_fields}
    form = AlertForm(request.POST if request.method == 'POST' else None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        values = form.cleaned_data
        values['platform_slugs'] = sorted(set(values['platform_slugs']))
        with transaction.atomic():
            existing = owned.select_for_update().first()
            threshold_changed = existing and (existing.target != values['target'] or
                                              existing.platform_slugs != values['platform_slugs'])
            if threshold_changed:
                values['armed'] = True
            owned.update_or_create(user=request.user, product=product, defaults=values)
        messages.success(request, 'Price alert saved.')
        return redirect('market_alerts')
    return render(request, 'price_compare/alert_form.html', {'product': product, 'form': form, 'alert': alert})


@login_required
@require_POST
def alert_delete(request, pk):
    alert = get_object_or_404(PriceAlert, pk=pk, user=request.user)
    alert.delete()
    messages.success(request, 'Price alert deleted.')
    return redirect('market_alerts')


@login_required
@require_GET
def alerts_page(request):
    alerts = list(PriceAlert.objects.filter(user=request.user).select_related('product').order_by('-created_at'))
    stores = {'cartify': 'Cartify', **dict(ShoppingPlatform.objects.values_list('slug', 'name'))}
    for alert in alerts:
        alert.store_names = ', '.join(stores.get(slug, slug) for slug in alert.platform_slugs)
    notices = PriceAlertNotice.objects.filter(alert__user=request.user, in_app=True).select_related(
        'alert__product').order_by('-created_at')[:50]
    return render(request, 'price_compare/alerts.html', {'alerts': alerts, 'notices': notices})

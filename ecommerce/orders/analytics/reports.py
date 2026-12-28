from collections import Counter, defaultdict
from decimal import Decimal, ROUND_CEILING

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Max, Min, Q, Sum
from django.urls import reverse
from django.utils import timezone

from catalog.models import Category, ProductReview
from gamification.models import MissionProgress, RewardRedemption
from order_tracking.models import OrderTracking
from orders.analytics_models import AnalyticsEvent
from orders.models import Order, OrderItem
from promotions.models import Coupon, DailyCoupon, FlashSale, Offer, SpinWheelSpin

from .metrics import ELIGIBLE, LOW_STOCK, PENDING, ZERO, bucket, growth, ledger, money, percentage, scoped_products


SECTIONS = {
    'overview': 'Overview', 'sales': 'Sales', 'revenue': 'Revenue', 'products': 'Products',
    'categories': 'Categories', 'customers': 'Customers', 'inventory': 'Inventory',
    'orders': 'Orders & delivery', 'payments': 'Payments', 'promotions': 'Promotions', 'behaviour': 'Shopping funnel',
    'returns': 'Returns and refunds', 'forecast': 'Sales forecast', 'insights': 'AI business insights', 'exports': 'Reports & exports',
}
NOTES = {
    'returns': 'Original order dates and selected scope. Rates use inspected and accepted units divided by delivered units. Demo orders excluded.',
    'overview': 'Dates use the order placement time in Cartify’s time zone. Order counts include cancellations and exclude demos. Sales count units on delivered cash-on-delivery or paid orders. Cancelled, failed and refunded payments are excluded. Revenue includes shipping, less checkout discounts and verified item refunds. Stock is current.',
    'sales': 'Sales count delivered units on non-demo cash-on-delivery or paid orders, excluding failed, cancelled and refunded payments. Verified item refunds reduce revenue without reversing original units delivered. Product, category and brand filters allocate checkout discounts and shipping proportionally.',
    'revenue': 'Gross order value includes all non-demo orders before checkout discounts. Revenue uses delivered cash-on-delivery or paid orders, excluding failed, cancelled and refunded payments. It includes shipping after discounts and subtracts verified item refunds in the original order period. Profit requires historical costs.',
    'products': 'Sales and demand use delivered orders. Views and wishlist additions begin when event collection starts. Current markdowns use catalog prices. Product revenue excludes shipping.',
    'categories': 'Merchandise revenue excludes shipping. Product counts, average catalog price and available units reflect the current product catalog.',
    'customers': 'Buyer counts exclude staff and guests. Guest orders are counted separately. Returning buyers had an earlier eligible purchase. Retention is the share of previous-period buyers who bought again. Geographic figures require five eligible orders per state.',
    'inventory': 'Current stock covers active products. Low stock means 1 to 5 units. Stock cover and the 14-day restock target use the selected sales period. Valuation and turnover need recorded costs and stock balances.',
    'orders': 'Delivery duration uses recorded delivery transitions. Overdue orders compare the saved estimate with the current time. An order without a recorded delivery estimate is not classified as late.',
    'payments': 'UPI credits and refunds are grouped by verification date. Pending intents and payment method choice use the placement period. Demo payments and unverified transfers are excluded from collected amounts.',
    'promotions': 'Coupon order revenue is associated with the recorded coupon. Promotion totals alone cannot establish whether a campaign caused incremental sales.',
    'behaviour': 'The funnel counts distinct anonymous sessions in chronological order. Cart abandonment here means a session with a cart event and no subsequent order placement in the selected window.',
    'forecast': 'Estimates use delivered units by order date. Mean absolute error (MAE) measures the average miss in units. Weighted absolute percentage error divides total absolute error by actual units. Lower values indicate a closer fit.',
    'insights': 'Verified totals come from Cartify’s records. Gemini recommendations are AI-generated and may propose hypotheses that need further evidence.',
    'exports': 'Downloads use the selected reporting window and filters. Customer references are pseudonymous and exports require analytics permission.',
}
WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
Kind = AnalyticsEvent.Kind


def table(title, columns, rows, types=(), links=None):
    return {'title': title, 'columns': columns, 'rows': rows, 'types': types, 'links': links or {}}


def chart(title, kind, labels, series, *, links=None):
    return {'title': title, 'kind': kind, 'labels': list(labels), 'series': series, 'links': links or []}


def dataset(label, values):
    return {'label': label, 'values': list(values)}


def group(title, *, tables=(), charts=(), note=''):
    return {'title': title, 'tables': list(tables), 'charts': list(charts), 'note': note}


def window_filters(selection, field):
    first, end = selection.window
    return {f'{field}__gte': first, f'{field}__lt': end}


def product_names(products):
    totals = Counter(product.name for product in products)
    return {product.pk: product.name if totals[product.name] == 1 else f'{product.name} (product {product.pk})'
            for product in products}


def event_metrics(selection, product_ids):
    events = AnalyticsEvent.objects.filter(**window_filters(selection, 'occurred_at'))
    first = AnalyticsEvent.objects.filter(session_token__isnull=False).order_by('occurred_at').values_list('occurred_at', flat=True).first()
    covered = bool(first and first < selection.window[1]) and not selection.order_scoped
    result = {'start': timezone.localdate(first).isoformat() if first else None, 'counts': {},
              'funnel': None, 'searches': [], 'covered': covered, 'abandonment': None, 'product_conversions': {}}
    if not covered:
        return result

    product_events = events.filter(product_id__in=product_ids) if selection.product_scoped else events
    counts = product_events.filter(kind__in=(Kind.VIEW, Kind.CLICK, Kind.CART, Kind.WISHLIST)).order_by().values(
        'product_id', 'kind',
    ).annotate(total=Count('pk'), sessions=Count('session_token', distinct=True))
    result['counts'] = {(row['product_id'], row['kind']): (row['total'], row['sessions']) for row in counts}
    if not selection.product_scoped:
        searches = events.filter(kind=Kind.SEARCH).order_by().values('term').annotate(
            total=Count('pk'), empty=Count('pk', filter=Q(has_results=False)),
        ).filter(total__gte=2).order_by('-total', 'term')[:50]
        result['searches'] = [(row['term'], row['total'], row['empty']) for row in searches]

    stages = (Kind.VIEW, Kind.CART, Kind.CHECKOUT, Kind.ORDER, Kind.COMPLETE)
    step = {kind: index for index, kind in enumerate(stages)}
    levels = defaultdict(int)
    cart_seen = set()
    ordered = set()
    seen_products = set()
    converted_products = set()
    sequence = events.filter(kind__in=stages, session_token__isnull=False)
    if selection.product_scoped:
        sequence = sequence.filter(Q(order__isnull=True) | Q(order_id__in=OrderItem.objects.filter(
            product_id__in=product_ids,
        ).values('order_id')))
    for session, kind, product in sequence.order_by(
        'occurred_at', 'pk',
    ).values_list('session_token', 'kind', 'product_id').iterator():
        if selection.product_scoped and kind in (Kind.VIEW, Kind.CART) and product not in product_ids:
            continue
        if kind == Kind.CART:
            cart_seen.add(session)
            if (session, product) in seen_products:
                converted_products.add((session, product))
        if kind == Kind.VIEW and product:
            seen_products.add((session, product))
        if kind == Kind.ORDER and session in cart_seen:
            ordered.add(session)
        if levels[session] == step[kind]:
            levels[session] += 1

    reached = [sum(level > index for level in levels.values()) for index in range(len(stages))]
    result['funnel'] = list(zip(('Viewed a product', 'Added to cart', 'Started checkout', 'Placed order', 'Completed order'), reached))
    result['abandonment'] = percentage(len(cart_seen - ordered), len(cart_seen))
    result['product_conversions'] = Counter(product for _, product in converted_products)
    return result


def make_reports(selection):
    current, previous = ledger(selection), ledger(selection.previous)
    products = list(scoped_products(selection).select_related('category').prefetch_related('images').order_by('name', 'pk'))
    active = [p for p in products if p.is_active]
    ids = {p.pk for p in products}
    days = (selection.last - selection.first).days + 1
    events = event_metrics(selection, ids)
    metrics = all_kpis(selection, current, previous, active, events, ids)
    sections = {'overview': overview(current, previous, metrics), 'sales': sales(selection, current, previous),
                'revenue': revenue(current, previous), 'products': product_report(selection, products, current, events),
                'categories': category_report(selection, products, current, previous),
                'customers': customers(selection, current, previous), 'inventory': inventory(active, current, days),
                'orders': fulfilment(current), 'promotions': promotions(selection, current), 'behaviour': behaviour(events)}
    from .forecast import forecast_report
    from payments.reporting import report as payment_report

    sections['returns'] = return_report(selection, ids)
    sections['payments'] = payment_report(selection)
    sections['forecast'] = forecast_report(selection, current.daily_units)
    sections['inventory']['tables'].extend(t for t in sections['forecast']['tables']
                                            if t['title'] == 'Demand and shortage recommendations')
    summary = {
        'buyers': len(current.buyers), 'guests': current.guest_orders,
        'orders': len(current.orders), 'units': current.units,
        'best': sections['products']['tables'][0]['rows'][:5],
    }
    return {'metrics': metrics, 'sections': sections, 'summary': summary, 'generated': timezone.now().isoformat(),
            'period': [selection.first.isoformat(), selection.last.isoformat()],
            'previous': [selection.previous.first.isoformat(), selection.previous.last.isoformat()]}


def all_kpis(selection, current, previous, active, events, ids):
    unscoped = not (selection.product_scoped or selection.order_scoped)
    users = get_user_model().objects.filter(is_staff=False)
    _, end = selection.window
    _, previous_end = selection.previous.window
    registered = users.filter(date_joined__lt=end).aggregate(
        current=Count('pk'), previous=Count('pk', filter=Q(date_joined__lt=previous_end))
    ) if unscoped else {}
    retention = percentage(len(current.buyers.keys() & previous.buyers.keys()), len(previous.buyers))
    sales_growth = growth(current.revenue, previous.revenue)
    older = ledger(selection.previous.previous)
    previous_retention = percentage(len(previous.buyers.keys() & older.buyers.keys()), len(older.buyers))
    earlier_events = event_metrics(selection.previous, ids) if events['funnel'] is not None else {}
    def conversion(data):
        funnel = data.get('funnel')
        return percentage(funnel[3][1], funnel[0][1]) if funnel else None
    definitions = [
        ('Total Revenue', 'revenue', '₹', current.revenue, previous.revenue, 'money', False),
        ('Total Sales', 'sales', '▥', current.units, previous.units, 'number', False),
        ('Total Orders', 'orders', '▤', len(current.orders), len(previous.orders), 'number', False),
        ('Total Customers', 'customers', '◎', registered.get('current'), registered.get('previous'), 'number', False),
        ('Total Products', 'products', '▧', len(active), None, 'number', False),
        ('Average Order Value', 'revenue', '₹', average(current.revenue, len(current.eligible_ids)), average(previous.revenue, len(previous.eligible_ids)), 'money', False),
        ('Recorded Discounts', 'revenue', '%', current.recorded_discount, previous.recorded_discount, 'money', None),
        ('Total Coupon Usage', 'promotions', '◇', sum(v[0] for v in current.coupons.values()), sum(v[0] for v in previous.coupons.values()), 'number', False),
        ('Delivered Orders', 'orders', '✓', current.statuses['delivered'], previous.statuses['delivered'], 'number', False),
        ('Pending Orders', 'orders', '◷', current.statuses['pending'], previous.statuses['pending'], 'number', True),
        ('Cancelled Orders', 'orders', '×', current.statuses['cancelled'], previous.statuses['cancelled'], 'number', True),
        ('Low Stock Products', 'inventory', '↓', sum(0 < p.stock <= LOW_STOCK for p in active), None, 'number', True),
        ('Out-of-Stock Products', 'inventory', '□', sum(p.stock == 0 for p in active), None, 'number', True),
        ('Customer Retention', 'customers', '↶', retention, previous_retention, 'percent', False),
        ('Revenue Growth', 'revenue', '↗', sales_growth, growth(previous.revenue, older.revenue), 'percent', False),
        ('Purchase Conversion', 'behaviour', '⇢', conversion(events), conversion(earlier_events), 'percent', False),
        ('Net Profit', 'revenue', '₹', None, None, 'money', False),
    ]
    metrics = []
    for title, section, icon, value, comparator, kind, reverse_signal in definitions:
        if kind == 'percent':
            delta = money(value - comparator) if value is not None and comparator is not None else None
        else:
            delta = growth(value, comparator)
        tone = 'neutral'
        if delta and reverse_signal is not None:
            tone = 'good' if (delta < 0) == reverse_signal else 'bad'
        metrics.append({'label': title, 'section': section, 'icon': icon, 'value': value,
                        'previous': comparator, 'delta': delta, 'type': kind, 'tone': tone})
    return metrics


def average(total, count):
    return money(Decimal(total) / count) if count else None


def overview(current, previous, metrics):
    return group('Overview', charts=[
        comparison_chart(current, previous),
        chart('Order status distribution', 'doughnut', [label for _, label in Order.STATUS_CHOICES],
              [dataset('Orders', [current.statuses[key] for key, _ in Order.STATUS_CHOICES])]),
    ], tables=[table('Key performance indicators', ['Metric', 'Selected period', 'Previous period', 'Change (% or pp)'],
                    [(m['label'], m['value'], m['previous'], m['delta']) for m in metrics])])


def comparison_chart(current, previous):
    count = max(len(current.trends), len(previous.trends))
    def alignment(ledger_data):
        return [row[2] for row in ledger_data.trends.values()] + [None] * (count - len(ledger_data.trends))
    labels = list(current.trends) + [f'Interval {i + 1}' for i in range(len(current.trends), count)]
    return chart('Revenue by interval versus previous period', 'line', labels,
                 [dataset('Selected period', alignment(current)), dataset('Previous period', alignment(previous))])


def sales(selection, current, previous):
    labels = list(current.trends)
    counts = [current.trends[label] for label in labels]
    hourly = [(day, hour, current.hours.get((i, hour), 0))
              for i, day in enumerate(WEEKDAYS) for hour in range(24)]
    brands = defaultdict(lambda: [0, ZERO])
    brand_map = dict(scoped_products(selection).values_list('pk', 'brand'))
    for key, facts in current.products.items():
        row = brands[brand_map.get(key) or 'Unspecified']
        row[0] += facts.units
        row[1] += facts.revenue
    peak = sorted((row for row in hourly if row[2]), key=lambda row: -row[2])[:10]
    return group('Sales analytics', tables=[
        table('Sales by time period', ['Period', 'Orders', 'Units sold', 'Recognised revenue', 'Cancelled'],
              [(name, *values) for name, values in current.trends.items()], ('text', 'number', 'number', 'money', 'number')),
        table('Sales by brand', ['Brand', 'Units sold', 'Merchandise revenue'],
              [(name, *amounts) for name, amounts in sorted(brands.items(), key=lambda item: -item[1][1])],
              ('text', 'number', 'money')),
        table('Peak shopping periods', ['Weekday', 'Hour', 'Eligible orders'], peak),
    ], charts=[
        chart('Units sold', 'area', labels, [dataset('Units', [row[1] for row in counts])]),
        comparison_chart(current, previous),
        chart('Peak shopping hours by weekday', 'heatmap', list(range(24)),
              [dataset(day, [current.hours.get((i, hour), 0) for hour in range(24)]) for i, day in enumerate(WEEKDAYS)]),
    ])


def revenue(current, previous):
    rows = [
        ('Gross order value before checkout discounts', current.gross, previous.gross),
        ('Eligible revenue before item refunds', current.revenue + current.refunds, previous.revenue + previous.refunds),
        ('Open order value', current.pending_value, previous.pending_value),
        ('Cancelled order value', current.cancelled_value, previous.cancelled_value),
        ('Recorded checkout discounts on eligible orders', current.recorded_discount, previous.recorded_discount),
        ('Coupon discount subset', current.coupon_discount, previous.coupon_discount),
        ('Identifiable shipping charges', current.shipping if not current.unknown_shipping else None,
         previous.shipping if not previous.unknown_shipping else None),
        ('Verified item refunds', current.refunds, previous.refunds),
        ('Net revenue after refunds', current.revenue, previous.revenue),
        ('Recorded cost of goods', None, None),
        ('Gross profit', None, None),
        ('Gross margin (%)', None, None),
        ('Average order value', average(current.revenue, len(current.eligible_ids)),
         average(previous.revenue, len(previous.eligible_ids))),
    ]
    return group('Revenue analytics', tables=[table('Financial reconciliation', ['Measure', 'Selected period', 'Previous period'],
                                                   rows, ('text', 'money', 'money'))],
                 charts=[comparison_chart(current, previous)])


def product_report(selection, products, current, events):
    by_id = {p.pk: p for p in products}
    names = product_names(products)
    active = {names[p.pk] for p in products if p.is_active}
    keys = {*current.products, *by_id}
    review_values = ProductReview.objects.filter(is_approved=True, product_id__in=by_id,
        **window_filters(selection, 'created_at')).values('product_id').annotate(value=Avg('rating'), count=Count('pk'))
    reviews = {row['product_id']: (money(str(row['value'])), row['count']) for row in review_values}
    body, links = [], {}
    merchandise = sum((item.revenue for item in current.products.values()), ZERO)
    for key in keys:
        product, result = by_id.get(key), current.products.get(key)
        name = names[key] if product else result.name + ' (archived)'
        if product:
            image = next((row.image for row in product.images.all() if row.image), product.image)
            links[name] = {'url': reverse('business_analytics:overview') + f'?report=products&product={product.pk}',
                           'image': image.url if image else ''}
        def interaction(kind):
            return events['counts'].get((key, kind), (0, 0))[0] if events['covered'] else None
        rating, review_count = reviews.get(key, (None, 0))
        amount = result.revenue if result else ZERO
        compare = product.compare_price if product else None
        markdown = percentage(compare - product.price, compare) if compare and compare > product.price else None
        viewed = events['counts'].get((key, Kind.VIEW), (0, 0))[1]
        body.append((name, result.units if result else 0, amount, result.orders if result else 0,
                     interaction(Kind.VIEW), interaction(Kind.WISHLIST), rating, review_count, markdown,
                     percentage(amount, merchandise),
                     percentage(events['product_conversions'].get(key, 0), viewed) if events['covered'] else None))
    body.sort(key=lambda row: (-row[1], row[0]))
    sold = [row for row in body if row[1] > 0]
    top = sold[:10]
    by_revenue = sorted(sold, key=lambda row: (-row[2], row[0]))[:10]
    pairs = [(by_id[left].name, by_id[right].name, count)
             for (left, right), count in current.pairs.most_common(20) if left in by_id and right in by_id]
    lists = [
        table('Product performance', ['Product', 'Units sold', 'Merchandise revenue', 'Orders', 'Views', 'Wishlist adds',
                                   'Approved rating', 'Reviews', 'Catalog markdown (%)', 'Revenue share (%)', 'View to cart (%)'],
              body, ('text', 'number', 'money', 'number', 'number', 'number', 'number', 'number', 'percent', 'percent', 'percent'), links),
        table('Top 10 by revenue', ['Product', 'Merchandise revenue'], [(row[0], row[2]) for row in by_revenue], ('text', 'money'), links),
        table('Least-selling active products', ['Product', 'Units sold'], sorted(((row[0], row[1]) for row in body
              if row[0] in active), key=lambda row: row[1])[:10], links=links),
        table('Frequently purchased together', ['Product', 'Also purchased', 'Eligible orders'], pairs, links=links),
    ]
    chart_links = [links.get(row[0], {}).get('url', '') for row in top]
    demand_labels = list(current.trends)
    demand_top = [key for key, fact in sorted(current.products.items(), key=lambda pair: -pair[1].units)[:5]]
    return group('Product analytics', tables=lists, charts=[
        chart('Top 10 bestselling products', 'horizontal', [row[0] for row in top],
              [dataset('Units sold', [row[1] for row in top])], links=chart_links),
        chart('Demand trends by product', 'stacked', demand_labels,
              [dataset(current.products[key].name, [current.product_trends.get(interval, {}).get(key, 0)
                                                   for interval in demand_labels]) for key in demand_top]),
    ])


def category_report(selection, products, current, previous):
    groups = defaultdict(list)
    for p in products:
        groups[p.category_id].append(p)
    categories = Category.objects.order_by('name')
    if selection.category:
        categories = categories.filter(pk=selection.category)
    if selection.product or selection.brand:
        categories = categories.filter(pk__in=groups)
    categories = [(item.pk, item.name) for item in categories]
    if None in groups:
        categories.append((None, 'Uncategorised'))
    all_revenue = sum((item.revenue for item in current.products.values()), ZERO)
    rows = []
    grid = []
    for key, title in categories:
        members = groups[key]
        available = [p for p in members if p.is_active]
        sold = sum(current.products[p.pk].units for p in members if p.pk in current.products)
        income = sum((current.products[p.pk].revenue for p in members if p.pk in current.products), ZERO)
        prior = sum((previous.products[p.pk].revenue for p in members if p.pk in previous.products), ZERO)
        best = max((p for p in members if p.pk in current.products), key=lambda p: current.products[p.pk].units, default=None)
        rows.append((title, len(available), sold, income, average(sum(p.price for p in available), len(available)),
                     best.name if best else None, sum(p.stock for p in available), growth(income, prior),
                     percentage(income, all_revenue)))
        ids = {p.pk for p in members}
        grid.append(dataset(title, [sum(value for pk, value in current.product_trends.get(period, {}).items() if pk in ids)
                                    for period in current.trends]))
    # Deleted products keep their order-line snapshots but have no reliable category.
    archived = [item for pk, item in current.products.items() if isinstance(pk, tuple)]
    if archived:
        income = sum((item.revenue for item in archived), ZERO)
        rows.append(('Archived products', 0, sum(item.units for item in archived), income, None,
                     max(archived, key=lambda item: item.units).name, 0, None, percentage(income, all_revenue)))
        grid.append(dataset('Archived products', [
            sum(value for pk, value in current.product_trends.get(period, {}).items() if isinstance(pk, tuple))
            for period in current.trends]))
    links = {name: {'url': reverse('business_analytics:overview') + f'?report=categories&category={pk}'}
             for pk, name in categories if pk}
    return group('Category analytics', tables=[table('Category performance', ['Category', 'Products', 'Units sold',
        'Merchandise revenue', 'Average catalog price', 'Bestseller', 'Available stock', 'Growth (%)', 'Revenue share (%)'],
        rows, ('text', 'number', 'number', 'money', 'money', 'text', 'number', 'percent', 'percent'), links)],
        charts=[
            chart('Category revenue', 'bar', [r[0] for r in rows], [dataset('Revenue', [r[3] for r in rows])],
                  links=[links.get(r[0], {}).get('url') for r in rows]),
            chart('Revenue contribution', 'doughnut', [r[0] for r in rows], [dataset('Revenue', [r[3] for r in rows])]),
            chart('Category demand over time', 'stacked', list(current.trends), grid[:15]),
        ])



def customers(selection, current, previous):
    users = get_user_model().objects.filter(is_staff=False)
    first, end = selection.window
    scoped = selection.product_scoped or selection.order_scoped
    orders = Order.objects.filter(ELIGIBLE, created_at__lt=end, user__is_staff=False, user_id__isnull=False)
    if selection.product_scoped:
        orders = orders.filter(pk__in=orders.filter(items__product__in=scoped_products(selection)).values('pk'))
    if selection.method:
        orders = orders.filter(payment_method=selection.method)
    if selection.status and selection.status != 'delivered':
        orders = orders.none()
    history = {row['user_id']: row for row in orders.order_by().values('user_id').annotate(
        first=Min('created_at'), last=Max('created_at'), visits=Count('pk'), lifetime=Sum('total_amount'),
    )}
    buyers = {key: values for key, values in current.buyers.items() if key in history}
    returning = sum(history[key]['first'] < first for key in buyers)
    repeated = sum(values[0] > 1 for values in buyers.values())
    registered = users.filter(date_joined__lt=end).count() if not scoped else None
    signups = users.filter(date_joined__gte=first, date_joined__lt=end).count() if not scoped else None
    prior = {key for key in previous.buyers if key in history}
    retention = percentage(len(prior & buyers.keys()), len(prior))
    spending = sum((order[1] for order in buyers.values()), ZERO)
    stats = [
        ('Registered accounts at period end', registered), ('New registrations', signups),
        ('New purchasing customers', len(buyers) - returning), ('Returning purchasing customers', returning),
        ('Active purchasing customers', len(buyers)), ('Repeat purchase rate (%)', percentage(repeated, len(buyers))),
        ('Guest purchases without an account', current.guest_orders),
        ('Average spend per active customer', average(spending, len(buyers))),
        ('Average purchases per active customer', average(sum(values[0] for values in buyers.values()), len(buyers))),
        ('Buyer retention from the previous period (%)', retention),
    ]

    sorted_paid = sorted(row['lifetime'] for row in history.values())
    high_value = sorted_paid[-((len(sorted_paid) + 3) // 4)] if sorted_paid else None
    segments = Counter()
    rfm = []
    for key, row in history.items():
        recency = (selection.last - timezone.localdate(row['last'])).days
        frequency = row['visits']
        monetary = row['lifetime'] if not selection.product_scoped else None
        if recency >= 180:
            segment = 'Inactive'
        elif recency >= 60:
            segment = 'Re-engagement'
        elif row['first'] >= first and frequency == 1:
            segment = 'New'
        elif monetary is not None and high_value and monetary >= high_value:
            segment = 'High value'
        elif frequency >= 3:
            segment = 'Loyal'
        else:
            segment = 'Recent'
        segments[segment] += 1
        rfm.append((f'Customer {key}', segment, recency, frequency, monetary,
                    buyers.get(key, [0, ZERO])[0], buyers.get(key, [0, ZERO])[1]))
    rfm.sort(key=lambda row: (-row[6], -row[3], row[0]))

    acquisition = Counter()
    if not scoped:
        dates = users.filter(date_joined__gte=first, date_joined__lt=end).order_by('date_joined').values_list('date_joined', flat=True)
        for instant in dates.iterator():
            acquisition[bucket(timezone.localtime(instant), selection.grain)] += 1
    geography = [(state.title(), count) for state, count in current.cities.most_common() if count >= 5]
    return group('Customer analytics', tables=[
        table('Customer metrics', ['Measure', 'Value'], stats),
        table('Customer spending and RFM', ['Customer reference', 'Segment', 'Days since purchase', 'Lifetime purchases',
            'Lifetime spend before item refunds', 'Period purchases', 'Period spend'], rfm,
              ('text', 'text', 'number', 'number', 'money', 'number', 'money')),
        table('Geographic distribution', ['State', 'Eligible orders'], geography),
    ], charts=[
        chart('Customer acquisition', 'line', acquisition, [dataset('New accounts', acquisition.values())]),
        chart('RFM segments', 'doughnut', segments, [dataset('Customers', segments.values())]),
        chart('Order distribution by state', 'horizontal', [key for key, _ in geography],
              [dataset('Orders', [value for _, value in geography])]),
    ])


def inventory(products, current, days):
    active_stock = sum(p.stock for p in products)
    names = product_names(products)
    shelves, counts, links = [], Counter(), {}
    for p in products:
        facts = current.products.get(p.pk)
        units = facts.units if facts else 0
        pace = Decimal(units) / days
        cover = money(Decimal(p.stock) / pace) if pace else None
        recommended = max(0, int((pace * 14).to_integral_value(rounding=ROUND_CEILING)) - p.stock) if pace else None
        supply = 'Out of stock' if not p.stock else ('Low stock' if p.stock <= LOW_STOCK else 'Available')
        movement = 'Fast-moving' if pace >= 1 else ('Slow-moving' if units <= 1 else 'Regular')
        surplus = bool(p.stock > LOW_STOCK and ((cover and cover >= 90) or (not pace and p.stock >= 20)))
        counts[supply] += 1
        counts[movement] += 1
        counts['Overstocked'] += surplus
        name = names[p.pk]
        shelves.append((name, p.stock, supply, movement, surplus, units, cover, recommended))
        links[name] = {'url': reverse('admin:catalog_product_change', args=[p.pk])}
    shelves.sort(key=lambda row: (row[1] > LOW_STOCK, -(row[-1] or 0), row[1], row[0]))
    rows = [('Total available inventory units', active_stock), ('Active products', len(products)),
            *[(label, counts[label]) for label in ('Low stock', 'Out of stock', 'Overstocked', 'Fast-moving', 'Slow-moving')],
            ('Inventory value', None), ('Inventory turnover', None)]
    levels = ['Available', 'Low stock', 'Out of stock']
    return group('Inventory analytics', tables=[
        table('Inventory position', ['Measure', 'Current'], rows),
        table('Stock and restock recommendations', ['Product', 'Stock units', 'Availability', 'Movement',
              'Overstocked', 'Units sold', 'Stock cover (days)', 'Suggested restock units'],
              shelves, ('text', 'number', 'text', 'text', 'text', 'number', 'number', 'number'), links),
    ], charts=[chart('Stock availability', 'bar', levels, [dataset('Products', [counts[key] for key in levels])])])


def fulfilment(current):
    details = {key: (status, created, payment) for key, status, created, payment in current.orders}
    durations = []
    completed_at = {}
    if details:
        first = min(row[1] for row in details.values())
        for pk, when in AnalyticsEvent.objects.filter(kind=Kind.COMPLETE, occurred_at__gte=first).values_list('order_id', 'occurred_at').iterator():
            if pk in details and details[pk][0] == 'delivered' and when >= details[pk][1]:
                completed_at[pk] = when
                durations.append(Decimal(str((when - details[pk][1]).total_seconds())) / 3600)
    tracking_rows = OrderTracking.objects.filter(details_confirmed=True, order__created_at__gte=min(
        (row[1] for row in details.values()), default=timezone.now(),
    )).values_list('order_id', 'agent_id', 'estimated_delivery_time')
    agents = defaultdict(lambda: [0, 0, 0, 0])
    delayed = []
    overdue = 0
    now = timezone.now()
    for pk, agent_id, estimate in tracking_rows.iterator():
        if pk not in details:
            continue
        status, created, method = details[pk]
        late = status in PENDING and estimate and estimate < now
        if late:
            overdue += 1
            delayed.append((f'ORD{pk:06d}', dict(Order.STATUS_CHOICES).get(status, status),
                            timezone.localtime(estimate).isoformat(timespec='minutes'),
                            money(Decimal(str((now - estimate).total_seconds())) / 3600)))
        if agent_id:
            record = agents[agent_id]
            record[0] += 1
            record[1] += status == 'delivered'
            record[2] += bool(late)
            record[3] += bool(pk in completed_at and estimate and completed_at[pk] > estimate)

    total = len(current.orders)
    metrics = [('Order completion rate (%)', percentage(current.statuses['delivered'], total)),
               ('Cancellation rate (%)', percentage(current.statuses['cancelled'], total)),
               ('Orders still processing', sum(current.statuses[s] for s in PENDING)),
               ('Average delivery time (hours)', average(sum(durations, ZERO), len(durations))),
               ('Deliveries with recorded completion time', len(durations)), ('Overdue open orders', overdue)]
    statuses = [(name, current.statuses[key]) for key, name in Order.STATUS_CHOICES]
    agents_rows = [(f'Partner {key}', *counts) for key, counts in sorted(agents.items())]
    return group('Order and delivery analytics', tables=[
        table('Fulfilment metrics', ['Measure', 'Current period'], metrics),
        table('Order statuses', ['Status', 'Orders'], statuses),
        table('Orders past their saved estimate', ['Order', 'Status', 'Delivery estimate', 'Hours overdue'], delayed),
        table('Delivery partner performance', ['Partner reference', 'Assigned', 'Delivered', 'Overdue open', 'Recorded late'],
              agents_rows),
    ], charts=[
        chart('Order status distribution', 'doughnut', [label for label, _ in statuses],
              [dataset('Orders', [value for _, value in statuses])]),
        chart('Orders by payment method', 'pie', current.payments, [dataset('Orders', current.payments.values())]),
        chart('Order volume and cancellations', 'bar', current.trends,
              [dataset('Placed', [row[0] for row in current.trends.values()]),
               dataset('Cancelled', [row[3] for row in current.trends.values()])]),
    ])


def promotions(selection, current):
    start, end = selection.window
    scope = selection.order_scoped or selection.product_scoped
    daily = DailyCoupon.objects.filter(created_at__gte=start, created_at__lt=end)
    shared = Coupon.objects.filter(created_at__gte=start, created_at__lt=end)
    coupon_rows = [(code, *values) for code, values in sorted(current.coupons.items(), key=lambda item: (-item[1][0], item[0]))]
    issued_daily = daily.count() if not scope else None
    claimed_redeemed = daily.filter(orders__in=current.eligible_ids).distinct().count() if issued_daily else 0
    rewards = RewardRedemption.objects.filter(created_at__gte=start, created_at__lt=end)
    flash = FlashSale.objects.filter(start_date__lt=end, end_date__gte=start).select_related('product')
    offers = Offer.objects.filter(start_date__lt=end, end_date__gte=start)
    if selection.product_scoped:
        flash = flash.filter(product__in=scoped_products(selection))
        matching = scoped_products(selection)
        offers = offers.filter(Q(product__in=matching) | Q(category_id__in=matching.values('category_id')))
    if selection.order_scoped:
        flash = flash.none()
        offers = offers.none()
    summary = [('Shared coupon definitions created', shared.count() if not scope else None),
               ('Personal coupons issued', issued_daily), ('Coupon redemptions on eligible orders', sum(row[1] for row in coupon_rows)),
               ('Expired personal coupons from selected issuance', daily.filter(expires_at__lt=min(end, timezone.now())).count() if not scope else None),
               ('Expired shared coupons from selected creation', shared.filter(expiry_date__lt=min(end, timezone.now())).count() if not scope else None),
               ('Personal coupon issuance cohort redeemed (%)', percentage(claimed_redeemed, issued_daily)),
               ('Recorded coupon discounts', current.coupon_discount),
               ('Revenue from eligible coupon orders', sum((row[3] for row in coupon_rows), ZERO)),
               ('Flash sales overlapping the period', flash.count()), ('Offers overlapping the period', offers.count()),
               ('Recorded wheel spins', SpinWheelSpin.objects.filter(created_at__gte=start, created_at__lt=end).count() if not scope else None),
               ('Reward redemptions', rewards.count() if not scope else None),
               ('Reward points spent', (rewards.aggregate(total=Sum('points_spent'))['total'] or 0) if not scope else None),
               ('Completed shopping missions', missions_completed(start, end) if not scope else None)]
    return group('Promotion analytics', tables=[
        table('Promotion metrics', ['Measure', 'Selected period'], summary),
        table('Coupon performance', ['Coupon', 'Eligible orders', 'Discount', 'Associated order revenue'],
            coupon_rows, ('text', 'number', 'money', 'money')),
        table('Flash sale counters', ['Flash sale', 'Product', 'Units recorded across the campaign', 'Planned stock'],
            [(sale.title or sale.product.name, sale.product.name, sale.sold_count, sale.stock_limit or None) for sale in flash]),
    ], charts=[chart('Most-used coupons', 'horizontal', [r[0] for r in coupon_rows[:10]],
                    [dataset('Uses', [r[1] for r in coupon_rows[:10]])])])


def missions_completed(start, end):
    return MissionProgress.objects.filter(completed_at__gte=start, completed_at__lt=end).count()


def behaviour(events):
    observed = events['funnel']
    if observed is None:
        note = ('Shopping event reports are unavailable for the selected dates or order filters.'
                if events['start'] else 'No shopping events have been recorded yet. Older visits cannot be reconstructed.')
        return group('Shopping behaviour and conversion', note=note)
    counts = [value for _, value in observed]
    rollup = [('View-to-cart conversion (%)', percentage(counts[1], counts[0])),
              ('Cart-to-checkout conversion (%)', percentage(counts[2], counts[1])),
              ('Checkout-to-order conversion (%)', percentage(counts[3], counts[2])),
              ('Overall purchase conversion (%)', percentage(counts[3], counts[0])),
              ('Cart abandonment (%)', events['abandonment'])]
    return group('Shopping behaviour and conversion',
                 note=f"Event history is available from {events['start']}.",
                 tables=[
                     table('Ordered funnel stages', ['Stage', 'Anonymous sessions'], observed),
                     table('Conversion rates', ['Measure', 'Rate (%)'], rollup, ('text', 'percent')),
                     table('Popular search terms and no-result searches', ['Search term', 'Searches', 'No results'], events['searches']),
                 ], charts=[chart('Shopping conversion funnel', 'funnel', [name for name, _ in observed],
                                 [dataset('Sessions', counts)])])


def return_report(selection, ids):
    from orders.aftercare import ReturnRequest
    from .metrics import scoped_orders
    lines = OrderItem.objects.filter(order__in=scoped_orders(selection).filter(status='delivered',total_amount__gt=0))
    if selection.product_scoped:
        lines = lines.filter(product_id__in=ids)
    cases = ReturnRequest.objects.filter(item__in=lines)
    tables = []
    for field, title in [('product_name','Product'),('product__category__name','Category')]:
        totals = lines.order_by().values(field).annotate(n=Sum('quantity'))
        key = 'item__'+field
        accepted = {row[key]:row['n'] for row in cases.exclude(disposition='').values(key).annotate(n=Sum('quantity'))}
        rows = [(r[field] or 'Archived',r['n'],accepted.get(r[field],0),percentage(accepted.get(r[field],0),r['n']))
                for r in totals if r[field] in accepted]
        tables.append(table(title+' return rates',[title,'Delivered','Accepted','Rate (%)'],
                            sorted(rows,key=lambda r:-r[2])))
    for field,title in [('reason','Reason'),('disposition','Inspection outcome'),('status','Status'),
                        ('customer_id','Customer ID')]:
        rows = [(r[field] or 'Pending',r['n'],r['units'],r['amount'] or ZERO) for r in
                cases.values(field).annotate(n=Count('pk'),units=Sum('quantity'),amount=Sum(
                    'refund__amount', filter=Q(refund__verified__isnull=False))).order_by('-n')]
        tables.append(table(title,[title,'Requests','Units','Verified INR'],rows))
    periods = defaultdict(lambda:[0,0,0,ZERO])
    for case in cases.select_related('refund','item__order'):
        values = periods[bucket(timezone.localtime(case.item.order.created_at),selection.grain)]
        values[0] += 1
        values[1] += case.kind=='replace'
        values[2] += case.kind=='replace' and case.status in ('replacement_delivered','completed')
        if hasattr(case,'refund') and case.refund.verified:
            values[3] += case.refund.amount
    tables.append(table('Order periods',['Period','Requests','Replacements','Delivered replacements','Refund INR'],
                        [(label,*row) for label,row in periods.items()]))
    tables.append(table('Processing time',['Request','Type','Hours to completion'],
        [(c.number,c.kind,round((c.updated-c.created).total_seconds()/3600,2)) for c in cases.filter(status='completed')]))
    reasons = tables[2]['rows']
    return group('Returns and refunds', tables=tables, charts=[
        chart('Reasons','bar',[r[0] for r in reasons],[dataset('Requests',[r[1] for r in reasons])])])

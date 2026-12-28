from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta, timezone as utc
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations

from django.db.models import Prefetch, Q
from django.contrib.auth import get_user_model
from django.utils import timezone

from catalog.models import Product
from orders.models import Order, OrderItem


ZERO = Decimal('0.00')
CENT = Decimal('0.01')
PENDING = ('pending', 'confirmed', 'packed', 'shipped', 'out_for_delivery')
ELIGIBLE = Q(status='delivered', payment_demo=False) & (Q(payment_method='cod') | Q(payment_status='paid')) & ~Q(
    payment_status__in=('cancelled', 'failed', 'refunded', 'partially_refunded'),
)
LOW_STOCK = 5


def money(amount):
    return Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP)


def percentage(numerator, denominator):
    return money(Decimal(numerator) * 100 / denominator) if denominator else None


def growth(current, previous):
    return percentage(current - previous, previous) if current is not None and previous else None


def scoped_products(selection):
    products = Product.objects.all()
    if selection.product:
        products = products.filter(pk=selection.product)
    if selection.category:
        products = products.filter(category_id=selection.category)
    if selection.brand:
        products = products.filter(brand__iexact=selection.brand)
    return products


def scoped_orders(selection):
    start, end = selection.window
    orders = Order.objects.filter(created_at__gte=start, created_at__lt=end, payment_demo=False)
    if selection.status:
        orders = orders.filter(status=selection.status)
    if selection.method:
        orders = orders.filter(payment_method=selection.method)
    return orders


def is_revenue(order):
    return (
        not order.payment_demo and order.status == 'delivered'
        and order.payment_status not in ('cancelled', 'failed', 'refunded', 'partially_refunded')
        and (order.payment_method == 'cod' or order.payment_status == 'paid')
    )


def bucket(day, grain):
    if grain == 'hour':
        return day.strftime('%d %b %H:00 %z')
    if grain == 'week':
        monday = day - timedelta(days=day.weekday())
        return monday.strftime('%d %b %Y')
    if grain == 'month':
        return day.strftime('%b %Y')
    if grain == 'quarter':
        return f'{day.year} Q{(day.month - 1) // 3 + 1}'
    if grain == 'year':
        return str(day.year)
    return day.strftime('%d %b %Y')


@dataclass
class ProductTotals:
    name: str
    units: int = 0
    revenue: Decimal = ZERO
    orders: int = 0


@dataclass
class Ledger:
    orders: list = field(default_factory=list)
    eligible_ids: list = field(default_factory=list)
    statuses: Counter = field(default_factory=Counter)
    payments: Counter = field(default_factory=Counter)
    products: dict = field(default_factory=dict)
    buyers: dict = field(default_factory=dict)
    guest_orders: int = 0
    coupons: dict = field(default_factory=dict)
    pairs: Counter = field(default_factory=Counter)
    cities: Counter = field(default_factory=Counter)
    trends: dict = field(default_factory=dict)
    product_trends: dict = field(default_factory=dict)
    daily_units: Counter = field(default_factory=Counter)
    hours: Counter = field(default_factory=Counter)
    refunds: Decimal = ZERO
    gross: Decimal = ZERO
    revenue: Decimal = ZERO
    coupon_discount: Decimal = ZERO
    recorded_discount: Decimal = ZERO
    shipping: Decimal = ZERO
    unknown_shipping: int = 0
    pending_value: Decimal = ZERO
    cancelled_value: Decimal = ZERO
    units: int = 0


def allocate(total, lines):
    """Allocate order-level adjustments proportionally and reconcile the final cent."""
    values = [line.subtotal for line in lines]
    if not sum(values):
        values = [line.quantity for line in lines]
    denominator = sum(values)
    amount = ZERO
    for value in values:
        target = amount + Decimal(value)
        yield money(total * target / denominator) - money(total * amount / denominator) if denominator else ZERO
        amount = target


def ledger(selection):
    scoped_ids = set(scoped_products(selection).values_list('pk', flat=True)) if selection.product_scoped else None
    item_fields = ('pk', 'order_id', 'product_id', 'product_name', 'quantity', 'price')
    orders = scoped_orders(selection).only('id', 'status', 'payment_status', 'payment_method', 'payment_demo', 'total_amount',
        'discount_amount', 'coupon_code', 'created_at', 'user_id', 'state').prefetch_related(Prefetch(
            'items', queryset=OrderItem.objects.only(*item_fields).order_by('pk'), to_attr='report_lines',
        )).order_by('created_at', 'pk')
    result = Ledger()
    first, end = selection.window
    if selection.grain == 'hour':
        first, end = first.astimezone(utc.utc), end.astimezone(utc.utc)
        step = timedelta(hours=1)
    else:
        step = timedelta(days=1)
    while first < end:
        result.trends.setdefault(bucket(timezone.localtime(first), selection.grain), [0, 0, ZERO, 0])
        first += step
    staff = set(get_user_model().objects.filter(is_staff=True).values_list('pk', flat=True))
    from orders.aftercare import RefundTransaction
    refunds = defaultdict(Decimal)
    for line_id, amount in RefundTransaction.objects.filter(
        request__item__order__in=scoped_orders(selection), verified__isnull=False
    ).values_list('request__item_id', 'amount'):
        refunds[line_id] += amount
    for order in orders.iterator(chunk_size=500):
        lines = order.report_lines
        included = [scoped_ids is None or line.product_id in scoped_ids for line in lines]
        if scoped_ids is not None and not any(included):
            continue

        result.orders.append((order.pk, order.status, order.created_at, order.payment_method))
        result.statuses[order.status] += 1
        result.payments[order.payment_method] += 1
        discount = order.discount_amount
        gross = order.total_amount + discount
        total = order.total_amount
        freight = gross - sum(line.subtotal for line in lines)
        known_freight = bool(lines) and freight >= 0
        discounts = list(allocate(discount, lines))
        if scoped_ids is not None:
            # Product and category scopes represent their merchandise and prorated checkout adjustments.
            part_shipping = sum(ship for ship, chosen in zip(allocate(freight, lines), included) if chosen) if known_freight else ZERO
            discount = sum(adjustment for adjustment, chosen in zip(discounts, included) if chosen)
            gross = sum(line.subtotal for line, chosen in zip(lines, included) if chosen) + part_shipping
            total = gross - discount
            freight = part_shipping

        result.gross += gross
        if order.status == 'cancelled':
            result.cancelled_value += total
        if order.status in PENDING:
            result.pending_value += total
        local = timezone.localtime(order.created_at)
        time_key = bucket(local, selection.grain)
        trend = result.trends.setdefault(time_key, [0, 0, ZERO, 0])
        trend[0] += 1
        trend[3] += order.status == 'cancelled'
        if not is_revenue(order):
            continue

        result.eligible_ids.append(order.pk)
        returned = sum(refunds[line.pk] for line, chosen in zip(lines, included) if chosen)
        result.refunds += returned
        total -= returned
        result.revenue += total
        trend[2] += total
        result.recorded_discount += discount
        if known_freight:
            result.shipping += freight
        else:
            result.unknown_shipping += 1
        if order.coupon_code:
            result.coupon_discount += discount
            coupon = result.coupons.setdefault(order.coupon_code, [0, ZERO, ZERO])
            coupon[0] += 1
            coupon[1] += discount
            coupon[2] += total
        if order.user_id is None:
            result.guest_orders += 1
        elif order.user_id not in staff:
            shopper = result.buyers.setdefault(order.user_id, [0, ZERO, order.created_at])
            shopper[0] += 1
            shopper[1] += total
            shopper[2] = order.created_at
        if region := ' '.join(order.state.split()).casefold():
            result.cities[region] += 1

        result.hours[(local.weekday(), local.hour)] += 1
        bought = set()
        order_products = set()
        for line, chosen, adjustment in zip(lines, included, discounts):
            if not chosen:
                continue
            key = line.product_id if line.product_id else ('archived', line.product_name)
            stats = result.products.setdefault(key, ProductTotals(line.product_name))
            stats.units += line.quantity
            stats.revenue += line.subtotal - adjustment - refunds[line.pk]
            order_products.add(key)
            if line.product_id:
                bought.add(line.product_id)
            result.units += line.quantity
            result.daily_units[local.date()] += line.quantity
            trend[1] += line.quantity
            demand = result.product_trends.setdefault(time_key, Counter())
            demand[key] += line.quantity
        for key in order_products:
            result.products[key].orders += 1
        if not selection.product_scoped:
            result.pairs.update(combinations(sorted(bought), 2))
    return result

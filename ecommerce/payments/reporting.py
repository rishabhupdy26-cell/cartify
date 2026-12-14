from collections import Counter, defaultdict
from decimal import Decimal

from django.db.models import BooleanField, Case, When
from django.utils import timezone

from orders.analytics.metrics import ZERO, bucket, percentage, scoped_orders, scoped_products
from orders.analytics.reports import chart, dataset, group, table
from orders.models import OrderItem

from .models import Payment, UPISubmission
from .upi import REVIEW


def report(selection):
    start, end = selection.window
    payments = Payment.objects.filter(payment_method='upi', order__payment_demo=False)
    orders = scoped_orders(selection)
    if selection.status:
        payments = payments.filter(order__status=selection.status)
    if selection.method and selection.method != 'upi':
        payments = payments.none()
    if selection.product_scoped:
        match = OrderItem.objects.filter(product__in=scoped_products(selection)).values('order_id')
        payments = payments.filter(order_id__in=match)
        orders = orders.filter(pk__in=match)
    verified = payments.filter(verified_at__gte=start, verified_at__lt=end).values_list('verified_at', 'received_amount')
    refunded = payments.filter(refunded_at__gte=start, refunded_at__lt=end).values_list('refunded_at', 'received_amount')
    issued = list(payments.filter(created_at__gte=start, created_at__lt=end).annotate(
        approved=Case(When(receipt_pdf__isnull=False, then=True), default=False, output_field=BooleanField()),
    ).values('pk', 'status', 'amount', 'verified_at', 'approved'))
    by_day = defaultdict(lambda: [ZERO, ZERO])
    collected = ZERO
    refunds = ZERO
    for when, value in verified.iterator():
        by_day[timezone.localtime(when).date()][0] += value
        collected += value
    from itertools import chain
    from orders.aftercare import RefundTransaction
    item_refunds = RefundTransaction.objects.filter(
        request__item__order_id__in=payments.values('order_id'), verified__gte=start, verified__lt=end)
    if selection.product_scoped:
        item_refunds = item_refunds.filter(request__item__product__in=scoped_products(selection))
    for when, value in chain(refunded.iterator(), item_refunds.values_list('verified', 'amount')):
        by_day[timezone.localtime(when).date()][1] += value
        refunds += value
    buckets = defaultdict(lambda: [ZERO, ZERO])
    for date, values in sorted(by_day.items()):
        row = buckets[bucket(date, selection.grain if selection.grain != 'hour' else 'day')]
        row[0] += values[0]
        row[1] += values[1]
    pending = {row['pk']: row for row in issued}
    delays = []
    submitted = set()
    for payment_id, sent in UPISubmission.objects.filter(payment__in=payments, created_at__lt=end).order_by(
        'created_at', 'pk',
    ).values_list('payment_id', 'created_at').iterator():
        if payment_id not in pending or payment_id in submitted:
            continue
        submitted.add(payment_id)
        verified_at = pending[payment_id]['verified_at']
        if verified_at and sent <= verified_at < end:
            delays.append(Decimal(str((verified_at - sent).total_seconds())) / 60)
    statuses = Counter(row['status'] for row in issued)
    method_counts = Counter(orders.values_list('payment_method', flat=True))
    records = [
        ('Verified UPI credits (INR)', collected), ('Recorded UPI refunds (INR)', refunds), ('Net UPI cash movement (INR)', collected - refunds),
        ('Pending verification amount (INR)', sum((row['amount'] for row in issued if row['status'] in REVIEW), ZERO)),
        ('Awaiting transfer amount (INR)', sum((row['amount'] for row in issued if row['status'] == 'awaiting'), ZERO)),
        ('Rejected registrations', statuses['rejected']), ('Refunds pending', statuses['refund_pending']),
        ('Payment intent approval rate (%)', percentage(sum(bool(row['approved'] and row['verified_at'] < end) for row in issued), len(issued))),
        ('Mean minutes to verification', round(sum(delays) / len(delays), 2) if delays else None),
    ]
    return group('Payments and reconciliation', tables=[
        table('Payments summary', ['Measure', 'Selected period'], records),
        table('Verified cash movements', ['Period', 'Credits', 'Refunds'],
              [(label, *values) for label, values in buckets.items()], ('text', 'money', 'money')),
        table('Payment methods on placed orders', ['Method', 'Orders'], list(method_counts.items())),
        table('Current status of period UPI intents', ['Status', 'Payments'], list(statuses.items())),
    ], charts=[
        chart('Verified UPI credits and refunds', 'bar', buckets,
              [dataset('Credits', [row[0] for row in buckets.values()]), dataset('Refunds', [row[1] for row in buckets.values()])]),
        chart('Checkout payment methods', 'doughnut', method_counts, [dataset('Orders', method_counts.values())]),
    ])

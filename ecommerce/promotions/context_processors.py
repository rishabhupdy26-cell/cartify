from .models import FlashSale
from django.utils import timezone
from django.utils.functional import SimpleLazyObject


def compare_count_processor(request):
    ids = request.session.get('compare_list', [])
    if not isinstance(ids, list):
        ids = []
    return {'compare_count': len(ids)}


def active_flash_sale_processor(request):
    """Expose whether any flash sale is currently live, for nav badges."""
    # Admin pages don't render the storefront nav — skip the query there.
    if request.path.startswith('/admin/'):
        return {'live_flash_sales_count': 0}
    # Most templates have no badge. Only count deals when one is rendered.
    return {'live_flash_sales_count': SimpleLazyObject(lambda: FlashSale.objects.live(timezone.now()).count())}


# ============================================================
# ADMIN DASHBOARD: Top-navbar notification bell (real data)
# ============================================================
LOW_STOCK_THRESHOLD = 20


def admin_notifications_processor(request):
    """Provide real pending-order / low-stock notifications for the admin
    top navbar bell. Scoped to /admin/ requests only so the storefront pages
    don't pay for the extra queries.
    """
    if not request.path.startswith('/admin/') or not request.user.is_staff:
        return {}

    from orders.models import Order
    from catalog.models import Product

    pending_orders = Order.objects.filter(status='pending', payment_demo=False).exclude(payment_method='upi')
    pending_orders_count = pending_orders.count()
    low_stock_count = Product.objects.filter(is_active=True, stock__lte=LOW_STOCK_THRESHOLD).count()

    notifications = []
    returns_count = 0
    if request.user.has_perm('orders.change_returnrequest'):
        from orders.aftercare import ReturnRequest
        from django.urls import reverse
        queue = ReturnRequest.objects.filter(status__in=['requested','review','received','inspection',
            'refund_pending','refund_processing','pickup_failed','refund_failed']).order_by('updated')
        returns_count = queue.count()
        for case in queue[:3]:
            notifications.append({'icon':'fa-rotate-left', 'color':'#be185d',
                'text':f'{case.number} - {case.get_status_display()}', 'time':case.updated,
                'url':reverse('return_review', args=[case.key])})
    upi_count = 0
    if request.user.has_perm('payments.verify_upi'):
        from django.urls import reverse
        from payments.models import Payment
        from payments.upi import REVIEW

        queue = Payment.objects.filter(payment_method='upi', order__payment_demo=False,
                                       status__in=REVIEW | {'refund_pending'}).select_related('order').order_by('-updated_at')
        upi_count = queue.count()
        for payment in queue[:4]:
            alerts = set(payment.audit.values_list('action', flat=True))
            detail = 'Ready for payment review'
            if payment.status == 'refund_pending':
                detail = 'Refund needs reconciliation'
            elif 'duplicate_reference' in alerts:
                detail = 'Possible duplicate payment'
            elif 'late_submission' in alerts:
                detail = 'Late payment submission'
            notifications.append({
                'icon': 'fa-wallet', 'color': '#be185d', 'text': f'{payment.order.order_number} · {detail}',
                'time': payment.updated_at, 'url': reverse('upi_admin_review', args=[payment.pk]),
            })
    for order in pending_orders.order_by('-created_at')[:4]:
        notifications.append({
            'icon': 'fa-receipt',
            'color': '#f59e0b',
            'text': f'Order {order.order_number} is pending confirmation',
            'time': order.created_at,
            'url': f'/admin/orders/order/{order.id}/change/',
        })
    for product in Product.objects.filter(is_active=True, stock__lte=LOW_STOCK_THRESHOLD).order_by('stock')[:4]:
        notifications.append({
            'icon': 'fa-triangle-exclamation',
            'color': '#ef4444',
            'text': f'{product.name} is low on stock ({product.stock} left)',
            'time': None,
            'url': f'/admin/catalog/product/{product.id}/change/',
        })

    return {
        'admin_pending_orders_count': pending_orders_count,
        'admin_low_stock_count': low_stock_count,
        'admin_notifications_total': pending_orders_count + low_stock_count + upi_count + returns_count,
        'admin_notifications': notifications[:6],
    }

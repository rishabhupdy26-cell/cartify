"""
Auto-sync Order.status → OrderTracking.status whenever an Order is saved
(e.g. admin changes the status in the Django admin panel).
"""
from django.db.models.signals import post_save
from django.dispatch import receiver
from orders.models import Order


# Mapping from Order.STATUS_CHOICES values to OrderTracking.ORDER_STATUS_CHOICES values
ORDER_TO_TRACKING_STATUS = {
    'pending': 'placed',
    'confirmed': 'confirmed',
    'packed': 'packed',
    'shipped': 'shipped',
    'out_for_delivery': 'out_for_delivery',
    'delivered': 'delivered',
    # 'cancelled' has no tracking equivalent — leave tracking as-is
}

TRACKING_ORDER = ['placed', 'confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered']


@receiver(post_save, sender=Order)
def sync_order_status_to_tracking(sender, instance, **kwargs):
    """When Order.status changes, update the linked OrderTracking record."""
    from .models import OrderTracking

    if instance.payment_demo:
        return
    try:
        tracking = OrderTracking.objects.get(order=instance)
    except OrderTracking.DoesNotExist:
        return  # No tracking record yet — it will be created on first track-page visit

    mapped = ORDER_TO_TRACKING_STATUS.get(instance.status)
    if not mapped or mapped == tracking.status:
        return

    # Only advance forward (never regress)
    try:
        current_idx = TRACKING_ORDER.index(tracking.status)
        new_idx = TRACKING_ORDER.index(mapped)
    except ValueError:
        return

    if new_idx >= current_idx:
        tracking.status = mapped
        tracking.save(update_fields=['status'])

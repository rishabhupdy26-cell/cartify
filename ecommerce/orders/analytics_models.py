from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class AnalyticsEvent(models.Model):
    class Kind(models.TextChoices):
        VIEW = 'view', 'Product view'
        CLICK = 'click', 'Product click'
        SEARCH = 'search', 'Product search'
        CART = 'cart', 'Add to cart'
        WISHLIST = 'wishlist', 'Add to wishlist'
        CHECKOUT = 'checkout', 'Checkout started'
        ORDER = 'order', 'Order placed'
        COMPLETE = 'complete', 'Order completed'

    kind = models.CharField(max_length=12, choices=Kind.choices)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    session_token = models.UUIDField(null=True, editable=False)
    product = models.ForeignKey('catalog.Product', null=True, on_delete=models.SET_NULL)
    order = models.ForeignKey('orders.Order', null=True, on_delete=models.CASCADE)
    term = models.CharField(max_length=60, blank=True)
    has_results = models.BooleanField(null=True)
    dedupe = models.CharField(max_length=64, unique=True, editable=False)

    class Meta:
        default_permissions = ()
        permissions = [('view_business_analytics', 'Can view and export business analytics')]
        indexes = [
            models.Index(fields=['kind', 'occurred_at'], name='analytics_kind_time_idx'),
            models.Index(fields=['product', 'kind', 'occurred_at'], name='analytics_product_time_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['kind', 'order'], condition=Q(order__isnull=False),
                                    name='analytics_unique_order_event'),
        ]


class AnalyticsDelivery(models.Model):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=16)
    period_end = models.DateField()
    claimed_at = models.DateTimeField(default=timezone.now)
    delivered_at = models.DateTimeField(null=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=['recipient', 'kind', 'period_end'], name='analytics_unique_delivery'),
        ]

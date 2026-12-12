from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class ShoppingPlatform(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=80)
    mark = models.CharField(max_length=4)
    enabled = models.BooleanField(default=False)
    refresh_minutes = models.PositiveIntegerField(default=360, validators=[MinValueValidator(15)])
    stale_minutes = models.PositiveIntegerField(default=1440, validators=[MinValueValidator(30)])
    next_sync_at = models.DateTimeField(default=timezone.now)
    last_sync_started_at = models.DateTimeField(null=True, blank=True)
    retry_not_before = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.CheckConstraint(condition=Q(refresh_minutes__gte=15) & Q(stale_minutes__gte=F('refresh_minutes')),
                                   name='market_refresh_window_valid'),
        ]

    def __str__(self):
        return self.name


class ExternalProduct(models.Model):
    class Mode(models.TextChoices):
        LIVE = 'live', 'Live'
        DEMO = 'demo', 'Demonstration'

    class Availability(models.TextChoices):
        AVAILABLE = 'in_stock', 'In stock'
        OUT = 'out_of_stock', 'Out of stock'
        UNKNOWN = 'unknown', 'Unknown'

    platform = models.ForeignKey(ShoppingPlatform, on_delete=models.PROTECT, related_name='listings')
    mode = models.CharField(max_length=4, choices=Mode.choices)
    external_id = models.CharField(max_length=160)
    title = models.CharField(max_length=300)
    identity = models.JSONField(default=dict, blank=True)
    url = models.URLField(max_length=1000, blank=True)
    image_url = models.URLField(max_length=1000, blank=True)
    seller = models.CharField(max_length=150, blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    shipping = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    availability = models.CharField(max_length=12, choices=Availability.choices)
    stock = models.PositiveIntegerField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    observed_at = models.DateTimeField(db_index=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['platform', 'mode', 'external_id'], name='market_listing_unique'),
            models.CheckConstraint(
                condition=Q(price__gte=0) & (Q(original_price__isnull=True) | Q(original_price__gte=F('price')))
                & (Q(shipping__isnull=True) | Q(shipping__gte=0))
                & (Q(rating__isnull=True) | Q(rating__range=(0, 5))), name='market_listing_values_valid',
            ),
        ]

    def __str__(self):
        return f'{self.platform}: {self.title}'


class ProductMatch(models.Model):
    class Status(models.TextChoices):
        APPROVED = 'approved', 'Approved'
        REVIEW = 'review', 'Needs review'
        REJECTED = 'rejected', 'Rejected'

    product = models.ForeignKey('catalog.Product', on_delete=models.CASCADE, related_name='market_matches')
    listing = models.ForeignKey(ExternalProduct, on_delete=models.CASCADE, related_name='matches')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.REVIEW)
    confidence = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    evidence = models.JSONField(default=dict, blank=True)
    fingerprint = models.CharField(max_length=64)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = 'Product matches'
        indexes = [models.Index(fields=['product', 'status'], name='market_product_status_idx')]
        constraints = [
            models.UniqueConstraint(fields=['product', 'listing'], name='market_product_match_unique'),
            models.UniqueConstraint(fields=['listing'], condition=Q(status='approved'), name='market_listing_approval_unique'),
            models.CheckConstraint(condition=Q(confidence__lte=100), name='market_confidence_range'),
        ]

    def __str__(self):
        return f'{self.product} / {self.listing}'


class ExternalPriceHistory(models.Model):
    listing = models.ForeignKey(ExternalProduct, on_delete=models.CASCADE, related_name='daily_prices')
    variant_key = models.CharField(max_length=64)
    date = models.DateField()
    observed_at = models.DateTimeField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    shipping = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ['date']
        verbose_name_plural = 'External price history'
        constraints = [
            models.UniqueConstraint(fields=['listing', 'variant_key', 'date'], name='market_daily_variant_unique'),
            models.CheckConstraint(condition=Q(price__gte=0) & (Q(shipping__isnull=True) | Q(shipping__gte=0)),
                                   name='market_history_values_valid'),
        ]


class PriceAlert(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='market_alerts')
    product = models.ForeignKey('catalog.Product', on_delete=models.CASCADE)
    target = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    platform_slugs = models.JSONField(default=list)
    in_app = models.BooleanField(default=True)
    email = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    armed = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['enabled', 'product'], name='market_active_alert_idx')]
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='market_alert_user_product_unique'),
            models.CheckConstraint(condition=Q(target__gt=0) & (Q(in_app=True) | Q(email=True)),
                                   name='market_alert_delivery_valid'),
        ]


class PriceAlertNotice(models.Model):
    alert = models.ForeignKey(PriceAlert, on_delete=models.CASCADE, related_name='notices')
    platform = models.CharField(max_length=80)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    in_app = models.BooleanField()
    email_pending = models.BooleanField(default=False)
    email_attempts = models.PositiveSmallIntegerField(default=0)
    email_claimed_until = models.DateTimeField(null=True)
    emailed_at = models.DateTimeField(null=True)
    email_failed = models.BooleanField(default=False)


class PriceSyncLog(models.Model):
    platform = models.ForeignKey(ShoppingPlatform, on_delete=models.CASCADE, related_name='sync_logs')
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.CharField(max_length=24, default='running')
    requests = models.PositiveSmallIntegerField(default=0)
    processed = models.PositiveIntegerField(default=0)
    rejected = models.PositiveIntegerField(default=0)
    detail = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-started_at']

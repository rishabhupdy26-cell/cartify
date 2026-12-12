import random
import string
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import F
from django.utils import timezone

from catalog.models import Category, Product

from .pricing import quantize_price


# ============================================================
# FEATURE 4 : FLASH SALE
# ============================================================
class FlashSaleQuerySet(models.QuerySet):
    """Timezone-aware status filters. ``now`` must be an aware datetime
    (``timezone.now()``) so comparisons are exact regardless of server clock."""

    def _now(self, now):
        return now or timezone.now()

    def enabled(self):
        return self.filter(is_active=True, product__is_active=True)

    def live(self, now=None):
        """Enabled, started and not yet ended (end is exclusive)."""
        now = self._now(now)
        return self.enabled().filter(start_date__lte=now, end_date__gt=now)

    def upcoming(self, now=None):
        now = self._now(now)
        return self.enabled().filter(start_date__gt=now)

    def expired(self, now=None):
        now = self._now(now)
        return self.filter(end_date__lte=now)

    def recently_ended(self, now=None, within=timedelta(hours=24)):
        now = self._now(now)
        return self.filter(end_date__lte=now, end_date__gt=now - within)


class FlashSale(models.Model):
    """Admin-managed flash sale tied to a specific product.

    Pricing: set EITHER ``discount_percent`` (1-99 % off the product price)
    OR ``fixed_sale_price`` (an absolute rupee price below the product price).
    ``sale_price`` is always computed from the *current* product price so a
    discount can never be applied twice and never exceeds the regular price.
    """
    MIN_DISCOUNT = 1
    MAX_DISCOUNT = 99
    LOW_STOCK_THRESHOLD = 5

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='flash_sales')
    title = models.CharField(max_length=200, blank=True, help_text="Optional custom banner title")
    discount_percent = models.PositiveIntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(MIN_DISCOUNT), MaxValueValidator(MAX_DISCOUNT)],
        help_text="Discount % applied on the product price (1-99). Leave blank when using a fixed sale price.",
    )
    fixed_sale_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Alternative to discount %: an absolute sale price (₹) that must be lower than the product price.",
    )
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    stock_limit = models.PositiveIntegerField(default=0, help_text="0 = use product stock, else limit sale quantity")
    sold_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, help_text="Master on/off switch")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = FlashSaleQuerySet.as_manager()

    class Meta:
        ordering = ['-start_date']
        verbose_name = 'Flash Sale'
        verbose_name_plural = 'Flash Sales'
        indexes = [
            models.Index(fields=['is_active', 'start_date', 'end_date'], name='promo_flash_window_idx'),
        ]

    def __str__(self):
        try:
            name = self.product.name
        except Product.DoesNotExist:  # unsaved / product not chosen yet
            name = 'Flash Sale'
        if self.fixed_sale_price is not None:
            return f"{name} — ₹{self.fixed_sale_price}"
        return f"{name} — {self.discount_percent or 0}% OFF"

    # ------------------------------------------------------------------
    # Validation (used by Django admin / ModelForms via full_clean())
    # ------------------------------------------------------------------
    def clean(self):
        errors = {}

        has_percent = self.discount_percent is not None
        has_fixed = self.fixed_sale_price is not None
        if has_percent and has_fixed:
            errors['fixed_sale_price'] = 'Set either a discount percentage OR a fixed sale price, not both.'
        elif not has_percent and not has_fixed:
            errors['discount_percent'] = 'Enter a discount percentage or a fixed sale price.'

        if has_percent and not (self.MIN_DISCOUNT <= self.discount_percent <= self.MAX_DISCOUNT):
            errors['discount_percent'] = f'Discount must be between {self.MIN_DISCOUNT}% and {self.MAX_DISCOUNT}%.'

        if self.start_date and self.end_date and self.end_date <= self.start_date:
            errors['end_date'] = 'End date/time must be after the start date/time.'

        product = None
        if self.product_id:
            try:
                product = self.product
            except Product.DoesNotExist:
                product = None

        if product is not None:
            if product.price is None or product.price <= 0:
                errors['product'] = 'The selected product must have a positive price before it can go on sale.'
            elif has_fixed and not has_percent:
                if self.fixed_sale_price <= 0:
                    errors['fixed_sale_price'] = 'Sale price must be greater than ₹0.'
                elif self.fixed_sale_price >= product.price:
                    errors['fixed_sale_price'] = (
                        f'Sale price must be lower than the product price (₹{product.price}).'
                    )

            # Prevent two enabled sales overlapping on the same product, which
            # would make the effective price ambiguous / double-discounted.
            if self.is_active and self.start_date and self.end_date and 'end_date' not in errors:
                overlap = FlashSale.objects.filter(
                    product_id=product.id, is_active=True,
                    start_date__lt=self.end_date, end_date__gt=self.start_date,
                ).exclude(pk=self.pk)
                if overlap.exists():
                    other = overlap.first()
                    errors['start_date'] = (
                        f'"{product.name}" already has an active flash sale from '
                        f'{timezone.localtime(other.start_date):%d %b %Y %H:%M} to '
                        f'{timezone.localtime(other.end_date):%d %b %Y %H:%M}. '
                        'Deactivate it or choose a non-overlapping window.'
                    )

        if errors:
            raise ValidationError(errors)

    # ------------------------------------------------------------------
    # Status helpers (timezone-aware)
    # ------------------------------------------------------------------
    @property
    def is_live(self):
        now = timezone.now()
        return bool(self.is_active and self.product.is_active and self.start_date <= now < self.end_date)

    @property
    def is_upcoming(self):
        return bool(self.is_active and timezone.now() < self.start_date)

    @property
    def is_expired(self):
        return timezone.now() >= self.end_date

    @property
    def status(self):
        """'live' | 'upcoming' | 'expired' | 'inactive' — used by admin + templates."""
        if not self.is_active:
            return 'inactive'
        if self.is_expired:
            return 'expired'
        if self.is_upcoming:
            return 'upcoming'
        return 'live'

    @property
    def seconds_remaining(self):
        return max(int((self.end_date - timezone.now()).total_seconds()), 0)

    @property
    def seconds_until_start(self):
        return max(int((self.start_date - timezone.now()).total_seconds()), 0)

    # ------------------------------------------------------------------
    # Pricing (single source of truth — reused by cart & checkout)
    # ------------------------------------------------------------------
    @property
    def original_price(self):
        return self.product.price

    @property
    def sale_price(self):
        """Discounted price computed from the *current* product price.
        Clamped to [0.01, product.price] so it can never be higher than the
        regular price (e.g. if the product price was later reduced)."""
        price = self.product.price
        if self.fixed_sale_price is not None:
            sale = Decimal(self.fixed_sale_price)
        elif self.discount_percent:
            sale = price - (price * Decimal(self.discount_percent) / Decimal(100))
        else:
            sale = price
        sale = quantize_price(sale)
        if sale > price:
            sale = price
        if sale < Decimal('0.01'):
            sale = Decimal('0.01')
        return sale

    @property
    def savings(self):
        return quantize_price(self.product.price - self.sale_price)

    @property
    def effective_discount_percent(self):
        """Integer % off for badges — derived from the real prices so both
        pricing modes render consistently."""
        price = self.product.price
        if not price:
            return 0
        pct = (price - self.sale_price) / price * 100
        return int(pct.quantize(Decimal('1')))

    # ------------------------------------------------------------------
    # Stock helpers
    # ------------------------------------------------------------------
    @property
    def sale_cap(self):
        """Total units available for this sale (for progress bars)."""
        if self.stock_limit > 0:
            return self.stock_limit
        return self.product.stock + self.sold_count

    @property
    def remaining_stock(self):
        """Units still purchasable at the sale price. Product stock is
        decremented at checkout, so it always acts as the hard ceiling."""
        product_stock = max(self.product.stock, 0)
        if self.stock_limit > 0:
            remaining = self.stock_limit - self.sold_count
            return max(0, min(remaining, product_stock))
        return product_stock

    @property
    def claimed_percent(self):
        cap = self.sale_cap
        if cap <= 0:
            return 100
        return max(0, min(100, int(self.sold_count * 100 / cap)))

    @property
    def is_sold_out(self):
        return self.remaining_stock <= 0

    @property
    def is_low_stock(self):
        return 0 < self.remaining_stock <= self.LOW_STOCK_THRESHOLD

    def can_purchase(self, quantity):
        """Return (ok, message) for buying ``quantity`` units at the sale price."""
        if quantity < 1:
            return False, 'Quantity must be at least 1.'
        if not self.is_live:
            return False, 'This flash sale is no longer live.'
        remaining = self.remaining_stock
        if remaining <= 0:
            return False, 'This flash deal is sold out.'
        if quantity > remaining:
            return False, f'Only {remaining} unit(s) left in this flash sale.'
        return True, ''

    def record_sale(self, quantity):
        """Atomically bump ``sold_count`` (called from checkout)."""
        if quantity > 0:
            FlashSale.objects.filter(pk=self.pk).update(sold_count=F('sold_count') + quantity)
            self.sold_count += quantity


# ============================================================
# FEATURE 5 : LIMITED TIME OFFERS
# ============================================================
class OfferQuerySet(models.QuerySet):
    def live(self, now=None):
        now = now or timezone.now()
        return self.filter(is_active=True, start_date__lte=now, end_date__gt=now)


class Offer(models.Model):
    """Product-specific or Category-wide limited time offer."""
    title = models.CharField(max_length=200)
    banner_text = models.CharField(max_length=300, blank=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name='offers')
    category = models.ForeignKey(Category, on_delete=models.CASCADE, null=True, blank=True, related_name='offers')
    discount_percent = models.PositiveIntegerField(
        default=0, validators=[MaxValueValidator(100)],
        help_text='Set to 0 when using a flat discount.',
    )
    discount_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Flat discount in rupees.',
    )
    start_date = models.DateTimeField(default=timezone.now)
    end_date = models.DateTimeField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = OfferQuerySet.as_manager()

    class Meta:
        ordering = ['-start_date']

    def __str__(self):
        target = self.product.name if self.product else (self.category.name if self.category else 'All')
        return f"{self.title} ({target}) · {self.discount_label}"

    @property
    def discount_label(self):
        if self.discount_amount is not None:
            return f"₹{self.discount_amount:.2f}".removesuffix('.00')
        return f"{self.discount_percent}%"

    def clean(self):
        super().clean()
        if self.discount_amount is not None and self.discount_percent:
            raise ValidationError('Choose either a flat or a percentage discount.')

    @property
    def is_live(self):
        now = timezone.now()
        return bool(self.is_active and self.start_date <= now < self.end_date)

    def offer_price_for(self, product: Product):
        price = product.price
        discount = self.discount_amount
        if discount is None:
            pct = min(max(int(self.discount_percent or 0), 0), 100)
            discount = price * Decimal(pct) / 100
        sale = price - discount
        return quantize_price(min(max(sale, Decimal('0.00')), price))


# ============================================================
# FEATURE 6 : DAILY LUCKY COUPON
# ============================================================
class DailyCoupon(models.Model):
    """One randomly generated coupon per user per calendar day, expires in 24h."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='daily_coupons')
    code = models.CharField(max_length=30, unique=True)
    discount_percent = models.PositiveIntegerField()
    claim_date = models.DateField(default=timezone.localdate)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        unique_together = ('user', 'claim_date')
        verbose_name = 'Daily Lucky Coupon'

    def __str__(self):
        return f"{self.code} ({self.discount_percent}%) - {self.user}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = 'LUCKY-' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(hours=24)
        super().save(*args, **kwargs)

    @property
    def is_valid(self):
        return not self.redemption_status and timezone.now() < self.expires_at

    @property
    def redemption_status(self):
        orders = self.orders.exclude(status='cancelled').exclude(payment_status='failed')
        if self.is_used or orders.exclude(status='pending').exists():
            return 'used'
        if orders.filter(status='pending').exists():
            return 'reserved'
        return ''

    @classmethod
    def generate_discount(cls):
        return random.choice([5, 10, 15, 20, 25, 30])


# ============================================================
# FEATURE 8 : COUPON & DISCOUNT SYSTEM (Admin-managed Coupons)
# ============================================================
class Coupon(models.Model):
    DISCOUNT_TYPES = [
        ('percent', 'Percentage Discount'),
        ('fixed', 'Fixed Amount'),
    ]

    code = models.CharField(max_length=50, unique=True, db_index=True)
    discount_type = models.CharField(max_length=10, choices=DISCOUNT_TYPES, default='percent')
    discount_value = models.DecimalField(max_digits=10, decimal_places=2, help_text="Percentage or fixed ₹ amount")
    min_order_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Minimum cart subtotal required")
    max_discount_limit = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Max discount for percentage coupons (0 = no limit)")
    start_date = models.DateTimeField()
    expiry_date = models.DateTimeField()
    usage_limit = models.PositiveIntegerField(default=0, help_text="0 = unlimited")
    per_user_limit = models.PositiveIntegerField(default=1, help_text="Max times per user can use")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Coupon'
        verbose_name_plural = 'Coupons'

    def __str__(self):
        return f"{self.code} ({self.discount_value}{'%' if self.discount_type == 'percent' else '₹'})"

    @property
    def is_valid_now(self):
        now = timezone.now()
        return self.is_active and self.start_date <= now <= self.expiry_date

    @property
    def usage_count(self):
        return self.completed_usages.count()

    @property
    def completed_usages(self):
        return self.reserved_usages.exclude(order__status='pending')

    @property
    def reserved_usages(self):
        return self.usages.exclude(order__status='cancelled').exclude(order__payment_status='failed')

    def can_use(self, user, subtotal=None):
        """Returns (bool, message)"""
        now = timezone.now()
        if not self.is_active:
            return False, "This coupon is inactive."
        if self.expiry_date < now:
            return False, "This coupon has expired."
        if self.start_date > now:
            return False, "This coupon is not active yet."
        if subtotal is not None and subtotal < self.min_order_amount:
            return False, f"Minimum order amount of ₹{self.min_order_amount} required."
        reservations = self.reserved_usages
        if self.usage_limit > 0 and reservations.count() >= self.usage_limit:
            return False, "Coupon usage limit has been reached."
        if self.per_user_limit > 0:
            user_uses = reservations.filter(user=user).count()
            if user_uses >= self.per_user_limit:
                return False, "You have already used this coupon the maximum number of times."
        return True, "Coupon is valid!"

    def calculate_discount(self, subtotal):
        """Returns the discount amount for a given subtotal."""
        subtotal = quantize_price(subtotal)
        discount = self.discount_value
        if self.discount_type == 'percent':
            discount = subtotal * discount / 100
            if self.max_discount_limit > 0:
                discount = min(discount, self.max_discount_limit)
        return quantize_price(max(Decimal('0'), min(discount, subtotal)))


class CouponUsage(models.Model):
    """Tracks every coupon usage by users on orders."""
    coupon = models.ForeignKey(Coupon, on_delete=models.CASCADE, related_name='usages')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coupon_usages')
    order = models.ForeignKey('orders.Order', on_delete=models.SET_NULL, null=True, blank=True, related_name='coupon_usages')
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Coupon Usage'
        verbose_name_plural = 'Coupon Usages'

    def __str__(self):
        return f"{self.user} used {self.coupon.code} - ₹{self.discount_amount}"


# ============================================================
# FEATURE 9 : SPIN & WIN WHEEL
# ============================================================
class SpinWheelReward(models.Model):
    """Each segment on the spin wheel."""
    REWARD_TYPES = [
        ('percent', 'Percentage Discount'),
        ('free_shipping', 'Free Shipping'),
        ('flat_coupon', 'Flat Amount Coupon'),
        ('none', 'Better Luck Next Time'),
    ]
    label = models.CharField(max_length=100, help_text='e.g. "10% OFF", "Free Shipping"')
    reward_type = models.CharField(max_length=20, choices=REWARD_TYPES, default='percent')
    value = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='Percent or flat ₹ amount')
    weight = models.PositiveIntegerField(default=10, help_text='Higher weight = higher probability')
    color = models.CharField(max_length=20, default='#ff2d55', help_text='Hex color for wheel segment')
    icon = models.CharField(max_length=50, default='fa-percent', help_text='Font Awesome icon class')
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'Spin Wheel Reward'
        verbose_name_plural = 'Spin Wheel Rewards'

    def __str__(self):
        return self.label


class WheelConfig(models.Model):
    """Singleton config for the spin wheel feature."""
    title = models.CharField(max_length=150, default='Spin & Win')
    is_enabled = models.BooleanField(default=True, help_text='Master ON/OFF switch for the spin wheel feature')
    spin_cooldown_hours = models.PositiveIntegerField(default=24, help_text='Hours a user must wait between spins')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Wheel Configuration'
        verbose_name_plural = 'Wheel Configuration'

    def __str__(self):
        return self.title


class SpinWheelSpin(models.Model):
    """Records each spin attempt by a user."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='spin_results')
    reward = models.ForeignKey(SpinWheelReward, on_delete=models.SET_NULL, null=True, related_name='wins')
    coupon_code = models.CharField(max_length=30, blank=True)
    is_applied = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Spin Result'
        verbose_name_plural = 'Spin History'

    def __str__(self):
        return f"{self.user} → {self.reward.label if self.reward else 'N/A'} ({self.created_at:%Y-%m-%d %H:%M})"

    @property
    def next_spin_at(self):
        """When this user can spin again (based on WheelConfig cooldown)."""
        config = WheelConfig.objects.first()
        hours = config.spin_cooldown_hours if config else 24
        return self.created_at + timedelta(hours=hours)


# ============================================================
# ADMIN STATS: Product Comparison tracking (lightweight, session-driven feature,
# but we keep an aggregate counter model so Admin dashboard has real stats)
# ============================================================
class ComparisonLog(models.Model):
    """Lightweight log incremented whenever a product is added to a comparison list."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='comparison_logs')
    session_key = models.CharField(max_length=64, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Compare: {self.product.name}"
from . import marketplace_models  # noqa: F401  (register marketplace models)

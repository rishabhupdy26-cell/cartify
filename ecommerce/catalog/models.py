from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='categories/', blank=True, null=True)
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='children')
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = 'Categories'

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=300)
    slug = models.SlugField(unique=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name='products')
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    compare_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    # Extra attributes used by Product Comparison (Feature 2). Kept optional/blank
    # so existing products/admin forms are unaffected.
    brand = models.CharField(max_length=150, blank=True)
    features = models.TextField(blank=True, help_text="One feature per line, shown in comparison table")
    comparison_attributes = models.JSONField(
        default=dict, blank=True,
        help_text="Optional verified comparison attributes such as model, gtin, sku, ram, storage, colour, condition and warranty.",
    )
    is_active = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)

        # ---- FEATURE 3: PRICE HISTORY ----
        # Detect price changes on update and auto-create a PriceHistory record.
        is_new = self._state.adding
        old_price = None
        if not is_new and self.pk:
            old_price = Product.objects.filter(pk=self.pk).values_list('price', flat=True).first()

        super().save(*args, **kwargs)

        if is_new:
            PriceHistory.objects.create(product=self, price=self.price)
        elif old_price is not None and old_price != self.price:
            PriceHistory.objects.create(product=self, price=self.price)

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def discount_percent(self):
        if self.compare_price and self.compare_price > self.price:
            return int(((self.compare_price - self.price) / self.compare_price) * 100)
        return 0

    @property
    def feature_list(self):
        return [f.strip() for f in self.features.splitlines() if f.strip()]

    # ---- Price history helpers (Feature 3) ----
    @property
    def highest_price(self):
        agg = self.price_history.aggregate(models.Max('price'))
        return agg['price__max'] or self.price

    @property
    def lowest_price(self):
        agg = self.price_history.aggregate(models.Min('price'))
        return agg['price__min'] or self.price

    @property
    def average_price(self):
        agg = self.price_history.aggregate(models.Avg('price'))
        avg = agg['price__avg']
        return round(avg, 2) if avg else self.price

    # ---- Flash sale / offer helpers (Features 4 & 5) ----
    # All of these delegate to promotions.pricing so the product page, the
    # cart and checkout always agree on the effective price.
    @property
    def active_flash_sale(self):
        from promotions.pricing import get_live_flash_sale
        return get_live_flash_sale(self)

    @property
    def active_offer(self):
        from promotions.pricing import get_live_offer
        return get_live_offer(self)

    @property
    def effective_price(self):
        """EffectivePrice object (unit_price, original_price, source, ...)."""
        from promotions.pricing import get_effective_price
        return get_effective_price(self)

    @property
    def display_price(self):
        """Best effective price after flash sale / offer, else regular price."""
        return self.effective_price.unit_price

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'created_at']


class ProductReview(models.Model):
    product = models.ForeignKey(Product, related_name='reviews', on_delete=models.CASCADE)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=1200)
    is_approved = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=['product', 'customer'], name='catalog_review_one_per_customer'),
            models.CheckConstraint(check=models.Q(rating__range=(1, 5)), name='catalog_review_rating_range'),
        ]


# ============================================================
# FEATURE 3 : PRICE HISTORY
# ============================================================
class PriceHistory(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='price_history')
    price = models.DecimalField(max_digits=10, decimal_places=2)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['recorded_at']
        verbose_name = 'Price History'
        verbose_name_plural = 'Price History'

    def __str__(self):
        return f"{self.product.name} — Rs.{self.price} @ {self.recorded_at:%Y-%m-%d %H:%M}"

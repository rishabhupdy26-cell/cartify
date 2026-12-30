"""
Server-side effective pricing — the single source of truth for what a
product costs *right now*.

Used by:
  * ``cart.cart.Cart``          – every cart read re-prices from the DB
  * ``orders.views.checkout``   – snapshot into OrderItem / bump sold_count
  * ``catalog.models.Product``  – ``display_price`` on product pages
  * ``promotions.views``        – flash-sale page

Rules
-----
1. Prices are never trusted from the browser or the session.
2. Only ONE promotion applies at a time (flash sale beats offer); discounts
   are never stacked, so a product can't be discounted twice.
3. Every money value is a ``Decimal`` quantized to 2 dp (ROUND_HALF_UP).
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from django.db.models import Prefetch
from django.utils import timezone

TWO_PLACES = Decimal('0.01')


def quantize_price(value) -> Decimal:
    """Coerce any numeric to a 2-dp Decimal using commercial rounding."""
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


@dataclass
class EffectivePrice:
    product: object
    unit_price: Decimal            # what the customer pays per unit
    original_price: Decimal        # product.price
    source: str                    # 'flash_sale' | 'offer' | 'regular'
    flash_sale: Optional[object] = None
    offer: Optional[object] = None

    @property
    def is_discounted(self) -> bool:
        return self.unit_price < self.original_price

    @property
    def discount_percent(self) -> int:
        if not self.original_price or not self.is_discounted:
            return 0
        pct = (self.original_price - self.unit_price) / self.original_price * 100
        return int(pct.quantize(Decimal('1'), rounding=ROUND_HALF_UP))

    @property
    def savings(self) -> Decimal:
        return quantize_price(self.original_price - self.unit_price)

    @property
    def max_quantity(self) -> int:
        """Hard ceiling for a single cart line (flash-sale cap or product stock)."""
        if self.flash_sale is not None:
            return self.flash_sale.remaining_stock
        return max(int(self.product.stock or 0), 0)


def get_live_flash_sale(product, now=None):
    """Return the single live FlashSale for ``product`` (or None).

    Uses the prefetched ``flash_sales`` relation when available so list
    pages don't issue N+1 queries, otherwise falls back to a DB query.
    Comparisons use aware datetimes (``timezone.now()``).
    """
    now = now or timezone.now()
    if not getattr(product, 'is_active', True):
        return None

    cache = getattr(product, '_prefetched_objects_cache', {})
    if 'flash_sales' in cache:
        candidates = [
            fs for fs in cache['flash_sales']
            if fs.is_active and fs.start_date <= now < fs.end_date
        ]
        candidates.sort(key=lambda fs: fs.end_date)
        return candidates[0] if candidates else None

    return (
        product.flash_sales
        .filter(is_active=True, start_date__lte=now, end_date__gt=now)
        .order_by('end_date')
        .first()
    )


def store_price_lookups(now=None):
    """Shared ORM lookups for one queryset or multiple homepage collections."""
    from .models import FlashSale, Offer

    now = now or timezone.now()
    offers = Offer.objects.filter(is_active=True, start_date__lte=now, end_date__gt=now).order_by('end_date', 'pk')
    return (
        Prefetch('flash_sales', queryset=FlashSale.objects.live(now)),
        Prefetch('offers', queryset=offers, to_attr='store_offers'),
        Prefetch('category__offers', queryset=offers, to_attr='store_offers'),
    )


def with_store_prices(products, now=None, *, checkout=False):
    """Batch the live promotion candidates for one storefront render."""
    # Checkout locks product rows. A nullable category JOIN cannot be locked on
    # PostgreSQL, so fetch categories separately and skip unused gallery images.
    if checkout:
        products = products.prefetch_related('category')
    else:
        products = products.select_related('category').prefetch_related('images')
    return products.prefetch_related(*store_price_lookups(now))


def get_live_offer(product, now=None):
    """Product-level offer first, then category-wide offer (or None)."""
    from .models import Offer  # local import to avoid circular import

    now = now or timezone.now()
    if hasattr(product, 'store_offers'):
        for owner in (product, product.category):
            if owner:
                for offer in owner.store_offers:
                    if offer.start_date <= now < offer.end_date:
                        return offer
        return None
    offer = (
        Offer.objects.filter(product=product, is_active=True, start_date__lte=now, end_date__gt=now)
        .order_by('end_date', 'pk').first()
    )
    if offer:
        return offer
    if getattr(product, 'category_id', None):
        return (
            Offer.objects.filter(category_id=product.category_id, is_active=True,
                                 start_date__lte=now, end_date__gt=now)
            .order_by('end_date', 'pk').first()
        )
    return None


def get_effective_price(product, now=None) -> EffectivePrice:
    """Compute the price a customer pays for ``product`` at ``now``.

    Priority: live flash sale  >  live offer  >  regular price.
    A flash sale that is sold out falls back to the regular/offer price so
    the customer can still buy at full price if product stock remains.
    """
    now = now or timezone.now()
    original = quantize_price(product.price)

    sale = get_live_flash_sale(product, now)
    if sale is not None and not sale.is_sold_out:
        unit = sale.sale_price
        if unit < original:
            return EffectivePrice(product, unit, original, 'flash_sale', flash_sale=sale)

    offer = get_live_offer(product, now)
    if offer is not None:
        unit = offer.offer_price_for(product)
        if unit < original:
            return EffectivePrice(product, unit, original, 'offer', offer=offer)

    return EffectivePrice(product, original, original, 'regular')

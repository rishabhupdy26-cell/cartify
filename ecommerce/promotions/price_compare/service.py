from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256

from django.conf import settings
from django.core.cache import cache
from django.db.models import Avg
from django.urls import reverse
from django.utils import timezone

from promotions.marketplace_models import ExternalProduct, ProductMatch
from promotions.pricing import get_effective_price

from .forecast import estimate
from .matching import evaluate, variant_key
from .providers import FeedError, platform_logo, published_url


CENT = Decimal('.01')
OBSERVED = 'in_stock'


@dataclass
class Offer:
    key: str
    platform_key: str
    platform: str
    mark: str
    title: str
    price: Decimal
    original: Decimal | None
    shipping: Decimal | None
    availability: str
    stock: int | None
    rating: Decimal | None
    seller: str
    delivery: object
    observed_at: object
    url: str = ''
    image: str = ''
    logo: str = ''
    confidence: int | None = None
    listing: ExternalProduct | None = None
    stale: bool = False
    demo: bool = False
    badges: list = field(default_factory=list)

    @property
    def total(self):
        return self.price + self.shipping if self.shipping is not None else None

    @property
    def discount(self):
        return round((self.original - self.price) * 100 / self.original) if self.original and self.original > self.price else None

    @property
    def eligible(self):
        return not self.stale and self.availability == OBSERVED

def product_image(product):
    image = product.store_image
    return image.url if image else ''


def collect_offers(product, mode='live', now=None, presentation=True):
    now = now or timezone.now()
    price = get_effective_price(product, now)
    rating = product.reviews.filter(is_approved=True).aggregate(stars=Avg('rating'))['stars'] if presentation else None
    local = Offer(
        key='cartify', platform_key='cartify', platform='Cartify', mark='Ca', title=product.name, price=price.unit_price,
        original=max(price.original_price, product.compare_price or price.original_price), shipping=Decimal('0.00'),
        availability='in_stock' if product.stock else 'out_of_stock', stock=price.max_quantity,
        rating=Decimal(str(rating)).quantize(CENT) if rating is not None else None, seller='Cartify', delivery=None,
        observed_at=now, url=reverse('product_detail', args=[product.slug]) if presentation else '',
        image=product_image(product) if presentation else '',
    )
    if mode == 'live':
        rows = [local]
    else:
        rows = []
    matches = ProductMatch.objects.filter(product=product, status=ProductMatch.Status.APPROVED, listing__mode=mode)
    if mode == 'live':
        matches = matches.filter(listing__platform__enabled=True)
    matches = matches.select_related('listing__platform').order_by('-listing__observed_at', 'pk')
    for match in matches[:40]:
        item, platform = match.listing, match.listing.platform
        if mode == 'live':
            status, _, _, fingerprint = evaluate(product, item.title, item.identity)
            if status == ProductMatch.Status.REJECTED or fingerprint != match.fingerprint:
                continue
        try:
            url = published_url(platform.slug, item.url)
            image = published_url(platform.slug, item.image_url, image=True)
        except FeedError:
            continue
        if mode == 'live' and not url:
            continue
        rows.append(Offer(
            key=f'{platform.slug}-{item.pk}', platform_key=platform.slug, platform=platform.name, mark=platform.mark,
            title=item.title, price=item.price, original=item.original_price, shipping=item.shipping,
            availability=item.availability, stock=item.stock, rating=item.rating, seller=item.seller,
            delivery=item.delivery_date if item.delivery_date and item.delivery_date >= timezone.localdate(now) else None,
            observed_at=item.observed_at, url=url, image=image or (local.image if mode == 'demo' else ''),
            logo=platform_logo(platform.slug) if presentation else '',
            confidence=match.confidence, listing=item,
            stale=mode == 'live' and now - item.observed_at > timedelta(minutes=platform.stale_minutes), demo=mode == 'demo',
        ))
    return sorted(rows, key=lambda offer: (
        not offer.eligible, offer.total is None, offer.total if offer.total is not None else offer.price,
        offer.platform.casefold(), offer.key,
    ))


def rank_offers(offers):
    def comparable(rows):
        return rows if len({row.platform_key for row in rows}) >= 2 else []

    eligible = [offer for offer in offers if offer.eligible]
    prices = comparable(eligible)
    totals = comparable([offer for offer in prices if offer.total is not None])
    low = min((offer.price for offer in prices), default=None)
    high = max((offer.price for offer in prices), default=None)
    best = min(totals, key=lambda row: row.total, default=None)
    max_total = max((offer.total for offer in totals), default=None)
    rated = [offer for offer in totals if offer.rating is not None and offer.rating >= 4]
    value = min(comparable(rated), key=lambda row: (row.total, -row.rating), default=None)
    for offer in eligible:
        if low is not None and offer.price == low:
            offer.badges.append('Lowest Price')
        if best and offer.total == best.total:
            offer.badges.append('Best Deal')
        if value and offer.total == value.total and offer.rating == value.rating:
            offer.badges.append('Best Value')
        if offer.stock is not None and 0 < offer.stock <= 3:
            offer.badges.append('Limited Stock')
    return {
        'lowest': low, 'highest': high,
        'average': (sum(offer.price for offer in prices) / len(prices)).quantize(CENT) if prices else None,
        'best': best, 'savings': max_total - best.total if len(totals) >= 2 else None,
    }


def daily_history(product, offer, days=365):
    today = timezone.localdate()
    first = today - timedelta(days=days - 1)
    if offer.listing:
        prices = dict(offer.listing.daily_prices.filter(date__gte=first, date__lte=today,
                                                       variant_key=variant_key(offer.listing)).values_list('date', 'price'))
    else:
        history = product.price_history.filter(recorded_at__gte=timezone.make_aware(
            datetime.combine(first, time.min)
        )).order_by('recorded_at', 'pk').values_list('recorded_at', 'price')
        prices = {timezone.localdate(recorded): price for recorded, price in history}
        if offer.eligible:
            prices[today] = offer.price
    return prices


def aggregate_prices(points, period):
    grouped = defaultdict(list)
    for day, price in sorted(points.items()):
        key = day
        if period == 'weekly':
            key -= timedelta(days=day.weekday())
        elif period == 'monthly':
            key = day.replace(day=1)
        grouped[key.isoformat()].append(price)
    return {date: str((sum(prices) / len(prices)).quantize(CENT)) for date, prices in grouped.items()}


def forecast_for(offer, points):
    if not settings.MARKET_ENABLE_FORECAST or not offer.eligible or not points or max(points) < timezone.localdate() - timedelta(days=2):
        return None
    signature = tuple(sorted((day.isoformat(), str(price)) for day, price in points.items()))
    cache_key = 'market-forecast:' + sha256(repr(signature).encode()).hexdigest()
    return cache.get_or_set(cache_key, lambda: estimate(points), timeout=3600)


def history_data(product, offers, days, period):
    series = []
    forecasts = []
    for offer in offers[:20]:
        points = daily_history(product, offer)
        today = timezone.localdate()
        first = today - timedelta(days=days - 1)
        visible = {day: value for day, value in points.items() if day >= first}
        if not visible:
            continue
        prices = list(visible.values())
        series.append({'key': offer.key, 'label': history_label(offer), 'prices': aggregate_prices(visible, period),
                       'lowest': min(prices), 'highest': max(prices), 'average': (sum(prices) / len(prices)).quantize(CENT),
                       'change': prices[-1] - prices[-2] if len(prices) > 1 else None})
        previous = [price for day, price in points.items() if day < timezone.localdate(offer.observed_at)]
        if offer.eligible and previous:
            if offer.price < previous[-1]:
                offer.badges.append('Price Dropped')
            if offer.price <= min(previous):
                offer.badges.append('Lowest Recorded Price')
        if result := forecast_for(offer, points):
            forecasts.append({'key': offer.key, 'label': history_label(offer),
                              'latest': [max(points).isoformat(), points[max(points)]], **result})
    return {'series': series, 'forecasts': forecasts,
            'has_trend': any(len(row['prices']) > 1 for row in series)}


def history_label(offer):
    return f'{offer.platform} · {offer.seller}' if offer.seller and offer.seller != offer.platform else offer.platform

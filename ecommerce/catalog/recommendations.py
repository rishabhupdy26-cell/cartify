"""Small, deterministic recommendations. No profile store or cross-session guest tracking."""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Case, F, Sum, When
from django.db.models.functions import Abs

from orders.analytics.events import activity_allowed
from orders.analytics.metrics import ELIGIBLE
from orders.models import Order, OrderItem
from promotions.pricing import with_store_prices

from .models import Product


@dataclass
class Suggestions:
    products: list
    basis: str


def available():
    return Product.objects.filter(is_active=True, stock__gt=0).exclude(category__is_active=False)


def purchases():
    return OrderItem.objects.filter(order__in=Order.objects.filter(ELIGIBLE), product_id__isnull=False)


def popular_ids():
    """Use the same delivered units as analytics. Only fetch a short leaderboard."""
    return list(purchases().filter(product__in=available()).values('product_id')
                .annotate(units=Sum('quantity')).filter(units__gt=0)
                .order_by('-units', 'product_id').values_list('product_id', flat=True)[:32])


def _score(field, weights):
    return Case(*(When(**{field: key}, then=weight) for key, weight in weights.items()), default=0)


def suggest(request, *, current=None, popular=None, limit=4, wishlist_categories=(), candidates=None):
    """Rank related items first, then category interests, delivered sales and editorial picks."""
    cart = {int(key) for key in request.session.get('cart', {}) if str(key).isdecimal()}
    excluded = set(cart)
    categories = Counter()
    if activity_allowed(request):
        categories.update(pk for pk in wishlist_categories if pk)
        # One cart item outweighs a view. Limit both query size and the effect of old visits.
        viewed = request.session.get('recently_viewed', [])[:8]
        signals = Counter({pk: 6 for pk in sorted(cart)[:20]})
        for index, pk in enumerate(viewed):
            if pk not in cart:
                signals[pk] = 3 if index < 3 else 1
        excluded.update(viewed)
        for pk, category in Product.objects.filter(pk__in=signals, is_active=True).values_list('pk', 'category_id'):
            if category:
                categories[category] += signals[pk]
        if request.user.is_authenticated:
            recent = purchases().filter(order__user=request.user).order_by('-order__created_at', '-pk')
            for pk, category in recent.values_list('product_id', 'product__category_id')[:12]:
                excluded.add(pk)
                if category:
                    categories[category] += 2

    if popular is None:
        popular = popular_ids()
    ranking = []
    if current:
        excluded.add(current.pk)
        if current.category_id:
            ranking.append(_score('category_id', {current.category_id: 1}).desc())
        if current.brand:
            ranking.append(_score('brand__iexact', {current.brand: 1}).desc())
    if categories:
        ranking.append(_score('category_id', dict(categories.most_common(8))).desc())
    if current and current.category_id:
        ranking.append(Case(When(category_id=current.category_id,
                                 then=Abs(F('price') - Decimal(current.price)))).asc(nulls_last=True))
    if popular:
        ranking.append(_score('pk', {pk: len(popular) - i for i, pk in enumerate(popular)}).desc())
    if candidates is None:
        candidates = available()
    else:
        candidates = candidates.filter(pk__in=available())
    candidates = candidates.exclude(pk__in=excluded).order_by(*ranking, '-is_featured', '-created_at', '-pk')
    products = list(with_store_prices(candidates[:limit]))
    for item in products:
        item.store_price = item.effective_price
    basis = 'explore'
    if current and any((current.category_id and p.category_id == current.category_id) or
                       (current.brand and current.brand.casefold() == p.brand.casefold()) for p in products):
        basis = 'related'
    elif any(p.category_id in categories for p in products):
        basis = 'personal'
    elif products and all(p.pk in popular for p in products):
        basis = 'popular'
    return Suggestions(products, basis)

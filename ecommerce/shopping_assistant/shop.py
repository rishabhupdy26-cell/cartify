import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from difflib import get_close_matches
from typing import Annotated, Literal

from django.db.models import Avg, Count, Q
from django.urls import reverse
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cart.cart import Cart
from catalog.models import Product
from catalog.recommendations import purchases, suggest
from orders.analytics.events import activity_allowed
from orders.models import Order
from promotions.coupons import active_coupons
from promotions.models import DailyCoupon
from promotions.pricing import get_effective_price, with_store_prices
from wishlist.utils import get_wishlist_products

from .models import ChatAction


CARD_LIMIT = 6
SEARCH_LIMIT = 180
ProductID = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
Price = Annotated[Decimal, Field(ge=0, le=99_999_999, max_digits=10, decimal_places=2)]
WORD = re.compile(r'[\u0900-\u0963\u0970-\u097f]+|[^\W_]+', re.UNICODE)
STOP_WORDS = frozenset('a an are best can chahiye cheeze compare for good hai help i is it ka ke ki '
                       'kisi ko mein me mujhe need of on or please recommend recommendation show suggest '
                       'the to under with within want you and this these see find tell order mera my list '
                       'add cart wishlist buy under inside budget price details about highest product products '
                       'available do does there which what latest new currently trending exact kya accha andar '
                       'dikhao less than rs in want prefer affordable from that support have online classes'.split())
ALIASES = {'mobiles': 'phone', 'mobile': 'phone', 'smartphone': 'phone', 'smartphones': 'phone',
           'फोन': 'phone', 'स्मार्टफोन': 'phone', 'लैपटॉप': 'laptop', 'हेडफोन': 'headphone',
           'लैपटॉप्स': 'laptop', 'हेडफ़ोन': 'headphone', 'laptops': 'laptop', 'headphones': 'headphone',
           'speakers': 'speaker', 'gifts': 'gift', 'smartwatches': 'smartwatch', 'hedphones': 'headphone',
           'laptp': 'laptop', 'samsng': 'samsung', 'wireles': 'wireless'}
PRODUCT_TYPES = {'phone': r'\b(?:smart\s*)?phones?\b', 'laptop': r'\blaptops?\b',
                 'headphone': r'\b(?:headphones?|headsets?|earbuds?)\b', 'speaker': r'\bspeakers?\b',
                 'smartwatch': r'\bsmart\s*watch(?:es)?\b'}
BUDGET = re.compile(
    r'(?:₹\s*|\brs\.?\s*|\binr\s*|\b(?:under|below|within|budget(?: of)?|up to)\s*)(\d[\d,]*(?:\.\d{1,2})?)\s*(k\b|हज़ार|हजार)?',
    re.I,
)
ORDER_REF = re.compile(r'\b(?:ORD|order\s*(?:number\s*)?#?\s*)(\d{1,9})\b', re.I)
SHOP_WORDS = tuple(sorted(set(PRODUCT_TYPES) | {'smartphone', 'wireless', 'samsung', 'headphones', 'bluetooth', 'laptops', 'smartwatch'}))


def catalog_word(word):
    if word in ALIASES:
        return ALIASES[word]
    if len(word) >= 5 and word.isascii() and word.isalpha():
        matches = get_close_matches(word, SHOP_WORDS, n=1, cutoff=0.88)
        if matches:
            return ALIASES.get(matches[0], matches[0])
    return word


def terms(query):
    return tuple(dict.fromkeys(
        catalog_word(word) for word in WORD.findall(query.casefold())
        if not word.isdigit() and word not in STOP_WORDS and len(word) > 1
    ))[:10]


def rated_products():
    return Product.objects.filter(is_active=True).annotate(
        review_score=Avg('reviews__rating', filter=Q(reviews__is_approved=True)),
        review_count=Count('reviews', filter=Q(reviews__is_approved=True)),
    )


def storefront_products():
    return with_store_prices(rated_products())


def image_url(product):
    image = product.store_image
    if not image:
        return ''
    try:
        return image.url
    except ValueError:
        return ''


def card(product, price=None):
    price = price or get_effective_price(product)
    original = max(price.original_price, product.compare_price or price.original_price)
    summary = ({'average': product.review_score, 'count': product.review_count} if hasattr(product, 'review_score') else
               product.reviews.filter(is_approved=True).aggregate(average=Avg('rating'), count=Count('pk')))
    return {
        'id': product.pk, 'name': product.name, 'brand': product.brand,
        'category': product.category.name if product.category else '', 'image': image_url(product),
        'url': reverse('product_detail', args=[product.slug]),
        'compare_url': reverse('compare_add_api', args=[product.pk]),
        'price': str(price.unit_price), 'original_price': str(original),
        'discount_percent': float(round((original - price.unit_price) * 100 / original, 1)) if original else 0,
        'rating': round(summary['average'], 1) if summary['count'] else None, 'review_count': summary['count'],
        'stock': min(product.stock, price.max_quantity), 'highlights': [line[:95] for line in product.feature_list[:3]],
        'promo': price.source,
    }


def public_product(row):
    return {key: row[key] for key in ('id', 'name', 'brand', 'category', 'price', 'original_price',
                                      'discount_percent', 'rating', 'review_count', 'stock', 'promo', 'highlights')}


def product_matches(tokens):
    matched = Q()
    for token in tokens:
        matched |= (Q(name__icontains=token) | Q(brand__icontains=token)
                    | Q(category__name__icontains=token) | Q(description__icontains=token)
                    | Q(features__icontains=token))
    return matched


def relevance(product, tokens):
    name = f'{product.name} {product.brand}'.casefold()
    category = product.category.name.casefold() if product.category else ''
    details = f'{product.store_description} {product.features}'.casefold()
    return sum(5 if token in name else 3 if token in category else int(token in details) for token in tokens)


def has_documented_specification(product, specification):
    details = f'{product.name}\n{product.store_description}\n{product.features}'.casefold()
    spec = specification.casefold()
    if spec == '5g' and re.search(r'\b(?:no|without|does not support)\s+5g\b|\b5g\s+(?:is )?not supported\b', details):
        return False
    return bool(re.search(r'(?<!\w)' + re.escape(spec) + r'(?!\w)', details))


def catalog_search(query='', max_price=None, sort='relevance', category_ids=(), *, brand='', specification='', discount_gt=None):
    tokens = terms(query)
    products = storefront_products().filter(stock__gt=0).exclude(category__is_active=False).order_by('-is_featured', 'pk')
    if category_ids:
        products = products.filter(category_id__in=category_ids)
    if brand:
        products = products.filter(brand__iexact=brand)
    if specification:
        products = products.filter(Q(name__icontains=specification) | Q(description__icontains=specification)
                                   | Q(features__icontains=specification))
    if tokens:
        query_filter = product_matches(tokens)
        if set(tokens) & {'phone', 'smartwatch'}:
            query_filter |= product_matches(['smart phone', 'smart watch'])
        products = products.filter(query_filter)
    if sort == 'newest':
        products = products.order_by('-created_at', '-pk')
    candidates = list(products[:SEARCH_LIMIT + 1])
    rows = []
    type_patterns = [PRODUCT_TYPES[token] for token in tokens if token in PRODUCT_TYPES]
    for product in candidates[:SEARCH_LIMIT]:
        score = relevance(product, tokens)
        if type_patterns and not any(re.search(pattern, product.name, re.I) for pattern in type_patterns):
            continue
        if specification and not has_documented_specification(product, specification):
            continue
        if tokens and not score and not type_patterns:
            continue
        price = get_effective_price(product)
        row = card(product, price)
        reference = Decimal(row['original_price'])
        exact_discount = (reference - price.unit_price) * 100 / reference if reference else Decimal('0')
        if (max_price is None or price.unit_price <= max_price) and (discount_gt is None or exact_discount > discount_gt):
            rows.append((product, price, row, score, exact_discount))
    if sort == 'price':
        rows.sort(key=lambda item: (item[1].unit_price, -item[3]))
    elif sort == 'discount':
        rows.sort(key=lambda item: (-item[4], -item[3], item[1].unit_price))
    elif sort != 'newest':
        rows.sort(key=lambda item: (-item[3], -item[0].is_featured, item[1].unit_price))
    return [row[2] for row in rows[:CARD_LIMIT]], len(candidates) > SEARCH_LIMIT


def product_details(product, row):
    from orders.aftercare import policy
    return {**public_product(row), 'return_policy':policy(product).label, 'description': product.store_description[:800], 'features': product.feature_list[:12]}


def eligible_coupons(user):
    global_coupons = active_coupons(user).order_by('expiry_date')[:30]
    coupons = [
        {'code': coupon.code, 'discount': str(coupon.discount_value), 'kind': coupon.discount_type,
         'minimum': str(coupon.min_order_amount), 'expires_at': coupon.expiry_date.isoformat()}
        for coupon in global_coupons if coupon.can_use(user)[0]
    ]
    daily = DailyCoupon.objects.filter(user=user, is_used=False, expires_at__gt=timezone.now())
    coupons.extend(
        {'code': coupon.code, 'discount': str(coupon.discount_percent), 'kind': 'percent',
         'minimum': '0.00', 'expires_at': coupon.expires_at.isoformat()}
        for coupon in daily if coupon.is_valid
    )
    return coupons[:8]


FAQ = {
    'delivery': ('Cartify currently lists standard delivery at no extra charge at checkout. '
                 'Sign in and open My Orders to see an estimate if tracking has one.', 'my_orders'),
    'returns': ('Check each item in My Orders for its delivery-based deadline. Select Return or Replace, '
                'choose the quantity, attach evidence and confirm. Track pickup and download verified refund receipts in My Returns.', 'my_orders'),
    'payments': ('Cartify checkout lists cash on delivery and available online payment methods. '
                 'Check the options shown at checkout for your order.', 'cart'),
    'account': ('Use the login page to sign in with your password or request an email code. '
                'Keep login codes private.', 'login'),
    'support': ('I can help you check orders, compare products, review prices, or find coupons. '
                'Start with a product name or open My Orders for an account-specific issue.', 'my_orders'),
}


@dataclass
class ShoppingTurn:
    request: object
    text: str
    context_id: int | None = None
    previous_ids: list[int] = field(default_factory=list)
    previous_panel: dict = field(default_factory=dict)
    cards: dict = field(default_factory=dict)
    panel: dict = field(default_factory=dict)
    proposals: list = field(default_factory=list)
    verified_ratings: set[int] = field(default_factory=set)
    topic: str = 'general'
    local_answer: str = ''
    private: bool = False
    truncated: bool = False

    def get_product(self, product_id=None, query=''):
        products = storefront_products()
        if product_id:
            return products.filter(pk=product_id).first()
        if query:
            exact = products.filter(name__iexact=query).first()
            if exact:
                return exact
            tokens = terms(query)
            matches = list(products.filter(product_matches(tokens))[:50]) if tokens else []
            matches.sort(key=lambda item: relevance(item, tokens), reverse=True)
            if matches and (len(matches) == 1 or relevance(matches[0], tokens) > relevance(matches[1], tokens)):
                return matches[0]
            return None
        known_id = self.context_id or (self.previous_ids[0] if len(self.previous_ids) == 1 else None)
        return products.filter(pk=known_id).first() if known_id else None

    def remember(self, rows):
        for row in rows:
            if row['id'] in self.cards or len(self.cards) < CARD_LIMIT:
                self.cards[row['id']] = row

    def add_card(self, product):
        row = card(product)
        self.remember([row])
        return row


class Args(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class SearchArgs(Args):
    query: str = Field(default='', max_length=135)
    max_price: Price | None = None
    sort: str = Field(default='relevance', pattern='^(relevance|price|discount|newest)$')
    brand: str = Field(default='', max_length=80)
    specification: str = Field(default='', max_length=80)
    discount_gt: int | None = Field(default=None, ge=0, le=100)


class RecommendationArgs(SearchArgs):
    basis: Literal['any', 'purchases', 'viewed'] = 'any'


class ProductArgs(Args):
    product_id: ProductID | None = None
    query: str = Field(default='', max_length=135)


class CompareArgs(Args):
    product_ids: list[ProductID] = Field(default_factory=list, max_length=4)
    names: list[Annotated[str, Field(min_length=2, max_length=100)]] = Field(default_factory=list, max_length=4)


class ActionArgs(ProductArgs):
    quantity: int = Field(default=1, strict=True, ge=1, le=Cart.MAX_QTY_PER_LINE)


class UpdateArgs(ProductArgs):
    quantity: int = Field(strict=True, ge=1, le=Cart.MAX_QTY_PER_LINE)


class OrderArgs(Args):
    order_number: str = Field(default='', pattern=r'^(?:ORD)?[0-9]{0,9}$', max_length=12)
    view: str = Field(default='status', pattern='^(status|estimate|agent|tracking|recent|history)$')


class FAQArgs(Args):
    topic: str = Field(pattern='^(delivery|returns|payments|account|support)$')


def search_products(turn, args):
    turn.topic = 'product_search'
    rows, turn.truncated = catalog_search(args.query, args.max_price, args.sort, brand=args.brand,
                                          specification=args.specification, discount_gt=args.discount_gt)
    turn.remember(rows)
    return {'products': [public_product(row) for row in rows], 'scan_limited': turn.truncated}


def get_product_details(turn, args):
    turn.topic = 'product_details'
    product = turn.get_product(args.product_id, args.query)
    return product_details(product, turn.add_card(product)) if product else {'found': False}


def check_availability(turn, args):
    turn.topic = 'availability'
    product = turn.get_product(args.product_id, args.query)
    return public_product(turn.add_card(product)) if product else {'found': False}


def compare_products(turn, args):
    turn.topic = 'comparison'
    ids = list(dict.fromkeys(args.product_ids))
    if not (ids or args.names):
        ids = list(dict.fromkeys(([turn.context_id] if turn.context_id else []) + list(turn.cards) + turn.previous_ids))[:4]
    found = {product.pk: product for product in storefront_products().filter(pk__in=ids)}
    ordered = [found[pk] for pk in ids if pk in found]
    for name in args.names:
        product = turn.get_product(query=name)
        if product and product.pk not in {item.pk for item in ordered}:
            ordered.append(product)
    comparison = [product_details(product, turn.add_card(product)) for product in ordered[:4]]
    if len(comparison) >= 2:
        turn.panel = {'kind': 'comparison', 'products': comparison, 'url': reverse('compare')}
    return {'products': comparison, 'needs_more_products': len(comparison) < 2}


def price_history(turn, args):
    turn.topic = 'price_history'
    product = turn.get_product(args.product_id, args.query)
    if not product:
        return {'found': False}
    row = turn.add_card(product)
    # Recorded observations contain regular prices. Today's deals are displayed separately.
    points = list(product.price_history.order_by('-recorded_at', '-pk').values_list('recorded_at', 'price')[:20])
    lowest = product.price_history.order_by('price', 'recorded_at').values_list('recorded_at', 'price').first()
    history = {'kind': 'price_history', 'product': product.name, 'price': row['price'],
               'regular': str(product.price), 'url': reverse('product_detail', args=[product.slug]),
               'points': [{'date': at.date().isoformat(), 'price': str(price)} for at, price in reversed(points)]}
    if lowest:
        history['lowest'] = {'date': lowest[0].date().isoformat(), 'price': str(lowest[1])}
    turn.panel = history
    return history


def recommendations(turn, args):
    turn.topic = 'recommendations'
    permitted = activity_allowed(turn.request)
    if args.basis != 'any' and not permitted:
        return {'products': [], 'needs_context': True}
    if (args.basis == 'any' and not terms(args.query) and args.sort == 'relevance'
            and args.max_price is None and not args.brand and not args.specification and args.discount_gt is None):
        current = (Product.objects.filter(pk=turn.context_id, is_active=True).first()
                   if turn.context_id else None)
        wishlist = get_wishlist_products(turn.request).values_list('category_id', flat=True)[:12] if permitted else ()
        picks = suggest(turn.request, current=current, wishlist_categories=wishlist,
                        candidates=rated_products(), limit=CARD_LIMIT)
        rows = [card(p, p.store_price) for p in picks.products]
        turn.remember(rows)
        return {'products': [public_product(row) for row in rows], 'scan_limited': False}
    relevant = []
    viewed = turn.request.session.get('recently_viewed', []) if permitted else []
    related = turn.context_id or (viewed[0] if viewed and type(viewed[0]) is int else None)
    if args.basis == 'any' and permitted:
        cart_ids = [int(key) for key in (turn.request.session.get('cart') or {}) if key.isdecimal()]
        relevant.extend(Product.objects.filter(is_active=True, pk__in=cart_ids).values_list('category_id', flat=True))
        relevant.extend(get_wishlist_products(turn.request).values_list('category_id', flat=True))
    if related and args.basis in ('any', 'viewed'):
        relevant.extend(Product.objects.filter(is_active=True, pk=related).values_list('category_id', flat=True))
    if permitted and args.basis in ('any', 'purchases') and turn.request.user.is_authenticated:
        relevant.extend(purchases().filter(order__user=turn.request.user, product__is_active=True).order_by('-order__created_at')
                        .values_list('product__category_id', flat=True)[:10])
    categories = [pk for pk, _ in Counter(pk for pk in relevant if pk).most_common(3)]
    if args.basis != 'any' and not categories:
        return {'products': [], 'needs_context': True}
    rows, turn.truncated = catalog_search(args.query, args.max_price, args.sort, categories if not terms(args.query) else (),
                                          brand=args.brand, specification=args.specification, discount_gt=args.discount_gt)
    if related and args.basis != 'purchases':
        rows = [row for row in rows if row['id'] != related]
    turn.remember(rows)
    return {'products': [public_product(row) for row in rows], 'scan_limited': turn.truncated}


def product_reviews(turn, args):
    from .conversation import redact

    turn.topic = 'product_reviews'
    product = turn.get_product(args.product_id, args.query)
    if not product:
        return {'found': False}
    row = turn.add_card(product)
    reviews = list(product.reviews.filter(is_approved=True).values('rating', 'comment')[:8])
    turn.verified_ratings.update(item['rating'] for item in reviews)
    return {**public_product(row), 'reviews': [{'rating': item['rating'], 'comment': redact(item['comment'])[:350]}
                                              for item in reviews]}


def customer_order(turn, args):
    turn.topic, turn.private = 'orders', True
    user = turn.request.user
    if not user.is_authenticated:
        turn.local_answer = 'Sign in to check your order status securely.'
        turn.panel = {'kind': 'link', 'label': 'Sign in', 'url': reverse('login')}
        return
    order_number = ORDER_REF.search(turn.text)
    reference = order_number[1] if order_number else args.order_number.removeprefix('ORD')
    queryset = Order.objects.filter(user=user).select_related('tracking__agent')
    if args.view in ('recent', 'history'):
        orders = [{'number': order.order_number, 'date': timezone.localtime(order.created_at).date().isoformat(),
                   'amount': str(order.total_amount), 'status': order.get_status_display(),
                   'url': reverse('order_detail', args=[order.pk])} for order in queryset[:6]]
        turn.local_answer = ('Here are your recent orders. Open My orders for the complete history.' if orders else
                             'There are no orders in your account yet.')
        turn.panel = {'kind': 'orders', 'orders': orders, 'url': reverse('my_orders')}
        return
    order = (queryset.filter(pk=int(reference)) if reference else queryset).first()
    if not order:
        turn.local_answer = 'I couldn’t find that order in your account.' if reference else 'There are no orders in your account yet.'
        turn.panel = {'kind': 'link', 'label': 'My orders', 'url': reverse('my_orders')}
        return
    tracking = getattr(order, 'tracking', None)
    if tracking and not tracking.details_confirmed:
        tracking = None
    estimate = tracking.estimated_delivery_time if tracking and order.status not in ('cancelled', 'delivered') else None
    turn.local_answer = f'Your order {order.order_number} is {order.get_status_display().lower()}.'
    turn.panel = {'kind': 'order', 'number': order.order_number, 'status': order.get_status_display(),
                  'estimate': estimate.isoformat() if estimate else None, 'url': reverse('track_order', args=[order.pk])}
    if args.view == 'estimate':
        turn.local_answer += (f' The current delivery estimate is {timezone.localtime(estimate):%d %b %Y, %I:%M %p}.' if estimate else
                              ' There’s no delivery estimate available for this order.')
    elif args.view == 'agent':
        agent = tracking.agent if tracking and order.status not in ('cancelled', 'delivered') else None
        turn.local_answer = f'Your assigned delivery agent is {agent.name}.' if agent else 'No delivery agent is currently shown for this order.'
    elif args.view == 'tracking':
        turn.local_answer += ' Open Track Order for the latest recorded order status.'


def available_coupons(turn, args):
    turn.topic, turn.private = 'coupons', True
    if not turn.request.user.is_authenticated:
        turn.local_answer = 'Sign in to view the coupons available to your account.'
        turn.panel = {'kind': 'link', 'label': 'Sign in', 'url': reverse('login')}
        return
    coupons = eligible_coupons(turn.request.user)
    turn.local_answer = 'Here are the active coupons available to your account. Eligibility is checked at checkout.' if coupons else 'There are no active coupons available to your account right now.'
    turn.panel = {'kind': 'coupons', 'coupons': coupons, 'url': reverse('my_coupons')}


def cart_or_wishlist(turn, kind):
    turn.topic, turn.private = kind, True
    if kind == 'cart':
        cart = Cart(turn.request)
        names = [item['product'].name for item in list(cart)[:5]]
        turn.local_answer = f'Your cart has {len(cart)} item(s) with a current subtotal of ₹{cart.get_total():,.2f}.'
        turn.panel = {'kind': 'items', 'label': 'Open cart', 'url': reverse('cart'), 'items': names}
    else:
        products = get_wishlist_products(turn.request)
        turn.local_answer = f'Your wishlist has {products.count()} available product(s).'
        turn.panel = {'kind': 'items', 'label': 'Open wishlist', 'url': reverse('wishlist'),
                      'items': list(products.values_list('name', flat=True)[:5])}


def propose_action(turn, args, kind):
    turn.topic = 'wishlist' if kind == ChatAction.Kind.WISHLIST else 'cart'
    product = turn.get_product(args.product_id, args.query)
    if not product or (kind in (ChatAction.Kind.CART, ChatAction.Kind.UPDATE) and not product.in_stock):
        return {'found': False, 'confirmation_required': True}
    if kind in (ChatAction.Kind.REMOVE, ChatAction.Kind.UPDATE) and str(product.pk) not in (turn.request.session.get('cart') or {}):
        return {'found': False, 'confirmation_required': True}
    row = turn.add_card(product)
    action = (kind, product.pk, args.quantity if kind in (ChatAction.Kind.CART, ChatAction.Kind.UPDATE) else 1)
    if action not in turn.proposals and len(turn.proposals) < 2:
        turn.proposals.append(action)
    return {'product': public_product(row), 'quantity': action[2], 'confirmation_required': True}


def support_answer(turn, args):
    turn.topic = args.topic
    answer, route = FAQ[args.topic]
    return {'answer': answer, 'url': reverse(route)}


def customer_returns(turn, args):
    from orders.aftercare import ReturnRequest
    from orders.return_service import eligibility
    turn.topic, turn.private = 'orders', True
    user = turn.request.user
    if not user.is_authenticated:
        turn.local_answer = 'Sign in to check returns.'
        turn.panel = {'kind':'link','label':'Sign in','url':reverse('login')}
        return
    ref = ORDER_REF.search(turn.text)
    rows = ReturnRequest.objects.filter(customer=user,item__order__user=user)
    if ref:
        rows = rows.filter(item__order_id=int(ref[1]))
    lines = []
    for case in rows.order_by('-updated')[:4]:
        line = f'{case.number} / {case.item.product_name}: {case.get_status_display()}.'
        if case.status == 'scheduled':
            line += f' Manual pickup: {case.pickup}.'
        if case.status in ('rejected','failed','refund_rejected'):
            line += ' '+case.events.last().message
        if case.kind == 'return':
            line += (f' Verified refund INR {case.refund.amount}. Receipt in Details.' if case.refund.verified
                     else f' Estimate INR {case.estimate}. Refund: {case.refund.status}.')
        if case.replacement_id:
            line += ' Replacement: '+case.replacement.get_status_display()
        lines.append(line)
    orders = Order.objects.filter(user=user,status='delivered')
    order = orders.filter(pk=int(ref[1])).first() if ref else orders.first()
    if order:
        for item in order.items.all()[:5]:
            info = eligibility(item)
            lines.append(f"{order.order_number} / {item.product_name}: {info['label']}. "
                         f"Eligible quantity: {info['available']}. " +
                         (f"Deadline: {timezone.localtime(info['deadline']):%d %b %Y %H:%M}." if info.get('deadline') else ''))
    turn.local_answer = '\n'.join(lines) or 'No matching returns or delivered items.'
    turn.panel = {'kind':'link','label':'My returns' if rows.exists() else 'My orders',
                  'url':reverse('returns' if rows.exists() else 'my_orders')}


TOOLS = {
    'get_my_returns': (Args, customer_returns, 'Privately display personal return eligibility, pickup, replacement and refund status or receipts. Read only.'),
    'search_products': (SearchArgs, search_products, 'Search active in-stock Cartify products with short product terms and an optional exact rupee budget. Use discount sort for highest discounts.'),
    'get_product_details': (ProductArgs, get_product_details, 'Get actual product specifications and current prices using a product ID or name.'),
    'get_product_reviews': (ProductArgs, product_reviews, 'Retrieve actual published customer reviews and rating for a product. Reviewer identities are omitted.'),
    'compare_products': (CompareArgs, compare_products, 'Compare 2 to 4 actual products by ID or name. If omitted, use the currently displayed products.'),
    'check_product_availability': (ProductArgs, check_availability, 'Check current live stock and pricing for a specific product.'),
    'get_customer_order_status': (OrderArgs, customer_order, 'Let Cartify privately look up the signed-in customer’s order. Omit order_number so Cartify resolves it from the customer request.'),
    'get_available_coupons': (Args, available_coupons, 'Show available coupons privately to the signed-in customer.'),
    'get_product_price_history': (ProductArgs, price_history, 'Get recorded regular price observations for an actual product; the current effective price is separate.'),
    'get_personalised_recommendations': (RecommendationArgs, recommendations, 'Find similar or personalised in-stock Cartify products. Specify basis=purchases or basis=viewed when asked about past purchases or recently viewed products.'),
    'add_to_cart': (ActionArgs, lambda turn, args: propose_action(turn, args, ChatAction.Kind.CART), 'Propose adding a real product to the cart. Customer confirmation is required through Cartify; this call does not modify the cart.'),
    'add_to_wishlist': (ActionArgs, lambda turn, args: propose_action(turn, args, ChatAction.Kind.WISHLIST), 'Propose adding a real product to the wishlist. Customer confirmation is required through Cartify; this call does not modify the wishlist.'),
    'remove_from_cart': (ProductArgs, lambda turn, args: propose_action(turn, args, ChatAction.Kind.REMOVE), 'Propose removing this product from the cart. Wait for the customer to confirm in Cartify.'),
    'update_cart_quantity': (UpdateArgs, lambda turn, args: propose_action(turn, args, ChatAction.Kind.UPDATE), 'Propose setting an existing cart line to the customer’s explicit final quantity. Ask for the quantity if missing. Wait for the customer to confirm in Cartify.'),
    'get_cart': (Args, lambda turn, args: cart_or_wishlist(turn, 'cart'), 'Show the current browser cart to the customer privately.'),
    'get_wishlist': (Args, lambda turn, args: cart_or_wishlist(turn, 'wishlist'), 'Show the current browser wishlist to the customer privately.'),
    'get_shopping_help': (FAQArgs, support_answer, 'Look up Cartify’s published information about delivery, returns, payment, account or support.'),
}


def run_tool(turn, name, raw_args, registry=None):
    specs = TOOLS if registry is None else registry
    if name not in specs:
        return {'error': 'Tool not allowed.'}
    schema, function, _ = specs[name]
    try:
        args = schema.model_validate(raw_args or {})
    except ValidationError:
        return {'error': 'Invalid tool parameters. Use only the documented fields and allowed values.'}
    result = function(turn, args)
    return {'private_result_displayed_by_cartify': True, 'sign_in_required': turn.panel.get('url') == reverse('login')} if turn.private else result

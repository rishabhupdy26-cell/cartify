from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Avg, Count, Max, Min, OuterRef, Q, Subquery, prefetch_related_objects
from django.http import JsonResponse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from orders.analytics.events import activity_allowed, record_product_view
from orders.models import OrderItem
from promotions.pricing import get_effective_price, store_price_lookups, with_store_prices

from .models import Category, MISASSIGNED_PHOTOS, Product, ProductReview, SEED_ARTWORK
from .recommendations import available, popular_ids, suggest


SEARCH_PROMPT_CATEGORIES = ('Electronics', 'Fashion', 'Home & Kitchen')
SEARCH_PROMPT_PRODUCTS = (
    ('Denim Jeans', 'denim jeans'),
    ('Winter Jackets', 'winter jacket'),
    ('Air Fryers', 'air fryer'),
    ('Coffee Makers', 'coffee maker'),
    ('Microwave Ovens', 'microwave oven'),
    ('Dumbbells', 'dumbbell'),
    ('Yoga Mats', 'yoga mat'),
)


@require_GET
@cache_control(max_age=30)
def search_prompts(request):
    categories = Category.objects.filter(is_active=True, products__is_active=True).distinct()
    preferred_categories = set(categories.filter(name__in=SEARCH_PROMPT_CATEGORIES).values_list('name', flat=True))
    products = Product.objects.filter(is_active=True)
    matching_products = products.aggregate(**{
        f'phrase_{index}': Count('pk', filter=Q(name__icontains=term))
        for index, (_, term) in enumerate(SEARCH_PROMPT_PRODUCTS)
    })

    suggestions = [name for name in SEARCH_PROMPT_CATEGORIES if name in preferred_categories]
    suggestions.extend(label for index, (label, _) in enumerate(SEARCH_PROMPT_PRODUCTS)
                       if matching_products[f'phrase_{index}'])
    suggestions.extend(categories.exclude(name__in=preferred_categories).order_by('-pk').values_list('name', flat=True)[:3])
    suggestions.extend(products.order_by('-pk').values_list('name', flat=True)[:5])
    return JsonResponse({'suggestions': list(dict.fromkeys(suggestions))})


class ProductReviewForm(forms.ModelForm):
    class Meta:
        model = ProductReview
        fields = ('rating', 'comment')


def eligible_review(product, user):
    return (user.is_authenticated
            and OrderItem.objects.filter(product=product, order__user=user, order__status='delivered')
            .exclude(order__payment_status='failed').exists()
            and not product.reviews.filter(customer=user).exists())


@login_required
@require_POST
def submit_review(request, slug):
    product = get_object_or_404(Product, slug=slug, is_active=True)
    form = ProductReviewForm(request.POST)
    if eligible_review(product, request.user) and form.is_valid():
        _, created = ProductReview.objects.get_or_create(product=product, customer=request.user,
                                                        defaults=form.cleaned_data)
        if created:
            messages.success(request, 'Thanks. Your review is pending moderation.')
    else:
        messages.error(request, 'Choose a rating from 1 to 5 and enter a review. One review is allowed per verified purchase account.')
    return redirect('product_detail', slug=slug)



def home_view(request):
    """Premium homepage with rich, real data from the database."""
    now = timezone.now()

    # All active root categories (for category shortcuts)
    cover = (Product.objects.filter(category_id=OuterRef('pk'), is_active=True, stock__gt=0)
             .exclude(image__in=SEED_ARTWORK | set(MISASSIGNED_PHOTOS.values()) | {''}).exclude(image__isnull=True)
             .order_by('-is_featured', 'pk').values('image')[:1])
    all_categories = list(Category.objects.filter(is_active=True, parent=None, products__is_active=True)
                          .annotate(cover=Subquery(cover)).distinct().order_by('name'))
    for category in all_categories:
        if not category.image and category.cover:
            category.cover_url = Product._meta.get_field('image').storage.url(category.cover)

    # Share the sales ranking and keep the adjacent featured grid distinct.
    leaderboard = popular_ids()
    recommendations = suggest(request, popular=leaderboard)
    displayed = {p.pk for p in recommendations.products}
    featured = (
        Product.objects.filter(is_active=True, is_featured=True)
        .exclude(pk__in=displayed)
        .select_related('category')
        .order_by('-created_at')[:12]
    )

    # New arrivals
    new_arrivals = (
        Product.objects.filter(is_active=True)
        .select_related('category')
        .order_by('-created_at')[:12]
    )

    best_seller_ids = [pk for pk in leaderboard if pk not in displayed][:12]
    best_sellers = list(
        available().filter(id__in=best_seller_ids)
        .select_related('category')
    )
    bs_order = {pid: i for i, pid in enumerate(best_seller_ids)}
    best_sellers.sort(key=lambda p: bs_order.get(p.id, 999))

    # Flash sales & offers
    from promotions.models import FlashSale, Offer
    live_flash_sales = (
        FlashSale.objects.live(now)
        .select_related('product', 'product__category')
        .prefetch_related('product__images')
        .order_by('end_date')[:8]
    )
    live_offers = (
        Offer.objects.live(now)
        .select_related('product', 'category')
        .order_by('end_date')[:6]
    )

    # Dynamic stats (real data only)
    total_products = Product.objects.filter(is_active=True).count()
    total_categories = Category.objects.filter(is_active=True).count()

    # Recently viewed (session)
    rv_ids = request.session.get('recently_viewed', []) if activity_allowed(request) else []
    recently_viewed = []
    if rv_ids:
        recently_viewed = list(
            Product.objects.filter(id__in=rv_ids[:8], is_active=True)
            .select_related('category')
        )
        rv_map = {pid: i for i, pid in enumerate(rv_ids)}
        recently_viewed.sort(key=lambda p: rv_map.get(p.id, 999))

    # Wishlist highlights (session)
    wl_ids = list(request.session.get('wishlist', {}).keys())
    wishlist_products = []
    if wl_ids:
        wishlist_products = list(
            Product.objects.filter(id__in=[int(x) for x in wl_ids[:8]], is_active=True)
            .select_related('category')
        )

    # Load galleries and promotions together for all visible homepage rows.
    cards = [*featured, *new_arrivals, *best_sellers, *recently_viewed, *wishlist_products]
    prefetch_related_objects(cards, 'images', *store_price_lookups(now))
    for card in cards:
        card.store_price = get_effective_price(card, now)

    hero_categories = set(Category.objects.filter(
        slug__in=('electronics', 'fashion', 'home-kitchen', 'beauty', 'sports-outdoors'),
        is_active=True, products__is_active=True).values_list('slug', flat=True))
    return render(request, 'catalog/home.html', {
        'recommendations': recommendations,
        'featured': featured,
        'categories': all_categories[:6],
        'all_categories': all_categories,
        'hero_categories': hero_categories,
        'hero_steps': range(1, 2 + len(hero_categories)),
        'new_arrivals': new_arrivals,
        'best_sellers': best_sellers,
        'live_flash_sales': live_flash_sales,
        'live_offers': live_offers,
        'total_products': total_products,
        'total_categories': total_categories,
        'recently_viewed': recently_viewed,
        'wishlist_products': wishlist_products,
    })


def product_list_view(request, price_comparison=False):
    products = Product.objects.filter(is_active=True)
    category_slug = request.GET.get('category')
    search = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'newest')

    categories = Category.objects.filter(is_active=True, parent=None)
    active_category = None

    if category_slug:
        active_category = get_object_or_404(Category, slug=category_slug, is_active=True)
        products = products.filter(category=active_category)

    if search:
        term = next((stem for label, stem in SEARCH_PROMPT_PRODUCTS
                     if label.casefold() == search.casefold()), search)
        products = products.filter(
            Q(name__icontains=term) | Q(slug__icontains=term) | Q(description__icontains=term)
            | Q(category__name__icontains=search) | Q(brand__icontains=search)
            | Q(comparison_attributes__gtin=search) | Q(comparison_attributes__sku=search)
        )

    # ---- Voice Search smart filters (price, brand) ----
    price_min = request.GET.get('price_min', '').strip()
    price_max = request.GET.get('price_max', '').strip()
    brand = request.GET.get('brand', '').strip()

    in_stock = request.GET.get('in_stock') == '1'
    if in_stock:
        products = products.filter(stock__gt=0)
    filter_error = ''
    bounds = forms.DecimalField(min_value=0, max_digits=10, decimal_places=2, required=False)
    try:
        low, high = bounds.clean(price_min), bounds.clean(price_max)
        if low is not None and high is not None and low > high:
            filter_error = _('The minimum price must not exceed the maximum.')
        else:
            if low is not None:
                products = products.filter(price__gte=low)
            if high is not None:
                products = products.filter(price__lte=high)
    except forms.ValidationError:
        filter_error = _('Use positive prices with up to two decimal places.')
    if filter_error:
        products = products.none()
    if brand:
        products = products.filter(brand__icontains=brand)

    if sort == 'featured':
        products = products.filter(is_featured=True)
    if sort == 'price_asc':
        products = products.order_by('price')
    elif sort == 'price_desc':
        products = products.order_by('-price')
    else:
        products = products.order_by('-created_at')

    # Live search suggestions (AJAX)
    # - This keeps existing /products/ HTML behavior intact.
    # - Frontend calls /products/?suggest=1&q=term with X-Requested-With: XMLHttpRequest.
    wants_suggestions = request.GET.get('suggest') == '1'
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
    if wants_suggestions and is_ajax:
        term = (search or '').strip()
        if not term:
            return JsonResponse({'results': []})

        suggestion_qs = products.values('id', 'name', 'slug')[:8]
        return JsonResponse({'results': list(suggestion_qs)})

    if price_comparison:
        products = products.select_related('category').prefetch_related('images')
    else:
        products = with_store_prices(products)
        for item in products:
            item.store_price = item.effective_price

    if search and request.method == 'GET' and not wants_suggestions:
        from orders.analytics.events import Kind, record

        record(request, Kind.SEARCH, term=search, has_results=bool(products))

    has_filters = any((active_category, price_min, price_max, brand, in_stock, sort == 'featured'))
    return render(
        request,
        'catalog/product_list.html',
        {
            'products': products,
            'categories': categories,
            'active_category': active_category,
            'search': search,
            'sort': sort,
            'price_min': price_min,
            'price_max': price_max,
            'brand': brand,
            'price_comparison': price_comparison,
            'in_stock': in_stock,
            'filter_error': filter_error,
            'filters_active': has_filters,
            'can_reset': has_filters or bool(search),
        },
    )


def product_detail_view(request, slug):
    product = get_object_or_404(Product.objects.select_related('category').prefetch_related('images'),
                                slug=slug, is_active=True)

    from cart.cart import Cart

    price = get_effective_price(product)
    record_product_view(request, product)
    recommendations = suggest(request, current=product)

    # FEATURE 2: Product comparison session state
    compare_ids = request.session.get('compare_list', [])
    if not isinstance(compare_ids, list):
        compare_ids = []

    # Track recently viewed products
    if request.method == 'GET' and activity_allowed(request):
        rv = request.session.get('recently_viewed', [])
        request.session['recently_viewed'] = [product.id, *(pk for pk in rv if pk != product.id)][:20]

    # Gamification: track product view
    if request.user.is_authenticated:
        try:
            from gamification.services import award_product_view_points
            award_product_view_points(request.user, product.id)
        except Exception:
            pass

    return render(request, 'catalog/product_detail.html', {
        'product': product,
        'purchase_limit': Cart.quantity_limit(price),
        'purchase_price': price.unit_price,
        'purchase_discount': price.discount_percent if price.is_discounted else product.discount_percent,
        'purchase_sale': price.flash_sale,
        'history': product.price_history.aggregate(count=Count('pk'), high=Max('price'),
                                                   low=Min('price'), average=Avg('price')),
        'recommendations': recommendations,
        'in_compare': product.id in compare_ids,
        'compare_full': len(compare_ids) >= 4 and product.id not in compare_ids,
        'reviews': product.reviews.filter(is_approved=True)[:10],
        'review_summary': product.reviews.filter(is_approved=True).aggregate(count=Count('pk'), average=Avg('rating')),
        'can_review': eligible_review(product, request.user),
    })


def product_price_history_api(request, slug):
    """FEATURE 3: Price History Graph — JSON data for Chart.js line chart."""
    product = get_object_or_404(Product, slug=slug, is_active=True)
    history = product.price_history.order_by('recorded_at').values('price', 'recorded_at')

    labels = [h['recorded_at'].strftime('%d %b %Y') for h in history]
    prices = [float(h['price']) for h in history]

    return JsonResponse({
        'labels': labels,
        'prices': prices,
        'current_price': float(product.price),
        'highest_price': max(prices) if prices else None,
        'lowest_price': min(prices) if prices else None,
        'average_price': float(sum(h['price'] for h in history) / len(prices)) if prices else None,
    })

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Avg, Q, Count, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from orders.models import OrderItem

from .models import Category, Product, ProductReview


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
    categories = Category.objects.filter(is_active=True)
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
    all_categories = Category.objects.filter(is_active=True, parent=None).order_by('name')

    # Featured products
    featured = (
        Product.objects.filter(is_active=True, is_featured=True)
        .select_related('category')
        .prefetch_related('images')
        .order_by('-created_at')[:12]
    )

    # New arrivals
    new_arrivals = (
        Product.objects.filter(is_active=True)
        .select_related('category')
        .prefetch_related('images')
        .order_by('-created_at')[:12]
    )

    # Best sellers (by order volume)
    from orders.models import OrderItem
    best_seller_ids = list(
        OrderItem.objects.values('product_id')
        .annotate(total_sold=Sum('quantity'))
        .order_by('-total_sold')
        .values_list('product_id', flat=True)[:12]
    )
    best_sellers = list(
        Product.objects.filter(id__in=best_seller_ids, is_active=True)
        .select_related('category').prefetch_related('images')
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
    rv_ids = request.session.get('recently_viewed', [])
    recently_viewed = []
    if rv_ids:
        recently_viewed = list(
            Product.objects.filter(id__in=rv_ids[:8], is_active=True)
            .select_related('category').prefetch_related('images')
        )
        rv_map = {pid: i for i, pid in enumerate(rv_ids)}
        recently_viewed.sort(key=lambda p: rv_map.get(p.id, 999))

    # Wishlist highlights (session)
    wl_ids = list(request.session.get('wishlist', {}).keys())
    wishlist_products = []
    if wl_ids:
        wishlist_products = list(
            Product.objects.filter(id__in=[int(x) for x in wl_ids[:8]], is_active=True)
            .select_related('category').prefetch_related('images')
        )

    return render(request, 'catalog/home.html', {
        'featured': featured,
        'categories': all_categories[:6],
        'all_categories': all_categories,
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
    search = request.GET.get('q')
    sort = request.GET.get('sort', 'newest')

    categories = Category.objects.filter(is_active=True, parent=None)
    active_category = None

    if category_slug:
        active_category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=active_category)

    if search:
        products = products.filter(Q(name__icontains=search) | Q(description__icontains=search))

    # ---- Voice Search smart filters (price, brand) ----
    price_min = request.GET.get('price_min', '').strip()
    price_max = request.GET.get('price_max', '').strip()
    brand = request.GET.get('brand', '').strip()

    if price_min:
        try:
            products = products.filter(price__gte=int(price_min))
        except (ValueError, TypeError):
            pass
    if price_max:
        try:
            products = products.filter(price__lte=int(price_max))
        except (ValueError, TypeError):
            pass
    if brand:
        products = products.filter(brand__icontains=brand)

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

        suggestion_qs = (
            Product.objects.filter(is_active=True)
            .filter(Q(name__icontains=term) | Q(slug__icontains=term))
            .select_related('category')
            .order_by('-created_at')
            .values('id', 'name', 'slug')[:8]
        )
        return JsonResponse({'results': list(suggestion_qs)})

    if price_comparison:
        products = products.prefetch_related('images')

    if search and request.method == 'GET' and not wants_suggestions:
        from orders.analytics.events import Kind, record

        record(request, Kind.SEARCH, term=search, has_results=products.exists())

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
        },
    )


def product_detail_view(request, slug):
    product = get_object_or_404(Product, slug=slug, is_active=True)
    from orders.analytics.events import record_product_view

    record_product_view(request, product)
    related = Product.objects.filter(category=product.category, is_active=True).exclude(id=product.id)[:4]

    # FEATURE 2: Product comparison session state
    compare_ids = request.session.get('compare_list', [])
    if not isinstance(compare_ids, list):
        compare_ids = []

    # Track recently viewed products
    rv = request.session.get('recently_viewed', [])
    if product.id in rv:
        rv.remove(product.id)
    rv.insert(0, product.id)
    request.session['recently_viewed'] = rv[:20]
    request.session.modified = True

    # Gamification: track product view
    if request.user.is_authenticated:
        try:
            from gamification.services import award_product_view_points
            award_product_view_points(request.user, product.id)
        except Exception:
            pass

    return render(request, 'catalog/product_detail.html', {
        'product': product,
        'related': related,
        'in_compare': product.id in compare_ids,
        'compare_full': len(compare_ids) >= 4 and product.id not in compare_ids,
        'reviews': product.reviews.filter(is_approved=True)[:10],
        'review_summary': product.reviews.filter(is_approved=True).aggregate(count=Count('pk'), average=Avg('rating')),
        'can_review': eligible_review(product, request.user),
    })


def product_price_history_api(request, slug):
    """FEATURE 3: Price History Graph — JSON data for Chart.js line chart."""
    product = get_object_or_404(Product, slug=slug)
    history = product.price_history.order_by('recorded_at').values('price', 'recorded_at')

    labels = [h['recorded_at'].strftime('%d %b %Y') for h in history]
    prices = [float(h['price']) for h in history]

    return JsonResponse({
        'labels': labels,
        'prices': prices,
        'current_price': float(product.price),
        'highest_price': float(product.highest_price),
        'lowest_price': float(product.lowest_price),
        'average_price': float(product.average_price),
    })

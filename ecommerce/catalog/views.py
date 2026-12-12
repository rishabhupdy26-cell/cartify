from django.shortcuts import render, get_object_or_404
from django.db.models import Q, Count, Sum
from django.http import JsonResponse
from django.utils import timezone
from .models import Category, Product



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


def product_list_view(request):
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
        },
    )


def product_detail_view(request, slug):
    product = get_object_or_404(Product, slug=slug, is_active=True)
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

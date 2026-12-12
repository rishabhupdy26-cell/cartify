import json
import random
import string
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from cart.cart import Cart

from .coupons import (
    COUPON_SESSION_KEY, CouponError, active_coupons, pricing_summary,
    selected_coupon, validate_coupon, visible_coupons,
)

from catalog.models import Product

from .models import (
    FlashSale, Offer,
    DailyCoupon, ComparisonLog, Coupon, CouponUsage,
    SpinWheelReward, WheelConfig, SpinWheelSpin,
)
from .pricing import get_effective_price
from .electronics import DEAL_CATEGORIES, deal_groups, electronics_catalog
from wishlist.utils import get_wishlist_product_ids


COMPARE_SESSION_KEY = 'compare_list'
MAX_COMPARE = 4


# ============================================================
# FLASH SALES / OFFERS (display pages)
# ============================================================
def _flash_sale_queryset():
    return (
        FlashSale.objects
        .select_related('product', 'product__category')
        .prefetch_related('product__images')
    )


def flash_sales_view(request):
    now = timezone.now()
    try:
        catalog = electronics_catalog()
        queryset = _flash_sale_queryset().filter(product__category_id__in=catalog)
        live_sales = list(queryset.live(now).order_by('end_date', 'pk'))
        upcoming_sales = list(queryset.upcoming(now).order_by('start_date', 'pk'))
        ended_sales = list(
            queryset.enabled().recently_ended(now).order_by('-end_date')[:4]
        )
        load_error = False
    except DatabaseError:
        catalog = {}
        live_sales, upcoming_sales, ended_sales = [], [], []
        load_error = True

    for sale in live_sales:
        sale.deal_groups = deal_groups(sale.product, catalog)
    next_ending = next((sale.end_date for sale in live_sales if not sale.is_sold_out), None)

    return render(request, 'promotions/flash_sales.html', {
        'sales': live_sales,
        'upcoming_sales': upcoming_sales,
        'ended_sales': ended_sales,
        'categories': DEAL_CATEGORIES,
        'brands': sorted({sale.product.brand for sale in live_sales if sale.product.brand}, key=str.casefold),
        'banner_end': next_ending,
        'next_start': upcoming_sales[0].start_date if upcoming_sales else None,
        'now': now,
        'load_error': load_error,
        'wishlist_ids': set(get_wishlist_product_ids(request)),
        'live_count': len(live_sales),
        'max_qty_per_line': Cart.MAX_QTY_PER_LINE,
    })


def flash_sales_status_api(request):
    """Lightweight JSON used by the page to keep cards in sync with the
    server (sold-out / ended / price changes) without a full reload."""
    now = timezone.now()
    sales = FlashSale.objects.enabled().select_related('product').filter(end_date__gt=now - timedelta(hours=24))
    if request.GET.get('electronics') == '1':
        sales = sales.filter(product__category_id__in=electronics_catalog())
    data = []
    for s in sales:
        upcoming = s.start_date > now
        live = s.start_date <= now < s.end_date
        entry = {
            'id': s.id,
            'product_id': s.product_id,
            'product_name': s.product.name,
            'status': 'upcoming' if upcoming else 'live' if live else 'expired',
            'is_live': live,
            'start': s.start_date.isoformat(),
            'end': s.end_date.isoformat(),
        }
        if not upcoming:
            entry.update(
                sale_price=str(s.sale_price), original_price=str(s.original_price),
                discount_percent=s.effective_discount_percent, remaining_stock=s.remaining_stock,
                claimed_percent=s.claimed_percent, is_sold_out=s.is_sold_out,
            )
        data.append(entry)
    response = JsonResponse({'now': now.isoformat(), 'sales': data})
    response['Cache-Control'] = 'no-store'
    return response


def offers_view(request):
    now = timezone.now()
    offers = Offer.objects.live(now).select_related('product', 'category').prefetch_related(
        'product__images', 'product__flash_sales',
    ).order_by('end_date', 'pk')
    product_offers = []
    category_offers = []
    for offer in offers:
        if offer.product_id and offer.product.is_active:
            price = get_effective_price(offer.product, now)
            if price.offer == offer:
                product_offers.append({'offer': offer, 'price': price})
        elif not offer.product_id and offer.category_id:
            category_offers.append(offer)
    return render(request, 'promotions/offers.html', {
        'product_offers': product_offers, 'category_offers': category_offers,
    })





# ============================================================
# DAILY LUCKY COUPON
# ============================================================
@login_required
def claim_daily_coupon_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    coupon, created = DailyCoupon.objects.get_or_create(
        user=request.user, claim_date=timezone.localdate(),
        defaults={
            'discount_percent': DailyCoupon.generate_discount(),
            'expires_at': timezone.now() + timedelta(hours=24),
        },
    )
    if not created:
        return JsonResponse({'error': "You already claimed today's coupon.", 'code': coupon.code}, status=400)

    return JsonResponse({
        'success': True,
        'code': coupon.code,
        'discount_percent': coupon.discount_percent,
        'expires_at': coupon.expires_at.isoformat(),
    })


def _coupon_feedback(request, payload, *, error=None):
    destination = request.POST.get('destination')
    if destination in {'checkout', 'my_coupons'} and request.headers.get('x-requested-with') != 'XMLHttpRequest':
        if error:
            messages.error(request, error)
            return redirect(destination)
        messages.success(request, payload['message'])
        if destination == 'my_coupons' and not any(Cart(request)):
            return redirect('my_coupons')
        return redirect('checkout')
    return JsonResponse({**payload, 'error': error} if error else payload, status=400 if error else 200)


@login_required
@require_POST
def apply_coupon_code_api(request):
    cart = Cart(request)
    subtotal = cart.get_total()
    try:
        coupon = validate_coupon(
            request.user, request.POST.get('code', ''), subtotal if any(cart) else None,
        )
    except CouponError as exc:
        return _coupon_feedback(request, {}, error=str(exc))

    daily = isinstance(coupon, DailyCoupon)
    request.session[COUPON_SESSION_KEY] = {
        'code': coupon.code,
        'source': 'daily_coupon' if daily else 'admin_coupon',
        'user_id': request.user.pk,
    }
    message = f'Coupon {coupon.code} applied.'
    if not any(cart):
        message = f'Coupon {coupon.code} selected. Add items to your cart to see your discount.'
    return _coupon_feedback(request, {
        **_coupon_payload(subtotal, coupon), 'success': True, 'message': message,
    })


@login_required
@require_POST
def remove_coupon_code_api(request):
    request.session.pop(COUPON_SESSION_KEY, None)
    return _coupon_feedback(request, {
        **_coupon_payload(Cart(request).get_total()), 'success': True, 'message': 'Coupon removed.',
    })


def _coupon_payload(subtotal, coupon=None):
    summary = pricing_summary(subtotal, coupon)
    return {
        **summary, 'code': summary['coupon_code'], 'discount': summary['discount_amount'],
        'discount_type': coupon.discount_type if isinstance(coupon, Coupon) else 'percent',
        'discount_value': coupon.discount_value if isinstance(coupon, Coupon) else getattr(coupon, 'discount_percent', 0),
        'discount_percent': getattr(coupon, 'discount_percent', None),
    }


@login_required
def get_applied_coupon_api(request):
    cart = Cart(request)
    subtotal = cart.get_total()
    try:
        coupon = selected_coupon(request, subtotal if any(cart) else None)
    except CouponError as exc:
        # Checkout also checks this selection and explains invalidation before ordering.
        return JsonResponse({**_coupon_payload(subtotal), 'error': str(exc)})
    return JsonResponse(_coupon_payload(subtotal, coupon))


@login_required
def available_coupons_api(request):
    cart = Cart(request)
    subtotal = cart.get_total()
    data = []
    for coupon in active_coupons(request.user):
        allowed, message = coupon.can_use(request.user, subtotal)
        data.append({
            'id': coupon.id, 'code': coupon.code, 'discount_type': coupon.discount_type,
            'discount_value': coupon.discount_value, 'min_order_amount': coupon.min_order_amount,
            'max_discount_limit': coupon.max_discount_limit, 'expiry_date': coupon.expiry_date,
            'usage_limit': coupon.usage_limit, 'per_user_limit': coupon.per_user_limit,
            'usage_count': coupon.usage_count, 'can_use': allowed, 'message': message,
        })
    for coupon in DailyCoupon.objects.filter(user=request.user, expires_at__gt=timezone.now()):
        if coupon.is_valid:
            data.append({
                'id': coupon.id, 'code': coupon.code, 'discount_type': 'percent',
                'discount_value': coupon.discount_percent, 'min_order_amount': 0,
                'expiry_date': coupon.expires_at, 'can_use': True,
            })
    return JsonResponse({'coupons': data})


@login_required
def my_coupons_view(request):
    daily_coupons = DailyCoupon.objects.filter(user=request.user)
    can_claim_today = not daily_coupons.filter(claim_date=timezone.localdate()).exists()
    now = timezone.now()
    usage_history = CouponUsage.objects.filter(user=request.user).exclude(
        order__status__in=['pending', 'cancelled'],
    ).exclude(order__payment_status='failed').select_related('coupon', 'order')

    available_list = []
    for coupon in active_coupons(request.user):
        remaining = coupon.expiry_date - now
        can_apply, status = coupon.can_use(request.user)
        available_list.append({
            'coupon': coupon,
            'remaining_days': remaining.days,
            'remaining_hours': remaining.seconds // 3600,
            'user_used_count': coupon.completed_usages.filter(user=request.user).count(),
            'can_apply': can_apply,
            'status': status,
        })

    return render(request, 'promotions/my_coupons.html', {
        'daily_coupons': daily_coupons,
        'can_claim_today': can_claim_today,
        'available_coupons': available_list,
        'used_coupons': usage_history,
        'expired_coupons': visible_coupons(request.user).filter(is_active=True, expiry_date__lt=now),
    })


# ============================================================
# SPIN & WIN WHEEL
# ============================================================
@login_required
def spin_win_view(request):
    """Render the Spin & Win page."""
    rewards = list(SpinWheelReward.objects.filter(is_active=True))
    config = WheelConfig.objects.first()
    cooldown_hours = config.spin_cooldown_hours if config else 24

    # Check last spin
    last_spin = SpinWheelSpin.objects.filter(user=request.user).first()
    can_spin = True
    next_spin_at = None
    last_prize = None

    if last_spin:
        next_spin_at = last_spin.created_at + timedelta(hours=cooldown_hours)
        if timezone.now() < next_spin_at:
            can_spin = False
            last_prize = {
                'label': last_spin.reward.label if last_spin.reward else '',
                'coupon_code': last_spin.coupon_code,
                'reward_type': last_spin.reward.reward_type if last_spin.reward else 'none',
            }
        else:
            next_spin_at = None

    # Prepare rewards data for JavaScript (segment rendering)
    rewards_data = []
    for r in rewards:
        rewards_data.append({
            'id': r.id,
            'label': r.label,
            'reward_type': r.reward_type,
            'value': float(r.value),
            'color': r.color,
            'icon': r.icon,
        })

    return render(request, 'promotions/spin_win.html', {
        'rewards': rewards,
        'rewards_json': json.dumps(rewards_data),
        'can_spin': can_spin,
        'next_spin_at': next_spin_at.isoformat() if next_spin_at else None,
        'last_prize': last_prize,
        'cooldown_hours': cooldown_hours,
    })


@login_required
@transaction.atomic
def spin_wheel_api(request):
    """AJAX POST endpoint — execute a spin and return the result."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    config = WheelConfig.objects.first()
    if config and not config.is_enabled:
        return JsonResponse({'error': 'Spin wheel is currently disabled.'}, status=403)

    cooldown_hours = config.spin_cooldown_hours if config else 24

    # Serialize spins for the same customer, including their generated coupon.
    get_user_model().objects.select_for_update().get(pk=request.user.pk)
    last_spin = SpinWheelSpin.objects.filter(user=request.user).first()
    if last_spin:
        next_spin_at = last_spin.created_at + timedelta(hours=cooldown_hours)
        if timezone.now() < next_spin_at:
            return JsonResponse({
                'error': 'You have already spun recently. Please wait.',
                'next_spin_at': next_spin_at.isoformat(),
            }, status=429)

    # Weighted random selection
    rewards = list(SpinWheelReward.objects.filter(is_active=True))
    if not rewards:
        return JsonResponse({'error': 'No rewards configured.'}, status=500)

    weights = [r.weight for r in rewards]
    winner = random.choices(rewards, weights=weights, k=1)[0]

    # Generate coupon code if not "better luck"
    coupon_code = ''
    if winner.reward_type != 'none':
        coupon_code = 'SPIN-' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))

        # Create a real Coupon so it can be applied at checkout
        expiry = timezone.now() + timedelta(hours=48)
        if winner.reward_type == 'percent':
            Coupon.objects.create(
                code=coupon_code,
                discount_type='percent',
                discount_value=winner.value,
                min_order_amount=0,
                max_discount_limit=500,
                start_date=timezone.now(),
                expiry_date=expiry,
                usage_limit=1,
                per_user_limit=1,
                is_active=True,
            )
        elif winner.reward_type == 'flat_coupon':
            Coupon.objects.create(
                code=coupon_code,
                discount_type='fixed',
                discount_value=winner.value,
                min_order_amount=0,
                max_discount_limit=0,
                start_date=timezone.now(),
                expiry_date=expiry,
                usage_limit=1,
                per_user_limit=1,
                is_active=True,
            )
        elif winner.reward_type == 'free_shipping':
            # Create a 100% shipping discount coupon (treated as fixed ₹0 shipping)
            Coupon.objects.create(
                code=coupon_code,
                discount_type='fixed',
                discount_value=99,
                min_order_amount=0,
                max_discount_limit=0,
                start_date=timezone.now(),
                expiry_date=expiry,
                usage_limit=1,
                per_user_limit=1,
                is_active=True,
            )

    # Record the spin
    spin = SpinWheelSpin.objects.create(
        user=request.user,
        reward=winner,
        coupon_code=coupon_code,
    )

    next_spin = spin.created_at + timedelta(hours=cooldown_hours)

    # Find the index (0-based) of the winning segment
    reward_index = rewards.index(winner)

    return JsonResponse({
        'success': True,
        'reward_index': reward_index,
        'reward_label': winner.label,
        'reward_type': winner.reward_type,
        'reward_value': float(winner.value),
        'coupon_code': coupon_code,
        'next_spin_at': next_spin.isoformat(),
    })


# ============================================================
# PRODUCT COMPARISON (session based, up to 4 products)
# ============================================================
def _get_compare_ids(request):
    ids = request.session.get(COMPARE_SESSION_KEY, [])
    if not isinstance(ids, list):
        ids = []
    return ids


def compare_view(request):
    ids = _get_compare_ids(request)
    products = list(Product.objects.filter(id__in=ids, is_active=True).select_related('category').prefetch_related('images'))
    # preserve session order
    products.sort(key=lambda p: ids.index(p.id) if p.id in ids else 999)

    if products:
        prices = [p.price for p in products]
        best_price_id = min(products, key=lambda p: p.price).id
    else:
        best_price_id = None

    return render(request, 'promotions/compare.html', {
        'products': products,
        'best_price_id': best_price_id,
        'max_compare': MAX_COMPARE,
    })


def compare_add_api(request, product_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    product = get_object_or_404(Product, id=product_id, is_active=True)
    ids = _get_compare_ids(request)

    if product.id in ids:
        return JsonResponse({'success': True, 'count': len(ids), 'ids': ids, 'message': 'Already in compare list'})

    if len(ids) >= MAX_COMPARE:
        return JsonResponse({'error': f'You can compare up to {MAX_COMPARE} products only.'}, status=400)

    ids.append(product.id)
    request.session[COMPARE_SESSION_KEY] = ids
    request.session.modified = True

    ComparisonLog.objects.create(
        product=product,
        session_key=request.session.session_key or '',
        user=request.user if request.user.is_authenticated else None,
    )

    return JsonResponse({'success': True, 'count': len(ids), 'ids': ids})


def compare_remove_api(request, product_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    ids = _get_compare_ids(request)
    if product_id in ids:
        ids.remove(product_id)
        request.session[COMPARE_SESSION_KEY] = ids
        request.session.modified = True
    return JsonResponse({'success': True, 'count': len(ids), 'ids': ids})


def compare_clear_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    request.session[COMPARE_SESSION_KEY] = []
    request.session.modified = True
    return JsonResponse({'success': True})

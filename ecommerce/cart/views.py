from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from catalog.models import Product
from catalog.recommendations import suggest
from payments.upi import release_expired_stock
from promotions.pricing import get_effective_price
from .cart import Cart, CartError

# ---------------------------------------------------------------------------
# Session key used by Buy Now to stash and restore the regular cart
# ---------------------------------------------------------------------------
_BUY_NOW_SAVED_CART_KEY = '_buy_now_saved_cart'


def _is_ajax(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _parse_quantity(request, default=1):
    try:
        return int(request.POST.get('quantity', default))
    except (TypeError, ValueError):
        return default


def _purchasable_product(product_id, cart=None):
    release_expired_stock([product_id])
    if cart is None:
        return get_object_or_404(Product, id=product_id, is_active=True)
    product = cart.load_products(product_id).get(str(product_id))
    if not product or not product.is_active:
        raise Http404
    return product


def _check_flash_deal(price, requested_id):
    if requested_id:
        if not price.flash_sale or str(price.flash_sale.pk) != requested_id:
            raise CartError(_('This flash deal has ended or sold out. Check the latest deals.'))


def cart_view(request):
    # If the user navigates to the cart page while a Buy Now session is
    # active, restore their original cart so they see their real items.
    _restore_cart_if_buy_now(request)
    cart = Cart(request)
    # Viewing the cart acknowledges the current server-side prices.
    cart.sync_prices()
    return render(request, 'cart/cart.html', {'cart': cart, 'recommendations': suggest(request)})


@require_POST
def cart_add(request, product_id):
    """Add a product to the cart.

    The price is NEVER read from the request — it's recomputed server-side
    (flash sale > offer > regular) by ``promotions.pricing`` every time the
    cart is read, so a tampered form cannot change what is charged.
    Stock / flash-sale caps / per-line limits are validated here and surfaced
    as JSON (AJAX) or a flash message (regular POST).
    """
    # Adding to cart also cancels any active Buy Now session
    _restore_cart_if_buy_now(request)
    cart = Cart(request)
    product = _purchasable_product(product_id, cart if _is_ajax(request) else None)
    price = get_effective_price(product)
    quantity = _parse_quantity(request)

    try:
        _check_flash_deal(price, request.POST.get('flash_sale'))
        line_qty = cart.add_validated(product, quantity=quantity, price=price)
    except CartError as exc:
        if _is_ajax(request):
            return JsonResponse({'ok': False, 'error': str(exc), 'cart_count': len(cart)}, status=400)
        messages.error(request, str(exc))
        return redirect(request.META.get('HTTP_REFERER', 'cart'))

    from orders.analytics.events import Kind, record

    record(request, Kind.CART, product=product)

    # AJAX request → return JSON for the toast notification
    if _is_ajax(request):
        image = product.store_image
        return JsonResponse({
            'ok': True,
            'name': product.name,
            'image': image.url if image else '',
            'quantity': quantity,
            'line_quantity': line_qty,
            'cart_count': len(cart),
            'price': str(price.unit_price),
            'original_price': str(price.original_price),
            'price_source': price.source,
            'cart_total': str(cart.get_total()),
        })

    # Normal (non-JS) fallback — existing behaviour
    messages.success(request, _('"{name}" added to cart.').format(name=product.name))
    return redirect(request.META.get('HTTP_REFERER', 'cart'))


@require_POST
def cart_remove(request, product_id):
    _restore_cart_if_buy_now(request)
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id)
    cart.remove(product)
    messages.info(request, _('"{name}" removed from cart.').format(name=product.name))
    return redirect('cart')


@require_POST
def cart_update(request, product_id):
    _restore_cart_if_buy_now(request)
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id)
    quantity = _parse_quantity(request)
    if quantity < 1:
        cart.remove(product)
        messages.info(request, _('"{name}" removed from cart.').format(name=product.name))
        return redirect('cart')

    price = get_effective_price(product)
    limit = Cart.quantity_limit(price)
    if not product.is_active or limit <= 0:
        cart.remove(product)
        messages.error(request, _('"{name}" is out of stock and was removed from your cart.').format(name=product.name))
        return redirect('cart')

    if quantity > limit:
        messages.warning(request, _(
            'Only {stock} unit(s) of "{name}" available. Quantity adjusted.'
        ).format(stock=limit, name=product.name))
        quantity = limit

    cart.add_validated(product, quantity=quantity, override=True, price=price)
    return redirect('cart')


# ============================================================
# BUY NOW — instant checkout for a single product
# ============================================================

def buy_now_view(request, product_id):
    """Buy Now: validate stock, stash current cart, place only this product
    in the cart, then redirect to checkout.  Requires login."""
    product = _purchasable_product(product_id)
    price = get_effective_price(product)

    # ---- quantity (POST or GET, default 1) ----
    try:
        quantity = int(request.POST.get('quantity', request.GET.get('qty', 1)))
    except (ValueError, TypeError):
        quantity = 1
    quantity = max(1, quantity)
    flash_sale = request.POST.get('flash_sale', request.GET.get('flash_sale', ''))
    try:
        _check_flash_deal(price, flash_sale)
    except CartError as exc:
        messages.error(request, str(exc))
        return redirect('flash_sales')

    # ---- stock validation (respects flash-sale caps + per-line limit) ----
    limit = Cart.quantity_limit(price)
    if not product.in_stock or limit <= 0:
        messages.error(request, _(
            '"{name}" is currently out of stock.'
        ).format(name=product.name))
        return redirect('product_detail', slug=product.slug)

    if quantity > limit:
        messages.warning(request, _(
            'Only {stock} unit(s) of "{name}" available. Quantity adjusted.'
        ).format(stock=limit, name=product.name))
        quantity = limit

    # ---- require login (redirect back after) ----
    if not request.user.is_authenticated:
        # Stash product + qty so we can resume after login
        request.session['_buy_now_pending'] = {
            'product_id': product.id,
            'quantity': quantity,
            'flash_sale': flash_sale,
        }
        messages.info(request, _('Please log in to continue with Buy Now.'))
        return redirect('/users/login/?next=/cart/buy-now/resume/')

    # ---- stash current cart & create a buy-now cart ----
    _stash_cart_for_buy_now(request, product, quantity, price)

    return redirect('checkout')


@login_required
def buy_now_resume_view(request):
    """Called after login redirect to resume a pending Buy Now flow."""
    pending = request.session.pop('_buy_now_pending', None)
    if not pending:
        return redirect('home')
    product = _purchasable_product(pending['product_id'])
    price = get_effective_price(product)
    try:
        _check_flash_deal(price, pending.get('flash_sale'))
    except CartError as exc:
        messages.error(request, str(exc))
        return redirect('flash_sales')
    limit = Cart.quantity_limit(price)
    quantity = min(pending.get('quantity', 1), limit) if product.in_stock else 0
    if quantity < 1:
        messages.error(request, _(
            '"{name}" is currently out of stock.'
        ).format(name=product.name))
        return redirect('product_detail', slug=product.slug)
    _stash_cart_for_buy_now(request, product, quantity, price)
    return redirect('checkout')


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _stash_cart_for_buy_now(request, product, quantity, price):
    """Save the user's real cart aside and replace it with a single-item cart."""
    current_cart = request.session.get('cart', {})
    from orders.analytics.events import Kind, record

    record(request, Kind.CART, product=product)
    # Starting another Buy Now must not replace the original cart with the previous item.
    if _BUY_NOW_SAVED_CART_KEY not in request.session:
        request.session[_BUY_NOW_SAVED_CART_KEY] = current_cart
    request.session.pop('checkout_id', None)
    request.session.pop('_buy_now_pending', None)

    # Build a cart with only the buy-now product. The price stored here is a
    # display cache only — Cart re-prices from the DB on every read.
    request.session['cart'] = {
        str(product.id): {
            'quantity': quantity,
            'price': str(price.unit_price),
        }
    }
    request.session.modified = True


def _restore_cart_if_buy_now(request):
    """If a saved cart exists from a Buy Now flow, restore it."""
    saved = request.session.pop(_BUY_NOW_SAVED_CART_KEY, None)
    if saved is not None:
        request.session.pop('checkout_id', None)
        request.session['cart'] = saved
        request.session.modified = True

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from catalog.models import Product
from promotions.pricing import with_store_prices
from cart.cart import Cart, CartError
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme

from .utils import (
    get_wishlist_products,
    remove_from_wishlist,
    toggle_wishlist,
)


def wishlist_view(request):
    products = with_store_prices(get_wishlist_products(request))
    for product in products:
        product.store_price = product.effective_price
    return render(request, 'wishlist/wishlist.html', {'products': products})


@require_POST
def wishlist_toggle(request, product_id: int):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    is_wished = toggle_wishlist(request, product.id)
    if is_wished:
        from orders.analytics.events import Kind, record

        record(request, Kind.WISHLIST, product=product)
        messages.success(request, _('Added "{name}" to wishlist.').format(name=product.name))
        # Gamification: award wishlist points
        if request.user.is_authenticated:
            try:
                from gamification.services import award_wishlist_points
                award_wishlist_points(request.user, product.id)
            except Exception:
                pass
    else:
        messages.info(request, _('Removed "{name}" from wishlist.').format(name=product.name))
    previous = request.META.get('HTTP_REFERER', '')
    if url_has_allowed_host_and_scheme(previous, {request.get_host()}, require_https=request.is_secure()):
        return redirect(previous)
    return redirect('wishlist')


@require_POST
def wishlist_remove(request, product_id: int):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    remove_from_wishlist(request, product.id)
    messages.info(request, _('Removed "{name}" from wishlist.').format(name=product.name))
    return redirect('wishlist')


@require_POST
def wishlist_move_to_cart(request, product_id: int):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    try:
        Cart(request).add_validated(product, quantity=1)
    except CartError as exc:
        messages.error(request, str(exc))
        return redirect('wishlist')
    remove_from_wishlist(request, product.id)
    from orders.analytics.events import Kind, record

    record(request, Kind.CART, product=product)
    messages.success(request, _('"{name}" moved to cart.').format(name=product.name))
    return redirect('cart')


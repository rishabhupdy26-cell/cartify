from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from catalog.models import Product
from cart.cart import Cart

from .utils import (
    add_to_wishlist,
    get_wishlist_products,
    remove_from_wishlist,
    toggle_wishlist,
    wishlist_count,
)


def wishlist_view(request):
    products = get_wishlist_products(request)
    return render(request, 'wishlist/wishlist.html', {'products': products})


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
    return redirect(request.META.get('HTTP_REFERER', 'wishlist'))


def wishlist_remove(request, product_id: int):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    remove_from_wishlist(request, product.id)
    messages.info(request, _('Removed "{name}" from wishlist.').format(name=product.name))
    return redirect('wishlist')


def wishlist_move_to_cart(request, product_id: int):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    # Remove from wishlist first to keep UI consistent
    remove_from_wishlist(request, product.id)

    cart = Cart(request)
    cart.add(product, quantity=1)
    from orders.analytics.events import Kind, record

    record(request, Kind.CART, product=product)
    messages.success(request, _('"{name}" moved to cart.').format(name=product.name))
    return redirect('cart')


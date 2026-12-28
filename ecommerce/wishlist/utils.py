from typing import List

from catalog.models import Product


WISHLIST_SESSION_KEY = 'wishlist'


def _ensure_session_cart_dict(request):
    wishlist = request.session.get(WISHLIST_SESSION_KEY)
    if not isinstance(wishlist, dict):
        wishlist = {}
        request.session[WISHLIST_SESSION_KEY] = wishlist
    return wishlist


def get_wishlist_product_ids(request) -> List[int]:
    wishlist = _ensure_session_cart_dict(request)
    return [int(pid) for pid in wishlist.keys()]


def toggle_wishlist(request, product_id: int) -> bool:
    """Toggle product in wishlist. Returns True if product is now wished."""
    wishlist = _ensure_session_cart_dict(request)
    pid = str(product_id)
    if pid in wishlist:
        del wishlist[pid]
        request.session.modified = True
        return False
    wishlist[pid] = 1
    request.session.modified = True
    return True


def add_to_wishlist(request, product_id: int) -> None:
    wishlist = _ensure_session_cart_dict(request)
    wishlist[str(product_id)] = 1
    request.session.modified = True


def remove_from_wishlist(request, product_id: int) -> None:
    wishlist = _ensure_session_cart_dict(request)
    wishlist.pop(str(product_id), None)
    request.session.modified = True


def get_wishlist_products(request):
    product_ids = get_wishlist_product_ids(request)
    if not product_ids:
        return Product.objects.none()
    # Keep ordering stable by newest-ish wishlist activity is not tracked;
    # returning default DB ordering is fine for now.
    return Product.objects.filter(id__in=product_ids, is_active=True).prefetch_related("images")


def wishlist_count(request) -> int:
    wishlist = _ensure_session_cart_dict(request)
    return len(wishlist)


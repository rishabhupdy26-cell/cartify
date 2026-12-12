from .utils import wishlist_count


def wishlist_count_processor(request):
    return {'wishlist_count': wishlist_count(request)}


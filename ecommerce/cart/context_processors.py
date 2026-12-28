from .cart import Cart

def cart_count(request):
    if request.path.startswith('/admin/'):
        return {}
    cart = Cart(request)
    return {'cart_count': len(cart)}

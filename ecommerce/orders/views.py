from uuid import UUID, uuid4

from django.core.signing import BadSignature, Signer
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.cache import never_cache
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import F
from django.utils.translation import gettext as _
from cart.cart import Cart
from catalog.models import Product
from payments.razorpay import configured as razorpay_configured
from order_tracking.views import tracking_context
from payments import upi
from payments.models import UPIConfiguration
from .models import Order, OrderItem
from promotions.coupons import (
    COUPON_SESSION_KEY, ZERO, CouponError, active_coupons, pricing_summary, selected_coupon,
)
from promotions.models import Coupon, CouponUsage, DailyCoupon, FlashSale
from promotions.pricing import get_effective_price, with_store_prices
from django.utils import timezone
from .forms import CheckoutForm

def _checkout_signer(request):
    return Signer(salt=f'orders.checkout.{request.session.session_key}')


def _order_destination(order):
    if order.payment_method == 'upi':
        return redirect('upi_payment', order_id=order.pk)
    if order.payment_method != 'cod' and order.status == 'pending':
        return redirect('payment', order_id=order.pk)
    return redirect('order_success', order_id=order.pk)


def customer_order(request, order_id, *, lock=False, with_tracking=False):
    orders = Order.objects.select_for_update() if lock else Order.objects
    if with_tracking:
        orders = orders.select_related('tracking__agent')
    order = get_object_or_404(orders, id=order_id)
    owned = order.user_id is not None and order.user_id == request.user.pk
    guest = order.user_id is None and (
        order.checkout_id is not None and order.pk in request.session.get('guest_checkout_orders', [])
    )
    if not (owned or guest):
        raise Http404
    return order


def checkout_view(request):
    if request.method == 'POST':
        try:
            checkout_id = UUID(_checkout_signer(request).unsign(request.POST.get('checkout_token', '')))
        except (BadSignature, ValueError):
            messages.error(request, _('Your checkout session changed. Please review your cart.'))
            return redirect('checkout')
        previous = Order.objects.filter(checkout_id=checkout_id).first()
        if previous:
            return _order_destination(previous)
        if str(checkout_id) != request.session.get('checkout_id'):
            messages.error(request, _('Your checkout session changed. Please review your cart.'))
            return redirect('checkout')
    else:
        checkout_id = UUID(request.session.get('checkout_id') or str(uuid4()))

    cart = Cart(request)
    if cart.cart:
        upi.release_expired_stock(list(cart.cart))
    if not any(cart):
        messages.warning(request, _('Your cart is empty.'))
        return redirect('cart')

    # Server-side stock / flash-sale re-validation. The cart re-prices every
    # line from the DB, but quantities may have become unavailable since the
    # item was added (sale sold out, stock reduced, product deactivated).
    problems = cart.validate_stock()
    if problems:
        for product, requested, available in problems:
            if available <= 0:
                cart.remove(product)
                messages.error(request, _(
                    '"{name}" is no longer available and was removed from your cart.'
                ).format(name=product.name))
            else:
                cart.add(product, quantity=available, override=True)
                messages.warning(request, _(
                    'Only {stock} unit(s) of "{name}" available. Quantity adjusted.'
                ).format(stock=available, name=product.name))
        return redirect('cart')
    
    initial = {}
    if request.user.is_authenticated:
        u = request.user
        initial = {
            'full_name': f'{u.first_name} {u.last_name}'.strip(),
            'email': u.email,
            'phone': u.phone,
            'address': u.address,
            'city': u.city,
            'state': u.state,
            'pincode': u.pincode,
        }
    
    if request.session.get('checkout_id') != str(checkout_id):
        request.session['checkout_id'] = str(checkout_id)
    subtotal = cart.get_total()
    coupon_error = ''
    try:
        coupon = selected_coupon(request, subtotal)
    except CouponError as exc:
        coupon = None
        coupon_error = str(exc)
        request.session.pop(COUPON_SESSION_KEY, None)
    summary = pricing_summary(subtotal, coupon)
    online_payment_available = razorpay_configured()
    upi_account = upi.configuration() if request.user.is_authenticated else None
    upi_demo = upi.demo_available(request.user)

    form = None

    def render_checkout():
        coupons = []
        if request.user.is_authenticated:
            coupons = [
                candidate for candidate in active_coupons(request.user)
                if candidate.can_use(request.user, subtotal)[0]
            ]
            coupons.extend(
                candidate for candidate in DailyCoupon.objects.filter(
                    user=request.user, expires_at__gt=timezone.now(),
                ) if candidate.is_valid
            )
        if request.method == 'GET':
            from .analytics.events import Kind, record

            record(request, Kind.CHECKOUT)
        return render(request, 'orders/checkout.html', {
            'cart': cart, 'initial': initial, 'form': form, 'available_coupons': coupons,
            'coupon_error': coupon_error, 'checkout_token': _checkout_signer(request).sign(str(checkout_id)),
            'online_payment_available': online_payment_available,
            'upi_available': bool(upi_account and summary['total_after_discount'] > ZERO),
            'upi_demo_available': upi_demo,
            **summary,
        })

    if request.method != 'POST':
        return render_checkout()

    initial = request.POST
    if coupon_error:
        return render_checkout()

    changed = cart.sync_prices()
    if changed:
        for product, old, new in changed:
            messages.warning(request, _(
                'The price of "{name}" changed from {old} to {new}. Please review your cart.'
            ).format(name=product.name, old=old, new=new))
        return redirect('cart')

    form = CheckoutForm({**request.POST.dict(), 'payment_method': request.POST.get('payment_method', 'cod')})
    if not form.is_valid() or form.cleaned_data['payment_method'] not in {'cod', 'card', 'upi', 'upi_demo'}:
        messages.error(request, _('Please check your shipping details and payment method.'))
        return render_checkout()
    method = form.cleaned_data['payment_method']
    if (method == 'upi' and not upi_account) or (method == 'upi_demo' and not upi_demo):
        messages.error(request, _('This UPI option is unavailable. Sign in and choose an available payment method.'))
        return render_checkout()
    is_upi = method in {'upi', 'upi_demo'}
    is_demo = method == 'upi_demo'
    try:
        with transaction.atomic():
            previous = Order.objects.filter(checkout_id=checkout_id).first()
            if previous:
                return _order_destination(previous)

            # Lock in a consistent order and reprice from fresh, batched promotion data.
            locked = Product.objects.select_for_update().filter(pk__in=cart.cart).order_by('pk')
            products = {p.pk: p for p in with_store_prices(locked, checkout=True)}
            line_items = []
            for item in sorted(cart, key=lambda item: item['product'].pk):
                product = products.get(item['product'].pk)
                qty = item['quantity']
                if product is None or not product.is_active:
                    messages.error(request, _('A product is no longer available. Please review your cart.'))
                    return redirect('cart')
                price = get_effective_price(product)
                if qty > min(product.stock, price.max_quantity) or price.unit_price != item['price']:
                    messages.error(request, _(
                        'Availability or pricing changed for "{name}". Please review your cart.'
                    ).format(name=product.name))
                    return redirect('cart')
                line_items.append((product, qty, price))

            subtotal_final = sum((price.unit_price * qty for _, qty, price in line_items), ZERO)
            coupon = selected_coupon(request, subtotal_final, lock=True)
            final = pricing_summary(subtotal_final, coupon)
            if is_upi and final['total_after_discount'] <= ZERO:
                messages.info(request, _('This order has no payable balance. Select Cash on Delivery to place it.'))
                return render_checkout()
            if form.cleaned_data['payment_method'] == 'card' and not online_payment_available and final['total_after_discount'] > ZERO:
                messages.error(request, _('Online payment is unavailable. Please select cash on delivery.'))
                return render_checkout()
            if request.POST.get('quote') != final['quote']:
                summary = final
                messages.warning(request, _('Your order total changed. Review the new amount before placing your order.'))
                return render_checkout()

            order = form.save(commit=False)
            order.user = request.user if request.user.is_authenticated else None
            order.checkout_id = checkout_id
            order.total_amount = final['total_after_discount']
            order.coupon_code = final['coupon_code']
            order.discount_amount = final['discount_amount']
            if is_upi:
                if not is_demo:
                    upi_account = UPIConfiguration.objects.defer('qr_image').select_for_update().filter(
                        pk=upi_account.pk, enabled=True,
                    ).first()
                    if not upi_account:
                        messages.info(request, _('UPI settings changed. Reload checkout and select an available method.'))
                        return redirect('checkout')
                order.payment_method = 'upi'
                order.payment_status = 'awaiting'
                order.payment_demo = is_demo
            if order.payment_method == 'cod' or order.total_amount == ZERO:
                order.status = 'confirmed'
            if order.total_amount == ZERO:
                order.payment_status = 'paid'
            if isinstance(coupon, DailyCoupon) and not is_demo:
                order.daily_coupon = coupon
            order.save()

            for product, qty, price in line_items:
                OrderItem.objects.create(
                    order=order, product=product, product_name=product.name,
                    price=price.unit_price, quantity=qty,
                    original_unit_price=price.original_price,
                    reserved_flash_sale=price.flash_sale if is_upi and not is_demo else None,
                )
                if is_demo:
                    continue
                Product.objects.filter(pk=product.pk).update(stock=F('stock') - qty)
                if price.flash_sale is not None:
                    FlashSale.objects.filter(pk=price.flash_sale.pk).update(sold_count=F('sold_count') + qty)

            if isinstance(coupon, Coupon) and not is_demo:
                CouponUsage.objects.create(
                    coupon=coupon, user=request.user, order=order, discount_amount=order.discount_amount,
                )
            if order.status == 'confirmed' and not order.payment_demo and not is_upi:
                from .receipts import schedule_receipt
                schedule_receipt(request, order)
            if is_upi:
                upi.begin(order, upi_account if not is_demo else None, final)
    except CouponError as exc:
        previous = Order.objects.filter(checkout_id=checkout_id).first()
        if previous:
            return _order_destination(previous)
        request.session.pop(COUPON_SESSION_KEY, None)
        coupon_error = str(exc)
        summary = pricing_summary(subtotal)
        return render_checkout()
    except IntegrityError:
        previous = Order.objects.filter(checkout_id=checkout_id).first()
        if previous:
            return _order_destination(previous)
        raise
    except OperationalError as exc:
        if 'locked' not in str(exc).lower():
            raise
        messages.warning(request, _('Checkout is busy. Please try placing your order again.'))
        return redirect('checkout')

    from .analytics.events import Kind, record

    if not is_demo:
        record(request, Kind.ORDER, order=order)
    request.session.pop(COUPON_SESSION_KEY, None)
    request.session.pop('checkout_id', None)
    if order.user_id is None:
        guest_orders = request.session.get('guest_checkout_orders', [])
        request.session['guest_checkout_orders'] = [*guest_orders, order.pk]

    saved_cart = request.session.pop('_buy_now_saved_cart', None)
    cart.clear()
    if saved_cart:
        request.session['cart'] = saved_cart

    if order.status == 'confirmed' and order.user_id is not None:
        try:
            from gamification.services import award_order_points
            award_order_points(request.user, order.id, order.total_amount)
        except Exception:
            pass
    return _order_destination(order)


@never_cache
def order_success_view(request, order_id):
    order = customer_order(request, order_id, with_tracking=True)
    if order.payment_method != 'cod' and order.payment_status != 'paid':
        return redirect('upi_payment' if order.payment_method == 'upi' else 'payment', order_id=order.pk)
    response = render(request, 'orders/order_success.html', {
        'order': order,
        'receipt_items': order.items.select_related('product').prefetch_related('product__images'),
        **(tracking_context(request, order) if order.can_track else {}),
    })
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Robots-Tag'] = 'noindex'
    return response

@login_required
def my_orders_view(request):
    orders = Order.objects.filter(user=request.user).prefetch_related("items__product__images")
    latest = next((order for order in orders if order.can_track and order.status != 'delivered'), None)
    return render(request, 'orders/my_orders.html', {'orders': orders, 'latest_shipment': latest})

@login_required
@never_cache
def order_detail_view(request, order_id):
    orders = Order.objects.select_related("tracking__agent").prefetch_related("items__product__images")
    order = get_object_or_404(orders, id=order_id, user=request.user)
    context = tracking_context(request, order) if order.can_track else {'order': order}
    response = render(request, 'orders/order_detail.html', context)
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Robots-Tag'] = 'noindex'
    return response

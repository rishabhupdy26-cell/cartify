from django.conf import settings
from django.shortcuts import render, redirect
from orders.views import customer_order
from django.db import OperationalError, transaction
from . import razorpay
from .models import Payment

def payment_view(request, order_id):
    order = customer_order(request, order_id)
    if order.payment_method == 'upi':
        return redirect('upi_payment', order_id=order.pk)
    if razorpay.configured():
        return razorpay_payment(request, order)
    return render(request, 'payments/payment.html', {'order': order, 'payment_unavailable': True})


def razorpay_payment(request, order):
    if order.status == 'cancelled' or order.payment_status == 'failed':
        return render(request, 'payments/payment.html', {'order': order, 'payment_unavailable': True})
    if order.payment_status == 'paid' or order.payment_method == 'cod':
        return redirect('order_success', order_id=order.pk)

    error = ''
    payment = Payment.objects.filter(order=order, gateway_order_id__isnull=False).first()
    if request.method == 'POST':
        try:
            if request.POST.get('action') == 'verify':
                if payment is None:
                    raise razorpay.GatewayError('Start a Razorpay payment first.')
                payment_id = razorpay.verify_payment(order, payment.gateway_order_id, request.POST)
                with transaction.atomic():
                    current = customer_order(request, order.pk, lock=True)
                    if current.payment_status == 'paid' and current.transaction_id == payment_id:
                        return redirect('order_success', order_id=current.pk)
                    if current.status != 'pending' or current.payment_status != 'pending':
                        raise razorpay.GatewayError('This order can no longer be confirmed. Contact the store for help.')
                    payment.status = 'completed'
                    payment.transaction_id = payment_id
                    payment.save(update_fields=['status', 'transaction_id', 'updated_at'])
                    _confirm_order(current, payment_id)
                    from orders.receipts import schedule_receipt
                    schedule_receipt(request, current)
                return redirect('order_success', order_id=order.pk)
            if request.POST.get('action') == 'start':
                with transaction.atomic():
                    current = customer_order(request, order.pk, lock=True)
                    if current.status != 'pending' or current.payment_status != 'pending':
                        raise razorpay.GatewayError('This order can no longer be paid.')
                    payment, _ = Payment.objects.get_or_create(order=current, defaults={
                        'user_id': current.user_id, 'amount': current.total_amount, 'payment_method': 'card',
                    })
                    if not payment.gateway_order_id:
                        payment.gateway_order_id = razorpay.create_order(current)
                        payment.save(update_fields=['gateway_order_id', 'updated_at'])
                return redirect('payment', order_id=order.pk)
            raise razorpay.GatewayError('Choose a payment action.')
        except razorpay.GatewayError as exc:
            error = str(exc)
        except OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            error = 'Checkout is busy. Please try again.'

    # A creation failure may have rolled back the in-memory Payment instance.
    payment = Payment.objects.filter(order=order, gateway_order_id__isnull=False).first()
    return render(request, 'payments/payment.html', {
        'order': order, 'razorpay_mode': True, 'payment_error': error,
        'razorpay_options': {
            'key': settings.RAZORPAY_TEST_KEY_ID,
            'order_id': payment.gateway_order_id,
            'amount': razorpay.amount_in_paise(order),
            'currency': 'INR', 'name': 'Cartify',
        } if payment else None,
        'verification_fields': {
            name: request.POST.get(name, '') for name in (
                'razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature',
            )
        } if error and request.POST.get('action') == 'verify' else None,
    })


def _confirm_order(order, payment_id):
    order.payment_status = 'paid'
    order.status = 'confirmed'
    order.transaction_id = payment_id
    order.save(update_fields=['payment_status', 'status', 'transaction_id', 'updated_at'])
    if order.user_id:
        transaction.on_commit(lambda: _award_payment_points(order.user, order))


def _award_payment_points(user, order):
    try:
        from gamification.services import award_order_points
        award_order_points(user, order.id, order.total_amount)
    except Exception:
        pass

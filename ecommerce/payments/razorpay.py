import hashlib
import hmac
import re

import requests
from django.conf import settings


class GatewayError(Exception):
    pass


def configured():
    return not settings.IS_PRODUCTION and (
        settings.RAZORPAY_TEST_KEY_ID.startswith('rzp_test_')
        and bool(settings.RAZORPAY_TEST_KEY_SECRET)
    )


def demo_enabled():
    return not settings.IS_PRODUCTION and not (
        settings.RAZORPAY_TEST_KEY_ID or settings.RAZORPAY_TEST_KEY_SECRET
    )


def amount_in_paise(order):
    return int(order.total_amount * 100)


def _request(method, resource, **kwargs):
    try:
        response = requests.request(
            method, f'https://api.razorpay.com/v1/{resource}',
            auth=(settings.RAZORPAY_TEST_KEY_ID, settings.RAZORPAY_TEST_KEY_SECRET),
            timeout=10, allow_redirects=False, **kwargs,
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError('Unexpected gateway response')
        return result
    except (requests.RequestException, ValueError) as exc:
        raise GatewayError('Razorpay is temporarily unavailable. Please try again.') from exc


def create_order(order):
    result = _request('POST', 'orders', json={
        'amount': amount_in_paise(order), 'currency': 'INR', 'receipt': order.order_number,
    })
    gateway_id = result.get('id', '')
    if not isinstance(gateway_id, str) or not re.fullmatch(r'order_[A-Za-z0-9]{1,58}', gateway_id):
        raise GatewayError('Razorpay returned an invalid order. Please try again.')
    return gateway_id


def verify_payment(order, gateway_id, fields):
    payment_id = fields.get('razorpay_payment_id', '')
    signature = fields.get('razorpay_signature', '')
    if (
        fields.get('razorpay_order_id') != gateway_id
        or not re.fullmatch(r'pay_[A-Za-z0-9]{1,60}', payment_id)
        or not re.fullmatch(r'[0-9a-f]{64}', signature)
    ):
        raise GatewayError('Invalid payment confirmation.')

    expected = hmac.new(
        settings.RAZORPAY_TEST_KEY_SECRET.encode(), f'{gateway_id}|{payment_id}'.encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise GatewayError('Invalid payment confirmation.')

    result = _request('GET', f'payments/{payment_id}')
    if (
        result.get('id') != payment_id or result.get('order_id') != gateway_id
        or result.get('amount') != amount_in_paise(order) or result.get('currency') != 'INR'
    ):
        raise GatewayError('The payment details did not match this order.')
    if result.get('status') != 'captured':
        raise GatewayError('Razorpay has not captured this payment yet. Try verifying it again.')
    return payment_id

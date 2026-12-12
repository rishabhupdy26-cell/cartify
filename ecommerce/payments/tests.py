import hashlib
import hmac
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from orders.models import Order

from .models import Payment


@override_settings(IS_PRODUCTION=False, RAZORPAY_TEST_KEY_ID='rzp_test_example', RAZORPAY_TEST_KEY_SECRET='test-secret')
class RazorpayCheckoutTests(TestCase):
    def setUp(self):
        self.customer = get_user_model().objects.create_user(username='payer', email='payer@example.com')
        self.client.force_login(self.customer)
        self.order = Order.objects.create(
            user=self.customer, full_name='Customer', email=self.customer.email,
            phone='123', address='Street', city='City', state='State', pincode='123456',
            payment_method='card', total_amount=Decimal('90.25'), discount_amount=Decimal('9.75'),
        )
        self.url = reverse('payment', args=[self.order.pk])

    def start_payment(self, gateway):
        gateway.return_value = {'id': 'order_example'}
        response = self.client.post(self.url, {'action': 'start'})
        self.assertRedirects(response, self.url)
        return Payment.objects.get(order=self.order)

    def verification(self):
        return {
            'action': 'verify', 'razorpay_order_id': 'order_example', 'razorpay_payment_id': 'pay_example',
            'razorpay_signature': hmac.new(b'test-secret', b'order_example|pay_example', hashlib.sha256).hexdigest(),
        }

    @patch('payments.razorpay._request')
    def test_starts_once_at_discounted_total(self, gateway):
        payment = self.start_payment(gateway)
        self.assertEqual(payment.amount, Decimal('90.25'))
        self.assertEqual(payment.gateway_order_id, 'order_example')
        self.assertRedirects(self.client.post(self.url, {'action': 'start'}), self.url)
        gateway.assert_called_once_with('POST', 'orders', json={
            'amount': 9025, 'currency': 'INR', 'receipt': self.order.order_number,
        })
        page = self.client.get(self.url)
        self.assertContains(page, 'rzp_test_example')
        self.assertNotContains(page, 'test-secret')
        self.assertNotContains(page, 'name="card_number"')

    @patch('payments.razorpay._request')
    def test_confirms_captured_payment_and_is_idempotent(self, gateway):
        payment = self.start_payment(gateway)
        gateway.reset_mock()
        gateway.return_value = {
            'id': 'pay_example', 'order_id': 'order_example', 'amount': 9025,
            'currency': 'INR', 'status': 'captured',
        }
        for _ in range(2):
            self.assertRedirects(self.client.post(self.url, self.verification()), reverse('order_success', args=[self.order.pk]))
        gateway.assert_called_once_with('GET', 'payments/pay_example')
        payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual((self.order.status, self.order.payment_status), ('confirmed', 'paid'))
        self.assertEqual(payment.status, 'completed')
        self.assertEqual(payment.transaction_id, 'pay_example')

    @patch('payments.razorpay._request')
    def test_rejects_signature_wrong_amount_and_uncaptured_payments(self, gateway):
        self.start_payment(gateway)
        gateway.reset_mock()
        response = self.client.post(self.url, {**self.verification(), 'razorpay_signature': '0' * 64})
        self.assertContains(response, 'Invalid payment confirmation')
        gateway.assert_not_called()
        gateway.return_value = {
            'id': 'pay_example', 'order_id': 'order_example', 'amount': 1,
            'currency': 'INR', 'status': 'captured',
        }
        self.assertContains(self.client.post(self.url, self.verification()), 'did not match')
        gateway.return_value.update(amount=9025, status='authorized')
        self.assertContains(self.client.post(self.url, self.verification()), 'has not captured')
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')

    @override_settings(IS_PRODUCTION=True)
    def test_production_rejects_sandbox_and_demo(self):
        page = self.client.post(self.url, {'card_number': '4111111111111111'})
        self.assertContains(page, 'Payment is unavailable')
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')

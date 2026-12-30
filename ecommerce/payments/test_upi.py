from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import qrcode
import zxingcpp
from PIL import Image
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalog.models import Product
from gamification.models import PointTransaction
from orders.models import Order
from promotions.models import Coupon
from shopping_assistant.capabilities import PaymentArgs, customer_payment

from . import upi
from .admin import UPIConfigurationForm
from .models import Payment, UPIConfiguration


def png(value):
    buffer = BytesIO()
    qrcode.make(value).save(buffer, format='PNG')
    return buffer.getvalue()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class UPICheckoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.customer = users.create_user(username='upi-buyer', email='upi@example.com')
        cls.outsider = users.create_user(username='upi-other', email='other@example.com')
        cls.staff = users.create_user(username='upi-staff', email='staff@example.com', is_staff=True)
        cls.admin = users.create_superuser(username='upi-reviewer', email='reviewer@example.com')
        cls.product = Product.objects.create(name='Test Desk Lamp', slug='test-lamp', description='A fixture.',
                                             price=Decimal('349.99'), stock=8)
        cls.original = png('upi://pay?pa=fixture@bank&pn=Fixture+Merchant')
        cls.account = UPIConfiguration.objects.create(recipient='Fixture Merchant', qr_image=cls.original,
                                                       qr_content_type='image/png', enabled=True)

    def setUp(self):
        self.client.force_login(self.customer)
        self.operator = Client()
        self.operator.force_login(self.admin)

    def checkout(self, method='upi', repeat=False, apply_coupon=None, client=None):
        client = client or self.client
        client.post(reverse('cart_add', args=[self.product.pk]), {'quantity': 1})
        if apply_coupon:
            self.assertEqual(client.post(reverse('apply_coupon_code_api'), {'code': apply_coupon}).status_code, 200)
        page = client.get(reverse('checkout'))
        data = {'payment_method': method, 'checkout_token': page.context['checkout_token'], 'quote': page.context['quote'],
                'full_name': 'Fixture Buyer', 'email': 'upi@example.com', 'phone': '9000000000',
                'address': 'Fixture Street', 'city': 'Delhi', 'state': 'Delhi', 'pincode': '110001', 'total_amount': '0.01'}
        response = client.post(reverse('checkout'), data)
        self.assertEqual(response.status_code, 302)
        if repeat:
            self.assertEqual(client.post(reverse('checkout'), data).url, response.url)
        return Order.objects.latest('pk')

    def proof(self, order, reference='BANK00000001', **fields):
        return self.client.post(reverse('upi_payment', args=[order.pk]), {
            'action': 'submit', 'reference': reference, **fields,
        })

    def approve(self, payment):
        return upi.review(payment.pk, self.admin, 'approve', submission_id=payment.upi_submissions.first().pk,
                          received=payment.amount, checked=True, notes='Fixture credit confirmed.')

    def test_checkout_static_qr_coupon_idempotency_and_cod(self):
        now = timezone.now()
        coupon = Coupon.objects.create(code='UPI-FIXTURE', discount_type='fixed', discount_value=Decimal('50'),
                                       start_date=now - timedelta(hours=1), expiry_date=now + timedelta(hours=1))
        order = self.checkout(repeat=True, apply_coupon=coupon.code)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual((order.status, order.payment_status, order.payment.amount), ('pending', 'awaiting', Decimal('299.99')))
        self.assertEqual(coupon.usage_count, 0)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 7)
        page = self.client.get(reverse('upi_payment', args=[order.pk]))
        self.assertContains(page, 'Fixture Merchant')
        self.assertContains(page, '299.99')
        self.assertNotContains(page, 'data-upi-app')
        self.assertNotContains(page, 'data-tracking-url')
        self.assertNotContains(page, 'data-review-url')
        qr = self.client.get(reverse('upi_qr', args=[order.pk]))
        self.assertEqual(qr.content, self.original)
        self.assertIn('no-store', qr['Cache-Control'])
        self.assertEqual(self.client.get(reverse('upi_receipt', args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('track_order', args=[order.pk])).status_code, 404)
        self.proof(order)
        self.approve(order.payment)
        self.assertEqual(coupon.usage_count, 1)

        self.account.enabled = False
        self.account.save(update_fields=['enabled'])
        cod = self.checkout(method='cod')
        self.assertEqual((cod.payment_method, cod.status), ('cod', 'confirmed'))
        self.assertContains(self.client.get(reverse('payment_history')), 'Cash on Delivery')

    def test_verified_vpa_controls_amount_link_and_configuration(self):
        data = {'recipient': self.account.recipient, 'minutes': 15, 'enabled': True,
                'verified_vpa': 'wrong@bank', 'confirm_destination': True}
        self.assertIn('verified_vpa', UPIConfigurationForm(data, instance=self.account).errors)
        data.update(verified_vpa='fixture@bank', confirm_destination=False)
        self.assertIn('confirm_destination', UPIConfigurationForm(data, instance=self.account).errors)
        data['confirm_destination'] = True
        saved = UPIConfigurationForm(data, instance=self.account).save()
        self.assertEqual(bytes(saved.qr_image), self.original)
        order = self.checkout()
        page = self.client.get(reverse('upi_payment', args=[order.pk]))
        self.assertContains(page, 'href="upi://pay?')
        self.assertContains(page, 'Pay via UPI App')
        response = self.client.get(reverse('upi_qr', args=[order.pk]))
        codes = zxingcpp.read_barcodes(Image.open(BytesIO(response.content)).convert('RGB'))
        self.assertEqual(len(codes), 1)
        uri = urlsplit(codes[0].text)
        self.assertEqual((uri.scheme, uri.netloc), ('upi', 'pay'))
        values = parse_qs(uri.query)
        self.assertEqual((values['am'], values['tr'], values['cu']), (['349.99'], [order.order_number], ['INR']))
        self.assertFalse(UPIConfigurationForm({**data, 'recipient': 'Changed'}, instance=saved).is_valid())

    def test_review_reject_request_clarification_approve_once_and_refund(self):
        order = self.checkout()
        payment = order.payment
        invalid = self.proof(order, 'abc')
        self.assertContains(invalid, '8–35')
        self.assertEqual(self.proof(order).status_code, 302)
        self.assertEqual(self.proof(order, 'bank00000001').status_code, 302)
        self.assertEqual(payment.upi_submissions.count(), 1)
        state = reverse('upi_review_state', args=[order.pk])
        waiting = self.client.get(reverse('upi_payment', args=[order.pk]))
        self.assertContains(waiting, state)
        self.assertNotContains(waiting, 'data-tracking-url')
        self.assertEqual(self.client.get(state).json(), {'reviewing': True})
        self.assertEqual(self.operator.get(state).status_code, 404)
        self.assertEqual(PointTransaction.objects.filter(user=self.customer, category='order').count(), 0)
        review = reverse('upi_admin_review', args=[payment.pk])
        response = self.operator.post(review, {'action': 'information', 'notes': 'Internal audit only.',
                                               'customer_message': 'Check the last four digits of your reference.'})
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse('upi_payment', args=[order.pk]))
        self.assertContains(page, 'Check the last four digits')
        self.assertNotContains(page, 'Internal audit only')
        upi.review(payment.pk, self.admin, 'reject', notes='First transfer not found.')
        self.assertEqual(Payment.objects.get(pk=payment.pk).status, 'rejected')
        self.proof(order, 'BANK00000002')
        submission = payment.upi_submissions.first()
        options = {'action': 'approve', 'submission': submission.pk, 'received': '349.98',
                   'checked': 'on', 'notes': 'Matched actual transfer.'}
        self.assertContains(self.operator.post(review, options), 'exact amount')
        self.assertEqual(Order.objects.get(pk=order.pk).status, 'pending')
        with patch.dict('os.environ', {'CARTIFY_UPI_EMAIL': 'true'}), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.operator.post(review, {**options, 'received': '349.99'}).status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn(submission.reference, mail.outbox[0].body)
        order.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual((order.status, order.payment_status, payment.verified_by), ('confirmed', 'paid', self.admin))
        self.assertEqual(self.client.get(state).json(), {'reviewing': False})
        confirmed = self.client.get(reverse('upi_payment', args=[order.pk]))
        self.assertContains(confirmed, 'Order progress')
        self.assertContains(confirmed, 'data-tracking-url')
        self.assertContains(confirmed, 'Download receipt')
        self.assertNotContains(confirmed, 'data-review-url')
        self.assertEqual(PointTransaction.objects.filter(user=self.customer, category='order').count(), 1)
        with self.assertRaises(ValidationError):
            self.approve(payment)
        receipt = self.client.get(reverse('upi_receipt', args=[order.pk]))
        self.assertTrue(receipt.content.startswith(b'%PDF'))
        self.assertEqual(receipt.content, bytes(payment.receipt_pdf))
        self.assertEqual(self.client.post(reverse('upi_payment', args=[order.pk]), {'action': 'refund'}).status_code, 302)
        upi.review(payment.pk, self.admin, 'refund', received=payment.amount, checked=True,
                   notes='Refund verified in bank.', refund_reference='RETURN123456')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'refunded')
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 8)
        self.assertContains(self.client.get(reverse('payment_history'), {'status': 'refunded'}), 'Receipt')

    def test_private_uploads_csrf_and_reviewer_permissions(self):
        order = self.checkout()
        payment = order.payment
        malformed = SimpleUploadedFile('screenshot.png', b'not an image', content_type='image/png')
        self.assertContains(self.proof(order, screenshot=malformed), 'valid PNG or JPEG')
        upload = SimpleUploadedFile('screenshot.png', png('fixture screenshot'), content_type='image/png')
        self.assertEqual(self.proof(order, screenshot=upload).status_code, 302)
        submission = payment.upi_submissions.get()
        evidence = reverse('upi_admin_evidence', args=[submission.pk])
        screenshot = self.operator.get(evidence)
        self.assertEqual(screenshot['Content-Type'], 'image/jpeg')
        self.assertTrue(screenshot.content.startswith(b'\xff\xd8'))
        self.assertContains(self.operator.get(reverse('upi_admin')), submission.reference)
        self.assertContains(self.operator.get(reverse('upi_admin_review', args=[payment.pk])), 'Download private screenshot')
        self.assertEqual(self.client.get(evidence).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(evidence).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('upi_payment', args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('upi_qr', args=[order.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('payment_history')), order.order_number)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.customer)
        self.assertEqual(strict.post(reverse('upi_payment', args=[order.pk]), {'action': 'cancel'}).status_code, 403)

    def test_expiry_releases_once_and_late_partial_credit_is_logged(self):
        order = self.checkout()
        payment = order.payment
        Payment.objects.filter(pk=payment.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.client.post(reverse('cart_add', args=[self.product.pk]), {'quantity': 1})
        self.assertEqual(Payment.objects.get(pk=payment.pk).status, 'expired')
        for _ in range(2):
            call_command('expire_upi', stdout=StringIO())
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 8)
        self.assertContains(self.client.get(reverse('upi_payment', args=[order.pk])), 'Retry from cart')
        self.assertEqual(self.proof(order, 'LATE00000001').status_code, 302)
        submission = payment.upi_submissions.get()
        self.assertTrue(submission.late)
        with self.assertRaises(ValidationError):
            self.approve(payment)
        upi.review(payment.pk, self.admin, 'reconcile', submission_id=submission.pk, received=Decimal('100'),
                   checked=True, notes='Late partial transfer verified.')
        order.refresh_from_db()
        self.assertEqual((order.status, order.payment_status), ('cancelled', 'refund_pending'))
        self.assertEqual(self.client.get(reverse('upi_receipt', args=[order.pk])).status_code, 404)

    def test_duplicate_reference_cannot_verify_twice(self):
        first = self.checkout()
        second = self.checkout()
        self.proof(first)
        self.proof(second, 'bank00000001')
        self.assertTrue(second.payment.audit.filter(action='duplicate_reference').exists())
        self.approve(first.payment)
        with self.assertRaisesMessage(ValidationError, 'already verified'):
            self.approve(second.payment)
        self.assertEqual(Payment.objects.filter(verified_reference='BANK00000001').count(), 1)

    def test_demo_isolated_and_analytics_exports_and_private_chat(self):
        live = self.checkout()
        self.proof(live)
        self.approve(live.payment)
        self.client.force_login(self.admin)
        with patch.dict('os.environ', {'CARTIFY_UPI_DEMO': 'true'}):
            demo = self.checkout(method='upi_demo')
        self.assertTrue(demo.payment_demo)
        self.assertEqual(self.client.get(reverse('track_order', args=[demo.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse('upi_payment', args=[demo.pk])), 'Demo Mode')
        self.proof(demo, 'DEMO00000001')
        self.approve(demo.payment)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 7)
        self.assertFalse(PointTransaction.objects.filter(user=self.admin, category='order').exists())

        args = PaymentArgs(order_number=live.order_number)
        turn = SimpleNamespace(request=SimpleNamespace(user=self.outsider))
        customer_payment(turn, args)
        self.assertTrue(turn.private)
        self.assertIn('No matching', turn.local_answer)
        turn.request.user = self.customer
        customer_payment(turn, args)
        self.assertIn('completed', turn.local_answer)
        self.assertEqual(turn.panel['url'], reverse('upi_payment', args=[live.pk]))
        for kind, content_type in [('csv', 'text/csv'), ('pdf', 'application/pdf'),
                                   ('xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')]:
            response = self.operator.get(reverse('business_analytics:download', args=[kind]), {'kind': 'payments'})
            self.assertEqual(response.status_code, 200)
            self.assertIn(content_type, response['Content-Type'])
            if kind == 'csv':
                self.assertIn(b'349.99', response.content)
                self.assertIn(b'Payments summary', response.content)
                self.assertNotIn(b'699.98', response.content)

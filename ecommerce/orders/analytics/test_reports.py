from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from catalog.models import Category, Product
from order_tracking.models import OrderTracking
from orders.analytics_models import AnalyticsDelivery, AnalyticsEvent
from orders.models import Order, OrderItem

from .exports import safe_cell
from .filters import Selection
from .insights import answer_question, evidence_for
from .metrics import ledger
from .reports import event_metrics, make_reports


class BusinessAnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.staff = users.objects.create_user(username='analytics', email='reports@example.test', is_staff=True)
        cls.staff.user_permissions.add(Permission.objects.get(codename='view_business_analytics'))
        cls.other = users.objects.create_user(username='ordinary-staff', email='other@example.test', is_staff=True)
        cls.buyer = users.objects.create_user(username='buyer', email='private@example.test')
        cls.category = Category.objects.create(name='Books')
        cls.book = Product.objects.create(name='Sample book', price=Decimal('100'), stock=3, category=cls.category)
        cls.other_item = Product.objects.create(name='Second product', price=Decimal('100'), stock=0)
        cls.today = timezone.localdate()
        cls.selection = Selection(cls.today, cls.today)

    def setUp(self):
        cache.clear()

    def order(self, status='delivered', method='cod', payment='pending', amount='180',
              discount='20', days_ago=0, product=True):
        row = Order.objects.create(user=self.buyer, status=status, payment_method=method, payment_status=payment,
                                   total_amount=Decimal(amount), discount_amount=Decimal(discount),
                                   coupon_code='SAMPLE', full_name='Private name', email=self.buyer.email,
                                   phone='1234567890', address='Private Street', city='Town', state='UP', pincode='111111')
        when = timezone.make_aware(datetime.combine(self.today - timedelta(days=days_ago), datetime.min.time())) + timedelta(hours=2)
        Order.objects.filter(pk=row.pk).update(created_at=when)
        if product:
            OrderItem.objects.create(order=row, product=self.book, product_name=self.book.name, price=Decimal('100'), quantity=2)
        row.refresh_from_db()
        return row

    def test_revenue_excludes_undelivered_and_failed_online_payments(self):
        self.order()
        self.order(status='cancelled', amount='500', discount='0')
        self.order(status='shipped')
        self.order(method='card', payment='failed')
        self.order(method='card', payment='paid')
        facts = ledger(self.selection)
        self.assertEqual(facts.revenue, Decimal('360.00'))
        self.assertEqual(facts.units, 4)
        self.assertEqual(facts.cancelled_value, Decimal('500.00'))
        self.assertEqual(facts.pending_value, Decimal('180.00'))
        self.assertEqual(facts.coupon_discount, Decimal('40.00'))
        self.assertEqual(facts.shipping, Decimal('0.00'))
        self.assertEqual(len(facts.orders), 5)
        self.assertEqual(facts.coupons['SAMPLE'], [2, Decimal('40.00'), Decimal('360.00')])

    def test_category_filters_prorate_orders_and_compare_equal_period(self):
        order = self.order(amount='298.00', discount='12.00')
        OrderItem.objects.create(order=order, product=self.other_item, product_name=self.other_item.name,
                                 price=Decimal('100'), quantity=1)
        self.order(amount='180.00', days_ago=1)
        scoped = Selection(self.today, self.today, category=self.category.pk)
        current = ledger(scoped)
        self.assertEqual(current.revenue, Decimal('198.67'))
        self.assertEqual(current.products[self.book.pk].revenue, Decimal('192.00'))
        self.assertEqual(current.shipping, Decimal('6.67'))
        self.assertEqual(current.coupon_discount, Decimal('8.00'))
        self.assertEqual(ledger(scoped.previous).revenue, Decimal('180.00'))

    def test_admin_permissions_validation_refresh_and_ai_privacy(self):
        self.order()
        page = reverse('business_analytics:overview')
        data = reverse('business_analytics:data')
        self.assertEqual(self.client.get(page).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(page).status_code, 403)
        self.assertEqual(self.client.get(reverse('business_analytics:download', args=['csv'])).status_code, 403)
        self.assertEqual(self.client.post(reverse('business_analytics:insights'), {'question': 'What are the sales?'}).status_code, 403)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(page, {'period':'today'}), '₹180.00')
        self.assertContains(self.client.get(reverse('admin:index')), page)
        self.assertEqual(self.client.get(page, {'period': 'custom', 'start': '9999-01-01'}).status_code, 400)
        self.assertEqual(self.client.get(page, {'period': 'month', 'grain': 'hour'}).status_code,
                         200 if self.today.day <= 7 else 400)
        self.assertIn('html', self.client.get(data, {'period':'today','force':'1'}).json())
        report = make_reports(self.selection)
        evidence = repr(evidence_for(report))
        self.assertNotIn(self.buyer.email, evidence)
        self.assertNotIn('Private Street', evidence)
        self.assertNotIn(f'Customer {self.buyer.pk}', evidence)
        self.assertNotIn('SAMPLE', evidence)
        request = Client(enforce_csrf_checks=True)
        request.force_login(self.staff)
        self.assertEqual(request.post(reverse('business_analytics:insights'),
                                      {'question': 'What are the sales?'}).status_code, 403)
        with patch('orders.analytics.views.answer_question', return_value='Review stock for the bestselling product.'):
            reply = self.client.post(reverse('business_analytics:insights') + '?period=today',
                                     {'question': 'What are the sales?'})
        self.assertEqual(reply.status_code, 200)
        self.assertIn('Review stock', reply.json()['answer'])

    def test_public_tracking_respects_privacy_and_collects_successes(self):
        self.client.get(reverse('product_detail', args=[self.book.slug]), HTTP_DNT='1')
        self.assertFalse(AnalyticsEvent.objects.exists())
        self.client.get(reverse('product_detail', args=[self.book.slug]),
                        HTTP_REFERER='http://testserver/products/')
        self.client.get(reverse('product_list'), {'q':'nothing here'})
        self.client.get(reverse('product_list'), {'q': 'private@example.test'})
        self.client.post(reverse('cart_add', args=[self.book.pk]), {'quantity': 1})
        self.client.get(reverse('checkout'))
        self.assertSetEqual(set(AnalyticsEvent.objects.values_list('kind', flat=True)),
                            {'view', 'click', 'search', 'cart', 'checkout'})
        self.assertEqual(AnalyticsEvent.objects.get(kind='search').term, 'nothing here')
        result = event_metrics(self.selection, {self.book.pk})
        self.assertEqual([value for _, value in result['funnel']], [1, 1, 1, 0, 0])

    def test_delivery_timestamp_records_only_a_transition(self):
        legacy = self.order()
        with self.captureOnCommitCallbacks(execute=True):
            legacy.notes = 'Legacy edit'
            legacy.save(update_fields=['notes'])
        self.assertFalse(AnalyticsEvent.objects.exists())
        pending = self.order(status='shipped')
        # A fixed 02:00 fixture is still in the future during early-morning runs.
        pending.created_at = min(pending.created_at, timezone.now())
        pending.save(update_fields=['created_at'])
        token = uuid4()
        AnalyticsEvent.objects.create(kind='order', dedupe='order', session_token=token, order=pending)
        with self.captureOnCommitCallbacks(execute=True):
            pending.status = 'delivered'
            pending.save(update_fields=['status'])
            pending.save()
        event = AnalyticsEvent.objects.get(kind='complete')
        self.assertEqual(event.session_token, token)
        self.assertEqual(event.order_id, pending.pk)
        OrderTracking.objects.create(order=pending, estimated_delivery_time=timezone.now() + timedelta(days=1))
        report = make_reports(self.selection)
        results = dict(report['sections']['orders']['tables'][0]['rows'])
        self.assertEqual(results['Deliveries with recorded completion time'], 1)

    def test_exports_apply_filters_and_neutralize_formulas(self):
        malicious = Product.objects.create(name='=SUM(1,2)', slug='spreadsheet-input', price='100')
        row = self.order()
        OrderItem.objects.create(order=row, product=malicious, product_name=malicious.name, price=Decimal(0), quantity=1)
        self.client.force_login(self.staff)
        for file_format in ('pdf', 'xlsx', 'csv'):
            url = reverse('business_analytics:download', args=[file_format])
            export = self.client.get(url, {'kind': 'products', 'period': 'today', 'product': malicious.pk})
            self.assertEqual(export.status_code, 200)
            self.assertIn('attachment;', export['Content-Disposition'])
            if file_format == 'csv':
                self.assertIn("'=SUM(1,2)", export.content.decode('utf-8-sig'))
                self.assertNotIn('Sample book', export.content.decode('utf-8-sig'))
            elif file_format == 'xlsx':
                book = load_workbook(BytesIO(export.content))
                cell = book['Product performance']['A2']
                self.assertEqual(cell.data_type, 's')
                self.assertEqual(cell.value, "'=SUM(1,2)")
                self.assertIsNotNone(book['Product performance'].auto_filter.ref)
            else:
                self.assertTrue(export.content.startswith(b'%PDF-'))
        self.assertEqual(safe_cell('\ufeff＝1+2'), "'\ufeff＝1+2")

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_scheduled_reports_are_only_sent_once_to_authorised_staff(self):
        for _ in range(2):
            call_command('analytics_report', '--send', '--recipient', self.staff.email,
                         '--output', 'csv', stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(AnalyticsDelivery.objects.count(), 1)
        self.assertEqual(mail.outbox[0].to, [self.staff.email])

    def test_sales_prediction_without_provider_has_no_numbers(self):
        result = make_reports(self.selection)['sections']['forecast']
        self.assertIn('no configured provider', result['note'])
        self.assertEqual(result['charts'], [])

    @override_settings(GEMINI_API_KEY='fixture-only')
    def test_gemini_retries_unverified_figures_and_accepts_a_verified_product_name(self):
        Product.objects.create(name='Kettle 2L', slug='kettle-2l', price='100', stock=1)
        client = MagicMock()
        generate = client.__enter__.return_value.models.generate_content
        generate.side_effect = [
            SimpleNamespace(text='This store made ₹900,000.'),
            SimpleNamespace(text='Check Kettle 2L for restock priorities.'),
        ]
        with patch('orders.analytics.insights.open_client', return_value=client), patch(
                'orders.analytics.insights.allow_gemini', return_value=True):
            answer = answer_question(make_reports(self.selection), 'Which product needs a restock review?')
        self.assertEqual(answer, 'Check Kettle 2L for restock priorities.')
        self.assertEqual(generate.call_count, 2)

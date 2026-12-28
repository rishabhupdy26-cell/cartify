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
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from catalog.models import Category, Product
from order_tracking.models import OrderTracking
from orders.analytics_models import AnalyticsDelivery, AnalyticsEvent
from orders.models import Order, OrderItem

from .exports import safe_cell
from .filters import Selection
from .forecast import forecast_report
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

    def test_empty_dashboard_does_not_rank_unsold_inventory(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('business_analytics:overview'))
        self.assertContains(page, 'No orders match these dates')
        self.assertContains(page, '<option value="" selected>Automatic</option>', html=True)
        self.assertNotContains(page, 'Top products by units sold')
        self.assertEqual(page.context['charts'], [])
        self.assertEqual(page.context['summary']['low'], 1)
        self.assertEqual(page.context['summary']['out'], 1)
        data = make_reports(self.selection)
        self.assertEqual(data['sections']['products']['tables'][1]['rows'], [])
        self.assertIsNone(next(m['value'] for m in data['metrics'] if m['label'] == 'Average Order Value'))

    def test_staff_gate_in_addition_to_permission_and_filtered_export(self):
        self.buyer.user_permissions.add(Permission.objects.get(codename='view_business_analytics'))
        self.client.force_login(self.buyer)
        download = reverse('business_analytics:download', args=['csv'])
        for url in (reverse('business_analytics:overview'), reverse('business_analytics:data'), download):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.staff)
        self.order(days_ago=1)
        self.order(method='card', payment='paid')
        self.order(status='shipped')
        self.order()
        filters = {'period': 'custom', 'start': self.today.isoformat(), 'end': self.today.isoformat(),
                   'method': 'cod', 'status': 'delivered', 'category': self.category.pk}
        response = self.client.get(reverse('business_analytics:overview'), filters)
        self.assertEqual([m['value'] for m in response.context['primary_metrics']], [180, 2, 1, 180])
        self.assertIn('method=cod', response.context['export_url'])
        csv = self.client.get(download, {**filters, 'kind': 'sales'}).content.decode('utf-8-sig')
        self.assertIn(',1,2,180.00,0', csv)
        self.assertEqual(self.client.get(download, {**filters, 'start': 'invalid'}).status_code, 400)

    def test_item_refunds_buyers_guests_statuses_and_category_totals(self):
        from orders.aftercare import ReturnRequest, RefundTransaction
        first = self.order()
        self.order()
        guest = self.order()
        staff = self.order()
        demo = self.order()
        self.order(status='cancelled')
        Order.objects.filter(pk=guest.pk).update(user=None)
        Order.objects.filter(pk=staff.pk).update(user=self.staff)
        Order.objects.filter(pk=demo.pk).update(payment_demo=True)
        case = ReturnRequest.objects.create(item=first.items.get(), customer=self.buyer, quantity=1, estimate=90,
                                            pickup=self.today, kind='return', reason='damage')
        RefundTransaction.objects.create(request=case, amount=90, status='completed', verified=timezone.now(),
                                         reference='TESTONLY', verifier=self.staff)
        report = make_reports(self.selection)
        sections = report['sections']
        revenue = {r[0]: r[1] for r in sections['revenue']['tables'][0]['rows']}
        self.assertEqual(revenue['Eligible revenue before item refunds'], 720)
        self.assertEqual(revenue['Verified item refunds'], 90)
        self.assertEqual(revenue['Net revenue after refunds'], 630)
        self.assertEqual(sections['categories']['tables'][0]['rows'][0][2:4], (8, 630))
        self.assertEqual(sections['products']['tables'][0]['rows'][0][1:3], (8, 630))
        buyers = dict(sections['customers']['tables'][0]['rows'])
        self.assertEqual(buyers['Guest purchases without an account'], 1)
        self.assertEqual(buyers['Active purchasing customers'], 1)
        self.assertEqual(buyers['Average spend per active customer'], 270)
        statuses = dict(sections['orders']['tables'][1]['rows'])
        self.assertEqual((statuses['Delivered'], statuses['Cancelled']), (4, 1))
        self.client.force_login(self.staff)
        home = self.client.get(reverse('admin:index'))
        self.assertEqual(home.context['kpi_total_revenue'], 630)
        self.assertEqual(home.context['chart_revenue_data'][-1], 630)

    def test_deleted_product_stays_in_unfiltered_performance_totals(self):
        self.order()
        self.book.delete()
        report = make_reports(self.selection)
        rows = report['sections']['categories']['tables'][0]['rows']
        self.assertEqual(sum(row[3] for row in rows), 180)
        self.assertEqual(rows[-1][:4], ('Archived products', 0, 2, 180))
        self.assertEqual(ledger(Selection(self.today, self.today, category=self.category.pk)).revenue, 0)

    def test_report_queries_do_not_grow_per_order_or_product(self):
        self.order()
        with CaptureQueriesContext(connection) as initial:
            make_reports(self.selection)
        for i in range(15):
            product = Product.objects.create(name=f'Book {i}', category=self.category, price='100')
            OrderItem.objects.create(product=product, order=self.order(product=False),
                                     product_name=product.name, quantity=2, price='100')
        with self.assertNumQueries(len(initial)):
            make_reports(self.selection)
        self.client.force_login(self.staff)
        page = reverse('business_analytics:overview')
        self.client.get(page)
        with CaptureQueriesContext(connection) as cached:
            self.client.get(page)
        self.assertLess(len(cached), 14)

    @patch.dict('os.environ', CARTIFY_SALES_FORECAST_PROVIDER='')
    def test_local_forecast_backtest_has_no_future_leakage(self):
        for day in range(1, 43):
            self.order(days_ago=day)
        selection = Selection(self.today - timedelta(days=42), self.today, grain='week')
        series = make_reports(selection)['sections']['forecast']
        rows = series['tables'][1]['rows']
        self.assertEqual(len(rows), 21)
        self.assertEqual(rows[-7][:3], (self.today.isoformat(), None, 2))
        self.assertEqual(rows[0][1:3], (2, 2))
        self.assertEqual(dict(series['tables'][0]['rows'])['Validation MAE (units)'], 0)
        history = ledger(selection).daily_units
        history[self.today - timedelta(days=14)] = 30
        changed = forecast_report(selection, history)
        self.assertEqual(changed['tables'][1]['rows'][0][1:3], (30, 2))
        self.assertGreater(changed['tables'][0]['rows'][-1][1], 0)
        self.assertEqual(forecast_report(selection, {self.today: 42})['charts'], [])
        historical = Selection(self.today - timedelta(days=43), self.today - timedelta(days=2))
        history[historical.first] = 1
        past = forecast_report(historical, history)
        self.assertEqual(len(past['tables'][1]['rows']), 14)
        self.assertEqual(past['tables'][1]['rows'][-1][0], historical.last.isoformat())

    @patch.dict('os.environ', CARTIFY_SALES_FORECAST_PROVIDER='test.provider')
    @patch('orders.analytics.forecast.import_string')
    def test_provider_precedence_validation_and_zero_actuals(self, load):
        row = dict(date=self.today, actual=0, prediction=3, low=1, high=4)
        source = dict(model_name='Test provider', mae=3, validation_periods=1, points=[row])
        load.return_value.return_value = source
        result = forecast_report(self.selection, {})
        self.assertEqual(result['charts'][0]['series'][1]['values'], [3])
        self.assertIsNone(result['tables'][0]['rows'][-1][1])
        source['points'].append(row)
        self.assertEqual(forecast_report(self.selection, {})['charts'], [])
        load.return_value.side_effect = TimeoutError
        self.assertEqual(forecast_report(self.selection, {})['charts'], [])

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

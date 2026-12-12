import json
import os
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalog.models import Product
from promotions.marketplace_models import ExternalPriceHistory, ExternalProduct, PriceAlert, PriceAlertNotice, PriceSyncLog, ProductMatch, ShoppingPlatform
from shopping_assistant.capabilities import compare_external_prices
from shopping_assistant.shop import ProductArgs, ShoppingTurn

from .alerts import process_alerts
from .forecast import estimate
from .matching import evaluate, identity
from .providers import FeedError, fetch_payload, parse_quote, public_feed_url
from .service import collect_offers, history_data, rank_offers
from .sync import seed_demo, store_observation, sync_enabled


class PriceComparisonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.product = Product.objects.create(name='Acme AX4 8GB 128GB Black', slug='acme-ax4', brand='Acme',
                                             description='Smartphone', price=Decimal('10000'), stock=5,
                                             comparison_attributes={'model': 'AX4', 'warranty': '1 year'})
        cls.platform = ShoppingPlatform.objects.create(name='Amazon India', slug='amazon-india', mark='a',
                                                       enabled=True)
        cls.owner = get_user_model().objects.create_user(username='market-owner', email='owner@example.com', password='owner-test')
        cls.other = get_user_model().objects.create_user(username='market-other', password='other-test')

    def row(self, **overrides):
        return {'external_id': 'AX4-128', 'title': self.product.name, 'cartify_slug': self.product.slug,
                'currency': 'INR', 'price': '9500', 'original_price': '11000', 'shipping': '70', 'rating': '4.4',
                'url': 'https://www.amazon.in/dp/ABC123', 'attributes': {
                    'model': 'AX4', 'brand': 'Acme', 'condition': 'new', 'warranty': '12 months',
                }, 'availability': 'in_stock', 'stock': 3, 'observed_at': timezone.now().isoformat(), **overrides}

    def store(self, **overrides):
        quote, payload = parse_quote(self.platform.slug, self.row(**overrides))
        return store_observation(self.platform, 'live', quote.external_id, payload, quote.cartify_slug)

    def test_strong_match_and_title_only_variant_rejection(self):
        listing = self.store()
        match = listing.matches.get()
        self.assertEqual(match.status, ProductMatch.Status.APPROVED)
        self.assertGreaterEqual(match.confidence, 91)
        wrong_listing = self.store(external_id='AX4-256', title='Acme AX4 8GB 256GB Black')
        self.assertEqual(wrong_listing.matches.get().status, ProductMatch.Status.REJECTED)
        self.assertIn('storage', wrong_listing.matches.get().evidence['conflicts'])
        external = identity('Acme AX4 8GB 128GB Black', {'model': 'AX4', 'brand': 'Acme', 'condition': 'refurbished'})
        self.assertEqual(evaluate(self.product, listing.title, external)[0], ProductMatch.Status.REJECTED)

    def test_uncertain_match_requires_admin_review_and_hard_conflict_blocks_approval(self):
        unknown = self.store(external_id='unknown-warranty',
                             attributes={'model': 'AX4', 'brand': 'Acme', 'condition': 'new'})
        wrong = self.store(external_id='wrong', title='Acme AX4 8GB 128GB Blue')
        self.assertEqual(unknown.matches.get().status, ProductMatch.Status.REVIEW)
        staff = get_user_model().objects.create_superuser('market-admin', 'admin@example.com', 'admin-test')
        self.client.force_login(staff)
        response = self.client.post(reverse('admin:promotions_productmatch_changelist'), {
            'action': 'approve', '_selected_action': [unknown.matches.get().pk, wrong.matches.get().pk],
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(unknown.matches.get().status, ProductMatch.Status.APPROVED)
        self.assertEqual(wrong.matches.get().status, ProductMatch.Status.REJECTED)
        self.assertEqual(unknown.matches.get().reviewed_by, staff)

    def test_best_deal_uses_shipping_and_excludes_stale_prices(self):
        self.store()
        self.store(external_id='unknown-shipping', shipping=None, price='9000')
        self.store(external_id='stale', price='8000', observed_at=(timezone.now() - timedelta(days=2)).isoformat())
        offers = collect_offers(self.product)
        metrics = rank_offers(offers)
        self.assertEqual(metrics['lowest'], Decimal('9000'))
        self.assertEqual(metrics['best'].platform, 'Amazon India')
        self.assertEqual(metrics['best'].total, Decimal('9570'))
        self.assertEqual(metrics['savings'], Decimal('430'))
        self.assertEqual(metrics['average'], Decimal('9500'))
        self.assertIn('Limited Stock', metrics['best'].badges)
        stale = next(offer for offer in offers if offer.stale)
        self.assertEqual(stale.badges, [])

    def test_same_day_snapshot_and_variant_history_isolation(self):
        now = timezone.now() - timedelta(minutes=4)
        listing = self.store(observed_at=now.isoformat())
        self.store(price='9400', observed_at=(now + timedelta(minutes=1)).isoformat())
        self.store(price='9200', observed_at=(now - timedelta(seconds=1)).isoformat())
        listing.refresh_from_db()
        self.assertEqual(listing.price, Decimal('9400'))
        self.assertEqual(ExternalPriceHistory.objects.filter(listing=listing).count(), 1)
        self.store(price='9100', observed_at=(now + timedelta(minutes=2)).isoformat(),
                   title='Acme AX4 8GB 256GB Black')
        self.assertEqual(ExternalPriceHistory.objects.filter(listing=listing).count(), 2)
        self.assertEqual(len(collect_offers(self.product)), 1)

    def test_history_periods_and_cartify_reuse(self):
        self.store(observed_at=(timezone.now() - timedelta(days=10)).isoformat(), price='9700')
        self.store()
        offers = collect_offers(self.product)
        histories = history_data(self.product, offers, 90, 'weekly')['series']
        self.assertEqual(len(histories), 2)
        external = next(row for row in histories if row['key'] != 'cartify')
        self.assertEqual(external['lowest'], Decimal('9500'))
        self.assertEqual(external['change'], Decimal('-200'))
        self.assertIn('Price Dropped', next(row for row in offers if row.listing).badges)

    @override_settings(MARKET_ENABLE_DEMO=True, MARKET_ENABLE_FORECAST=True)
    def test_demo_never_enters_live_page_chat_or_alerts(self):
        seed_demo(self.product)
        page = reverse('market_compare', args=[self.product.slug])
        self.assertContains(self.client.get(page), 'no fresh, approved external offers')
        demo = self.client.get(page, {'mode': 'demo'})
        self.assertContains(demo, 'Demonstration data')
        self.assertContains(demo, 'Sample forecasts')
        self.assertNotContains(demo, 'Visit Store')
        self.assertEqual(self.client.post(reverse('market_analysis', args=[self.product.slug]) + '?mode=demo').status_code, 400)
        turn = ShoppingTurn(request=None, text='Compare with Amazon', context_id=self.product.pk)
        compare_external_prices(turn, ProductArgs())
        self.assertEqual([row['store'] for row in turn.panel['offers']], ['Cartify'])
        PriceAlert.objects.create(user=self.owner, product=self.product, target='99999', platform_slugs=['amazon-india'])
        self.assertEqual(process_alerts(), 0)

    def test_forecast_chronological_per_horizon(self):
        start = timezone.localdate() - timedelta(days=100)
        samples = {start + timedelta(days=index): Decimal(12000 - index * 15) for index in range(96)}
        prediction = estimate(samples)
        self.assertEqual(set(prediction['steps']), {7, 30})
        for step in prediction['steps'].values():
            self.assertGreaterEqual(step['folds'], 5)
            self.assertLessEqual(step['mae'], step['baseline_mae'])
            self.assertLess(step['low'], step['price'])
            self.assertGreater(step['high'], step['price'])
        self.assertEqual(prediction['recommendation'], 'Wait')
        self.assertIsNone(estimate(dict(list(samples.items())[:29])))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', MARKET_ALERT_EMAIL_ENABLED=True)
    def test_alert_authentication_ownership_channels_and_deduplication(self):
        page = reverse('market_alert_edit', args=[self.product.slug])
        self.assertRedirects(self.client.get(page), f"/users/login/?next={page}", fetch_redirect_response=False)
        self.client.force_login(self.owner)
        response = self.client.post(page, {
            'target': '9600', 'platform_slugs': [self.platform.slug], 'email': 'on', 'in_app': 'on', 'enabled': 'on',
        })
        self.assertRedirects(response, reverse('market_alerts'))
        alert = PriceAlert.objects.get(user=self.owner)
        self.store()
        self.assertEqual(process_alerts(), 1)
        self.assertEqual(process_alerts(), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(self.client.get(reverse('market_alerts')), 'reached')
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('market_alerts')), 'reached')
        self.assertEqual(self.client.post(reverse('market_alert_delete', args=[alert.pk])).status_code, 404)
        self.assertTrue(PriceAlertNotice.objects.get(alert=alert).emailed_at)
        self.store(price='10000', original_price='11000', observed_at=(timezone.now() + timedelta(seconds=3)).isoformat())
        self.assertEqual(process_alerts(), 0)
        self.store(price='9000', observed_at=(timezone.now() + timedelta(seconds=4)).isoformat())
        self.assertEqual(process_alerts(), 1)

    def test_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse('market_alert_edit', args=[self.product.slug])).status_code, 403)
        self.assertEqual(client.post(reverse('market_analysis', args=[self.product.slug])).status_code, 403)
        self.assertEqual(client.post(reverse('market_refresh', args=[self.product.slug])).status_code, 403)

    @patch('promotions.price_compare.views.analyse', return_value='The delivered offer is lower on Amazon India.')
    def test_gemini_page_endpoint_and_chat_get_verified_data(self, analyse):
        self.store()
        page = self.client.get(reverse('market_compare', args=[self.product.slug]))
        self.assertContains(page, 'AI Price Comparison')
        self.assertContains(page, 'Amazon India')
        url = reverse('market_analysis', args=[self.product.slug])
        response = self.client.post(url, {'question': 'Which seller offers better value?'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Amazon India', response.json()['answer'])
        evidence = analyse.call_args.args[0]
        self.assertEqual(evidence['lowest_delivered'], Decimal('9570'))
        turn = ShoppingTurn(request=None, text='Compare with Amazon', context_id=self.product.pk)
        facts = compare_external_prices(turn, ProductArgs())
        self.assertEqual(facts['max_savings'], '430.00')
        self.assertEqual(turn.panel['kind'], 'market_prices')
        self.assertEqual(len(turn.cards), 1)

    def test_provider_schema_and_url_validation(self):
        for overrides in ({'currency': 'USD'}, {'price': '-10'}, {'rating': '9'},
                          {'url': 'https://amazon.in.evil.example/a'}, {'url': 'https://test@amazon.in/a'},
                          {'url': 'http://amazon.in/a'}, {'stock': 0}):
            with self.subTest(overrides=overrides), self.assertRaises(FeedError):
                parse_quote(self.platform.slug, self.row(**overrides))
        with self.assertRaises(FeedError):
            public_feed_url('https://127.0.0.1/feed')
        with patch('promotions.price_compare.providers.socket.getaddrinfo',
                   return_value=[(None, None, None, None, ('169.254.169.254', 443))]):
            with self.assertRaises(FeedError):
                public_feed_url('https://feeds.example.com/offers')

    @patch.dict(os.environ, {'MARKET_AMAZON_INDIA_FEED_URL': 'https://feeds.example.com/offers',
                             'MARKET_AMAZON_INDIA_FEED_TOKEN': 'test-token'})
    @patch('promotions.price_compare.providers.public_feed_url', side_effect=lambda value: value)
    @patch('promotions.price_compare.providers.requests.Session')
    @patch('promotions.price_compare.providers.time.sleep')
    def test_authorized_feed_transport_retry_limits_and_logging(self, sleep, session, url):
        session_client = session.return_value.__enter__.return_value
        first, second = MagicMock(), MagicMock()
        first.__enter__.return_value = first
        second.__enter__.return_value = second
        first.status_code = 429
        first.headers = {'Retry-After': '1'}
        second.status_code = 200
        second.headers = {'Content-Type': 'application/json'}
        quote = self.row()
        second.iter_content.return_value = [json.dumps({'offers': [quote, quote, {'bad': 'row'}]}).encode()]
        session_client.get.side_effect = [first, second]
        output = sync_enabled(self.platform.slug)
        self.assertEqual([(row.status, row.requests, row.processed, row.rejected) for row in output], [('partial', 2, 1, 2)])
        self.assertEqual(session_client.get.call_args.kwargs['headers']['Authorization'], 'Bearer test-token')
        self.assertFalse(session_client.get.call_args.kwargs['allow_redirects'])
        self.assertEqual(sync_enabled(self.platform.slug, force=True), [])
        self.assertEqual(ExternalProduct.objects.filter(mode='live').count(), 1)
        self.assertEqual(PriceSyncLog.objects.count(), 1)

    def test_provider_failure_does_not_remove_known_offers(self):
        self.store()
        with patch('promotions.price_compare.sync.fetch_payload', side_effect=FeedError('Provider HTTP 503')):
            call_error = sync_enabled(self.platform.slug)
        self.assertEqual(call_error[0].status, 'failed')
        self.assertEqual(len(collect_offers(self.product)), 2)
        call_command('sync_market_prices', '--alerts-only', verbosity=0)

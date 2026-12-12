import json
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from google.genai import types

from catalog.models import Category, Product
from gamification.models import GamificationProfile, Mission, Reward
from order_tracking.models import DeliveryAgent, OrderTracking
from orders.models import Order, OrderItem
from promotions.models import Coupon, FlashSale, Offer
from promotions.pricing import get_effective_price

from .models import ChatRateBucket


QUESTIONS = json.loads((Path(__file__).parent / 'test_data' / 'reference_questions.json').read_text(encoding='utf-8'))
WORDS = {
    9: 'budget', 11: 'camera, gaming, or battery', 12: 'for programming', 21: 'exact models',
    31: '₹16200.00', 32: 'decreased', 34: 'lowest recorded regular price',
    35: 'no verified live prices', 36: 'no verified live prices', 37: 'no verified live prices',
    38: 'saving of', 39: 'alerts are not available', 40: 'lowest recorded regular price',
    43: 'verified prices and stock', 44: 'active coupons', 45: 'select Apply', 46: 'expired',
    48: 'check your eligibility', 49: 'expires on', 50: 'eligible coupons', 51: '2 item(s)',
    54: '₹29,160.00', 55: '₹3,240.00', 59: 'final quantity', 60: 'proceed to checkout',
    63: 'current delivery estimate', 64: 'shipped', 65: 'shipped', 66: 'shipped', 67: 'delivery location',
    68: 'Demo Delivery Agent', 69: 'no self-service order cancellation', 70: 'complete history',
    71: 'Cash on Delivery', 72: 'Cash on Delivery', 73: 'UPI, are currently unavailable', 74: 'currently unavailable',
    75: 'does not publish', 76: 'does not publish', 77: 'no self-service refund', 78: 'no self-service refund',
    79: 'exchange eligibility', 80: 'take photos', 81: 'registration form', 82: 'password reset form is not currently available',
    83: 'Google sign-in is not currently enabled', 84: 'edit your mobile number', 85: 'change the delivery details',
    86: 'does not currently publish a working support contact', 87: 'check the email and password',
    88: 'globe icon', 89: 'moon or sun', 90: 'requires authentication', 91: 'attach a product photo',
    92: 'attach a product photo', 93: 'your budget', 95: 'does not currently have verified customer ratings',
    98: 'Reward Shop', 99: 'missions are available', 100: 'must-have features',
}
PANELS = {
    **dict.fromkeys((22, 23, 24, 25, 26, 27, 28, 29, 30), 'comparison'),
    **dict.fromkeys((32, 33, 34, 40), 'price_history'),
    **dict.fromkeys((44, 46, 49), 'coupons'),
    **dict.fromkeys((51, 54, 55, 57, 98, 99), 'items'),
    **dict.fromkeys((61, 63, 64, 65, 66, 67, 68), 'order'),
    59: 'quantity', 62: 'orders', 70: 'orders',
}
LINKS = dict(zip(
    (35, 36, 37, 39, 41, 45, 47, 48, 50, 59, 60, 69, 71, 75, 77, 80, 81, 82, 83, 84, 85, 86, 87, 95, 97, 98, 99),
    ('/product/', '/product/', '/product/', '/product/', '/promo/offers/', '/cart/', '/promo/flash-sales/',
     '/promo/spin-win/', '/promo/offers/', None, '/cart/', '/orders/my-orders/', '/cart/', '/orders/my-orders/',
     '/orders/my-orders/', '/orders/my-orders/', '/users/register/', '/users/otp-login/', '/users/login/',
     '/users/profile/', '/users/profile/', '/orders/my-orders/', '/users/login/', '/products/',
     '/gamification/', '/gamification/rewards/', '/gamification/'),
))
CARDS = {*range(1, 9), 10, *range(11, 21), 31, 38, 41, 42, 43, 47, 58, 94, 96}
ACTIONS = {52: 'cart', 53: 'remove', 56: 'wishlist'}
PROVIDER_LIMITED = {35, 36, 37, 39, 69, 73, 74, 75, 76, 77, 78, 79, 82, 83, 86, 91, 92, 95}


def api(name, *args):
    return reverse(f'assistant:{name}', args=args)


def clean_cell(text):
    return ' '.join(str(text).split()).replace('|', '\\|')


@override_settings(GEMINI_API_KEY='', RAZORPAY_TEST_KEY_ID='', RAZORPAY_TEST_KEY_SECRET='')
class ReferenceQuestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.buyer = users.objects.create_user('reference_buyer', email='buyer@example.test')
        other = users.objects.create_user('reference_other', email='other@example.test')
        phones = Category.objects.create(name='Mobile Phones')
        laptops = Category.objects.create(name='Laptops')
        audio = Category.objects.create(name='Audio')

        def product(name, category, price, stock=8, **fields):
            return Product.objects.create(name=name, category=category, price=price, stock=stock, **fields)

        cls.apple = product('Apple iPhone Smartphone', phones, 32000, brand='Apple', features='48 MP camera\n4200 mAh battery\n256 GB storage')
        cls.samsung = product('Samsung Aster 5G Smartphone', phones, 19000, brand='Samsung', compare_price=22000,
                              features='50 MP camera\n5000 mAh battery\n128 GB storage\nBlack finish')
        cls.samsung.price = Decimal('18000.00')
        cls.samsung.save(update_fields=['price'])
        cls.coding = product('Campus Coding Laptop', laptops, 42000, features='16 GB RAM\n512 GB SSD\nLightweight')
        cls.gaming = product('Arcade Gaming Laptop', laptops, 65000, features='32 GB RAM\nDedicated graphics')
        cls.headphones = product('Wireless Class Headphones', audio, 1500, compare_price=2500, features='Black\nBluetooth microphone')
        cls.office = product('Office Headphones', audio, 1700, features='Wired microphone')
        cls.gift = product('Birthday Desk Gift', audio, 750)
        product('Basic Smartwatch', audio, 2499)
        product('Out of stock Smartphone', phones, 10000, stock=0, description='Black, 5G')
        cls.newest = product('Pocket Travel Adapter', audio, 650)
        now = timezone.now()
        yesterday, tomorrow = now - timedelta(days=1), now + timedelta(days=1)
        Offer.objects.create(title='Ten percent on Samsung', product=cls.samsung, discount_percent=10,
                             start_date=yesterday, end_date=tomorrow)
        FlashSale.objects.create(product=cls.headphones, discount_percent=20, start_date=yesterday, end_date=tomorrow)
        cls.active_coupon = Coupon.objects.create(code='REFSAVE10', discount_type='percent', discount_value=10,
                                                  start_date=yesterday, expiry_date=tomorrow)
        cls.ended_coupon = Coupon.objects.create(code='REFEXPIRED', discount_type='percent', discount_value=10,
                                                 start_date=now - timedelta(days=4), expiry_date=yesterday)
        for user in (cls.buyer, other):
            order = Order.objects.create(user=user, status='delivered', payment_status='paid', total_amount=20000)
            for item in (cls.samsung, cls.headphones):
                OrderItem.objects.create(order=order, product=item, product_name=item.name, price=item.price, quantity=1)
        cls.current = Order.objects.create(user=cls.buyer, status='shipped', total_amount=20000, phone='9999999000',
                                           address='Test Street Address', email='private@example.test')
        delivery = DeliveryAgent.objects.create(name='Demo Delivery Agent', phone='9000000000')
        OrderTracking.objects.create(order=cls.current, status='shipped', agent=delivery, estimated_delivery_time=tomorrow)
        GamificationProfile.objects.update_or_create(user=cls.buyer, defaults={'available_points': 125})
        Mission.objects.create(title='Browse two products', mission_type='product_view', target_count=2, reward_xp=20)
        Reward.objects.create(name='Starter reward', reward_type='flat_coupon', value=20, points_required=100)

    def open_case(self, case):
        self.client.force_login(self.buyer)
        session = self.client.session
        session['cart'] = {str(self.samsung.pk): {'quantity': 2, 'price': str(self.samsung.price)}}
        session['wishlist'] = {str(self.samsung.pk): 1}
        session['recently_viewed'] = [self.samsung.pk]
        coupon = self.ended_coupon if case == 46 else self.active_coupon
        session['applied_coupon'] = {'code': coupon.code, 'source': 'admin_coupon', 'user_id': self.buyer.pk}
        session.save()
        ChatRateBucket.objects.all().delete()
        response = self.client.post(api('chats'), {})
        self.assertEqual(response.status_code, 201)
        chat = response.json()['chat']['id']
        if case in PANELS and PANELS[case] == 'comparison':
            query = 'Find laptops' if case in (23, 27) else 'Find headphones' if case == 29 else 'Find smartphones'
            self.ask(chat, query)
        return chat

    def ask(self, chat, text, product=None):
        payload = {'text': text, 'product': product.pk if product else ''}
        response = self.client.post(api('send', chat), payload)
        self.assertEqual(response.status_code, 200)
        events = [json.loads(line) for line in b''.join(response.streaming_content).splitlines()]
        self.assertEqual(events[-1]['event'], 'done', events[-1])
        return events[-1]['message']

    def assert_case(self, key, actual):
        reply, panel, rows = actual['text'], actual['panel'], actual['cards']
        self.assertTrue(reply.strip())
        for marker in ('[Product Name]', '[Price]', '[Date]', '[Actual Order Status]', 'private@example.test', '9999999000', '9000000000', 'Test Street Address'):
            self.assertNotIn(marker, json.dumps(actual))
        if key in WORDS:
            self.assertIn(WORDS[key].casefold(), reply.casefold())
        if key in PANELS:
            self.assertEqual(panel.get('kind'), PANELS[key])
        if key in LINKS and LINKS[key]:
            self.assertTrue(panel.get('url', '').startswith(LINKS[key]), panel)
        if key in CARDS:
            self.assertTrue(rows, actual)
        known = Product.objects.in_bulk([item['id'] for item in rows])
        for item in rows:
            product = known[item['id']]
            self.assertEqual(product.name, item['name'])
            effective = get_effective_price(product)
            self.assertEqual(effective.unit_price, Decimal(item['price']))
            self.assertEqual(min(product.stock, effective.max_quantity), item['stock'])
            self.assertIsNone(item['rating'])
        if key in (2, 3, 11, 16):
            budget = {2: 50000, 3: 2000, 11: 20000, 16: 1000}[key]
            self.assertTrue(all(Decimal(row['price']) <= budget for row in rows))
        if key in (1, 4, 5, 31):
            self.assertEqual(rows[0]['id'], self.samsung.pk)
        if key in (8, 12, 14, 18, 94):
            expected = {8: self.gaming.pk, 12: self.coding.pk, 14: self.coding.pk, 18: self.headphones.pk, 94: self.headphones.pk}
            self.assertIn(expected[key], [row['id'] for row in rows])
        if key == 10:
            self.assertTrue(all('black' in known[row['id']].features.casefold() for row in rows))
        if key == 6:
            self.assertEqual(rows[0]['id'], self.newest.pk)
        if key == 19:
            self.assertTrue(all(row['category'] in ('Mobile Phones', 'Audio') for row in rows))
        if key == 20:
            self.assertTrue(all(row['category'] == 'Mobile Phones' for row in rows))
            self.assertNotIn(self.samsung.pk, [row['id'] for row in rows])
        if key == 34:
            self.assertEqual(Decimal(panel['lowest']['price']), Decimal('18000'))
        if key == 42:
            discounts = [row['discount_percent'] for row in rows]
            self.assertEqual(discounts, sorted(discounts, reverse=True))
        if key == 43:
            self.assertTrue(all(row['discount_percent'] > 30 for row in rows))
        if key == 47:
            self.assertTrue(all(row['promo'] == 'flash_sale' and row['ends_at'] for row in rows))
        if key in (61, 63, 64, 65, 66, 67, 68):
            self.assertEqual(panel['number'], self.current.order_number)
            self.assertEqual(panel['status'], 'Shipped')
        if key in (62, 70):
            self.assertEqual(len(panel['orders']), 2)
        if key == 96:
            self.assertTrue(all(row['stock'] > 0 for row in rows))
        if key == 97:
            balance = GamificationProfile.objects.get(user=self.buyer).available_points
            self.assertIn(f'{balance:,} points', reply)
        if key in ACTIONS:
            self.assertEqual([item['kind'] for item in actual['actions']], [ACTIONS[key]])
            self.assertFalse(actual['actions'][0]['confirmed'])
            self.assertEqual(int(self.client.session['cart'][str(self.samsung.pk)]['quantity']), 2)
        else:
            self.assertEqual(actual['actions'], [])

    def test_every_reference_question(self):
        self.assertEqual([entry['id'] for entry in QUESTIONS], list(range(1, 101)))
        report = []
        for entry in QUESTIONS:
            key = entry['id']
            with self.subTest(number=key, question=entry['question']):
                result = {}
                issue = ''
                status = 'PASS'
                try:
                    chat = self.open_case(key)
                    product = self.samsung if key in (*range(31, 41), 52, 53, 59, 94) else self.apple if key == 56 else None
                    result = self.ask(chat, entry['question'], product)
                    self.assert_case(key, result)
                except Exception as exc:
                    status, issue = 'FAIL', str(exc)
                    raise
                finally:
                    cards = ', '.join(f'{card["name"]} ₹{card["price"]} ({card["stock"]} in stock)' for card in result.get('cards', []))
                    panel = result.get('panel', {})
                    kind, url = panel.get('kind'), panel.get('url')
                    action = ', '.join(item['kind'] for item in result.get('actions', []))
                    detail = ' · '.join(part for part in (result.get('text', ''), f'Cards: {cards}' if cards else '',
                                                           f'Panel: {kind}' if kind else '', f'Link: {url}' if url else '',
                                                           f'Proposal: {action}' if action else '') if part)
                    if status == 'PASS' and key in PROVIDER_LIMITED:
                        issue = 'Verified limitation or prerequisite explained.'
                    if status == 'PASS' and key in (1, 24):
                        issue = 'The catalog has no verified rating values.'
                    report.append((key, entry['question'], entry['reference'], detail, status, issue))
        self.write_report(report)

    def test_quantity_and_removal_require_confirmation(self):
        chat = self.open_case(59)
        prompt = self.ask(chat, 'Increase the quantity of this product', self.samsung)
        self.assertEqual(prompt['panel']['kind'], 'quantity')
        self.assertEqual(prompt['actions'], [])
        update = self.ask(chat, 'make it 3')['actions'][0]
        self.assertEqual((update['kind'], update['quantity']), ('update', 3))
        self.assertEqual(self.client.session['cart'][str(self.samsung.pk)]['quantity'], 2)
        response = self.client.post(api('confirm', update['id']), {'confirm': True}, content_type='application/json')
        self.assertEqual(response.json()['cart_count'], 3)
        remove = self.ask(chat, 'Remove this product from my cart', self.samsung)['actions'][0]
        self.assertEqual(remove['kind'], 'remove')
        self.assertEqual(self.client.session['cart'][str(self.samsung.pk)]['quantity'], 3)
        for _ in range(2):
            response = self.client.post(api('confirm', remove['id']), {'confirm': True}, content_type='application/json')
            self.assertEqual(response.json()['cart_count'], 0)

    @override_settings(GEMINI_API_KEY='fixture-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_private_variations_never_call_gemini(self, provider):
        chat = self.open_case(97)
        balance = GamificationProfile.objects.get(user=self.buyer).available_points
        for text, expected in (('How many reward points do I have?', f'{balance:,} points'),
                               ('when will my package arrive?', 'delivery estimate'),
                               ('my cart discount?', 'applied coupon')):
            response = self.ask(chat, text)
            self.assertIn(expected, response['text'])
            self.assertEqual(response['mode'], 'local')
        provider.assert_not_called()

    @override_settings(GEMINI_API_KEY='fixture-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_model_can_route_a_paraphrase_to_a_private_tool_without_disclosing_the_result(self, provider):
        models = provider.return_value.__enter__.return_value.models
        call = types.FunctionCall(name='get_account_shopping_details', args={'view': 'points'})
        plan = types.Content(role='model', parts=[types.Part(function_call=call)])
        models.generate_content.return_value = types.GenerateContentResponse(candidates=[types.Candidate(content=plan)])
        chat = self.open_case(97)
        result = self.ask(chat, 'Any credits on my profile today?')
        balance = GamificationProfile.objects.get(user=self.buyer).available_points
        self.assertEqual(result['mode'], 'local')
        self.assertIn(f'{balance:,} points', result['text'])
        models.generate_content.assert_called_once()
        models.generate_content_stream.assert_not_called()

    @override_settings(GEMINI_API_KEY='fixture-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_unverified_model_money_is_not_displayed(self, provider):
        models = provider.return_value.__enter__.return_value.models
        call = types.FunctionCall(name='search_products', args={'query': 'smartphones'})
        plan = types.Content(role='model', parts=[types.Part(function_call=call)])
        models.generate_content.return_value = types.GenerateContentResponse(candidates=[types.Candidate(content=plan)])
        wording = types.Content(role='model', parts=[types.Part(text='This smartphone is priced at ₹1.00.')])
        models.generate_content_stream.return_value = iter([types.GenerateContentResponse(candidates=[types.Candidate(content=wording)])])
        chat = self.open_case(1)
        result = self.ask(chat, 'Find smartphones')
        self.assertEqual(result['mode'], 'fallback')
        self.assertNotIn('₹1.00', result['text'])
        self.assertTrue(result['cards'])

    def test_misspellings_and_hinglish_use_the_same_catalog(self):
        chat = self.open_case(3)
        for utterance in ('wireles hedphones below ₹2,000', 'Mujhe ₹2,000 ke andar wireless headphones chahiye',
                          '₹2,000 में हेडफोन दिखाओ'):
            response = self.ask(chat, utterance)
            self.assertIn(self.headphones.pk, [row['id'] for row in response['cards']])
            self.assertTrue(all(Decimal(row['price']) <= 2000 for row in response['cards']))

    def write_report(self, rows):
        output = os.environ.get('CARTIFY_ASSISTANT_TEST_REPORT')
        if not output:
            return
        passed = sum(row[4] == 'PASS' for row in rows)
        lines = [
            '# Cartify AI Assistant 100-question functional report', '',
            f'{passed} of {len(rows)} reference cases passed. {len(rows) - passed} failed.', '',
            'The Django chat endpoint ran with a test catalog, test orders, and synthetic customer data. The report records database fallback and local account results. It does not measure live Gemini model accuracy or validate external prices, product ratings, or visual identification. A case can pass by accurately explaining an unavailable feature or asking for missing information.', '',
            '| No. | Customer question | Expected behavior from brief | Actual application result | Status | Issue or limitation |',
            '| ---: | --- | --- | --- | --- | --- |',
        ]
        lines.extend('| ' + ' | '.join(clean_cell(value) for value in row) + ' |' for row in rows)
        Path(output).write_text('\n'.join(lines) + '\n', encoding='utf-8')

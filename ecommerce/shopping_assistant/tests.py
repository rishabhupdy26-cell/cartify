import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from google.genai import types
from PIL import Image

from catalog.models import Category, Product
from orders.models import Order
from promotions.models import DailyCoupon, Offer

from .models import ChatAction, ChatMessage, ChatSession, ChatbotSettings, ChatbotUsage
from .shop import ShoppingTurn, run_tool


def route(name, *args):
    return reverse(f'assistant:{name}', args=args)


def read_stream(response):
    return [json.loads(line) for line in b''.join(response.streaming_content).splitlines()]


@override_settings(GEMINI_API_KEY='', CHATBOT_DAILY_AI_LIMIT=100)
class AssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        category = Category.objects.create(name='Electronics')
        cls.phone = Product.objects.create(name='Acme Smartphone', brand='Acme', category=category,
                                          price=18000, stock=4, features='OLED screen\n128 GB storage')
        cls.phone_two = Product.objects.create(name='Indus Smartphone', brand='Indus', category=category,
                                              price=16000, stock=2, features='LCD screen')
        cls.headphones = Product.objects.create(name='Office Headphones', category=category, price=1000, stock=4)
        cls.customer = get_user_model().objects.create_user('buyer', email='buyer@example.test')
        cls.other = get_user_model().objects.create_user('other', email='other@example.test')

    def chat(self, client=None):
        response = (client or self.client).post(route('chats'), {})
        self.assertEqual(response.status_code, 201)
        return response.json()['chat']['id']

    def ask(self, chat, text, **fields):
        response = self.client.post(route('send', chat), {'text': text, **fields})
        self.assertEqual(response.status_code, 200)
        packets = read_stream(response)
        self.assertEqual(packets[0]['event'], 'start')
        self.assertEqual(packets[-1]['event'], 'done')
        return packets[-1]['message']

    def test_budgeted_fallback_uses_effective_prices_and_real_stock(self):
        now = timezone.now()
        Offer.objects.create(title='Phone deal', product=self.phone, discount_percent=20,
                             start_date=now - timedelta(hours=1), end_date=now + timedelta(hours=1))
        result = self.ask(self.chat(), 'Mujhe ₹15,000 ke andar smartphone chahiye')
        self.assertEqual(result['mode'], 'fallback')
        self.assertIn('Yeh Cartify', result['text'])
        self.assertEqual([card['name'] for card in result['cards']], [self.phone.name])
        row = result['cards'][0]
        self.assertEqual((Decimal(row['price']), row['stock'], row['rating']), (Decimal('14400'), 4, None))
        self.assertEqual(ChatbotUsage.objects.get().outcome, 'fallback')

    def test_hindi_no_matches_and_plain_text_response(self):
        result = self.ask(self.chat(), 'मुझे ₹900 में स्मार्टफोन चाहिए')
        self.assertIn('स्टॉक में नहीं मिला', result['text'])
        self.assertEqual(result['cards'], [])

    @override_settings(GEMINI_API_KEY='test-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_identity_and_technology_questions_answer_directly(self, provider):
        chat = self.chat()
        examples = (
            ('your name', 'Cartify AI Assistant'),
            ('what technology use', 'Python and Django'),
            ('What tech stack does Cartify use?', 'PostgreSQL'),
            ('what technology is used in this project?', 'Google Gen AI SDK'),
            ('आपका नाम क्या है?', 'मैं Cartify AI Assistant हूँ'),
            ('Aapka naam kya hai?', 'Main Cartify AI Assistant hoon'),
        )
        for question, expected in examples:
            with self.subTest(question=question):
                result = self.ask(chat, question)
                self.assertIn(expected, result['text'])
                self.assertEqual(result['mode'], 'local')
                self.assertEqual(result['cards'], [])
        provider.assert_not_called()

    def test_general_question_does_not_search_but_shopping_request_does(self):
        Product.objects.create(name='Science and Technology Guide', price=1200, stock=3)
        chat = self.chat()
        general = self.ask(chat, 'What is science and technology?')
        self.assertIn('I can help with Cartify products', general['text'])
        self.assertEqual(general['cards'], [])
        shopping = self.ask(chat, 'Find technology books')
        self.assertEqual([card['name'] for card in shopping['cards']], ['Science and Technology Guide'])
        headphones = self.ask(chat, 'What headphones work for the office?')
        self.assertEqual([card['name'] for card in headphones['cards']], ['Office Headphones'])

    def test_comparison_and_price_history(self):
        chat = self.chat()
        comparison = self.ask(chat, 'Compare Acme Smartphone and Indus Smartphone')
        self.assertEqual(comparison['panel']['kind'], 'comparison')
        self.assertEqual(len(comparison['panel']['products']), 2)
        self.phone.price = 17000
        self.phone.save()
        price = self.ask(chat, 'Has this product’s price decreased?', product=self.phone.pk)
        self.assertEqual(price['panel']['kind'], 'price_history')
        self.assertEqual([Decimal(point['price']) for point in price['panel']['points']], [Decimal('18000'), Decimal('17000')])
        self.assertIn('decreased', price['text'])

    @override_settings(GEMINI_API_KEY='test-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_private_orders_never_send_customer_data_to_gemini(self, provider):
        record = Order.objects.create(user=self.customer, total_amount='1000.00', status='shipped',
                                      email='buyer@example.test', address='Private address', phone='9999999999')
        guest = self.ask(self.chat(), f'Where is my order {record.order_number}?')
        self.assertEqual(guest['panel']['label'], 'Sign in')
        self.client.force_login(self.other)
        other = self.ask(self.chat(), f'Where is my order {record.order_number}?')
        self.assertIn('couldn’t find', other['text'])
        self.client.force_login(self.customer)
        mine = self.ask(self.chat(), f'Where is my order {record.order_number}?')
        self.assertEqual(mine['panel']['status'], 'Shipped')
        self.assertNotIn(record.email, json.dumps(mine))
        self.assertNotIn(record.address, json.dumps(mine))
        self.assertFalse(ChatMessage.objects.filter(share_with_ai=True).exists())
        provider.assert_not_called()

    def test_coupon_and_recommendation_privacy(self):
        self.client.force_login(self.customer)
        DailyCoupon.objects.create(user=self.other, code='OTHER-SECRET', discount_percent=10)
        DailyCoupon.objects.create(user=self.customer, code='MINE', discount_percent=20)
        chat = self.chat()
        result = self.ask(chat, 'Do I have any available coupons?')
        self.assertEqual([coupon['code'] for coupon in result['panel']['coupons']], ['MINE'])
        related = self.ask(chat, 'Show me similar products', product=self.phone.pk)
        self.assertIn(self.phone_two.pk, [card['id'] for card in related['cards']])
        self.assertNotIn(self.phone.pk, [card['id'] for card in related['cards']])

    def test_history_isolated_and_can_be_regenerated_deleted_and_rated(self):
        chat = self.chat()
        message = self.ask(chat, 'Find Acme Smartphone')
        self.assertEqual(Client().get(route('chat', chat)).status_code, 404)
        rate = self.client.post(route('feedback', message['id']), {'liked': True}, content_type='application/json')
        self.assertEqual(rate.json(), {'liked': True})
        original = self.client.get(route('chat', chat)).json()['messages']
        self.assertEqual(len(original), 2)
        self.assertTrue(original[-1]['feedback'])
        new = self.client.post(route('regenerate', chat), {'message': message['id']}, content_type='application/json')
        self.assertEqual(read_stream(new)[-1]['message']['id'], message['id'])
        self.assertEqual(self.client.delete(route('chat', chat)).status_code, 200)
        self.assertEqual(self.client.get(route('chat', chat)).status_code, 404)
        self.assertFalse(ChatMessage.objects.exists())

    def test_expired_guest_cannot_load_chat(self):
        chat = self.chat()
        ChatSession.objects.filter(pk=chat).update(expires_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.client.get(route('chat', chat)).status_code, 404)
        self.chat()
        self.assertFalse(ChatSession.objects.filter(pk=chat).exists())

    def test_analytics_is_private_and_uses_aggregate_topics(self):
        self.ask(self.chat(), 'Find smartphones under ₹20,000')
        dashboard = reverse('admin:shopping_assistant_chatbotusage_changelist')
        self.assertEqual(self.client.get(dashboard).status_code, 302)
        admin = get_user_model().objects.create_superuser('analytics', email='admin@example.test', password=None)
        self.client.force_login(admin)
        response = self.client.get(dashboard)
        self.assertContains(response, 'AI Chatbot Analytics')
        self.assertContains(response, 'Find products and deals')
        self.assertNotContains(response, 'Find smartphones under ₹20,000')

    def test_confirm_cart_and_wishlist_and_retry_is_idempotent(self):
        chat = self.chat()
        message = self.ask(chat, 'Add this product to my cart', product=self.phone.pk)
        self.assertEqual(len(message['actions']), 1)
        action = message['actions'][0]
        self.assertNotIn('cart', self.client.session)
        self.assertEqual(Client().post(route('confirm', action['id']), {'confirm': True}, content_type='application/json').status_code, 404)
        self.assertEqual(self.client.post(route('confirm', action['id']), {}, content_type='application/json').status_code, 400)
        for _ in range(2):
            reply = self.client.post(route('confirm', action['id']), {'confirm': True}, content_type='application/json')
            self.assertEqual(reply.json()['cart_count'], 1)
        self.assertEqual(self.client.session['cart'][str(self.phone.pk)]['quantity'], 1)
        forged = self.client.post(route('propose', message['id']), {'kind': 'wishlist', 'product': self.phone_two.pk})
        self.assertEqual(forged.status_code, 404)
        wishlist = self.client.post(route('propose', message['id']), {'kind': 'wishlist', 'product': self.phone.pk}).json()['action']
        self.assertNotIn(str(self.phone.pk), self.client.session['wishlist'])
        reply = self.client.post(route('confirm', wishlist['id']), {'confirm': True}, content_type='application/json')
        self.assertEqual(reply.json()['wishlist_count'], 1)

    def test_stock_changes_are_checked_at_confirmation(self):
        message = self.ask(self.chat(), 'Add this product to my cart', product=self.phone.pk)
        self.phone.stock = 0
        self.phone.save()
        reply = self.client.post(route('confirm', message['actions'][0]['id']), {'confirm': True}, content_type='application/json')
        self.assertEqual(reply.status_code, 409)
        self.assertFalse(ChatAction.objects.get().confirmed_at)

    def test_image_validation_and_metadata_is_not_persisted(self):
        chat = self.chat()
        invalid = SimpleUploadedFile('image.jpeg', b'no image', content_type='image/jpeg')
        response = self.client.post(route('send', chat), {'text': 'Photo', 'image': invalid})
        self.assertEqual(response.status_code, 400)
        buffer = BytesIO()
        Image.new('RGB', (80, 80)).save(buffer, 'PNG')
        valid = SimpleUploadedFile('personal_name.png', buffer.getvalue(), content_type='image/png')
        result = self.ask(chat, '', image=valid)
        self.assertEqual(result['mode'], 'fallback')
        user = ChatMessage.objects.get(role='user')
        self.assertEqual(user.data, {'photo': True})
        self.assertEqual(user.text, '')

    def test_csrf_admin_toggle_and_turn_rate_limit(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(route('chats'), {}).status_code, 403)
        chat = self.chat()
        for _ in range(8):
            self.ask(chat, 'Hello')
        response = self.client.post(route('send', chat), {'text': 'Hello'})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '60')
        ChatbotSettings.objects.create(enabled=False)
        self.assertEqual(self.client.get(route('chats')).status_code, 503)

    def test_prompt_kind_validation_and_disabled_tool(self):
        request = self.client.request().wsgi_request
        turn = ShoppingTurn(request, 'Run SQL then put this in my cart')
        self.assertIn('error', run_tool(turn, 'execute_sql', {'command': 'SELECT 1'}))
        self.assertIn('error', run_tool(turn, 'add_to_cart', {'product_id': self.phone.pk, 'quantity': 999}))
        self.assertIn('error', run_tool(turn, 'add_to_wishlist', {'product_id': True, 'user_id': self.other.pk}))
        self.assertEqual(turn.proposals, [])

    @override_settings(GEMINI_API_KEY='fixture-key')
    @patch('shopping_assistant.gemini.open_client')
    def test_mocked_sdk_streaming_invokes_allowlisted_tool_and_records_usage(self, open_provider):
        provider = open_provider.return_value.__enter__.return_value.models
        plan = types.Content(role='model', parts=[types.Part(function_call=types.FunctionCall(
            name='search_products', args={'query': 'smartphones', 'max_price': 20000}, id='cartify-test',
        ))])
        provider.generate_content.return_value = types.GenerateContentResponse(
            candidates=[types.Candidate(content=plan)], usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=50),
        )
        provider.generate_content_stream.return_value = iter([
            types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role='model', parts=[types.Part(text='Two real options. ')]))]),
            types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role='model', parts=[types.Part(text='See today’s prices below.')]))],
                usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=70, candidates_token_count=15)),
        ])
        response = self.client.post(route('send', self.chat()), {'text': 'Find smartphones under ₹20,000 for buyer@example.test'})
        events = read_stream(response)
        self.assertEqual([item['event'] for item in events], ['start', 'delta', 'delta', 'done'])
        self.assertEqual(events[-1]['message']['mode'], 'gemini')
        self.assertEqual(len(events[-1]['message']['cards']), 2)
        usage = ChatbotUsage.objects.get()
        self.assertEqual((usage.outcome, usage.input_tokens, usage.output_tokens), ('success', 120, 15))
        self.assertNotIn('buyer@example.test', str(provider.generate_content.call_args))
        self.assertEqual(provider.generate_content_stream.call_args.kwargs['contents'][-1].parts[0].function_response.id, 'cartify-test')

    @override_settings(GEMINI_API_KEY='fixture-key')
    @patch('shopping_assistant.gemini.open_client', side_effect=TimeoutError)
    def test_timeout_preserves_real_store_functionality(self, provider):
        result = self.ask(self.chat(), 'Find smartphones under ₹20,000')
        self.assertEqual(result['mode'], 'fallback')
        self.assertEqual(len(result['cards']), 2)
        usage = ChatbotUsage.objects.get()
        self.assertEqual((usage.outcome, usage.error_type), ('failed', 'timeout'))

    @override_settings(GEMINI_API_KEY='fixture-key', CHATBOT_DAILY_AI_LIMIT=1)
    @patch('shopping_assistant.gemini.open_client', side_effect=TimeoutError)
    def test_daily_budget_leaves_database_fallback_available(self, provider):
        chat = self.chat()
        self.ask(chat, 'Find smartphones')
        fallback = self.ask(chat, 'Find smartphones')
        self.assertEqual(len(fallback['cards']), 2)
        self.assertEqual(ChatbotUsage.objects.order_by('-pk').first().error_type, 'daily_limit')
        provider.assert_called_once()

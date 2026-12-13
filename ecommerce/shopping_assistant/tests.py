import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from google.genai import types
from PIL import Image

from catalog.models import Product, ProductReview
from orders.models import Order, OrderItem
from payments.models import Payment

from .formatting import render_reply
from .models import ChatMessage, ChatbotSettings, ChatbotUsage


def endpoint(name, *args):
    return reverse(f'assistant:{name}', args=args)


def candidate(*parts):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role='model', parts=list(parts)))])


def plan(name, **args):
    return candidate(types.Part(function_call=types.FunctionCall(name=name, args=args, id='fixture-call')))


@override_settings(GEMINI_API_KEY='test-key', CHATBOT_DAILY_AI_LIMIT=50)
class GeminiConversationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shopper = get_user_model().objects.create_user('shopper', email='private@example.test')
        cls.other = get_user_model().objects.create_user('other', email='other@example.test')
        cls.phone = Product.objects.create(name='Aster Smartphone', price='19900', stock=6, features='5G\n128 GB')
        cls.order = Order.objects.create(user=cls.shopper, status='shipped', total_amount='19900',
                                         full_name='Private Name', address='Private Street', email=cls.shopper.email)

    def setUp(self):
        self.chat = self.client.post(endpoint('chats'), {}).json()['chat']['id']
        patcher = patch('shopping_assistant.gemini.open_client')
        self.addCleanup(patcher.stop)
        self.provider = patcher.start().return_value.__enter__.return_value.models

    def arrange(self, name, reply, **args):
        calls = [plan(name, **args)]
        if name in ('search_products', 'get_personalised_recommendations'):
            calls.append(candidate(types.Part(text='Plan complete.')))
        self.provider.generate_content.side_effect = calls
        self.provider.generate_content_stream.return_value = iter([candidate(types.Part(text=reply))])

    def events(self, text, **payload):
        response = self.client.post(endpoint('send', self.chat), {'text': text, **payload})
        self.assertEqual(response.status_code, 200)
        return [json.loads(line) for line in b''.join(response.streaming_content).splitlines()]

    def send(self, text, **payload):
        packets = self.events(text, **payload)
        self.assertEqual(packets[-1]['event'], 'done', packets[-1])
        return packets[-1]['message']

    def test_general_question_and_multilingual_followup_go_to_gemini(self):
        self.arrange('answer_general_question', '**Mars** is the Red Planet.')
        events = self.events('Which planet is the Red Planet?')
        self.assertEqual([item['event'] for item in events], ['start', 'delta', 'done'])
        self.assertIn('<strong>Mars</strong>', events[-1]['message']['html'])
        self.arrange('answer_general_question', 'Uske moons **Phobos** aur **Deimos** hain.')
        followup = self.send('Uske moons ke naam Hinglish mein batao.')
        self.assertEqual(followup['mode'], 'gemini')
        self.assertIn('Deimos', followup['text'])
        context = str(self.provider.generate_content.call_args.kwargs['contents'])
        self.assertIn('Mars', context)
        self.assertIn('Uske moons', context)
        self.assertEqual(self.provider.generate_content.call_args.kwargs['config'].tool_config.function_calling_config.mode, 'ANY')

    def test_model_chooses_catalog_tool_and_cards_use_current_inventory(self):
        self.arrange('search_products', 'यह फ़ोन आपके बजट में है।', query='smartphones', max_price=20000)
        reply = self.send('Mujhe 20k ke andar smrtphone chahiye.')
        self.assertEqual(reply['mode'], 'gemini')
        self.assertEqual((reply['cards'][0]['name'], Decimal(reply['cards'][0]['price']), reply['cards'][0]['stock']),
                         (self.phone.name, Decimal(self.phone.price), 6))
        parts = self.provider.generate_content_stream.call_args.kwargs['contents'][-1].parts
        self.assertEqual(parts[0].function_response.response['products'][0]['name'], self.phone.name)

    def test_image_is_sent_as_reencoded_data_and_not_saved_in_history(self):
        picture = BytesIO()
        Image.new('RGB', (20, 20)).save(picture, 'PNG')
        upload = SimpleUploadedFile('photo.png', picture.getvalue(), content_type='image/png')
        self.arrange('get_product_details', 'I found a possible match.', product_id=self.phone.pk)
        reply = self.send('Look up a matching product', image=upload)
        self.assertEqual(reply['cards'][0]['id'], self.phone.pk)
        part = self.provider.generate_content.call_args.kwargs['contents'][-1].parts[-1]
        self.assertEqual(part.inline_data.mime_type, 'image/jpeg')
        self.assertEqual(ChatMessage.objects.get(role='user').data, {'photo': True})

    def test_order_panel_is_scoped_and_only_availability_goes_to_gemini(self):
        self.arrange('get_customer_order_status', 'Please sign in to see the account panel.')
        guest = self.send('Check my delivery')
        self.assertEqual(guest['panel']['label'], 'Sign in')
        self.client.force_login(self.other)
        self.chat = self.client.post(endpoint('chats'), {}).json()['chat']['id']
        self.arrange('get_customer_order_status', 'Check the order information below.')
        unrelated = self.send(f'Locate order {self.order.order_number}')
        self.assertNotIn('status', unrelated['panel'])
        self.client.force_login(self.shopper)
        self.chat = self.client.post(endpoint('chats'), {}).json()['chat']['id']
        self.arrange('get_customer_order_status', 'You’ll find the available tracking details below.')
        own = self.send(f'Locate order {self.order.order_number}; my email is {self.shopper.email}')
        self.assertEqual(own['panel']['status'], 'Shipped')
        self.assertEqual(own['mode'], 'gemini')
        request = str(self.provider.generate_content_stream.call_args.kwargs['contents'])
        for private in (self.order.order_number, self.shopper.email, 'Private Street', 'Shipped'):
            self.assertNotIn(private, request)
        self.assertEqual(Client().get(endpoint('chat', self.chat)).status_code, 404)

    def test_payment_panel_displays_only_the_signed_in_buyers_database_state(self):
        self.order.payment_method = 'upi'
        self.order.save(update_fields=['payment_method'])
        Payment.objects.create(order=self.order, user=self.shopper, payment_method='upi', amount='19900',
                               status='pending_verification', verified_reference='PRIVATE2560')
        for shopper, label in ((self.other, None), (self.shopper, 'Pending verification')):
            self.client.force_login(shopper)
            self.chat = self.client.post(endpoint('chats'), {}).json()['chat']['id']
            self.arrange('get_customer_payment_status', 'See the account panel for available payment information.')
            reply = self.send(f'Has my UPI payment been verified for {self.order.order_number}?')
            self.assertEqual(reply['panel'].get('status'), label)
            self.assertNotIn('receipt', reply['panel'])
            provider_request = str(self.provider.generate_content_stream.call_args.kwargs['contents'])
            for private in ('PRIVATE2560', self.order.order_number, 'Pending verification'):
                self.assertNotIn(private, provider_request)

    def test_model_cart_action_only_writes_after_confirmation(self):
        self.arrange('add_to_cart', 'Confirm below to add it.', product_id=self.phone.pk, quantity=2)
        proposed = self.send('Put two of these in my cart')['actions'][0]
        self.assertNotIn('cart', self.client.session)
        url = endpoint('confirm', proposed['id'])
        self.assertEqual(self.client.post(url, {}, content_type='application/json').status_code, 400)
        for _ in range(2):
            result = self.client.post(url, {'confirm': True}, content_type='application/json')
            self.assertEqual(result.json()['cart_count'], 2)
        self.assertEqual(self.client.session['cart'][str(self.phone.pk)]['quantity'], 2)

    def test_unverified_prices_and_provider_failures_return_errors_without_fake_replies(self):
        self.arrange('get_product_details', 'This product costs ₹1.', product_id=self.phone.pk)
        events = self.events('What is the price?')
        self.assertEqual([item['event'] for item in events], ['start', 'error'])
        self.assertEqual(ChatbotUsage.objects.last().error_type, 'unverified_store_fact')
        self.provider.generate_content.side_effect = TimeoutError
        self.assertIn('too long', self.events('Hello')[-1]['error'])
        self.assertEqual(ChatbotUsage.objects.last().error_type, 'timeout')
        self.assertFalse(ChatMessage.objects.filter(role='assistant').exists())

    @override_settings(GEMINI_API_KEY='')
    def test_missing_key_has_no_simulated_response(self):
        response = self.client.post(endpoint('send', self.chat), {'text': 'Hello'})
        self.assertEqual(response.status_code, 503)
        self.assertIn('not been configured', response.json()['error'])
        self.provider.generate_content.assert_not_called()
        self.assertFalse(ChatMessage.objects.exists())

    def test_review_retrieval_includes_only_published_reviews_without_identity(self):
        ProductReview.objects.create(product=self.phone, customer=self.shopper, rating=4,
                                     comment='Battery lasts all day. private@example.test', is_approved=True)
        ProductReview.objects.create(product=self.phone, customer=self.other, rating=1, comment='Unpublished content')
        self.arrange('get_product_reviews', 'Customers mention the battery life.', product_id=self.phone.pk)
        response = self.send('What do customers say?')
        self.assertEqual(response['cards'][0]['rating'], 4)
        tool_result = self.provider.generate_content_stream.call_args.kwargs['contents'][-1].parts[0].function_response.response
        tool_result = json.dumps(tool_result)
        self.assertIn('Battery lasts all day', tool_result)
        self.assertNotIn('private@example.test', tool_result)
        self.assertNotIn('Unpublished content', tool_result)

    def test_csrf_and_admin_toggle(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(endpoint('chats'), {}).status_code, 403)
        ChatbotSettings.objects.create(enabled=False)
        self.assertEqual(self.client.get(endpoint('chats')).status_code, 503)

    def test_markdown_does_not_enable_untrusted_html_or_images(self):
        html = render_reply('**Bold**\n\n<img src=x onerror=alert(1)>\n\n![x](https://example.com/a.png)')
        self.assertIn('<strong>Bold</strong>', html)
        self.assertNotIn('<img', html)

    def test_only_delivered_customer_can_submit_moderated_review(self):
        url = reverse('product_submit_review', args=[self.phone.slug])
        self.client.force_login(self.shopper)
        self.client.post(url, {'rating': 5, 'comment': 'Good phone.'})
        self.assertFalse(ProductReview.objects.exists())
        self.order.status = 'delivered'
        self.order.save(update_fields=['status'])
        OrderItem.objects.create(order=self.order, product=self.phone, product_name=self.phone.name, price=self.phone.price, quantity=1)
        for _ in range(2):
            self.client.post(url, {'rating': 5, 'comment': 'Good phone.'})
        self.assertEqual(ProductReview.objects.count(), 1)
        self.assertFalse(ProductReview.objects.get().is_approved)

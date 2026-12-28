from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from orders.models import Order, OrderItem
from promotions.models import Offer
from shopping_assistant.shop import RecommendationArgs, ShoppingTurn, recommendations

from .models import Category, Product, ProductImage
from .recommendations import popular_ids, suggest


class StorefrontPicksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.books = Category.objects.create(name='Books')
        cls.sport = Category.objects.create(name='Sport')
        cls.book = Product.objects.create(name='Atlas', category=cls.books, price=100, stock=2, brand='World')
        cls.related = Product.objects.create(name='World map', category=cls.books, price=130, stock=4, brand='World')
        cls.mat = Product.objects.create(name='Yoga mat', category=cls.sport, price=70, stock=4)
        cls.ball = Product.objects.create(name='Football', category=cls.sport, price=90, stock=3, is_featured=True)
        cls.customer = get_user_model().objects.create_user(username='shopper', email='shopper@example.test')

    def setUp(self):
        self.request = RequestFactory().get('/')
        self.request.user = AnonymousUser()
        self.request.session = {}

    def sale(self, product, qty=1, **fields):
        order = Order.objects.create(total_amount=product.price * qty, status=fields.pop('status', 'delivered'), **fields)
        OrderItem.objects.create(order=order, product=product, price=product.price, quantity=qty, product_name=product.name)

    def test_related_prefers_brand_then_price_and_ignores_unavailable(self):
        close = Product.objects.create(name='New atlas', category=self.books, price=101, stock=1)
        Product.objects.create(name='Sold out', price=99, stock=0, category=self.books)
        Product.objects.create(name='Inactive', price=90, stock=5, category=self.books, is_active=False)
        inactive = Category.objects.create(name='Hidden', is_active=False)
        Product.objects.create(name='Hidden item', price=101, stock=5, category=inactive)
        picks = suggest(self.request, current=self.book, limit=20)
        self.assertEqual(picks.basis, 'related')
        self.assertEqual(picks.products[:2], [self.related, close])
        self.assertCountEqual(picks.products, [close, self.related, self.mat, self.ball])

    def test_guest_fallback_filters_orders_and_uses_featured_when_empty(self):
        self.assertEqual(suggest(self.request).products[0], self.ball)
        self.sale(self.mat, 9, status='cancelled')
        self.sale(self.ball, 10, payment_demo=True)
        self.sale(self.mat, 20, payment_status='failed')
        self.sale(self.related, 4, payment_method='card', payment_status='pending')
        self.sale(self.book, 3)
        self.assertEqual(popular_ids(), [self.book.pk])
        self.assertEqual(suggest(self.request, limit=1).basis, 'popular')
        self.assertEqual(suggest(self.request).products[0], self.book)
        Product.objects.update(stock=0)
        self.assertEqual(suggest(self.request).products, [])
        self.assertNotContains(self.client.get(reverse('home')), 'class="store-picks"')

    def test_cart_and_session_activity_do_not_cross_shoppers(self):
        self.request.session['recently_viewed'] = [self.book.pk]
        self.assertEqual(suggest(self.request).products[0], self.related)
        self.request.session['cart'] = {str(self.ball.pk): {'quantity': 1}}
        self.assertEqual(suggest(self.request).products, [self.mat, self.related])
        self.sale(self.book, user=self.customer)
        self.request.session = {}
        self.sale(self.mat, 5)
        self.assertEqual(suggest(self.request).products[0], self.mat)
        self.request.user = self.customer
        self.assertEqual(suggest(self.request).products[0], self.related)
        self.assertNotIn(self.book, suggest(self.request).products)

    def test_opt_out_disables_personalisation_and_view_recording(self):
        self.request.user = self.customer
        self.sale(self.book, user=self.customer)
        self.request.session = {'recently_viewed': [self.book.pk]}
        self.request.META['HTTP_SEC_GPC'] = '1'
        self.assertEqual(suggest(self.request).products[0], self.book)
        result = recommendations(ShoppingTurn(self.request, ''), RecommendationArgs(basis='purchases'))
        self.assertTrue(result['needs_context'])
        self.client.get(reverse('product_detail', args=[self.book.slug]), HTTP_DNT='1')
        self.assertNotIn('recently_viewed', self.client.session)
        with patch.dict('os.environ', ANALYTICS_RECORD_EVENTS='false'):
            self.client.get(reverse('product_detail', args=[self.book.slug]))
            self.assertNotIn('recently_viewed', self.client.session)

    def test_assistant_uses_same_picks_and_still_honours_explicit_constraints(self):
        self.request.session['cart'] = {str(self.book.pk): {'quantity': 1}}
        turn = ShoppingTurn(self.request, '')
        result = recommendations(turn, RecommendationArgs())
        self.assertEqual(result['products'][0]['id'], self.related.pk)
        self.assertNotIn(self.book.pk, turn.cards)
        constrained = recommendations(turn, RecommendationArgs(max_price=10))
        self.assertEqual(constrained['products'], [])

    def test_pages_show_product_links_and_live_promotion_precedence(self):
        ends = timezone.now() + timedelta(days=1)
        Offer.objects.create(category=self.books, discount_percent=10, end_date=ends)
        Offer.objects.create(product=self.related, discount_percent=25, end_date=ends)
        response = self.client.get(reverse('product_detail', args=[self.book.slug]))
        self.assertContains(response, 'Related products')
        self.assertContains(response, reverse('product_detail', args=[self.related.slug]))
        self.assertContains(response, '₹97.50')
        self.assertContains(self.client.get(reverse('home')), 'Recommended for you')
        self.assertContains(self.client.get(reverse('cart')), 'Recommended for you')
        prices = {p.pk: p.store_price.unit_price for p in suggest(self.request).products}
        self.assertEqual(prices[self.book.pk], Decimal('90.00'))

    def test_constant_query_count_for_grid_images_and_recommendation_cards(self):
        self.request.session = {'recently_viewed': [self.mat.pk]}
        self.request.user = self.customer
        for i in range(46):
            p = Product.objects.create(name=f'Shoe {i}', stock=10, price=120, category=self.sport)
            ProductImage.objects.create(product=p, image='products/shoe.png')
        with CaptureQueriesContext(connection) as small:
            suggest(self.request, limit=2)
        with self.assertNumQueries(len(small)):
            picks = suggest(self.request, limit=24)
            for item in picks.products:
                list(item.images.all())
                self.assertEqual(item.display_price, item.price)
        self.assertLessEqual(len(small), 8)
        with CaptureQueriesContext(connection) as grid:
            response = self.client.get(reverse('product_list'))
        self.assertEqual(len(response.context['products']), 50)
        self.assertEqual(sum('catalog_productimage' in q['sql'] for q in grid), 1)
        self.assertLess(len(grid), 12)

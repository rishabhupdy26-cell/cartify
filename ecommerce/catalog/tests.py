from dataclasses import replace

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from promotions.price_compare.service import collect_offers, rank_offers
from .models import Category, Product, ProductImage, SEED_ARTWORK


class SearchPromptTests(TestCase):
    def test_prompts_follow_active_catalog_and_preserve_requested_order(self):
        fashion = Category.objects.create(name='Fashion')
        electronics = Category.objects.create(name='Electronics')
        Category.objects.create(name='Home & Kitchen', is_active=False)
        Product.objects.create(category=electronics, name='Portable radio', price=500, stock=2)
        Product.objects.create(category=fashion, name='Wool Winter Jacket', price='1000', stock=3)
        Product.objects.create(category=fashion, name='Casual Denim Jeans', price='900', stock=2)
        Product.objects.create(name='Microwave Oven 25L', price='3500', is_active=False)
        Category.objects.create(name='Empty category')
        url = reverse('search_prompts')

        suggestions = self.client.get(url).json()['suggestions']
        self.assertEqual(suggestions[:4], ['Electronics', 'Fashion', 'Denim Jeans', 'Winter Jackets'])
        self.assertNotIn('Empty category', suggestions)
        self.assertNotIn('Home & Kitchen', suggestions)
        self.assertNotIn('Microwave Ovens', suggestions)

        stationery = Category.objects.create(name='Stationery')
        Product.objects.create(category=stationery, name='Canvas Pencil Case', price='250', stock=6)
        updated = self.client.get(url).json()['suggestions']
        self.assertIn('Stationery', updated)
        self.assertIn('Canvas Pencil Case', updated)


class ComparisonDiscoveryTests(TestCase):
    def test_homepage_links_to_searchable_comparison_catalog(self):
        product = Product.objects.create(name='Canvas Pencil Case', price='250', stock=6)
        Product.objects.create(name='Wool Winter Jacket', price='1000', stock=3)
        catalog_url = reverse('market_catalog')
        product_url = reverse('market_compare', args=[product.slug])

        self.assertContains(self.client.get(reverse('home')), f'href="{catalog_url}"')
        catalog = self.client.get(catalog_url, {'q': 'pencil'})
        self.assertContains(catalog, 'AI Price Comparison')
        self.assertContains(catalog, f'href="{product_url}" class="product-card market-product-choice"')
        self.assertNotContains(catalog, 'Add to Cart')
        self.assertNotContains(catalog, 'Wool Winter Jacket')
        self.assertContains(self.client.get(product_url), 'Canvas Pencil Case')


class CatalogIntegrityTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name='Home & Kitchen')
        self.item = Product.objects.create(category=category, name='Air Fryer', price=1000, stock=4,
                                           description='High-quality air fryer with premium features and '
                                                       'excellent durability. Perfect for everyday use.',
                                           image=next(iter(SEED_ARTWORK)))

    def test_search_suggestions_and_html_agree(self):
        url = reverse('product_list')
        for q in ('Home & Kitchen', 'Air Fryers', ' air fryers '):
            self.assertContains(self.client.get(url, {'q': q}), self.item.name)
            suggestions = self.client.get(url, {'suggest': 1, 'q': q}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual([row['id'] for row in suggestions.json()['results']], [self.item.pk])
        self.assertNotContains(self.client.get(url), 'value="None"')
        self.assertNotContains(self.client.get(url, {'sort': 'featured'}), 'data-quick-view=')
        self.assertNotContains(self.client.get(reverse('home')), 'Shop Beauty')
        self.assertNotContains(self.client.get(reverse('shopping_help')), 'href="#"')

    def test_catalogue_has_one_image_query_as_it_grows(self):
        for size in (1, 15):
            for i in range(1, size):
                product = Product.objects.create(name=f'Fixture {i}', price=50, stock=4)
                ProductImage.objects.create(product=product, image=f'products/fixture{i}.jpg')
            with CaptureQueriesContext(connection) as captured:
                page = self.client.get(reverse('product_list'))
            self.assertContains(page, 'data-quick-view=', count=size)
            self.assertContains(page, 'js/promotions.js', count=1)
            self.assertEqual(sum('catalog_productimage' in q['sql'] for q in captured), 1)

    def test_seed_content_gallery_and_sparse_price_history(self):
        url = reverse('product_detail', args=[self.item.slug])
        history_url = reverse('product_price_history_api', args=[self.item.slug])
        page = self.client.get(url)
        self.assertNotContains(page, 'excellent durability')
        self.assertContains(page, 'Photo unavailable')
        self.assertNotContains(page, 'priceHistoryChart')
        self.assertContains(page, 'One price recorded')
        self.item.price_history.all().delete()
        self.assertContains(self.client.get(url), 'No price history yet')
        self.assertIsNone(self.client.get(history_url).json()['lowest_price'])
        ProductImage.objects.create(product=self.item, image='products/gallery.jpg')
        self.item.price_history.create(price=800)
        self.item.price_history.create(price=1000)
        page = self.client.get(url)
        self.assertContains(page, 'products/gallery.jpg')
        self.assertContains(page, 'priceHistoryChart')
        self.assertEqual(self.client.get(history_url).json()['average_price'], 900)
        Product.objects.filter(pk=self.item.pk).update(is_active=False)
        self.assertEqual(self.client.get(history_url).status_code, 404)

    def test_comparative_badges_require_distinct_current_stores_and_known_totals(self):
        page = self.client.get(reverse('market_compare', args=[self.item.slug]))
        self.assertContains(page, 'at least two stores')
        self.assertNotContains(page, 'id="market-history-chart"')
        self.assertContains(page, 'A trend needs prices')
        local, = collect_offers(self.item, presentation=False)
        other = replace(local, platform_key='partner', price=900, badges=[])
        summary = rank_offers([local, replace(local), replace(other, stale=True)])
        self.assertIsNone(summary['lowest'])
        self.assertIsNone(summary['best'])
        self.assertFalse(local.badges)
        summary = rank_offers([local, replace(other, shipping=None)])
        self.assertEqual(summary['lowest'], 900)
        self.assertIsNone(summary['best'])
        self.assertIsNone(summary['savings'])


class ShoppingJourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name='Studio')
        cls.item = Product.objects.create(
            category=cls.category, name='Travel Bag', stock=1, price='1250.50',
            comparison_attributes={'gtin': '0123456789012', 'sku': 'BAG-08'},
        )
        cls.empty = Product.objects.create(category=cls.category, name='Large Bag', stock=0, price=1300)

    def test_single_search_filters_and_invalid_bounds(self):
        page = self.client.get(reverse('product_list'), {
            'q': 'Bag', 'category': self.category.slug, 'price_min': '1250.50',
            'price_max': '1400', 'in_stock': '1',
        })
        self.assertEqual(list(page.context['products']), [self.item])
        self.assertContains(page, 'role="search"', count=1)
        self.assertContains(page, 'id="quick-view"')
        self.assertContains(page, 'id="bb-scan-modal"')
        self.assertContains(page, '1 product')
        for low, high in [('9', '3'), ('abc', '1'), ('-1', '0')]:
            page = self.client.get(reverse('product_list'), {'price_min': low, 'price_max': high})
            self.assertContains(page, 'Check your price range')
            self.assertNotContains(page, 'data-quick-view=')

    def test_identifier_search_and_suggestions_agree(self):
        for query in ['0123456789012', 'BAG-08']:
            params = {'q': query}
            page = self.client.get(reverse('product_list'), params)
            self.assertEqual(list(page.context['products']), [self.item])
            suggestions = self.client.get(reverse('product_list'), dict(params, suggest='1'),
                                          HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual([row['id'] for row in suggestions.json()['results']], [self.item.pk])

    def test_promotion_price_on_product_card_and_saved_list(self):
        from datetime import timedelta
        from django.utils import timezone
        from promotions.models import Offer

        Offer.objects.create(product=self.item, discount_percent=20, end_date=timezone.now() + timedelta(days=1))
        self.client.post(reverse('wishlist_toggle', args=[self.item.pk]))
        for route in ('home', 'product_list', 'wishlist'):
            self.assertContains(self.client.get(reverse(route)), '₹1,000.40')

    def test_saved_items_are_kept_when_unavailable_or_already_at_limit(self):
        for item in (self.empty, self.item):
            self.client.post(reverse('wishlist_toggle', args=[item.pk]))
            move = reverse('wishlist_move_to_cart', args=[item.pk])
            self.assertEqual(self.client.get(move).status_code, 405)
            if item.in_stock:
                self.client.post(reverse('cart_add', args=[item.pk]))
            self.assertRedirects(self.client.post(move), reverse('wishlist'))
            self.assertIn(str(item.pk), self.client.session['wishlist'])
        self.assertNotIn(str(self.empty.pk), self.client.session['cart'])
        self.assertEqual(self.client.session['cart'][str(self.item.pk)]['quantity'], 1)

    def test_successful_move_and_checkout_controls(self):
        self.client.post(reverse('wishlist_toggle', args=[self.item.pk]))
        self.assertRedirects(self.client.post(reverse('wishlist_move_to_cart', args=[self.item.pk])), reverse('cart'))
        self.assertNotIn(str(self.item.pk), self.client.session['wishlist'])
        page = self.client.get('/orders/checkout/')
        self.assertContains(page, 'form="checkoutForm" id="place-order"', count=1)
        self.assertContains(page, 'for="checkout-address"')
        self.assertLess(page.content.index(b'id="checkoutTotal"'), page.content.index(b'id="place-order"'))

    def test_empty_sale_page_has_no_active_offer_banner(self):
        page = self.client.get(reverse('flash_sales'))
        self.assertContains(page, 'No active flash sales right now')
        self.assertNotContains(page, 'class="fs-hero"')
        self.assertNotContains(page, 'class="fs-category-bar"')

    def test_wrong_legacy_photo_does_not_hide_correct_gallery_or_replacement(self):
        from .models import MISASSIGNED_PHOTOS

        slug = 'blender-1000w'
        product = Product.objects.create(name='Blender 1000W', slug=slug, stock=2, price='800',
                                         image=MISASSIGNED_PHOTOS[slug])
        self.assertIsNone(product.store_image)
        ProductImage.objects.create(product=product, image='products/verified-photo.jpg')
        self.assertEqual(product.store_image.name, 'products/verified-photo.jpg')
        product.image = 'products/updated-photo.jpg'
        self.assertEqual(len(product.store_images), 2)

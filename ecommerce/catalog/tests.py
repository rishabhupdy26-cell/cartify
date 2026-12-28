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

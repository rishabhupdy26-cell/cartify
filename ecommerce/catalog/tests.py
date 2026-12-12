from django.test import TestCase
from django.urls import reverse

from .models import Category, Product


class SearchPromptTests(TestCase):
    def test_prompts_follow_active_catalog_and_preserve_requested_order(self):
        Category.objects.create(name='Fashion')
        Category.objects.create(name='Electronics')
        Category.objects.create(name='Home & Kitchen', is_active=False)
        Product.objects.create(name='Wool Winter Jacket', price='1000', stock=3)
        Product.objects.create(name='Casual Denim Jeans', price='900', stock=2)
        Product.objects.create(name='Microwave Oven 25L', price='3500', is_active=False)
        url = reverse('search_prompts')

        suggestions = self.client.get(url).json()['suggestions']
        self.assertEqual(suggestions[:4], ['Electronics', 'Fashion', 'Denim Jeans', 'Winter Jackets'])
        self.assertNotIn('Home & Kitchen', suggestions)
        self.assertNotIn('Microwave Ovens', suggestions)

        Category.objects.create(name='Stationery')
        Product.objects.create(name='Canvas Pencil Case', price='250', stock=6)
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

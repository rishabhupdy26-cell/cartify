from decimal import Decimal

from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from catalog.models import Category, Product
from orders.models import Order
from promotions.pricing import get_effective_price, with_store_prices
from users.models import User


class CartResponseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user(username="shopper", email="buyer@example.test")
        category = Category.objects.create(name="Kitchen")
        cls.items = [
            Product.objects.create(category=category, name=f"Mug {i}", stock=12, price=120)
            for i in range(12)
        ]

    def setUp(self):
        self.client.force_login(self.buyer)
        self.client.defaults["HTTP_DNT"] = "1"

    def add(self, item, quantity=1):
        return self.client.post(reverse("cart_add", args=[item.pk]), {"quantity": quantity, "price": "1"},
                                HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def buy(self, item, quantity=1):
        return self.client.post(reverse("buy_now", args=[item.pk]), {"quantity": quantity})

    def test_add_queries_do_not_grow_with_basket_size(self):
        for size in (0, 9):
            session = self.client.session
            session["cart"] = {str(p.pk): {"quantity": 1, "price": "1.00"} for p in self.items[:size]}
            session.save()
            with CaptureQueriesContext(connection) as queries:
                data = self.add(self.items[size], 2).json()
            self.assertEqual(data["cart_count"], size + 2)
            self.assertEqual(Decimal(data["cart_total"]), (size + 2) * 120)
            self.assertLessEqual(len(queries), 12)
            self.assertEqual(sum("catalog_productimage" in q["sql"] for q in queries), 1)
            self.assertEqual(sum("promotions_flashsale" in q["sql"] for q in queries), 1)

    def test_locked_checkout_prices_are_batched_and_fresh(self):
        Product.objects.filter(pk=self.items[0].pk).update(price=95)
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            products = Product.objects.select_for_update().order_by("pk")
            prices = [get_effective_price(p).unit_price for p in with_store_prices(products, checkout=True)]
        self.assertEqual(prices, [95] + [120] * 11)
        self.assertLessEqual(len(queries), 5)

    def test_repeated_buy_now_preserves_regular_cart_and_quantity(self):
        self.add(self.items[0], 3)
        saved = self.client.session["cart"]
        for item in self.items[1:3]:
            self.assertRedirects(self.buy(item, 2), reverse("checkout"), fetch_redirect_response=False)
            self.assertEqual(self.client.get(reverse("checkout")).context["subtotal"], Decimal("240"))
            self.assertEqual(self.client.session["_buy_now_saved_cart"], saved)
            self.assertEqual(list(self.client.session["cart"]), [str(item.pk)])
        cart = self.client.get(reverse("cart"))
        self.assertContains(cart, f'formaction="{reverse("buy_now", args=[self.items[0].pk])}"')
        self.assertEqual(self.client.session["cart"], saved)
        self.assertFalse(Order.objects.exists())

    def test_guest_resumes_after_sign_in_and_rechecks_stock(self):
        self.client.logout()
        product = self.items[0]
        self.assertRedirects(self.buy(product, 3), "/users/login/?next=/cart/buy-now/resume/",
                             fetch_redirect_response=False)
        self.client.force_login(self.buyer)
        Product.objects.filter(pk=product.pk).update(stock=2)
        response = self.client.get(reverse("buy_now_resume"))
        self.assertRedirects(response, reverse("checkout"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["cart"][str(product.pk)]["quantity"], 2)
        self.assertFalse(Order.objects.exists())

    def test_unavailable_products_and_quantity_limit(self):
        item = self.items[0]
        self.assertEqual(self.add(item, 11).status_code, 400)
        Product.objects.filter(pk=item.pk).update(stock=0)
        self.assertEqual(self.add(item).status_code, 400)
        self.assertRedirects(self.buy(item), reverse("product_detail", args=[item.slug]),
                             fetch_redirect_response=False)
        self.assertFalse(self.client.session.get("cart"))

    def test_visible_buy_now_on_recommendations_and_item(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, 'class="pick-buy"')
        self.assertNotContains(home, 'id="bb-page-loader"')
        item = self.items[0]
        detail = self.client.get(reverse("product_detail", args=[item.slug]))
        self.assertContains(detail, f'formaction="{reverse("buy_now", args=[item.pk])}"')
        self.assertContains(detail, 'name="quantity" id="pdpQty"')

"""Flash Sale feature tests.

Covers: activation logic (active / expired / inactive / future), timezone-
aware comparisons, discounted price calculation (percent + fixed), model
validation, cart integration (server-side pricing, stock caps), checkout
snapshotting, the public page states and the admin bulk-create form.
"""
from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalog.models import Category, Product
from orders.models import Order, OrderItem

from .models import Coupon, CouponUsage, DailyCoupon, FlashSale, Offer, SpinWheelReward
from .pricing import get_effective_price

User = get_user_model()


def make_product(name='Widget', price='1000.00', stock=20, **kw):
    return Product.objects.create(
        name=name, slug=name.lower().replace(' ', '-'), description='x',
        price=Decimal(price), stock=stock, **kw,
    )


def make_sale(product, pct=20, start=None, end=None, **kw):
    now = timezone.now()
    return FlashSale.objects.create(
        product=product, discount_percent=pct,
        start_date=start or now - timedelta(hours=1),
        end_date=end or now + timedelta(hours=1),
        **kw,
    )


class FlashSaleActivationTests(TestCase):
    def setUp(self):
        self.product = make_product()

    def test_live_sale_is_listed(self):
        sale = make_sale(self.product)
        self.assertTrue(sale.is_live)
        self.assertEqual(sale.status, 'live')
        self.assertIn(sale, FlashSale.objects.live())

    def test_expired_sale_excluded(self):
        now = timezone.now()
        sale = make_sale(self.product, start=now - timedelta(days=2), end=now - timedelta(hours=1))
        self.assertFalse(sale.is_live)
        self.assertTrue(sale.is_expired)
        self.assertEqual(sale.status, 'expired')
        self.assertNotIn(sale, FlashSale.objects.live())
        self.assertIn(sale, FlashSale.objects.expired())

    def test_future_sale_excluded_but_upcoming(self):
        now = timezone.now()
        sale = make_sale(self.product, start=now + timedelta(hours=2), end=now + timedelta(hours=5))
        self.assertFalse(sale.is_live)
        self.assertTrue(sale.is_upcoming)
        self.assertEqual(sale.status, 'upcoming')
        self.assertNotIn(sale, FlashSale.objects.live())
        self.assertIn(sale, FlashSale.objects.upcoming())

    def test_inactive_sale_excluded(self):
        sale = make_sale(self.product, is_active=False)
        self.assertFalse(sale.is_live)
        self.assertEqual(sale.status, 'inactive')
        self.assertNotIn(sale, FlashSale.objects.live())

    def test_inactive_product_excluded(self):
        self.product.is_active = False
        self.product.save()
        sale = make_sale(self.product)
        self.assertFalse(sale.is_live)
        self.assertNotIn(sale, FlashSale.objects.live())

    def test_end_is_exclusive_and_timezone_aware(self):
        now = timezone.now()
        self.assertTrue(timezone.is_aware(now))
        sale = make_sale(self.product, start=now - timedelta(hours=1), end=now)
        self.assertFalse(sale.is_live)
        self.assertNotIn(sale, FlashSale.objects.live(now))
        self.assertTrue(timezone.is_aware(FlashSale.objects.get(pk=sale.pk).end_date))


class FlashSalePricingTests(TestCase):
    def setUp(self):
        self.product = make_product(price='999.99')

    def test_percent_discount_rounds_half_up(self):
        sale = make_sale(self.product, pct=15)
        # 999.99 * 0.85 = 849.9915 -> 849.99
        self.assertEqual(sale.sale_price, Decimal('849.99'))
        self.assertEqual(sale.savings, Decimal('150.00'))
        self.assertEqual(sale.effective_discount_percent, 15)

    def test_fixed_sale_price(self):
        now = timezone.now()
        sale = FlashSale.objects.create(
            product=self.product, fixed_sale_price=Decimal('499.00'),
            start_date=now - timedelta(hours=1), end_date=now + timedelta(hours=1),
        )
        self.assertEqual(sale.sale_price, Decimal('499.00'))
        self.assertEqual(sale.effective_discount_percent, 50)

    def test_sale_price_never_exceeds_product_price(self):
        now = timezone.now()
        sale = FlashSale.objects.create(
            product=self.product, fixed_sale_price=Decimal('800.00'),
            start_date=now - timedelta(hours=1), end_date=now + timedelta(hours=1),
        )
        self.product.price = Decimal('500.00')
        self.product.save()
        sale.refresh_from_db()
        self.assertEqual(sale.sale_price, Decimal('500.00'))

    def test_effective_price_prefers_flash_sale_over_offer_no_stacking(self):
        make_sale(self.product, pct=20)
        Offer.objects.create(title='O', product=self.product, discount_percent=50,
                             end_date=timezone.now() + timedelta(days=1))
        ep = get_effective_price(self.product)
        self.assertEqual(ep.source, 'flash_sale')
        self.assertEqual(ep.unit_price, Decimal('799.99'))
        self.assertEqual(self.product.display_price, Decimal('799.99'))

    def test_effective_price_falls_back_when_sale_sold_out(self):
        sale = make_sale(self.product, pct=20, stock_limit=2, sold_count=2)
        self.assertTrue(sale.is_sold_out)
        ep = get_effective_price(self.product)
        self.assertEqual(ep.source, 'regular')
        self.assertEqual(ep.unit_price, self.product.price)

    def test_remaining_stock_capped_by_product_stock(self):
        self.product.stock = 3
        self.product.save()
        sale = make_sale(self.product, stock_limit=50)
        self.assertEqual(sale.remaining_stock, 3)


class FlashSaleValidationTests(TestCase):
    def setUp(self):
        self.product = make_product()
        self.now = timezone.now()

    def _sale(self, **kw):
        base = dict(product=self.product, discount_percent=10,
                    start_date=self.now, end_date=self.now + timedelta(hours=1))
        base.update(kw)
        return FlashSale(**base)

    def test_discount_range(self):
        with self.assertRaises(ValidationError):
            self._sale(discount_percent=0).full_clean()
        with self.assertRaises(ValidationError):
            self._sale(discount_percent=100).full_clean()
        self._sale(discount_percent=99).full_clean()

    def test_requires_exactly_one_pricing_mode(self):
        with self.assertRaises(ValidationError):
            self._sale(discount_percent=None, fixed_sale_price=None).full_clean()
        with self.assertRaises(ValidationError):
            self._sale(discount_percent=10, fixed_sale_price=Decimal('5')).full_clean()

    def test_fixed_price_must_be_below_product_price(self):
        with self.assertRaises(ValidationError):
            self._sale(discount_percent=None, fixed_sale_price=self.product.price).full_clean()
        self._sale(discount_percent=None, fixed_sale_price=Decimal('1.00')).full_clean()

    def test_end_after_start(self):
        with self.assertRaises(ValidationError):
            self._sale(end_date=self.now - timedelta(minutes=1)).full_clean()

    def test_overlapping_active_sales_rejected(self):
        make_sale(self.product)
        with self.assertRaises(ValidationError) as ctx:
            self._sale().full_clean()
        self.assertIn('start_date', ctx.exception.message_dict)
        # Non-overlapping window is fine
        self._sale(start_date=self.now + timedelta(days=1), end_date=self.now + timedelta(days=2)).full_clean()
        # Inactive sale may overlap
        self._sale(is_active=False).full_clean()


class FlashSalePageTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Electronics', slug='electronics')
        self.product = make_product(name='USB Hub', price='2000.00', category=self.category)
        self.url = reverse('flash_sales')

    def test_empty_state(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No active flash sales right now')

    def test_live_sale_rendered_with_prices_and_countdown(self):
        sale = make_sale(self.product, pct=25)
        r = self.client.get(self.url)
        self.assertContains(r, 'USB Hub')
        self.assertContains(r, '₹1500.00')
        self.assertContains(r, '₹2000.00')
        self.assertContains(r, 'data-fs-discount="25"')
        self.assertContains(r, 'data-fs-groups="accessories"')
        self.assertContains(r, f'/cart/add/{self.product.id}/')
        # Countdown must carry the real end time as an ISO string WITH a UTC
        # offset (so the browser can compute it unambiguously) — not hardcoded.
        import re
        from datetime import datetime
        found = re.findall(r'data-fs-countdown="([^"]+)"', r.content.decode())
        self.assertTrue(found)
        parsed = [datetime.fromisoformat(v) for v in found]
        self.assertTrue(all(timezone.is_aware(d) for d in parsed))
        # Same instant (offset may be rendered in local time, e.g. +05:30)
        self.assertTrue(any(abs((d - sale.end_date).total_seconds()) < 1 for d in parsed))

    def test_expired_and_future_and_inactive_not_in_live_grid(self):
        now = timezone.now()
        make_sale(self.product, start=now - timedelta(days=2), end=now - timedelta(hours=1))
        p2 = make_product(name='Future Item', category=self.category)
        make_sale(p2, start=now + timedelta(hours=1), end=now + timedelta(hours=3))
        p3 = make_product(name='Inactive Item', category=self.category)
        make_sale(p3, is_active=False)
        r = self.client.get(self.url)
        self.assertEqual(r.context['live_count'], 0)
        self.assertContains(r, 'No active flash sales right now')
        self.assertContains(r, 'Coming up next')
        self.assertContains(r, 'Future Item')
        self.assertContains(r, 'Recently ended')
        self.assertNotContains(r, 'Inactive Item')

    def test_status_api(self):
        sale = make_sale(self.product, pct=10)
        r = self.client.get(reverse('flash_sales_status_api'))
        self.assertEqual(r.status_code, 200)
        data = r.json()['sales'][0]
        self.assertEqual(data['id'], sale.id)
        self.assertEqual(data['sale_price'], '1800.00')
        self.assertTrue(data['is_live'])

    def test_electronics_scope_subcategories_and_upcoming_price_privacy(self):
        headphones = Category.objects.create(name='Headphones', parent=self.category)
        product = make_product(name='Wireless Set', category=headphones)
        make_sale(product)
        outside = make_product(name='Non-electronics product')
        make_sale(outside)
        now = timezone.now()
        upcoming = make_sale(self.product, pct=31, start=now + timedelta(hours=2), end=now + timedelta(hours=3))

        page = self.client.get(self.url)
        self.assertContains(page, 'data-fs-groups="headphones"')
        self.assertContains(page, 'Wireless Set')
        self.assertNotContains(page, outside.name)
        self.assertNotContains(page, '1380.00')
        response = self.client.get(reverse('flash_sales_status_api'), {'electronics': '1'}).json()
        entries = {item['product_id']: item for item in response['sales']}
        self.assertNotIn(outside.pk, entries)
        self.assertEqual(entries[self.product.pk]['id'], upcoming.pk)
        self.assertEqual(entries[self.product.pk]['status'], 'upcoming')
        self.assertNotIn('sale_price', entries[self.product.pk])
        self.assertNotIn('discount_percent', entries[self.product.pk])

    def test_expired_deal_buttons_cannot_fall_back_to_regular_price(self):
        now = timezone.now()
        sale = make_sale(self.product, start=now - timedelta(hours=2), end=now - timedelta(hours=1))
        add = self.client.post(
            reverse('cart_add', args=[self.product.pk]), {'quantity': 1, 'flash_sale': sale.pk},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(add.status_code, 400)
        self.assertFalse(self.client.session.get('cart'))
        buy = self.client.post(reverse('buy_now', args=[self.product.pk]), {'flash_sale': sale.pk})
        self.assertRedirects(buy, self.url)


class CartIntegrationTests(TestCase):
    def setUp(self):
        self.product = make_product(name='Lamp', price='500.00', stock=8)
        self.sale = make_sale(self.product, pct=40, stock_limit=3)
        self.add_url = reverse('cart_add', args=[self.product.id])

    def test_add_uses_sale_price_and_ignores_client_price(self):
        r = self.client.post(self.add_url, {'quantity': 1, 'price': '1.00'},
                             HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['price'], '300.00')
        self.assertEqual(data['price_source'], 'flash_sale')
        self.assertEqual(data['cart_total'], '300.00')

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(self.add_url).status_code, 405)

    def test_stock_limit_enforced(self):
        r = self.client.post(self.add_url, {'quantity': 5}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()['ok'])
        self.assertIn('Only 3', r.json()['error'])
        # fill up to the cap, then one more is rejected
        ok = self.client.post(self.add_url, {'quantity': 3}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(ok.status_code, 200)
        r = self.client.post(self.add_url, {'quantity': 1}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)

    def test_tampered_session_price_is_ignored(self):
        self.client.post(self.add_url, {'quantity': 1})
        session = self.client.session
        session['cart'][str(self.product.id)]['price'] = '0.01'
        session.save()
        r = self.client.get(reverse('cart'))
        self.assertContains(r, '₹300.00')
        self.assertNotContains(r, '₹0.01')

    def test_price_reverts_when_sale_ends(self):
        self.client.post(self.add_url, {'quantity': 1})
        self.sale.end_date = timezone.now() - timedelta(seconds=1)
        self.sale.save()
        r = self.client.get(reverse('cart'))
        self.assertContains(r, '₹500.00')
        self.assertNotContains(r, '₹300.00')

    def test_out_of_stock_rejected(self):
        self.product.stock = 0
        self.product.save()
        r = self.client.post(self.add_url, {'quantity': 1}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)
        self.assertIn('out of stock', r.json()['error'])


class CheckoutIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='buyer', email='b@example.com', password='pw12345678')
        self.product = make_product(name='Kettle', price='1200.00', stock=10)
        self.sale = make_sale(self.product, pct=50, stock_limit=5)
        self.client.login(username='buyer', password='pw12345678')
        self.client.post(reverse('cart_add', args=[self.product.id]), {'quantity': 2})
        checkout = self.client.get(reverse('checkout'))
        self.checkout_token = checkout.context['checkout_token']
        self.quote = checkout.context['quote']

    def _checkout(self):
        return self.client.post(reverse('checkout'), {
            'full_name': 'B', 'email': 'b@example.com', 'phone': '9000000000', 'address': 'a',
            'city': 'c', 'state': 's', 'pincode': '400001', 'payment_method': 'cod',
            'checkout_token': self.checkout_token, 'quote': self.quote,
        })

    def test_order_snapshot_uses_sale_price_and_updates_stock(self):
        r = self._checkout()
        self.assertEqual(r.status_code, 302)
        order = Order.objects.get()
        item = OrderItem.objects.get(order=order)
        self.assertEqual(item.price, Decimal('600.00'))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(order.total_amount, Decimal('1200.00'))
        self.product.refresh_from_db()
        self.sale.refresh_from_db()
        self.assertEqual(self.product.stock, 8)
        self.assertEqual(self.sale.sold_count, 2)
        self.assertEqual(self.sale.remaining_stock, 3)

    def test_checkout_blocks_when_sale_sold_out_meanwhile(self):
        FlashSale.objects.filter(pk=self.sale.pk).update(sold_count=5)
        r = self._checkout()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Order.objects.count(), 0)


class FlatOfferCheckoutTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username='offer-customer', email='offer@example.com')
        self.client.force_login(user)
        self.product = make_product(name='Featured product', price='599.00', image='products/featured.jpg')
        self.offer = Offer.objects.create(
            title='Special offer', product=self.product, discount_amount=Decimal('100.00'),
            end_date=timezone.now() + timedelta(days=1),
        )

    def test_offer_card_cart_buy_now_and_order_share_price(self):
        add_url = reverse('cart_add', args=[self.product.pk])
        buy_url = reverse('buy_now', args=[self.product.pk])
        page = self.client.get(reverse('offers'))
        for text in ('Featured product', 'featured.jpg', '&#8377;100', '599.00', '499.00', add_url, buy_url):
            self.assertContains(page, text)

        response = self.client.post(add_url, {'quantity': 2, 'price': '1.00'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.json()['cart_total'], '998.00')
        self.assertRedirects(self.client.post(buy_url, {'quantity': 1}), reverse('checkout'))
        checkout = self.client.get(reverse('checkout'))
        self.assertEqual(checkout.context['subtotal'], Decimal('499.00'))
        self.client.post(reverse('checkout'), {
            'full_name': 'Offer Customer', 'email': 'offer@example.com', 'phone': '9000000000',
            'address': 'Street', 'city': 'City', 'state': 'State', 'pincode': '123456',
            'payment_method': 'cod',
            'checkout_token': checkout.context['checkout_token'], 'quote': checkout.context['quote'],
        })
        self.assertEqual(OrderItem.objects.get().price, Decimal('499.00'))
        self.assertEqual(Order.objects.get().total_amount, Decimal('499.00'))
        restored_cart = self.client.get(reverse('cart')).context['cart']
        self.assertEqual(restored_cart.get_total(), Decimal('998.00'))

    def test_expired_and_shadowed_offers_do_not_advertise_a_different_price(self):
        make_sale(self.product, pct=50)
        self.assertNotContains(self.client.get(reverse('offers')), 'Featured product')
        FlashSale.objects.all().delete()
        self.offer.end_date = timezone.now() - timedelta(seconds=1)
        self.offer.save(update_fields=['end_date'])
        self.assertNotContains(self.client.get(reverse('offers')), 'Featured product')
        self.assertEqual(get_effective_price(self.product).unit_price, Decimal('599.00'))


class CouponCheckoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='coupon-customer', email='buyer@example.com')
        self.client.force_login(self.user)
        self.product = make_product(name='Coupon Product')
        self.add_to_cart()
        self.checkout_url = reverse('checkout')
        self.apply_url = reverse('apply_coupon_code_api')
        self.remove_url = reverse('remove_coupon_code_api')
        self.details = {
            'full_name': 'Coupon Customer', 'email': 'buyer@example.com', 'phone': '9000000000',
            'address': 'Street', 'city': 'City', 'state': 'State', 'pincode': '100001',
            'payment_method': 'cod',
        }

    def add_to_cart(self, quantity=1):
        self.client.post(reverse('cart_add', args=[self.product.pk]), {'quantity': quantity})

    def coupon(self, code='STORE-TEST', **overrides):
        now = timezone.now()
        return Coupon.objects.create(**{
            'code': code, 'discount_type': 'fixed', 'discount_value': Decimal('100'),
            'start_date': now - timedelta(days=2), 'expiry_date': now + timedelta(days=1),
            **overrides,
        })

    def checkout_data(self, **overrides):
        page = self.client.get(self.checkout_url)
        return {
            **self.details, **overrides,
            'checkout_token': page.context['checkout_token'], 'quote': page.context['quote'],
        }

    def apply(self, coupon, **fields):
        return self.client.post(self.apply_url, {'code': coupon.code, **fields})

    def test_fixed_application_refresh_cart_navigation_and_removal(self):
        coupon = self.coupon()
        response = self.client.post(self.apply_url, {'code': f' {coupon.code.lower()} '})
        self.assertEqual(response.json()['discount'], '100.00')
        self.assertEqual(response.json()['total_after_discount'], '900.00')
        self.client.get(reverse('cart'))
        for _ in range(2):
            checkout = self.client.get(self.checkout_url)
            self.assertContains(checkout, 'Apply Coupon')
            self.assertContains(checkout, 'id="checkoutTotal"')
            self.assertEqual(checkout.context['coupon_code'], coupon.code)
            self.assertEqual(checkout.context['total_after_discount'], Decimal('900.00'))
        removal = self.client.post(self.remove_url).json()
        self.assertEqual(removal['total_after_discount'], '1000.00')
        self.assertFalse(removal['has_coupon'])
        self.assertEqual(coupon.usage_count, 0)
        self.assertEqual(self.client.get(self.checkout_url).context['coupon_code'], '')

    def test_invalid_expired_inactive_future_and_minimum(self):
        cases = [
            ('MISSING', 'Invalid coupon'),
            (self.coupon('EXPIRED', expiry_date=timezone.now() - timedelta(days=1)).code, 'expired'),
            (self.coupon('INACTIVE', is_active=False).code, 'active'),
            (self.coupon('FUTURE', start_date=timezone.now() + timedelta(hours=1)).code, 'active'),
            (self.coupon('MINIMUM', min_order_amount=Decimal('1000.01')).code, 'Minimum order amount'),
        ]
        for code, error in cases:
            with self.subTest(code=code):
                response = self.client.post(self.apply_url, {'code': code})
                self.assertEqual(response.status_code, 400)
                self.assertIn(error, response.json()['error'])
        self.assertNotIn('applied_coupon', self.client.session)

    def test_percentage_rounding_cap_and_full_subtotal_discount(self):
        self.product.price = Decimal('1000.05')
        self.product.save(update_fields=['price'])
        percentage = self.coupon('PERCENT', discount_type='percent', discount_value=Decimal('10'))
        self.assertEqual(self.apply(percentage).json()['discount'], '100.01')
        percentage.max_discount_limit = Decimal('60')
        percentage.save()
        self.assertEqual(self.apply(percentage).json()['discount'], '60.00')
        fixed = self.coupon('OVER', discount_value=Decimal('2000'))
        self.assertEqual(self.apply(fixed).json()['total_after_discount'], '0.00')
        self.client.get(reverse('cart'))
        response = self.client.post(self.checkout_url, self.checkout_data(payment_method='card'))
        order = Order.objects.get()
        self.assertEqual(order.total_amount, Decimal('0.00'))
        self.assertEqual(order.payment_status, 'paid')
        self.assertRedirects(response, reverse('order_success', args=[order.pk]))

    def test_my_coupons_apply_redirect_and_empty_cart_selection(self):
        coupon = self.coupon(min_order_amount=Decimal('500'))
        page = self.client.get(reverse('my_coupons'))
        self.assertContains(page, coupon.code)
        self.assertContains(page, 'value="my_coupons"')
        self.assertRedirects(self.apply(coupon, destination='my_coupons'), self.checkout_url)
        self.assertEqual(Order.objects.count(), 0)
        self.client.post(reverse('cart_remove', args=[self.product.pk]))
        self.assertRedirects(self.apply(coupon, destination='my_coupons'), reverse('my_coupons'))
        self.add_to_cart()
        self.assertEqual(self.client.get(self.checkout_url).context['coupon_code'], coupon.code)

    def test_checkout_form_fallback_applies_and_removes_without_ordering(self):
        coupon = self.coupon()
        self.assertRedirects(self.apply(coupon, destination='checkout'), self.checkout_url)
        self.assertContains(self.client.get(self.checkout_url), 'id="checkoutCouponCode"')
        self.assertRedirects(
            self.client.post(self.remove_url, {'destination': 'checkout'}), self.checkout_url,
        )
        self.assertFalse(Order.objects.exists())

    def test_spin_coupon_is_generated_applied_and_private(self):
        SpinWheelReward.objects.update(is_active=False)
        SpinWheelReward.objects.create(label='Test spin reward', reward_type='flat_coupon', value=35)
        spin = self.client.post(reverse('spin_wheel_api')).json()
        code = spin['coupon_code']
        self.assertTrue(code)
        coupon = Coupon.objects.get(code=code)
        outsider = Client()
        outsider.force_login(User.objects.create_user(username='outsider', email='outsider@example.com'))
        self.assertNotContains(outsider.get(reverse('my_coupons')), code)
        self.assertEqual(outsider.post(self.apply_url, {'code': code}).status_code, 400)
        self.assertEqual(self.apply(coupon).json()['discount'], '35.00')
        self.client.post(self.checkout_url, self.checkout_data())
        self.assertEqual(Order.objects.get().coupon_code, code)
        self.assertEqual(coupon.usage_count, 1)

    def test_daily_coupon_claim_redemption_and_cancellation(self):
        claim = self.client.post(reverse('claim_daily_coupon_api')).json()
        coupon = DailyCoupon.objects.get(code=claim['code'])
        self.assertEqual(self.client.post(reverse('claim_daily_coupon_api')).status_code, 400)
        applied = self.client.post(reverse('apply_coupon_api'), {'code': coupon.code}).json()
        self.assertEqual(Decimal(applied['discount']), Decimal(10 * coupon.discount_percent))
        self.client.post(self.checkout_url, self.checkout_data())
        order = Order.objects.get()
        self.assertEqual(order.daily_coupon, coupon)
        self.assertEqual(coupon.redemption_status, 'used')
        self.add_to_cart()
        self.assertEqual(self.apply(coupon).status_code, 400)
        order.status = 'cancelled'
        order.save(update_fields=['status'])
        self.assertTrue(coupon.is_valid)
        self.assertEqual(self.apply(coupon).status_code, 200)

    def test_order_snapshot_usage_and_replayed_checkout(self):
        coupon = self.coupon()
        self.apply(coupon)
        data = self.checkout_data(discount_amount='999.99', total_amount='0.01')
        response = self.client.post(self.checkout_url, data)
        order = Order.objects.get()
        self.assertEqual(order.total_amount, Decimal('900.00'))
        self.assertEqual(order.coupon_code, coupon.code)
        self.assertEqual(order.discount_amount, Decimal('100.00'))
        self.assertEqual(CouponUsage.objects.get(order=order).discount_amount, order.discount_amount)
        self.assertEqual(coupon.usage_count, 1)
        self.assertContains(self.client.get(reverse('my_coupons')), reverse('order_detail', args=[order.pk]))

        self.add_to_cart()
        replay = self.client.post(self.checkout_url, data)
        self.assertEqual(replay['Location'], response['Location'])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(coupon.usage_count, 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 19)
        self.assertEqual(self.apply(coupon).status_code, 400)

    def test_coupon_revalidated_at_submit_and_changed_total_requires_review(self):
        coupon = self.coupon()
        self.apply(coupon)
        data = self.checkout_data()
        coupon.discount_value = Decimal('10')
        coupon.save()
        review = self.client.post(self.checkout_url, data)
        self.assertContains(review, 'total changed')
        self.assertEqual(review.context['total_after_discount'], Decimal('990.00'))
        coupon.is_active = False
        coupon.save()
        invalid = self.client.post(self.checkout_url, data)
        self.assertContains(invalid, 'This coupon is inactive.')
        self.assertFalse(Order.objects.exists())
        self.assertEqual(coupon.usage_count, 0)

    def test_cart_subtotal_change_revalidates_minimum(self):
        coupon = self.coupon(min_order_amount=Decimal('1500'))
        self.add_to_cart()
        self.apply(coupon)
        self.client.post(reverse('cart_update', args=[self.product.pk]), {'quantity': 1})
        checkout = self.client.get(self.checkout_url)
        self.assertContains(checkout, 'Minimum order amount')
        self.assertEqual(checkout.context['total_after_discount'], Decimal('1000.00'))

    def test_order_failure_rolls_back_order_stock_and_usage(self):
        coupon = self.coupon()
        self.apply(coupon)
        data = self.checkout_data()
        with patch('orders.views.OrderItem.objects.create', side_effect=RuntimeError('write failed')):
            with self.assertRaisesMessage(RuntimeError, 'write failed'):
                self.client.post(self.checkout_url, data)
        self.assertFalse(Order.objects.exists())
        self.assertEqual(coupon.usage_count, 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 20)
        self.client.post(self.checkout_url, data)
        self.assertEqual(coupon.usage_count, 1)

    @override_settings(IS_PRODUCTION=False, RAZORPAY_TEST_KEY_ID='rzp_test_checkout', RAZORPAY_TEST_KEY_SECRET='test-secret')
    @patch('payments.razorpay._request')
    def test_card_reservation_failed_payment_success_and_cancellation(self, gateway):
        coupon = self.coupon(usage_limit=1)
        self.apply(coupon)
        self.client.post(self.checkout_url, self.checkout_data(payment_method='card'))
        order = Order.objects.get()
        payment_url = reverse('payment', args=[order.pk])
        self.assertEqual(coupon.usage_count, 0)
        self.assertContains(self.client.post(payment_url, {'action': 'verify'}), 'Start a Razorpay payment first')
        self.assertEqual(coupon.usage_count, 0)

        outsider = Client()
        outsider.force_login(User.objects.create_user(username='second-buyer', email='second@example.com'))
        outsider.post(reverse('cart_add', args=[self.product.pk]), {'quantity': 1})
        self.assertEqual(outsider.get(payment_url).status_code, 404)
        self.assertEqual(outsider.post(self.apply_url, {'code': coupon.code}).status_code, 400)
        gateway.return_value = {'id': 'order_example'}
        self.assertRedirects(self.client.post(payment_url, {'action': 'start'}), payment_url)
        gateway.return_value = {'id': 'pay_example', 'order_id': 'order_example', 'amount': 90000,
                                'currency': 'INR', 'status': 'captured'}
        fields = {'action': 'verify', 'razorpay_order_id': 'order_example', 'razorpay_payment_id': 'pay_example',
                  'razorpay_signature': hmac.new(b'test-secret', b'order_example|pay_example', hashlib.sha256).hexdigest()}
        for _ in range(2):
            self.assertRedirects(
                self.client.post(payment_url, fields),
                reverse('order_success', args=[order.pk]),
            )
        self.assertEqual(coupon.usage_count, 1)
        order.status = 'cancelled'
        order.save(update_fields=['status'])
        self.assertEqual(coupon.usage_count, 0)
        self.assertContains(self.client.post(payment_url, fields), 'Payment is unavailable')
        self.assertEqual(outsider.post(self.apply_url, {'code': coupon.code}).status_code, 200)

    @override_settings(IS_PRODUCTION=False, RAZORPAY_TEST_KEY_ID='rzp_test_checkout', RAZORPAY_TEST_KEY_SECRET='test-secret')
    def test_terminal_card_failure_releases_daily_coupon(self):
        coupon = DailyCoupon.objects.create(user=self.user, discount_percent=10)
        self.apply(coupon)
        self.client.post(self.checkout_url, self.checkout_data(payment_method='card'))
        order = Order.objects.get()
        self.assertEqual(coupon.redemption_status, 'reserved')
        order.payment_status = 'failed'
        order.save(update_fields=['payment_status'])
        self.add_to_cart()
        self.assertEqual(self.apply(coupon).status_code, 200)
        response = self.client.post(reverse('payment', args=[order.pk]), {'action': 'start'})
        self.assertContains(response, 'Payment is unavailable')
        self.assertEqual(coupon.redemption_status, '')

    def test_csrf_and_guest_authentication(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.apply_url, {'code': self.coupon().code}).status_code, 403)
        self.assertEqual(client.post(self.remove_url).status_code, 403)
        guest = Client()
        self.assertEqual(guest.post(self.apply_url, {'code': 'STORE-TEST'}).status_code, 302)
        self.assertNotIn('applied_coupon', guest.session)

    def test_guest_checkout_uses_session_bound_token(self):
        guest = Client()
        guest.post(reverse('cart_add', args=[self.product.pk]), {'quantity': 1})
        page = guest.get(self.checkout_url)
        self.assertRedirects(guest.post(self.checkout_url, self.details), self.checkout_url)
        self.assertFalse(Order.objects.exists())
        data = {
            **self.details, 'checkout_token': page.context['checkout_token'], 'quote': page.context['quote'],
        }
        order_page = guest.post(self.checkout_url, data)
        order = Order.objects.get()
        self.assertIsNone(order.user_id)
        self.assertRedirects(order_page, reverse('order_success', args=[order.pk]))
        self.assertEqual(Client().get(order_page['Location']).status_code, 404)


class AdminBulkCreateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='root', email='r@example.com', password='pw12345678')
        self.p1 = make_product(name='A1', price='100.00')
        self.p2 = make_product(name='A2', price='50.00')
        self.client.login(username='root', password='pw12345678')
        self.url = reverse('admin:promotions_flashsale_bulk_create')

    def test_bulk_create_creates_one_sale_per_product(self):
        start = timezone.localtime(timezone.now())
        r = self.client.post(self.url, {
            'products': [self.p1.id, self.p2.id],
            'discount_percent': 30,
            'start_date': start.strftime('%Y-%m-%dT%H:%M'),
            'end_date': (start + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'stock_limit': 0, 'is_active': 'on',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(FlashSale.objects.count(), 2)
        self.assertEqual(FlashSale.objects.live().count(), 2)

    def test_bulk_create_rejects_invalid_fixed_price(self):
        start = timezone.localtime(timezone.now())
        r = self.client.post(self.url, {
            'products': [self.p1.id, self.p2.id],
            'fixed_sale_price': '75.00',   # above p2's price
            'start_date': start.strftime('%Y-%m-%dT%H:%M'),
            'end_date': (start + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'stock_limit': 0, 'is_active': 'on',
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(FlashSale.objects.count(), 0)
        self.assertContains(r, 'A2')

    def test_non_staff_cannot_access(self):
        self.client.logout()
        User.objects.create_user(username='u', email='u@example.com', password='pw12345678')
        self.client.login(username='u', password='pw12345678')
        r = self.client.get(self.url)
        self.assertIn(r.status_code, (302, 403))

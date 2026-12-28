"""Synthetic records only. No checkout or external mail delivery."""
import uuid
from unittest.mock import patch

from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from order_tracking.models import DeliveryAgent, DeliveryLocation, OrderTracking
from users.models import User
from .forms import CheckoutForm
from .models import Order
from .receipts import schedule_receipt


class CheckoutValidationTests(TestCase):
    def test_mobile_and_pincode(self):
        data = dict(full_name="Test", address="Fixture", city="Mumbai", state="Maharashtra",
                    email="buyer@example.test", payment_method="cod")
        form = CheckoutForm({**data, "phone": "+91 98765-43210", "pincode": "400001"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["phone"], "9876543210")
        for phone, pin in [("abc", "ABCDEF"), ("1234567890", "000000"), ("789", "12345")]:
            form = CheckoutForm({**data, "phone": phone, "pincode": pin})
            self.assertEqual(set(form.errors), {"phone", "pincode"})


class OrderAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="buyer", email="owner@example.test")
        cls.other = User.objects.create_user(username="other", email="other@example.test")
        cls.guest = Order.objects.create(checkout_id=uuid.uuid4(), total_amount=100,
                                         email="guest@example.test", status="confirmed", address="Private Lane")
        cls.order = Order.objects.create(user=cls.owner, total_amount=150, status="shipped")

    def test_confirmation_and_guest_tracking_require_checkout_session(self):
        success = reverse("order_success", args=[self.guest.pk])
        status = reverse("track_order", args=[self.guest.pk])
        for url in (success, status):
            self.assertEqual(self.client.get(url).status_code, 404)
        session = self.client.session
        session["guest_checkout_orders"] = [self.guest.pk]
        session.save()
        self.assertContains(self.client.get(success), status)
        self.assertContains(self.client.get(status), self.guest.order_number)
        self.assertFalse(OrderTracking.objects.exists())
        Order.objects.filter(pk=self.guest.pk).update(checkout_id=None)
        self.assertEqual(self.client.get(success).status_code, 404)

    @patch("orders.receipts.account_mail.send", return_value=True)
    def test_signed_link_is_status_only_expires_and_rejects_other_orders(self, send):
        with self.captureOnCommitCallbacks(execute=True):
            schedule_receipt(RequestFactory().get("/"), self.guest)
            send.assert_not_called()
        self.assertEqual(send.call_count, 1)
        path = send.call_args.args[2].split("http://testserver")[1].splitlines()[0]
        status = reverse("track_order", args=[self.guest.pk])
        self.assertRedirects(self.client.get(path), status, fetch_redirect_response=False)
        response = self.client.get(status)
        self.assertContains(response, self.guest.order_number)
        self.assertNotContains(response, self.guest.address)
        self.assertEqual(self.client.get(reverse("order_success", args=[self.guest.pk])).status_code, 404)
        self.assertEqual(Client().get(path + "x").status_code, 404)
        other = Order.objects.create(checkout_id=uuid.uuid4(), total_amount=200)
        self.assertEqual(Client().get(path.replace(status, reverse("track_order", args=[other.pk]))).status_code, 404)
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 31 * 86400):
            self.assertEqual(Client().get(path).status_code, 404)
            self.assertEqual(self.client.get(status).status_code, 404)

    def test_unpaid_card_cannot_show_confirmation(self):
        self.client.force_login(self.owner)
        Order.objects.filter(pk=self.order.pk).update(payment_method="card", status="pending")
        response = self.client.get(reverse("order_success", args=[self.order.pk]))
        self.assertRedirects(response, reverse("payment", args=[self.order.pk]), fetch_redirect_response=False)

    def test_tracking_never_uses_unconfirmed_or_cross_order_positions(self):
        api = reverse("api_tracking_data", args=[self.order.pk])
        page = reverse("track_order", args=[self.order.pk])
        update = reverse("api_update_location", args=[self.order.pk])
        self.client.force_login(self.other)
        for url in (api, page):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(update).status_code, 403)
        self.assertContains(self.client.get(page), "No confirmed delivery estimate")
        self.assertFalse(OrderTracking.objects.exists())
        agent = DeliveryAgent.objects.create(name="Test agent")
        record = OrderTracking.objects.create(order=self.order, agent=agent, estimated_delivery_time=timezone.now())
        DeliveryLocation.objects.create(agent=agent, order=self.guest, latitude=1, longitude=2)
        self.assertIsNone(self.client.get(api).json()["estimated_delivery_time"])
        record.details_confirmed = True
        record.save()
        self.assertIsNone(self.client.get(api).json()["driver_location"])
        DeliveryLocation.objects.create(agent=agent, order=self.order, latitude=3, longitude=4)
        self.assertEqual(float(self.client.get(api).json()["driver_location"]["lat"]), 3)

    def test_returns_empty_search_and_sign_in(self):
        url = reverse("returns")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(url), "No returns")
        self.assertContains(self.client.get(url, {"q": self.order.order_number}), "No matching requests")

"""Synthetic records only. No checkout or external mail delivery."""
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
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

    def test_receipt_shows_tracking_on_first_view_without_creating_tracking_data(self):
        url = reverse("order_success", args=[self.order.pk])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        Order.objects.filter(pk=self.order.pk).update(status="confirmed", payment_method="cod")
        response = self.client.get(url)
        self.assertContains(response, "Order confirmed")
        self.assertContains(response, "No confirmed delivery estimate")
        self.assertContains(response, "Awaiting assignment")
        self.assertContains(response, "Order progress", count=1)
        self.assertContains(response, 'aria-current="step"', count=1)
        self.assertContains(response, reverse("api_tracking_data", args=[self.order.pk]))
        self.assertNotContains(response, "demo-pins")
        self.assertNotContains(response, 'href="tel:')
        self.assertLess(response.content.index(b"Delivery map"), response.content.index(b'id="receipt"'))
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(OrderTracking.objects.exists())

    def test_guest_receipt_has_progress_without_courier_or_tracking_api(self):
        session = self.client.session
        session["guest_checkout_orders"] = [self.guest.pk]
        session.save()
        agent = DeliveryAgent.objects.create(name="Restricted courier", dispatch_phone="1234567890")
        OrderTracking.objects.create(order=self.guest, agent=agent, details_confirmed=True,
                                     destination_confirmed=True, delivery_latitude=19.123456, delivery_longitude=72)
        response = self.client.get(reverse("order_success", args=[self.guest.pk]))
        self.assertContains(response, "Order progress")
        self.assertContains(response, "Guest tracking")
        self.assertContains(response, "Route illustration")
        for marker in (agent.name, "19.123456", "/orders/track/api/", "tel:1234567890", "demo-pins"):
            self.assertNotContains(response, marker)

    def test_paid_confirmation_reuses_window_and_clears_map_for_terminal_orders(self):
        self.client.force_login(self.owner)
        url = reverse("order_success", args=[self.order.pk])
        Order.objects.filter(pk=self.order.pk).update(payment_method="card", payment_status="paid")
        start = datetime(2037, 1, 1, 9, tzinfo=ZoneInfo("Asia/Kolkata"))
        record = OrderTracking.objects.create(order=self.order, window_start=start,
                                             estimated_delivery_time=start + timedelta(hours=14))
        self.assertNotContains(self.client.get(url), "1 Jan 2037")
        record.details_confirmed = True
        record.save()
        response = self.client.get(url)
        for label in ("1 Jan 2037", "9:00 AM", "11:00 PM", "Order progress", "Delivery map"):
            self.assertContains(response, label)
        for status in ("delivered", "cancelled"):
            Order.objects.filter(pk=self.order.pk).update(status=status)
            response = self.client.get(url)
            self.assertNotContains(response, "data-tracking-url")
            self.assertNotContains(response, "1 Jan 2037")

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

    def test_map_waits_for_dispatch_and_hides_after_delivery(self):
        self.client.force_login(self.owner)
        page = reverse("track_order", args=[self.order.pk])
        api = reverse("api_tracking_data", args=[self.order.pk])
        agent = DeliveryAgent.objects.create(name="Courier")
        OrderTracking.objects.create(order=self.order, agent=agent, details_confirmed=True)
        DeliveryLocation.objects.create(order=self.order, agent=agent, latitude=20, longitude=75)
        for status in ("confirmed", "packed", "shipped", "out_for_delivery", "delivered", "cancelled"):
            Order.objects.filter(pk=self.order.pk).update(status=status)
            response = self.client.get(page)
            data = self.client.get(api).json()
            self.assertEqual(data["driver_location"] is not None, status in ("shipped", "out_for_delivery"))
            if status in ("cancelled", "delivered"):
                self.assertNotContains(response, "data-tracking-url")
            else:
                self.assertContains(response, f'data-tracking-url="{api}"')
                self.assertContains(response, "js/order_tracking.js")
                self.assertContains(response, "css/order_tracking.css")
                self.assertEqual(response["Referrer-Policy"], "no-referrer")

    def test_map_never_embeds_legacy_or_receipt_coordinates(self):
        agent = DeliveryAgent.objects.create(name="Courier")
        for order in (self.order, self.guest):
            OrderTracking.objects.create(order=order, agent=agent, delivery_latitude=19.123456,
                                         delivery_longitude=72.123456, details_confirmed=False)
        DeliveryLocation.objects.create(agent=agent, latitude=19.123456, longitude=72.123456)
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(reverse("track_order", args=[self.order.pk])), "19.123456")
        self.assertIsNone(self.client.get(reverse("api_tracking_data", args=[self.order.pk])).json()["driver_location"])
        browser = Client()
        session = browser.session
        session["guest_checkout_orders"] = [self.guest.pk]
        session.save()
        guest_page = browser.get(reverse("track_order", args=[self.guest.pk]))
        self.assertNotContains(guest_page, "data-tracking-url")
        self.assertNotContains(guest_page, "19.123456")

    def test_map_rejects_invalid_coordinates_and_other_agents(self):
        self.client.force_login(self.owner)
        agent = DeliveryAgent.objects.create(name="Courier")
        other = DeliveryAgent.objects.create(name="Different courier")
        OrderTracking.objects.create(order=self.order, agent=agent, details_confirmed=True)
        api = reverse("api_tracking_data", args=[self.order.pk])
        DeliveryLocation.objects.create(order=self.order, agent=other, latitude=12, longitude=77)
        self.assertIsNone(self.client.get(api).json()["driver_location"])
        DeliveryLocation.objects.create(order=self.order, agent=agent, latitude=91, longitude=77)
        self.assertIsNone(self.client.get(api).json()["driver_location"])

    def test_window_display_contact_and_destination_privacy(self):
        self.client.force_login(self.owner)
        page = reverse("track_order", args=[self.order.pk])
        api = reverse("api_tracking_data", args=[self.order.pk])
        agent = DeliveryAgent.objects.create(name="Parcel Partner", phone="private_number",
                                             dispatch_phone="+910000000000")
        start = datetime(2037, 1, 1, 9, tzinfo=ZoneInfo("Asia/Kolkata"))
        tracking = OrderTracking.objects.create(
            order=self.order, agent=agent, window_start=start,
            estimated_delivery_time=start + timedelta(hours=14), delivery_latitude=19, delivery_longitude=73,
        )
        response = self.client.get(page)
        self.assertNotContains(response, "Parcel Partner")
        self.assertNotContains(response, "1 Jan 2037")
        self.assertIsNone(self.client.get(api).json()["destination"])
        tracking.details_confirmed = True
        tracking.save()
        response = self.client.get(page)
        for label in ("9:00 AM", "11:00 PM", "1 Jan 2037", "Parcel Partner"):
            self.assertContains(response, label)
        self.assertNotContains(response, 'href="tel:')
        self.assertIsNone(self.client.get(api).json()["destination"])
        tracking.destination_confirmed = True
        tracking.save()
        Order.objects.filter(pk=self.order.pk).update(status="out_for_delivery")
        self.assertEqual(self.client.get(api).json()["destination"], {"lat": 19, "lng": 73})
        response = self.client.get(page)
        self.assertContains(response, 'href="tel:+910000000000"')
        self.assertNotContains(response, agent.phone)
        Order.objects.filter(pk=self.order.pk).update(status="delivered")
        self.assertNotContains(self.client.get(page), agent.name)
        self.assertIsNone(self.client.get(api).json()["destination"])

    def test_window_validation_and_overdue_estimate(self):
        self.client.force_login(self.owner)
        start = timezone.now() - timedelta(days=2)
        tracking = OrderTracking(order=self.order, details_confirmed=True, window_start=start)
        with self.assertRaises(ValidationError):
            tracking.full_clean()
        tracking.estimated_delivery_time = start - timedelta(minutes=10)
        with self.assertRaises(ValidationError):
            tracking.full_clean()
        tracking.estimated_delivery_time = start + timedelta(hours=1)
        tracking.save()
        self.assertContains(self.client.get(reverse("track_order", args=[self.order.pk])), "Awaiting a new estimate")

    def test_public_tracking_guide_is_separate_from_customer_locations(self):
        with self.settings(DEBUG=False):
            for name in ("tracking_guide", "tracking_preview"):
                response = self.client.get(reverse(name))
                for label in ("Example order", "Illustrated route", "Order progress", "Mumbai"):
                    self.assertContains(response, label)
                for label in ("Demo", "data-tracking-url", self.order.order_number, self.guest.address, 'href="tel:'):
                    self.assertNotContains(response, label)
            sample = self.client.get(reverse("tracking_guide"), {"checkout": "1"})
            self.assertContains(sample, "Confirmed")
            self.assertContains(sample, "9:00 AM")
            self.assertContains(sample, "11:00 PM")
            self.assertEqual(Order.objects.count(), 2)
            self.assertFalse(OrderTracking.objects.exists())

    def test_tracking_entry_scopes_active_orders_and_ignores_unpaid_and_test_orders(self):
        entry = reverse("track_latest")
        self.assertRedirects(self.client.get(entry), reverse("tracking_guide"))
        session = self.client.session
        session["guest_checkout_orders"] = [self.guest.pk]
        session.save()
        self.assertRedirects(self.client.get(entry), reverse("track_order", args=[self.guest.pk]))
        self.client.force_login(self.owner)
        Order.objects.create(user=self.owner, total_amount=100, status="confirmed", payment_demo=True)
        Order.objects.create(user=self.owner, total_amount=100, status="pending")
        self.assertRedirects(self.client.get(entry), reverse("track_order", args=[self.order.pk]))
        self.assertContains(self.client.get(reverse("my_orders")), "Track " + self.order.order_number)
        self.client.force_login(self.other)
        self.assertRedirects(self.client.get(entry), reverse("my_orders"))

    def test_order_details_and_tracking_show_route_without_simulating_gps(self):
        detail = reverse("order_detail", args=[self.order.pk])
        Order.objects.filter(pk=self.order.pk).update(city="Test City", status="confirmed")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_login(self.owner)
        for page in (detail, reverse("track_order", args=[self.order.pk]), reverse("order_success", args=[self.order.pk])):
            response = self.client.get(page)
            for marker in ("Test City", "Route illustration", "Order progress", "Awaiting assignment", "data-tracking-url"):
                self.assertContains(response, marker)
            for marker in ("Illustrated route", "Demo preview", "Example order", "Cartify courier"):
                self.assertNotContains(response, marker)
            self.assertIn("no-store", response["Cache-Control"])
        self.assertIsNone(self.client.get(reverse("api_tracking_data", args=[self.order.pk])).json()["driver_location"])

    def test_estimate_uses_recent_deliveries_only_when_supported(self):
        from orders.analytics_models import AnalyticsEvent
        self.client.force_login(self.owner)
        page = reverse("track_order", args=[self.order.pk])
        Order.objects.filter(pk=self.order.pk).update(state="Maharashtra")
        now = timezone.now()
        for i in range(6):
            completed = Order.objects.create(status="delivered", total_amount=100,
                                             state="Maharashtra", payment_demo=(i == 0))
            Order.objects.filter(pk=completed.pk).update(created_at=now - timedelta(days=4))
            AnalyticsEvent.objects.update_or_create(
                order=completed, kind=AnalyticsEvent.Kind.COMPLETE,
                defaults={"occurred_at": now - timedelta(days=1), "dedupe": str(i)},
            )
            if i == 4:
                self.assertNotContains(self.client.get(page), "Based on recent deliveries")
        self.assertContains(self.client.get(page), "Based on recent deliveries")
        OrderTracking.objects.create(order=self.order, estimated_delivery_time=now + timedelta(days=2),
                                     details_confirmed=True)
        self.assertNotContains(self.client.get(page), "Based on recent deliveries")

    def test_returns_empty_search_and_sign_in(self):
        url = reverse("returns")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(url), "No returns")
        self.assertContains(self.client.get(url, {"q": self.order.order_number}), "No matching requests")

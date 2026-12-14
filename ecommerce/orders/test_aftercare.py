from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from catalog.models import Category, Product
from order_tracking.models import DeliveryAgent
from payments.models import Payment
from payments.upi import customer_action
from shopping_assistant.shop import run_tool

from .aftercare import DeliveryRecord, ReturnPolicy, ReturnRequest
from .analytics.filters import Selection
from .analytics.reports import make_reports
from .models import Order, OrderItem
from .return_service import advance, eligibility, photographs, submit


class Returns(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(username="customer1", email="a@example.test")
        self.staff = User.objects.create_user(
            username="staff1", email="b@example.test", is_staff=True, is_superuser=True
        )
        self.other = User.objects.create_user(username="other1", email="c@example.test")
        self.order = Order.objects.create(
            user=self.user,
            status="delivered",
            address="Test address",
            total_amount=199,
            discount_amount=1,
            payment_method="cod",
        )
        self.record = DeliveryRecord.objects.create(order=self.order, delivered=timezone.now())
        self.product = Product.objects.create(
            name="Book", stock=3, price=800, category=Category.objects.create(name="Books")
        )
        self.item = OrderItem.objects.create(
            order=self.order, product=self.product, quantity=2, price=100, product_name="Book"
        )
        self.date = timezone.localdate() + timedelta(days=1)
        self.agent = DeliveryAgent.objects.create(name="Agent")
        self.client.force_login(self.user)

    def test_empty_return_history_and_staff_queue(self):
        response = self.client.get(reverse("returns"))
        self.assertContains(response, "No returns or refunds yet")
        self.assertContains(response, "View my orders")
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("return_admin")), "No return requests yet")

    def test_filters_with_no_matches_render_the_list(self):
        case = self.create()
        for user, route in [(self.user, "returns"), (self.staff, "return_admin")]:
            self.client.force_login(user)
            for params in [{"q": "absent product"}, {"status": "completed"}]:
                response = self.client.get(reverse(route), params)
                self.assertContains(response, "No matching requests")
                self.assertContains(response, "Clear filters")
                self.assertNotContains(response, case.number)

    def create(self, kind="return", qty=1):
        return submit(
            self.user, self.item.pk, kind, qty, "damage", "issue", self.date, self.order.pk, [b"private"]
        )

    def step(self, case, target, **kwargs):
        advance(case.key, self.staff, dict(target=target, **kwargs), staff=True)
        case.refresh_from_db()

    def inspect(self, case, stock="sellable"):
        self.step(case, "review")
        self.step(case, "approved")
        self.step(case, "scheduled", agent=self.agent, pickup=self.date)
        for state in ("collected", "transit", "received", "inspection"):
            self.step(case, state)
        self.step(
            case,
            "passed",
            received=case.quantity,
            eligible=True,
            disposition=stock,
            damage="none" if stock == "sellable" else "damaged",
            function="working",
            condition="checked",
            packaging="ok",
            accessories="ok",
            serial="NA",
            notes="checked",
        )

    def test_window_and_policies(self):
        self.assertEqual(eligibility(self.item)["available"], 2)
        self.order.created_at = timezone.now() - timedelta(days=10)
        self.record.delivered = timezone.now() - timedelta(days=8)
        self.assertFalse(eligibility(self.item)["available"])
        ReturnPolicy.objects.create(category=self.product.category, days=10, mode="replace")
        self.assertTrue(eligibility(self.item)["replace"])
        self.assertFalse(eligibility(self.item)["refund"])
        ReturnPolicy.objects.create(product=self.product, mode="none")
        self.item.refresh_from_db()
        self.assertFalse(eligibility(self.item)["available"])

    def test_duplicate_and_cancel(self):
        case = self.create(qty=2)
        self.assertEqual(case.estimate, 199)
        for qty in (-1, 0, 1, 3):
            with self.assertRaises(ValidationError):
                self.create(qty=qty)
        with self.assertRaises(PermissionDenied):
            advance(case.key, self.other, dict(target="cancelled"))
        advance(case.key, self.user, dict(target="cancelled"))
        self.assertEqual(self.create(qty=2).estimate, 199)

    def test_refund(self):
        from gamification.models import PointTransaction
        from gamification.services import award_order_points

        award_order_points(self.user, self.order.pk, 199)
        case = self.create()
        receipt = reverse("return_pdf", args=[case.key, "receipt"])
        self.assertEqual(self.client.get(receipt).status_code, 404)
        self.inspect(case)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 4)
        for state in ("refund_approved", "refund_pending", "refund_processing"):
            self.step(case, state)
        for amount, confirmed in [(100, True), (99, False)]:
            with self.assertRaises(ValidationError):
                self.step(
                    case,
                    "refund_completed",
                    amount=amount,
                    confirmed=confirmed,
                    reference="BANK12345678",
                )
        self.step(
            case, "refund_completed", amount=Decimal("99.50"), confirmed=True, reference="BANK12345678"
        )
        self.assertTrue(PointTransaction.objects.filter(user=self.user, points__lt=0).exists())
        with self.assertRaises(ValidationError):
            self.step(
                case,
                "refund_completed",
                amount=Decimal("99.50"),
                confirmed=True,
                reference="BANK12345679",
            )
        self.assertTrue(b"".join(self.client.get(receipt).streaming_content).startswith(b"%PDF"))
        self.step(case, "completed")
        data = make_reports(Selection(timezone.localdate(), timezone.localdate()))
        self.assertEqual(
            dict((k, a) for k, a, b in data["sections"]["revenue"]["tables"][0]["rows"])[
                "Net revenue after refunds"
            ],
            Decimal("99.50"),
        )
        self.assertEqual(self.create().estimate, Decimal("99.50"))

    def test_replacement(self):
        case = self.create("replace")
        self.inspect(case, "damaged")
        self.step(case, "replacement_processing")
        self.assertEqual(case.replacement.total_amount, 0)
        self.assertTrue(case.replacement.tracking)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        with self.assertRaises(ValidationError):
            self.step(case, "replacement_processing")
        with self.assertRaises(ValidationError):
            self.step(case, "replacement_delivered")
        shipment = case.replacement
        for status in ("shipped", "delivered"):
            with self.captureOnCommitCallbacks(execute=True):
                shipment.status = status
                shipment.save()
            case.refresh_from_db()
            self.assertEqual(case.status, "replacement_" + status)

    def test_stock_and_rejection(self):
        case = self.create("replace")
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        self.step(case, "review")
        with self.assertRaises(ValidationError):
            self.step(case, "approved")
        advance(case.key, self.user, dict(target="convert"))
        case.refresh_from_db()
        self.assertEqual(case.kind, "return")
        with self.assertRaises(ValidationError):
            self.step(case, "rejected")
        self.step(case, "rejected", message="Not covered")
        self.assertEqual(case.refund.status, "rejected")

    def test_upi(self):
        self.order.payment_method = "upi"
        self.order.payment_status = "paid"
        self.order.save()
        with self.assertRaises(ValidationError):
            self.create()
        payment = Payment.objects.create(
            order=self.order,
            user=self.user,
            payment_method="upi",
            status="completed",
            verified_at=timezone.now(),
            amount=199,
            received_amount=199,
        )
        self.create()
        with self.assertRaises(ValidationError):
            customer_action(payment.pk, self.user, "refund")

    def test_ui_and_access(self):
        with self.assertRaises(ValidationError):
            photographs([SimpleUploadedFile("bad.png", b"bad")])
        file = BytesIO()
        Image.new("RGB", (20, 20)).save(file, "PNG")
        url = reverse("return_start", args=[self.item.pk, "return"])
        self.assertContains(self.client.get(url), "Estimated refund")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                url,
                dict(
                    reason="damage",
                    quantity=1,
                    address_id=self.order.pk,
                    pickup=self.date.isoformat(),
                    photos=SimpleUploadedFile("proof.png", file.getvalue()),
                ),
            )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(mail.outbox)
        case = ReturnRequest.objects.get()
        detail = reverse("return_detail", args=[case.key])
        photo = reverse("return_photo", args=[case.key, case.events.first().photos.first().pk])
        for link in [
            detail,
            photo,
            reverse("returns"),
            reverse("my_orders"),
            reverse("order_detail", args=[self.order.pk]),
        ]:
            self.assertEqual(self.client.get(link).status_code, 200)
        self.assertContains(self.client.get(detail + "?contact=1"), "Send a message to support")
        self.assertEqual(
            self.client.post(
                detail + "?contact=1", {"target": "support", "message": "Please help"}
            ).status_code,
            302,
        )
        self.client.force_login(self.other)
        for link in [detail, photo, url]:
            self.assertEqual(self.client.get(link).status_code, 404)
        self.assertEqual(self.client.get(reverse("return_admin")).status_code, 403)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("return_admin")), case.number)
        review = reverse("return_review", args=[case.key])
        self.assertContains(self.client.get(review), "Update request")
        self.assertEqual(self.client.post(review, {"target": "review"}).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(detail, {"target": "cancelled"}).status_code, 403)

    def test_chat(self):
        case = self.create()
        turn = SimpleNamespace(request=SimpleNamespace(user=self.user), text="my refund")
        data = run_tool(turn, "get_my_returns", {})
        self.assertTrue(data["private_result_displayed_by_cartify"])
        self.assertNotIn(case.number, str(data))
        self.assertIn(case.number, turn.local_answer)
        turn.request.user = self.other
        run_tool(turn, "get_my_returns", {})
        self.assertNotIn(case.number, turn.local_answer)

    def test_exports(self):
        self.create()
        self.client.force_login(self.staff)
        for kind in ["csv", "xlsx", "pdf"]:
            url = reverse("business_analytics:download", args=[kind])
            response = self.client.get(url, {"kind": "returns", "period": "today"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("attachment", response["Content-Disposition"])

    def test_pickup_failure_and_stock_release(self):
        case = self.create("replace")
        self.step(case, "review")
        self.step(case, "approved")
        self.step(case, "scheduled", agent=self.agent, pickup=self.date)
        self.step(case, "pickup_failed", message="No access")
        advance(case.key, self.user, {"target": "cancelled"})
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        with self.assertRaises(ValidationError):
            advance(case.key, self.user, {"target": "cancelled"})

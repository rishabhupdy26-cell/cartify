import uuid
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .models import Order, OrderItem


class ReturnPolicy(models.Model):
    product = models.OneToOneField("catalog.Product", null=True, blank=True, on_delete=models.CASCADE)
    category = models.OneToOneField("catalog.Category", null=True, blank=True, on_delete=models.CASCADE)
    days = models.PositiveSmallIntegerField(default=7, choices=[(d, str(d)) for d in (7, 10, 15)])
    mode = models.CharField(
        max_length=12,
        default="both",
        choices=[
            ("both", "Returns and replacements"),
            ("replace", "Replacement only"),
            ("none", "Non-returnable"),
        ],
    )
    change_of_mind = models.BooleanField(default=False)
    include_shipping = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(product__isnull=True) | Q(category__isnull=True), name="one_policy_scope"
            ),
            models.UniqueConstraint(
                models.Value(1), condition=Q(product=None, category=None), name="one_default_policy"
            ),
        ]

    def __str__(self):
        return f"{self.product or self.category or 'Store'} - {self.label}"

    @property
    def label(self):
        if self.mode == "none":
            return self.get_mode_display()
        return f"{self.get_mode_display()} within {self.days} days of delivery"


def policy(product, default=None):
    if not product:
        return ReturnPolicy(mode="none")
    return (
        getattr(product, "returnpolicy", None)
        or getattr(product.category, "returnpolicy", None)
        or default
        or ReturnPolicy.objects.filter(category=None, product=None).first()
        or ReturnPolicy()
    )


class DeliveryRecord(models.Model):
    order = models.OneToOneField(Order, on_delete=models.PROTECT)
    delivered = models.DateTimeField()
    exception_until = models.DateTimeField(blank=True, null=True)

    def clean(self):
        from django.core.exceptions import ValidationError

        from .analytics_models import AnalyticsEvent

        if self.order_id:
            actual = AnalyticsEvent.objects.filter(order_id=self.order_id, kind="complete").first()
            if actual:
                self.delivered = actual.occurred_at
        if self.order_id and (
            self.order.status != "delivered"
            or not self.delivered
            or not self.order.created_at <= self.delivered <= timezone.now()
        ):
            raise ValidationError("Verify the actual delivery time on a delivered order.")


REASONS = {
    "damage": "Damaged product received",
    "defect": "Defective product",
    "wrong": "Wrong product delivered",
    "missing": "Missing parts or accessories",
    "broken": "Product not working",
    "size": "Incorrect size received",
    "colour": "Incorrect colour received",
    "description": "Does not match description",
    "quality": "Poor product quality",
    "unwanted": "No longer required",
    "other": "Other reason",
}
REPLACE = tuple(REASONS)[:7]
FLOW = {
    "requested": "review rejected cancelled",
    "review": "information approved rejected cancelled",
    "information": "review cancelled rejected",
    "approved": "scheduled cancelled",
    "scheduled": "collected pickup_failed cancelled",
    "pickup_failed": "scheduled cancelled",
    "collected": "transit received",
    "transit": "received",
    "received": "inspection",
    "inspection": "passed failed",
    "passed": "refund_approved replacement_processing refund_rejected",
    "refund_approved": "refund_pending",
    "refund_pending": "refund_processing",
    "refund_processing": "refund_completed refund_failed",
    "refund_failed": "refund_processing",
    "refund_completed": "completed",
    "replacement_processing": "replacement_shipped",
    "replacement_shipped": "replacement_delivered",
    "replacement_delivered": "completed",
}
RELEASED = ("cancelled", "rejected", "failed")
LABELS = {
    "failed": "Inspection failed",
    "passed": "Inspection passed",
    "information": "More information needed",
    "requested": "Request submitted",
    "scheduled": "Pickup scheduled",
    "collected": "Picked up",
    "received": "Product received",
    "inspection": "Quality inspection",
    "review": "Under review",
}
STATES = {
    key: LABELS.get(key, key.replace("_", " ").capitalize())
    for key in sorted(set(FLOW) | set(" ".join(FLOW.values()).split()))
}


class ReturnRequest(models.Model):
    submission = models.UUIDField(null=True, unique=True, editable=False)
    key = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    item = models.ForeignKey(OrderItem, related_name="returns", on_delete=models.PROTECT)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    kind = models.CharField(max_length=10, choices=[("return", "Return"), ("replace", "Replacement")])
    quantity = models.PositiveIntegerField()
    reason = models.CharField(max_length=20, choices=REASONS)
    comments = models.TextField(blank=True)
    units = models.JSONField(default=list)
    estimate = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=32, choices=STATES, default="requested", db_index=True)
    address = models.TextField()
    pickup = models.DateField()
    agent = models.ForeignKey("order_tracking.DeliveryAgent", null=True, on_delete=models.PROTECT)
    replacement = models.OneToOneField(
        Order, null=True, on_delete=models.PROTECT, related_name="replacement_for"
    )
    disposition = models.CharField(max_length=20, blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    updated = models.DateTimeField(auto_now=True)
    reminded = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0, estimate__gte=0), name="valid_return_amount"
            )
        ]
        permissions = [
            ("verify_return", "Verify manual refunds"),
            ("inspect_return", "Inspect returned merchandise"),
        ]

    @staticmethod
    def number_query(prefix):
        """Match a separator-free public ID prefix on native UUID and text backends."""
        prefix = prefix.upper().removeprefix("RET-").replace("-", "")
        if not 1 <= len(prefix) <= 32 or any(c not in "0123456789ABCDEF" for c in prefix):
            return Q(pk__in=[])
        return Q(key__range=(uuid.UUID(prefix.ljust(32, "0")), uuid.UUID(prefix.ljust(32, "f"))))

    @property
    def number(self):
        return "RET-" + self.key.hex[:12].upper()

    @property
    def can_cancel(self):
        return "cancelled" in self.next_steps()

    @property
    def tone(self):
        if self.status in ("completed", "refund_completed", "replacement_delivered", "passed"):
            return "good"
        if self.status in ("rejected", "failed", "refund_failed", "refund_rejected", "pickup_failed"):
            return "bad"
        if self.status == "cancelled":
            return "neutral"
        return "pending"

    def next_steps(self):
        steps = FLOW.get(self.status, "").split()
        if self.status == "passed":
            return (
                ["replacement_processing"]
                if self.kind == "replace"
                else ["refund_approved", "refund_rejected"]
            )
        return steps


class RefundTransaction(models.Model):
    destination = models.BinaryField(null=True, editable=False)
    requested_at = models.DateTimeField(null=True, editable=False)
    request = models.OneToOneField(ReturnRequest, related_name="refund", on_delete=models.PROTECT)
    status = models.CharField(max_length=24, default="requested", db_index=True)
    reference = models.CharField(max_length=35, null=True, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    verified = models.DateTimeField(null=True, db_index=True)
    verifier = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        status="completed",
                        amount__isnull=False,
                        amount__gt=0,
                        verified__isnull=False,
                        reference__isnull=False,
                        verifier__isnull=False,
                    )
                    | (
                        ~Q(status="completed")
                        & Q(amount=None, reference=None, verified=None, verifier=None)
                    )
                ),
                name="return_transfer_verified",
            )
        ]


class ReturnEvent(models.Model):
    request = models.ForeignKey(
        ReturnRequest, related_name="events", null=True, on_delete=models.PROTECT
    )
    order = models.ForeignKey(Order, related_name="support_events", null=True, on_delete=models.PROTECT)
    seen = models.BooleanField(default=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    status = models.CharField(max_length=32, choices={**STATES, "support": "Order support"})
    message = models.TextField(blank=True)
    internal = models.JSONField(default=dict)
    stock_delta = models.IntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(request__isnull=False, order__isnull=True)
                    | Q(request__isnull=True, order__isnull=False, status="support")
                ),
                name="case_or_order_message",
            )
        ]


class ReturnEvidence(models.Model):
    event = models.ForeignKey(ReturnEvent, related_name="photos", on_delete=models.PROTECT)
    data = models.BinaryField()


# Shipments remain owned by the existing Order admin and tracking screens.


@receiver(post_save, sender=Order, dispatch_uid="cartify_replacement_tracking")
def sync_replacement(sender, instance, raw, **kwargs):
    if (
        raw
        or instance.payment_method != "replacement"
        or instance.status not in ("shipped", "delivered")
    ):
        return
    order_id = instance.pk
    status = instance.status

    def sync():
        from .return_service import log

        with transaction.atomic():
            case = ReturnRequest.objects.select_for_update().filter(replacement_id=order_id).first()
            if not case or "replacement_" + status not in case.next_steps():
                return
            case.status = "replacement_" + status
            log(case, None, "Updated from the replacement order.", order=order_id)

    transaction.on_commit(sync)

from base64 import urlsafe_b64encode
from datetime import timedelta
from math import ceil

from cryptography.fernet import Fernet, InvalidToken
from django.utils.crypto import salted_hmac
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone
from PIL import Image, ImageOps

from catalog.models import Product
from gamification.models import GamificationProfile, PointTransaction
from order_tracking.models import OrderTracking
from payments.models import Payment
from payments.upi import VPA, reference_for

from .aftercare import (
    FLOW,
    REASONS,
    RELEASED,
    REPLACE,
    RefundTransaction,
    ReturnEvent,
    ReturnEvidence,
    ReturnRequest,
    policy,
)
from .analytics.metrics import allocate, money
from .analytics_models import AnalyticsEvent
from .models import Order, OrderItem


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def paid(order):
    if order.payment_demo or order.total_amount <= 0 or order.status != "delivered":
        return False
    if order.payment_method == "cod":
        return order.payment_status in ("pending", "paid", "completed")
    return (
        order.payment_method == "upi"
        and order.payment_status == "paid"
        and Payment.objects.filter(
            order=order,
            user=order.user,
            status="completed",
            verified_at__isnull=False,
            received_amount__gte=order.total_amount,
            refunded_at=None,
        ).exists()
    )


def delivery_time(order):
    if order.status != "delivered":
        return None
    record = getattr(order, "deliveryrecord", None)
    if record:
        delivered = record.delivered
    elif hasattr(order, "completed_at"):
        delivered = order.completed_at
    else:
        delivered = (
            AnalyticsEvent.objects.filter(order=order, kind="complete")
            .values_list("occurred_at", flat=True)
            .first()
        )
    if delivered and order.created_at <= delivered <= timezone.now():
        return delivered


def eligibility(item, default=None):
    order = item.order
    rule = policy(item.product, default=default)
    delivered = delivery_time(order)
    result = dict(label=rule.label, available=0, refund=False, replace=False, delivered=delivered)
    if not item.product:
        return dict(result, explanation="This item is archived. Contact support for help.")
    if order.status != "delivered":
        return dict(
            result,
            explanation="Cancelled order"
            if order.status == "cancelled"
            else "Eligibility starts after delivery.",
        )
    if rule.mode == "none":
        return dict(result, explanation="This product is non-returnable.")
    if order.payment_method == "replacement":
        return dict(result, explanation="Free replacement. Contact support about this item.")
    if order.payment_demo or order.total_amount <= 0:
        return dict(result, explanation="No refundable payment for this order.")
    if not delivered:
        return dict(
            result, missing=True, explanation="Delivery date needs verification. Contact support."
        )
    deadline = delivered + timedelta(days=rule.days)
    record = getattr(order, "deliveryrecord", None)
    if record and record.exception_until:
        deadline = max(deadline, record.exception_until)
    result["deadline"] = deadline
    seconds = (deadline - timezone.now()).total_seconds()
    if seconds <= 0:
        return dict(result, explanation="The return window has closed.")
    if not paid(order):
        return dict(
            result, explanation="The original payment needs verification or has already been refunded."
        )
    used = {unit for case in item.returns.all() if case.status not in RELEASED for unit in case.units}
    free = [i for i in range(item.quantity) if i not in used]
    if not free:
        return dict(result, explanation="All units are already covered by a request.")
    refund = rule.mode == "both" and item.price > 0
    replace = item.product.stock > 0
    if not refund and not replace:
        return dict(result, explanation="Replacement out of stock. Contact support.")
    return dict(
        result,
        available=len(free),
        units=free,
        refund=refund,
        replace=replace,
        remaining=ceil(seconds / 86400),
        change=rule.change_of_mind,
    )


def quote(item, units):
    lines = list(item.order.items.order_by("pk"))
    payable = max(Decimal(0), sum(line.subtotal for line in lines) - item.order.discount_amount)
    if policy(item.product).include_shipping:
        payable = item.order.total_amount
    total = list(allocate(min(item.order.total_amount, payable), lines))[lines.index(item)]
    return sum(
        (money(total * (i + 1) / item.quantity) - money(total * i / item.quantity) for i in units),
        Decimal(0),
    )


def photographs(files):
    require(len(files) <= 4, "Attach at most four images.")
    result = []
    for file in files:
        require(file.size <= 5 * 1024**2, "Each photo must be under 5 MB.")
        try:
            with Image.open(file, formats=["PNG", "JPEG", "WEBP"]) as image:
                require(image.width * image.height <= 16000000, "Image exceeds 16 megapixels.")
                image.thumbnail((1600, 1600))
                clean = ImageOps.exif_transpose(image).convert("RGB")
                buf = BytesIO()
                clean.save(buf, "JPEG", quality=86)
                result.append(buf.getvalue())
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValidationError("Upload a valid JPEG, PNG or WebP image.") from exc
    return result


def notify(case, delayed=False):
    if getattr(settings, "RETURNS_DEMO", False):
        return
    subject = f"Cartify {case.number} - " + ("Review overdue" if delayed else case.get_status_display())
    recipients = set()
    if not delayed and case.customer.email:
        recipients.add(case.customer.email)
    if (
        delayed
        or case.events.last().internal.get("support")
        or case.status
        in (
            "requested",
            "received",
            "inspection",
            "pickup_failed",
            "refund_pending",
            "refund_processing",
            "review",
            "refund_failed",
        )
    ):
        recipients.update(
            get_user_model()
            .objects.filter(is_staff=True, is_active=True)
            .filter(
                Q(is_superuser=True)
                | Q(user_permissions__codename="change_returnrequest")
                | Q(groups__permissions__codename="change_returnrequest")
            )
            .values_list("email", flat=True)
        )
    for email in recipients - {""}:
        send_mail(
            subject,
            "Sign in to Cartify to review the latest update. Never share PINs or OTPs.",
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=True,
        )


def log(case, actor, message="", photos=(), delta=0, **internal):
    if not internal.get("support") and not internal.get("reply"):
        case.reminded = False
        case.save()
    event = ReturnEvent.objects.create(
        request=case,
        actor=actor,
        status=case.status,
        message=message,
        internal=internal,
        stock_delta=delta,
    )
    for data in photos:
        ReturnEvidence.objects.create(event=event, data=data)
    transaction.on_commit(lambda: notify(case), robust=True)


@transaction.atomic
def submit(user, item_id, kind, quantity, reason, comments, pickup, address_id, photos, submission=None):
    row = OrderItem.objects.get(pk=item_id, order__user=user)
    order = Order.objects.select_for_update().get(pk=row.order_id, user=user)
    if submission:
        existing = ReturnRequest.objects.filter(customer=user, item=row, submission=submission).first()
        if existing:
            return existing
    item = OrderItem.objects.select_for_update().get(pk=row.pk, order=order)
    item.order = order
    info = eligibility(item)
    require(
        kind in ("return", "replace")
        and info["replace" if kind == "replace" else "refund"]
        and 0 < quantity <= info["available"],
        "Check eligibility, stock and remaining quantity.",
    )
    require(
        reason in REASONS
        and (kind != "replace" or reason in REPLACE)
        and (reason != "unwanted" or info["change"]),
        "Reason unavailable for this policy.",
    )
    require(photos or reason not in REPLACE, "Add a photo for this issue.")
    require(reason != "other" or comments.strip(), "Describe the issue.")
    if kind == "replace":
        require(item.product.stock >= quantity, "Insufficient replacement stock.")
    require(
        timezone.localdate() < pickup <= timezone.localdate() + timedelta(days=7),
        "Choose a date in the next week.",
    )
    address = Order.objects.filter(user=user, pk=address_id).first()
    require(address and address.address, "Choose an existing delivery address.")
    units = info["units"][:quantity]
    amount = quote(item, units)
    require(kind == "replace" or amount > 0, "No refundable balance.")
    case = ReturnRequest.objects.create(
        submission=submission,
        item=item,
        customer=user,
        kind=kind,
        quantity=quantity,
        units=units,
        reason=reason,
        comments=comments,
        estimate=amount,
        pickup=pickup,
        address=", ".join([address.address, address.city, address.state, address.pincode]),
    )
    if kind == "return":
        RefundTransaction.objects.create(request=case, requested_at=timezone.now())
    log(case, user, comments, photos, policy=info["label"], deadline=str(info["deadline"]))
    return case


def reverse_points(case):
    order = case.item.order
    user = case.customer
    earned = (
        PointTransaction.objects.filter(
            user=user, category="order", reference_id=f"order_{order.pk}", points__gt=0
        ).aggregate(n=Sum("points"))["n"]
        or 0
    )
    if not earned:
        return
    profile = GamificationProfile.objects.select_for_update().get(user=user)
    refunded = RefundTransaction.objects.filter(
        request__item__order=order, verified__isnull=False
    ).aggregate(n=Sum("amount"))["n"]
    prefix = f"return_{order.pk}_"
    reversed_points = -(
        PointTransaction.objects.filter(
            user=user, category="admin_adjust", reference_id__startswith=prefix
        ).aggregate(n=Sum("points"))["n"]
        or 0
    )
    due = int(earned * refunded / order.total_amount) - reversed_points
    debit = min(due, profile.available_points)
    if debit > 0:
        profile.available_points -= debit
        profile.save(update_fields=["available_points"])
        PointTransaction.objects.create(
            user=user,
            category="admin_adjust",
            points=-debit,
            description=f"Purchase points reversed for {case.number}",
            reference_id=prefix + str(case.pk),
            balance_after=profile.available_points,
        )
    return max(0, due - debit)


def settle(case, actor, data):
    order = case.item.order
    require(
        paid(order) and data.get("confirmed"), "Verify collection and the completed manual transfer."
    )
    refund = RefundTransaction.objects.select_for_update().get(request=case, verified=None)
    reference = reference_for(data.get("reference", ""), getattr(settings, "RETURNS_DEMO", False))
    require(
        not Payment.objects.filter(
            Q(verified_reference=reference) | Q(refund_reference=reference)
        ).exists(),
        "Use a unique outgoing transfer reference.",
    )
    previous = RefundTransaction.objects.filter(request__item__order=order, verified__isnull=False)
    refunded = previous.aggregate(total=Sum("amount"))["total"] or 0
    require(
        data.get("amount") == case.estimate
        and 0 < case.estimate <= order.total_amount - refunded
        and case.estimate <= quote(case.item, case.units),
        "Amount must match the eligible unpaid balance.",
    )
    refund.reference, refund.amount = reference, case.estimate
    refund.verified, refund.verifier, refund.status = timezone.now(), actor, "completed"
    refund.destination = None
    refund.save()
    if refunded + case.estimate == order.total_amount:
        from gamification.models import MissionProgress
        from promotions.models import DailyCoupon

        if order.daily_coupon_id and getattr(settings, "RESTORE_VALID_DAILY_COUPON", False):
            coupon = (
                DailyCoupon.objects.select_for_update()
                .filter(
                    pk=order.daily_coupon_id,
                    user=case.customer,
                    expires_at__gt=timezone.now(),
                    is_used=False,
                )
                .first()
            )
            if coupon:
                # Keep the original order, coupon code, discount and redemption audit intact.
                Order.objects.filter(pk=order.pk).update(daily_coupon=None)
                case._released_coupon = coupon.pk
        reward = PointTransaction.objects.filter(
            user=case.customer, category="order", reference_id=f"order_{order.pk}"
        ).first()
        if reward:
            for progress in MissionProgress.objects.select_for_update().filter(
                user=case.customer,
                date=reward.created_at.date(),
                mission__mission_type="purchase",
                is_claimed=False,
                current_count__gt=0,
            ):
                progress.current_count -= 1
                progress.is_completed = progress.current_count >= progress.mission.target_count
                if not progress.is_completed:
                    progress.completed_at = None
                progress.save()
    return reverse_points(case)


def replacement(case):
    order = case.item.order
    require(not case.replacement_id, "Replacement already created.")
    fields = {
        key: getattr(order, key)
        for key in ("user", "full_name", "email", "phone", "address", "city", "state", "pincode")
    }
    case.replacement = Order.objects.create(
        **fields,
        status="confirmed",
        total_amount=0,
        payment_method="replacement",
        payment_status="no_charge",
        notes=f"Free replacement for {case.number}",
    )
    OrderItem.objects.create(
        order=case.replacement,
        product=case.item.product,
        price=0,
        product_name=case.item.product_name,
        quantity=case.quantity,
    )
    OrderTracking.objects.get_or_create(order=case.replacement, defaults={"status": "confirmed"})


@transaction.atomic
def advance(key, actor, data, photos=(), staff=False):
    original = ReturnRequest.objects.get(key=key)
    order = Order.objects.select_for_update().get(pk=original.item.order_id)
    case = ReturnRequest.objects.select_for_update().get(key=key)
    require(order.user_id == case.customer_id, "Order ownership changed. Contact support.")
    case.item.order = order
    target = data["target"]
    message = data.get("message", "").strip()
    audit = {}
    delta = 0
    if target == "support" and actor.pk == case.customer_id and not staff:
        require(message, "Enter a message for support.")
        log(case, actor, message, support=True)
        return
    if staff:
        if (
            not actor.is_staff
            or not actor.has_perm("orders.change_returnrequest")
            or actor.pk == case.customer_id
        ):
            raise PermissionDenied
        if target.startswith("refund_") and not actor.has_perm("orders.verify_return"):
            raise PermissionDenied
        if target in ("passed", "failed") and not actor.has_perm("orders.inspect_return"):
            raise PermissionDenied
    elif actor.pk != case.customer_id or not (
        target == "cancelled"
        or (target == "review" and case.status == "information" and message)
        or target == "convert"
    ):
        raise PermissionDenied
    if target == "reschedule" and staff:
        require(case.status == "scheduled", "This pickup is no longer scheduled.")
        require(
            data.get("pickup") and data.get("agent") and data["pickup"] >= timezone.localdate(),
            "Select an agent and a new pickup date.",
        )
        require(
            data["pickup"] != case.pickup or data["agent"] != case.agent, "Change the date or agent."
        )
        case.pickup, case.agent = data["pickup"], data["agent"]
        log(
            case,
            actor,
            f"Pickup updated to {case.pickup} with {case.agent.name}. {message}",
            agent=case.agent_id,
            date=str(case.pickup),
        )
        return
    if target == "reply" and staff:
        require(message, "Enter a response.")
        log(case, actor, message, reply=True)
        return
    if target == "convert":
        require(
            not staff
            and case.kind == "replace"
            and case.status in ("requested", "review", "information")
            and policy(case.item.product).mode == "both"
            and case.estimate > 0
            and case.item.product.stock < case.quantity,
            "Conversion unavailable.",
        )
        case.kind = "return"
        RefundTransaction.objects.create(request=case, requested_at=timezone.now())
        log(case, actor, "Customer accepted a refund review instead of replacement.")
        return
    require(target in case.next_steps(), "This step is no longer available.")
    require(
        target
        not in ("rejected", "information", "failed", "pickup_failed", "refund_failed", "refund_rejected")
        or message,
        "Explain this decision to the customer.",
    )
    if target == "approved":
        require(paid(order), "Recheck original payment.")
    if case.kind == "replace" and target == "approved":
        require(
            Product.objects.filter(pk=case.item.product_id, stock__gte=case.quantity).update(
                stock=F("stock") - case.quantity
            ),
            "Stock unavailable. Ask the customer to choose an eligible refund.",
        )
        delta -= case.quantity
    if case.kind == "replace" and (
        target == "failed"
        or (target == "cancelled" and case.status in ("approved", "scheduled", "pickup_failed"))
    ):
        delta += case.quantity
    if target == "scheduled":
        require(
            data.get("agent") and data.get("pickup") and data["pickup"] >= timezone.localdate(),
            "Choose an active agent and a valid date.",
        )
        case.agent, case.pickup = data["agent"], data["pickup"]
        audit.update(agent=case.agent_id, date=str(case.pickup))
        message = f"{case.agent.name} - {case.pickup}. {message}"
    if target in ("passed", "failed"):
        fields = ("condition", "packaging", "accessories", "damage", "function", "serial", "notes")
        require(
            all(data.get(f) for f in fields) and data.get("received") is not None,
            "Complete all inspection checks. Use N/A where appropriate.",
        )
        audit.update({f: data[f] for f in fields}, received=data["received"])
        if target == "passed":
            require(
                data["received"] == case.quantity and data.get("disposition") and data.get("eligible"),
                "Confirm quantity, eligibility and stock disposition.",
            )
            case.disposition = data["disposition"]
            if case.disposition == "sellable":
                require(
                    data["damage"] == "none" and data["function"] == "working",
                    "Only working, undamaged goods can be restocked.",
                )
                delta += case.quantity
    if delta > 0:
        require(
            Product.objects.filter(pk=case.item.product_id).update(stock=F("stock") + delta),
            "Product unavailable.",
        )
    if target == "refund_processing":
        if order.payment_method == "cod":
            require(refund_destination(case), "The buyer must supply a valid UPI ID before processing.")
        require(
            paid(order) and case.estimate > 0 and case.estimate <= quote(case.item, case.units),
            "Confirm the original payment and refund balance before transferring.",
        )
    if target == "replacement_processing":
        replacement(case)
    if target in ("replacement_shipped", "replacement_delivered"):
        require(
            case.replacement.status == target.split("_")[1], "Update the actual replacement order first."
        )
    if target == "refund_completed":
        audit["points_due"] = settle(case, actor, data)
        if hasattr(case, "_released_coupon"):
            audit["released_daily_coupon"] = case._released_coupon
    elif case.kind == "return" and (target.startswith("refund_") or target in RELEASED):
        case.refund.status = "rejected" if target == "failed" else target.removeprefix("refund_")
        if target == "refund_rejected":
            case.refund.destination = None
        case.refund.save()
    case.status = target
    log(case, actor, message, photos, delta, **audit)


def _cipher(case):
    # Derive a separate key for each case. Swapping ciphertext across cases fails authentication.
    key = salted_hmac("orders.cod-refund.v1", str(case.key), algorithm="sha256").digest()
    return Fernet(urlsafe_b64encode(key))


def refund_destination(case):
    if not case.refund.destination:
        return ""
    try:
        return _cipher(case).decrypt(bytes(case.refund.destination)).decode("ascii")
    except InvalidToken:
        return ""


def needs_destination(case):
    return (
        case.kind == "return"
        and case.item.order.payment_method == "cod"
        and case.status in ("refund_approved", "refund_pending", "refund_failed")
    )


@transaction.atomic
def set_destination(key, user, value, confirmation):
    case = ReturnRequest.objects.select_for_update().get(key=key, customer=user)
    require(
        case.item.order.user_id == user.pk and needs_destination(case), "Refund destination is locked."
    )
    require(
        value and VPA.fullmatch(value) and value == confirmation, "Enter the same valid UPI ID twice."
    )
    refund = RefundTransaction.objects.select_for_update().get(request=case, verified=None)
    refund.destination = _cipher(case).encrypt(value.encode("ascii"))
    refund.save(update_fields=["destination"])
    log(case, user, "Refund UPI ID saved securely.", destination_updated=True)


def order_history(user):
    """Load policy, actual delivery and reserved units once for the order list and dashboard."""
    from django.db.models import Exists, OuterRef, Prefetch, Subquery
    from catalog.models import ProductReview

    lines = (
        OrderItem.objects.select_related("product__returnpolicy", "product__category__returnpolicy")
        .annotate(
            reviewed=Exists(
                ProductReview.objects.filter(product_id=OuterRef("product_id"), customer=user)
            )
        )
        .prefetch_related("product__images", "returns")
        .order_by("pk")
    )
    completion = AnalyticsEvent.objects.filter(order_id=OuterRef("pk"), kind="complete")
    return (
        Order.objects.filter(user=user)
        .select_related("deliveryrecord")
        .annotate(completed_at=Subquery(completion.values("occurred_at")[:1]))
        .prefetch_related(Prefetch("items", queryset=lines))
        .order_by("-created_at", "-pk")
    )


def prepare_orders(orders):
    from .aftercare import ReturnPolicy

    default = ReturnPolicy.objects.filter(category=None, product=None).first() or ReturnPolicy()
    for order in orders:
        order.delivered = delivery_time(order)
        for item in order.items.all():
            item.options = eligibility(item, default=default)
    return orders


def eligible_items(user):
    orders = (
        order_history(user)
        .filter(status="delivered", payment_demo=False, total_amount__gt=0)
        .filter(
            Q(deliveryrecord__exception_until__gt=timezone.now())
            | Q(deliveryrecord__delivered__gte=timezone.now() - timedelta(days=15))
            | Q(completed_at__gte=timezone.now() - timedelta(days=15))
        )
    )
    return [
        line
        for order in prepare_orders(orders)
        for line in order.items.all()
        if line.options["refund"] or line.options["replace"]
    ]


def unread_events(user):
    return (
        ReturnEvent.objects.filter(
            Q(request__customer=user, request__item__order__user=user) | Q(order__user=user), seen=False
        )
        .exclude(actor=user)
        .order_by("-pk")
    )


def progress(case, events):
    """Milestones are completed only when the corresponding event exists."""
    stages = [
        ("requested", "Request submitted"),
        ("approved", "Request approved"),
        ("scheduled", "Pickup scheduled"),
        ("collected", "Product picked up"),
        ("received", "Product received"),
        ("inspection", "Quality inspection"),
    ]
    if case.kind == "return":
        stages += [("refund_processing", "Refund processing"), ("refund_completed", "Refund verified")]
    else:
        stages += [
            ("replacement_processing", "Replacement processing"),
            ("replacement_shipped", "Replacement shipped"),
            ("replacement_delivered", "Replacement delivered"),
        ]
    stages.append(("completed", "Request completed"))
    records = {}
    for event in events:
        if not any(event.internal.get(k) for k in ("support", "reply", "destination_updated")):
            records[event.status] = event.created
    current = case.status
    position = max((i for i, (key, _) in enumerate(stages) if key in records), default=-1)
    if current not in dict(stages):
        stages.insert(position + 1, (current, case.get_status_display()))
        position += 1
    result = []
    for index, (key, title) in enumerate(stages):
        if index > position and current not in FLOW:
            break
        if index < position and key not in records:
            continue
        state = (
            "current"
            if key == current and current != "completed"
            else ("done" if key in records else "future")
        )
        result.append({"title": title, "state": state, "at": records.get(key)})
    return result

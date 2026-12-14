from datetime import timedelta
from uuid import uuid4
from django.contrib import messages
from django.views.decorators.debug import sensitive_post_parameters
from io import BytesIO

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Avg, Count, F, Q, Sum
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from reportlab.pdfgen.canvas import Canvas

from order_tracking.models import DeliveryAgent

from .aftercare import (
    REASONS,
    REPLACE,
    STATES,
    RefundTransaction,
    ReturnEvidence,
    ReturnEvent,
    FLOW,
    ReturnRequest,
    policy,
)
from .models import Order, OrderItem
from .return_service import (
    advance,
    eligibility,
    photographs,
    quote,
    submit,
    eligible_items,
    needs_destination,
    refund_destination,
    set_destination,
    progress,
    unread_events,
)

DEMO = getattr(settings, "RETURNS_DEMO", False)


def throttle(request):
    key = f"aftercare:{request.user.pk}"
    cache.add(key, 0, 60)
    return cache.incr(key) > 15


def accessible(user, staff):
    cases = ReturnRequest.objects.select_related(
        "item__order", "item__product", "agent", "replacement", "refund"
    )
    if staff:
        if not user.is_staff or not user.has_perm("orders.change_returnrequest"):
            raise PermissionDenied
        return cases
    return cases.filter(customer=user, item__order__user=user)


class RequestForm(forms.Form):
    submission = forms.UUIDField(widget=forms.HiddenInput)
    resolution = forms.ChoiceField(widget=forms.RadioSelect)
    quantity = forms.IntegerField(min_value=1)
    reason = forms.ChoiceField()
    comments = forms.CharField(required=False, max_length=1200, widget=forms.Textarea(attrs={"rows": 3}))
    address_id = forms.TypedChoiceField(label="Pickup address", coerce=int)
    pickup = forms.TypedChoiceField(
        label="Preferred pickup date", coerce=lambda s: timezone.datetime.fromisoformat(s).date()
    )


class ActionForm(forms.Form):
    target = forms.ChoiceField(label="Next step")
    message = forms.CharField(
        label="Customer-visible message",
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    agent = forms.ModelChoiceField(queryset=DeliveryAgent.objects.filter(is_active=True), required=False)
    pickup = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    condition = forms.CharField(required=False, max_length=150)
    packaging = forms.CharField(required=False, max_length=150)
    accessories = forms.CharField(required=False, max_length=150)
    damage = forms.ChoiceField(
        required=False, choices=[("", "Select"), ("none", "None"), ("damaged", "Damaged")]
    )
    function = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Select"),
            ("working", "Working"),
            ("defective", "Defective"),
            ("unknown", "Not tested"),
        ],
    )
    serial = forms.CharField(label="Serial or model", required=False, max_length=120)
    notes = forms.CharField(label="Private inspection notes", required=False, max_length=800)
    received = forms.IntegerField(label="Quantity received", min_value=0, required=False)
    eligible = forms.BooleanField(label="Meets return criteria", required=False)
    disposition = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Select"),
            ("sellable", "Sellable"),
            ("damaged", "Damaged"),
            ("defective", "Defective"),
        ],
    )
    amount = forms.DecimalField(required=False, decimal_places=2, max_digits=12)
    reference = forms.CharField(required=False, max_length=35, label="Outgoing transfer reference")
    confirmed = forms.BooleanField(
        required=False, label="I verified collection and the completed outgoing transfer."
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def start(request, pk, kind):
    item = get_object_or_404(
        OrderItem.objects.select_related("order", "product"), pk=pk, order__user=request.user
    )
    if request.method == "POST":
        if throttle(request):
            return HttpResponse("Please wait a minute.", status=429)
        try:
            token = forms.UUIDField().clean(request.POST.get("submission"))
        except ValidationError:
            token = None
        if token:
            previous = ReturnRequest.objects.filter(
                customer=request.user, item=item, submission=token
            ).first()
            if previous:
                return redirect("return_detail", previous.key)
    info = eligibility(item)
    if kind not in ("return", "replace") or not info["refund" if kind == "return" else "replace"]:
        raise Http404
    form = RequestForm(
        request.POST if request.method == "POST" else None,
        initial={"quantity": 1, "address_id": item.order_id, "submission": uuid4(), "resolution": kind},
    )
    form.fields["resolution"].choices = [
        choice
        for choice in (("return", "Return and refund"), ("replace", "Free replacement"))
        if info["refund" if choice[0] == "return" else "replace"]
    ]
    form.fields["quantity"].widget.attrs["max"] = info["available"]
    form.fields["reason"].choices = [("", "Choose a reason")] + [
        (key, label + (" (photo required)" if key in REPLACE else ""))
        for key, label in REASONS.items()
        if (info["refund"] or key in REPLACE) and (key != "unwanted" or info["change"])
    ]
    addresses = Order.objects.filter(user=request.user).exclude(address="").order_by("-pk")
    options = {}
    for row in [item.order, *addresses[:25]]:
        options.setdefault(f"{row.address}, {row.city}, {row.state} {row.pincode}", row.pk)
    form.fields["address_id"].choices = [(v, k) for k, v in options.items()]
    dates = [timezone.localdate() + timedelta(days=i) for i in range(1, 8)]
    form.fields["pickup"].choices = [(d.isoformat(), d.strftime("%a, %d %b")) for d in dates]
    if form.is_valid():
        try:
            case = submit(
                request.user,
                pk,
                form.cleaned_data.pop("resolution"),
                photos=photographs(request.FILES.getlist("photos")),
                **form.cleaned_data,
            )
            messages.success(request, f"Request {case.number} submitted.")
            return redirect("return_detail", case.key)
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "Request conflict. Check your return history before trying again.")
    if request.method == "POST" and "submission" in form.errors:
        form.data = form.data.copy()
        form.data["submission"] = str(uuid4())
    # One rounding adjustment per unit, calculated from the historical line amount.
    values = [0]
    total = quote(item, range(item.quantity))
    from .analytics.metrics import money

    for i in info["units"]:
        values.append(
            values[-1] + money(total * (i + 1) / item.quantity) - money(total * i / item.quantity)
        )
    alternatives = []
    for line in item.order.items.exclude(pk=item.pk):
        line.options = eligibility(line)
        if line.options["available"]:
            alternatives.append(line)
    return render(
        request,
        "orders/return_wizard.html",
        dict(
            form=form,
            item=item,
            kind=kind,
            info=info,
            prices=[str(v) for v in values],
            replace_reasons=REPLACE,
            other_items=alternatives,
            demo=DEMO,
            photos=True,
        ),
    )


@never_cache
@login_required
def index(request, staff=False):
    rows = accessible(request.user, staff).order_by("-created")
    stats = {}
    active = Q(status__in=tuple(FLOW))
    group = request.GET.get("tab", "all")
    filters = {
        "all": ("All requests", Q()),
        "return": ("Returns", Q(kind="return")),
        "replace": ("Replacements", Q(kind="replace")),
        "refund": ("Refunds", Q(refund__isnull=False)),
        "done": ("Completed", Q(status="completed")),
    }
    if group not in filters:
        group = "all"
    totals = rows.aggregate(
        returns=Count("pk", filter=active & Q(kind="return")),
        replacements=Count("pk", filter=active & Q(kind="replace")),
        refunds=Count("pk", filter=active & Q(refund__verified=None, kind="return")),
        done=Count("pk", filter=filters["done"][1]),
        total=Count("pk"),
    )
    summary = [
        ("Active returns", totals["returns"], "rotate-left", "rose"),
        ("Active replacements", totals["replacements"], "right-left", "blue"),
        ("Pending refunds", totals["refunds"], "wallet", "gold"),
        ("Completed requests", totals["done"], "circle-check", "mint"),
    ]
    if staff:
        counts = {r["status"]: r["n"] for r in rows.order_by().values("status").annotate(n=Count("pk"))}
        delivered = (
            OrderItem.objects.filter(
                order__status="delivered", order__payment_demo=False, order__total_amount__gt=0
            ).aggregate(n=Sum("quantity"))["n"]
            or 0
        )
        passed = rows.exclude(disposition="").aggregate(n=Sum("quantity"))["n"] or 0
        stats = {
            "All requests": rows.count(),
            "Replacements": rows.filter(kind="replace").count(),
            "Verified refunds (INR)": RefundTransaction.objects.aggregate(n=Sum("amount"))["n"] or 0,
            "Returned units (%)": round(100 * passed / delivered, 2) if delivered else 0,
            "Mean completion": rows.filter(status="completed").aggregate(
                t=Avg(F("updated") - F("created"))
            )["t"]
            or "-",
        }
        stats.update({STATES[k]: v for k, v in counts.items()})
        for field in ("item__product_name", "reason"):
            for row in rows.order_by().values(field).annotate(n=Count("pk")).order_by("-n")[:3]:
                stats["Top: " + REASONS.get(row[field], row[field])] = row["n"]
    rows = rows.filter(filters[group][1])
    q = request.GET.get("q", "").strip()[:80]
    status = request.GET.get("status", "")
    if status in STATES:
        rows = rows.filter(status=status)
    if q:
        query = Q(item__product_name__icontains=q) | ReturnRequest.number_query(q)
        number = q.upper().removeprefix("ORD")
        if number.isdecimal() and len(number) < 16:
            query |= Q(item__order_id=int(number))
        rows = rows.filter(query)
    return render(
        request,
        "orders/returns.html",
        dict(
            page=Paginator(rows, 12).get_page(request.GET.get("page")),
            revision=latest_update(request.user) if not staff else 0,
            staff=staff,
            stats=stats,
            summary=summary,
            total=totals["total"],
            tabs={code: data[0] for code, data in filters.items()},
            tab=group,
            eligible=eligible_items(request.user)
            if not staff and group == "all" and not q and not status
            else [],
            updates=unread_events(request.user).select_related("request", "order")[:8]
            if not staff
            else [],
            support_orders=Order.objects.filter(support_events__isnull=False).distinct().order_by("-pk")
            if staff
            else [],
            states=STATES,
            q=q,
            status=status,
            demo=DEMO,
        ),
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def detail(request, key, staff=False):
    case = get_object_or_404(accessible(request.user, staff), key=key)
    labels = dict(STATES, convert="Accept refund review instead", cancelled="Cancel request")
    steps = case.next_steps()
    if staff:
        steps = [
            s
            for s in steps
            if (not s.startswith("refund_") or request.user.has_perm("orders.verify_return"))
            and (s not in ("passed", "failed") or request.user.has_perm("orders.inspect_return"))
        ]
    else:
        steps = [
            s for s in steps if s == "cancelled" or (s == "review" and case.status == "information")
        ]
        if (
            case.kind == "replace"
            and case.status in ("requested", "review", "information")
            and case.item.product
            and case.item.product.stock < case.quantity
            and policy(case.item.product).mode == "both"
        ):
            steps.insert(0, "convert")
    if staff and case.status == "scheduled":
        steps.insert(0, "reschedule")
        labels["reschedule"] = "Reschedule pickup"
    if staff and case.events.filter(internal__support=True).exists():
        steps.append("reply")
        labels["reply"] = "Reply to support message"
    if not staff and request.GET.get("contact") == "1":
        steps = ["support"]
        labels["support"] = "Send a message to support"
    if not staff and case.status == "scheduled" and request.GET.get("contact") == "1":
        labels["support"] = "Request a new pickup date or contact support"
    initial = {"pickup": case.pickup.isoformat(), "agent": case.agent_id}
    if request.GET.get("cancel") and not staff and case.can_cancel:
        initial["target"] = "cancelled"
    elif len(steps) == 1 and steps[0] != "cancelled":
        initial["target"] = steps[0]
    form = ActionForm(request.POST if request.method == "POST" else None, initial=initial)
    if not staff:
        labels["review"] = "Submit more information"
    form.fields["target"].choices = [("", "Choose an action")] + [(s, labels[s]) for s in steps]
    keep = ["target", "message"]
    if "scheduled" in steps or "reschedule" in steps:
        keep += ["pickup", "agent"]
    if "passed" in steps:
        keep += [
            "condition",
            "packaging",
            "accessories",
            "damage",
            "function",
            "serial",
            "notes",
            "received",
            "eligible",
            "disposition",
        ]
    if "refund_completed" in steps:
        keep += ["reference", "amount", "confirmed"]
    form.fields = {k: form.fields[k] for k in keep}
    if request.method == "POST" and throttle(request):
        return HttpResponse("Please wait a minute.", status=429)
    if form.is_valid():
        try:
            advance(
                key, request.user, form.cleaned_data, photographs(request.FILES.getlist("photos")), staff
            )
            return redirect(request.path)
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "Record conflict. Check the refund reference and current status.")
    from django.db.models import Prefetch

    events = list(
        case.events.prefetch_related(
            Prefetch("photos", queryset=ReturnEvidence.objects.defer("data"))
        ).select_related("actor")
    )
    destination = ""
    if (
        staff
        and request.user.has_perm("orders.verify_return")
        and case.status == "refund_processing"
        and case.kind == "return"
        and request.user.pk != case.customer_id
    ):
        destination = refund_destination(case)
    return render(
        request,
        "orders/return_detail.html",
        dict(
            case=case,
            timeline=progress(case, events),
            revision=events[-1].pk if events else 0,
            destination=destination,
            collect_destination=not staff and needs_destination(case),
            collected=any(event.status == "collected" for event in events),
            contact=request.GET.get("contact") == "1" and not staff,
            events=events,
            staff=staff,
            support=getattr(settings, "RETURN_SUPPORT_EMAIL", ""),
            form=form if steps else None,
            photos="passed" in steps or case.status == "information",
            demo=DEMO,
        ),
    )


@never_cache
@login_required
def evidence(request, key, pk):
    case = get_object_or_404(
        accessible(
            request.user, request.user.is_staff and request.user.has_perm("orders.change_returnrequest")
        ),
        key=key,
    )
    photo = get_object_or_404(ReturnEvidence, pk=pk, event__request=case)
    if case.customer_id == request.user.pk and photo.event.actor_id != request.user.pk:
        raise Http404
    return HttpResponse(bytes(photo.data), content_type="image/jpeg")


@never_cache
@login_required
def document(request, key, kind):
    case = get_object_or_404(accessible(request.user, False), key=key)
    titles = {"request": "Return request acknowledgement"}
    if case.events.filter(status="collected").exists():
        titles["pickup"] = "Pickup acknowledgement"
    if case.replacement_id:
        titles["replacement"] = "Replacement confirmation"
    if hasattr(case, "refund") and case.refund.verified:
        titles["receipt"] = "Verified refund receipt"
    if kind not in titles:
        raise Http404
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(595, 842))
    pdf.setFillColorRGB(0.85, 0.06, 0.29)
    pdf.setFont("Helvetica-Bold", 21)
    pdf.drawString(42, 785, "Cartify   /   " + ("DEMO ONLY" if DEMO else "After-sales"))
    pdf.setFillColorRGB(0.12, 0.12, 0.18)
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(42, 730, titles[kind])
    rows = [
        case.number,
        case.item.order.order_number,
        case.item.product_name,
        f"Quantity: {case.quantity}",
        case.get_reason_display(),
        case.get_status_display(),
        f"Requested: {timezone.localtime(case.created):%d %b %Y %H:%M}",
    ]
    if "pickup" in titles:
        rows.append(
            f"Collected: {timezone.localtime(case.events.filter(status='collected').first().created):%d %b %Y %H:%M}"
        )
    if case.replacement_id:
        rows.append("Replacement: " + case.replacement.order_number + " / No charge")
    if kind == "receipt":
        rows += [
            f"INR {case.refund.amount}",
            "Reference: " + case.refund.reference,
            f"Verified: {timezone.localtime(case.refund.verified):%d %b %Y %H:%M}",
        ]
    import textwrap

    pdf.setFont("Helvetica", 11)
    y = 685
    for row in rows:
        for line in textwrap.wrap(row, 70):
            pdf.drawString(42, y, line)
            y -= 24
    pdf.save()
    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename=f"{case.number}-{kind}.pdf")


@never_cache
@login_required
@sensitive_post_parameters("vpa", "repeat_vpa")
@require_http_methods(["POST"])
def destination(request, key):
    case = get_object_or_404(accessible(request.user, False), key=key)
    if throttle(request):
        return HttpResponse("Please wait a minute.", status=429)
    try:
        set_destination(
            case.key,
            request.user,
            request.POST.get("vpa", "").strip(),
            request.POST.get("repeat_vpa", "").strip(),
        )
        messages.success(request, "Refund destination saved.")
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect("return_detail", key)


@never_cache
@login_required
@require_http_methods(["POST"])
def read_updates(request):
    value = request.POST.get("through", "")
    if value.isdecimal() and len(value) < 18:
        unread_events(request.user).filter(pk__lte=int(value)).update(seen=True)
    return redirect("returns")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def support(request, pk, staff=False):
    if staff and not (request.user.is_staff and request.user.has_perm("orders.change_returnrequest")):
        raise PermissionDenied
    order = get_object_or_404(
        Order.objects.all() if staff else Order.objects.filter(user=request.user), pk=pk
    )
    if staff and not order.support_events.exists():
        raise Http404
    thread = order.support_events.filter(
        Q(actor_id=order.user_id) | Q(internal__reply=True, internal__buyer=order.user_id)
    )
    if request.method == "POST":
        if throttle(request):
            return HttpResponse("Please wait a minute.", status=429)
        message = request.POST.get("message", "").strip()
        if 0 < len(message) <= 1000:
            ReturnEvent.objects.create(
                order=order,
                status="support",
                actor=request.user,
                message=message,
                internal={"reply": staff, "buyer": order.user_id},
            )
            return redirect(request.path)
        messages.error(request, "Please enter a message of up to 1,000 characters.")
    return render(request, "orders/support.html", {"order": order, "thread": thread, "staff": staff})


@never_cache
@login_required
def invoice(request, pk):
    from textwrap import wrap

    order = get_object_or_404(Order, pk=pk, user=request.user, status="delivered", payment_demo=False)
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(595, 842))
    pdf.setTitle(f"Cartify invoice {order.order_number}")

    def heading():
        pdf.setFillColorRGB(0.83, 0.05, 0.28)
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(42, 786, "Cartify  /  " + ("DEMO ONLY" if DEMO else "Order invoice"))
        pdf.setFillColorRGB(0.10, 0.1, 0.14)
        pdf.setFont("Helvetica", 11)
        pdf.drawString(
            42,
            756,
            f"{order.order_number}    /    {timezone.localtime(order.created_at):%d %b %Y}    /    {order.payment_method.upper()}",
        )
        pdf.drawRightString(550, 756, f"Page {pdf.getPageNumber()}")
        return 720

    y = heading()
    for line in wrap(
        f"Billed to {order.full_name}, {order.address}, {order.city}, {order.state} {order.pincode}", 70
    ):
        if y < 90:
            pdf.showPage()
            y = heading()
        pdf.drawString(42, y, line)
        y -= 16
    y -= 20
    subtotal = 0
    for item in order.items.all():
        subtotal += item.subtotal
        lines = wrap(item.product_name, 48)
        if y < 135 + 16 * len(lines):
            pdf.showPage()
            y = heading()
        pdf.line(42, y + 12, 550, y + 12)
        pdf.drawRightString(550, y - 4, f"{item.quantity} x {item.price}   INR {item.subtotal}")
        for line in lines:
            pdf.drawString(42, y - 4, line)
            y -= 16
        y -= 16
    if y < 140:
        pdf.showPage()
        y = heading()
    pdf.drawRightString(550, y, f"Subtotal    INR {subtotal}")
    pdf.drawRightString(550, y - 18, f"Discount    INR {order.discount_amount}")
    residual = order.total_amount + order.discount_amount - subtotal
    if residual:
        pdf.drawRightString(550, y - 36, f"Other checkout adjustments    INR {residual}")
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawRightString(550, y - 58, f"Order total    INR {order.total_amount}")
    pdf.save()
    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename=f"{order.order_number}-invoice.pdf")


def latest_update(user, key=None):
    events = ReturnEvent.objects.filter(request__customer=user, request__item__order__user=user)
    if key:
        events = events.filter(request__key=key)
    else:
        events = events | ReturnEvent.objects.filter(order__user=user)
    return events.order_by("-pk").values_list("pk", flat=True).first() or 0


@never_cache
@login_required
def version(request):
    try:
        revision = latest_update(request.user, request.GET.get("key"))
    except ValidationError:
        raise Http404
    return JsonResponse({"revision": revision})

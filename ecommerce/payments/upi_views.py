from django import forms
from django.contrib import admin, messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import OperationalError
from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from cart.cart import Cart
from orders.models import Order
from order_tracking.views import tracking_context
from shopping_assistant.history import ChatLimit, enforce_rate

from . import upi
from .models import Payment, UPISubmission


def owned(request, order_id):
    return get_object_or_404(Payment.objects.defer('receipt_pdf').select_related('order', 'upi_configuration').defer(
        'upi_configuration__qr_image',
    ), order_id=order_id, order__user=request.user, payment_method='upi')


def private_file(payload, mimetype, filename, attachment=False):
    response = HttpResponse(bytes(payload), content_type=mimetype)
    response['Content-Disposition'] = f'{"attachment" if attachment else "inline"}; filename="{filename}"'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response


def payable(payment):
    return (
        payment.status == 'awaiting' and payment.order.status == 'pending' and payment.expires_at > timezone.now()
        and (payment.order.payment_demo or (payment.upi_configuration and payment.upi_configuration.enabled))
    )


class EvidenceForm(forms.Form):
    reference = forms.CharField(max_length=35, label='UPI reference or UTR')
    note = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={'rows': 2}))
    screenshot = forms.FileField(required=False, help_text='PNG or JPEG up to 3 MB. Crop unrelated financial information.',
                                 widget=forms.ClearableFileInput(attrs={'accept': 'image/png,image/jpeg'}))


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def detail(request, order_id):
    payment = owned(request, order_id)
    form = EvidenceForm()
    error = ''
    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            enforce_rate(request, 'upi-evidence', 6)
            if action == 'submit':
                form = EvidenceForm(request.POST, request.FILES)
                if form.is_valid():
                    image, kind = upi.read_image(form.cleaned_data['screenshot'])
                    upi.submit(payment.pk, request.user, reference=form.cleaned_data['reference'],
                               note=form.cleaned_data['note'], image=image, image_type=kind)
                    messages.success(request, 'Payment evidence is awaiting verification.')
                    return redirect('upi_payment', order_id=order_id)
            elif action in ('cancel', 'refund', 'restart'):
                changed = upi.customer_action(payment.pk, request.user, 'cancel' if action == 'restart' else action)
                if action == 'restart' and not changed.order.payment_demo:
                    cart = Cart(request)
                    for line in changed.order.items.select_related('product'):
                        if line.product and line.product.is_active:
                            cart.add(line.product, quantity=line.quantity, override=True)
                    return redirect('cart')
                return redirect('upi_payment', order_id=order_id)
        except ChatLimit:
            error = 'Too many attempts. Wait a minute and try again.'
        except ValidationError as exc:
            error = exc.message
        except OperationalError:
            error = 'The payment record is busy. Try again shortly.'
    if payment.status in upi.EXPIRABLE and payment.expires_at <= timezone.now():
        try:
            upi.check_expiry(payment.pk)
        except OperationalError:
            messages.warning(request, 'Payment status is temporarily busy. Refresh shortly.')
        payment = owned(request, order_id)

    lines = list(payment.order.items.select_related('product').prefetch_related('product__images'))
    original_discount = sum(((line.original_unit_price or line.price) - line.price) * line.quantity for line in lines)
    active = payable(payment)
    events = [
        (action.replace('_', ' ').capitalize(), when)
        for action, when in payment.audit.exclude(action='duplicate_reference').values_list('action', 'created_at')[:12]
    ]
    confirmed = (payment.status == 'completed' and payment.order.payment_status == 'paid'
                 and payment.order.can_track)
    response = render(request, 'payments/upi.html', {
        'watch_review': payment.status in upi.REVIEW and not payment.order.payment_demo,
        **(tracking_context(request, payment.order) if confirmed else {}),
        'payment': payment, 'order': payment.order, 'active': active, 'form': form, 'lines': lines,
        'error': error,
        'promo_discount': original_discount, 'uri': upi.intent_uri(payment) if active else '',
        'subtotal': sum(line.subtotal for line in lines), 'events': events,
        'accepts_evidence': payment.status in upi.EVIDENCE_STATES,
        'can_cancel': payment.order.status == 'pending' and payment.status in upi.EXPIRABLE | upi.REVIEW,
        'can_restart': payment.status == 'expired' or payment.order.status == 'pending' and payment.status in upi.EXPIRABLE,
        'has_receipt': payment.status in ('completed', 'refund_pending', 'refunded')
        and Payment.objects.filter(pk=payment.pk, receipt_pdf__isnull=False).exists(),
        'submissions': payment.upi_submissions.values('reference', 'created_at', 'late')[:8],
    })
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Robots-Tag'] = 'noindex'
    return response


@login_required
@never_cache
@require_GET
def review_state(request, order_id):
    # A read-only check. Never process evidence or change a payment from a poll.
    payment = get_object_or_404(
        Payment.objects.only('status'), order_id=order_id, payment_method='upi',
        order__user=request.user, order__payment_demo=False,
    )
    return JsonResponse({'reviewing': payment.status in upi.REVIEW})


@login_required
@never_cache
@require_GET
def qr(request, order_id):
    payment = owned(request, order_id)
    if not payable(payment):
        raise Http404
    content, mimetype = upi.qr_bytes(payment)
    return private_file(content, mimetype, 'cartify-upi.' + ('png' if mimetype.endswith('png') else 'jpg'),
                        attachment=request.GET.get('download') == '1')


@login_required
@never_cache
@require_GET
def receipt(request, order_id):
    payment = owned(request, order_id)
    return receipt_response(payment)


def receipt_response(payment):
    if payment.status not in ('completed', 'refund_pending', 'refunded') or not payment.receipt_pdf:
        raise Http404
    return private_file(payment.receipt_pdf, 'application/pdf', f'cartify-receipt-UPI-{payment.pk:06d}.pdf')


@login_required
@never_cache
@require_GET
def history(request):
    orders = Order.objects.filter(user=request.user).annotate(
        has_receipt=Exists(Payment.objects.filter(order_id=OuterRef('pk'), receipt_pdf__isnull=False)),
    )
    term = request.GET.get('q', '').strip()[:35].upper().removeprefix('ORD')
    status = request.GET.get('status', '')
    statuses = [('paid', 'Paid'), *[(key, label) for key, label in Payment.PAYMENT_STATUS_CHOICES if key != 'completed']]
    if status in dict(statuses):
        orders = orders.filter(payment_status=status)
    if term:
        matching = Q(payment__verified_reference__icontains=term) | Q(payment__upi_submissions__reference__icontains=term)
        if term.isascii() and term.isdecimal() and len(term) <= 15:
            matching |= Q(pk=int(term))
        orders = orders.filter(matching).distinct()
    return render(request, 'payments/history.html', {
        'page': Paginator(orders, 20).get_page(request.GET.get('page')),
        'statuses': statuses, 'status': status, 'q': request.GET.get('q', '')[:35],
    })


class ReviewForm(forms.Form):
    action = forms.ChoiceField(choices=[
        ('review', 'Mark under review'), ('approve', 'Approve exact credited payment'),
        ('reject', 'Reject unmatched submission'), ('information', 'Request additional information'),
        ('reconcile', 'Record late or mismatched credit for manual refund'),
        ('refund', 'Record fully completed manual refund'), ('refund_failed', 'Log a failed manual refund attempt'),
        ('decline_refund', 'Decline refund request'),
    ])
    submission = forms.ModelChoiceField(queryset=UPISubmission.objects.none(), required=False)
    received = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, label='Amount confirmed by bank')
    checked = forms.BooleanField(required=False,
                                label='I independently confirmed the correct account, actual amount and unused bank reference')
    refund_reference = forms.CharField(max_length=35, required=False)
    notes = forms.CharField(max_length=400, label='Internal review notes', widget=forms.Textarea(attrs={'rows': 3}))
    customer_message = forms.CharField(max_length=400, required=False, label='Customer instructions for additional information',
                                       widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, payment, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['submission'].queryset = payment.upi_submissions.defer('image')
        self.fields['submission'].label_from_instance = lambda row: f'{row.reference} · {row.created_at:%d %b %H:%M}'


@require_GET
def admin_dashboard(request):
    upi.verify_access(request.user)
    rows = Payment.objects.filter(payment_method='upi').defer('receipt_pdf', 'payment_gateway_response').select_related('order')
    for pk in rows.filter(status__in=upi.EXPIRABLE, expires_at__lte=timezone.now()).values_list('pk', flat=True)[:40]:
        try:
            upi.check_expiry(pk)
        except OperationalError:
            break
    live = rows.filter(order__payment_demo=False)
    now = timezone.localtime()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = start.replace(day=1)
    collected = live.filter(verified_at__isnull=False)
    stats = [
        ('Verified transfers', collected.count()),
        ('Awaiting payment', live.filter(status='awaiting').count()),
        ('Awaiting verification', live.filter(status__in=upi.REVIEW).count()),
        ('Pending payments', live.filter(status__in=upi.REVIEW | {'awaiting'}).count()),
        ('Rejected', live.filter(status='rejected').count()),
        ('Failed', live.filter(status='failed').count()),
        ('Refunded', live.filter(status='refunded').count()),
        ('Refund pending', live.filter(status='refund_pending').count()),
        ('Cash on Delivery orders', Order.objects.filter(payment_method='cod', payment_demo=False).count()),
        ('Verified today', collected.filter(verified_at__gte=start).count()),
        ('Verified this month (INR)', collected.filter(verified_at__gte=month).aggregate(total=Sum('received_amount'))['total'] or 0),
        ('Verified UPI gross (INR)', collected.aggregate(total=Sum('received_amount'))['total'] or 0),
    ]
    latest = UPISubmission.objects.filter(payment_id=OuterRef('pk'))
    rows = rows.annotate(last_submission=Subquery(latest.values('created_at')[:1]),
                         last_reference=Subquery(latest.values('reference')[:1]),
                         has_evidence=Exists(latest.filter(image__isnull=False)))
    selected = request.GET.get('status', '')
    if selected in dict(Payment.PAYMENT_STATUS_CHOICES):
        rows = rows.filter(status=selected)
    return render(request, 'admin/upi_dashboard.html', {
        **admin.site.each_context(request), 'title': 'UPI Payment Management', 'stats': stats,
        'page': Paginator(rows, 25).get_page(request.GET.get('page')), 'statuses': Payment.PAYMENT_STATUS_CHOICES,
        'selected': selected,
    })


@require_http_methods(['GET', 'POST'])
def admin_review(request, payment_id):
    upi.verify_access(request.user)
    payment = get_object_or_404(Payment.objects.select_related('order', 'upi_configuration').defer(
        'upi_configuration__qr_image',
    ).filter(payment_method='upi'), pk=payment_id)
    form = ReviewForm(payment, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        fields = form.cleaned_data
        try:
            upi.review(payment.pk, request.user, fields['action'], submission_id=getattr(fields['submission'], 'pk', None),
                       received=fields['received'], checked=fields['checked'], notes=fields['notes'],
                       refund_reference=fields['refund_reference'], customer_message=fields['customer_message'])
        except ValidationError as exc:
            form.add_error(None, exc.message)
        except OperationalError:
            form.add_error(None, 'The payment is busy. Try again shortly.')
        else:
            messages.success(request, 'Payment review recorded.')
            return redirect('upi_admin_review', payment_id=payment.pk)
    submissions = payment.upi_submissions.defer('image').annotate(has_image=Count('pk', filter=Q(image__isnull=False)))
    return render(request, 'admin/upi_review.html', {
        **admin.site.each_context(request), 'title': 'UPI Payment Review', 'payment': payment, 'form': form,
        'submissions': submissions, 'audit': payment.audit.select_related('actor'),
    })


@require_GET
def admin_evidence(request, submission_id):
    upi.verify_access(request.user)
    row = get_object_or_404(UPISubmission, pk=submission_id)
    if not row.image:
        raise Http404
    return private_file(row.image, row.image_type, f'payment-evidence-{row.pk}.jpg', attachment=True)


@require_GET
def admin_receipt(request, payment_id):
    upi.verify_access(request.user)
    return receipt_response(get_object_or_404(Payment, pk=payment_id, payment_method='upi'))

import hashlib
import logging
import os
import re
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlencode, urlsplit

import qrcode
import zxingcpp
from PIL import Image, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone

from catalog.models import Product
from orders.models import Order, OrderItem
from promotions.models import FlashSale

from .models import Payment, PaymentAudit, UPIConfiguration, UPISubmission


logger = logging.getLogger(__name__)
VERIFY_PERMISSION = 'payments.verify_upi'
REVIEW = {'pending_verification', 'under_review'}
EXPIRABLE = {'awaiting', 'rejected'}
EVIDENCE_STATES = {'awaiting', 'rejected', 'expired', 'pending_verification', 'under_review'}
FILE_LIMIT = 3 * 1024 * 1024
VPA = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{1,79}@[A-Za-z0-9][A-Za-z0-9.-]{1,34}\Z')
REFERENCE = re.compile(r'(?=[A-Z0-9]{8,35}\Z)(?=.*[0-9])[A-Z0-9]+\Z')


def configuration():
    return UPIConfiguration.objects.defer('qr_image').filter(enabled=True).first()


def demo_available(user):
    return user.is_active and user.is_superuser and os.environ.get('CARTIFY_UPI_DEMO', '').lower() == 'true'


def verify_access(user):
    if not (user.is_active and user.is_staff and user.has_perm(VERIFY_PERMISSION)):
        raise PermissionDenied


def read_image(value, *, original=False):
    if not value:
        return None, ''
    raw = value.read(FILE_LIMIT + 1) if hasattr(value, 'read') else bytes(value)
    if len(raw) > FILE_LIMIT:
        raise ValidationError('Choose an image smaller than 3 MB.')
    try:
        with Image.open(BytesIO(raw), formats=('PNG', 'JPEG')) as check:
            if check.width * check.height > 12_000_000 or getattr(check, 'is_animated', False):
                raise ValidationError('Choose a single image of at most 12 megapixels.')
            media = 'image/png' if check.format == 'PNG' else 'image/jpeg'
            if original:
                pixels = check.convert('RGB')
                codes = zxingcpp.read_barcodes(pixels, formats=zxingcpp.BarcodeFormat.QRCode)
                if len(codes) != 1:
                    raise ValidationError('Upload an image containing one scannable UPI QR code.')
                data = urlsplit(codes[0].text)
                values = parse_qs(data.query, max_num_fields=30)
                vpa = values.get('pa', [])
                if (data.scheme != 'upi' or data.netloc != 'pay' or len(vpa) != 1
                        or not VPA.fullmatch(vpa[0]) or 'am' in values):
                    raise ValidationError('Use a UPI receiving QR without a preset amount.')
                return raw, media, vpa[0]
            check.thumbnail((1800, 1800))
            output = BytesIO()
            check.convert('RGB').save(output, format='JPEG', quality=88)
            return output.getvalue(), 'image/jpeg'
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValidationError('Choose a valid PNG or JPEG image.') from exc


def reference_for(value, demo=False):
    reference = value.strip().upper()
    if not REFERENCE.fullmatch(reference) or reference.startswith('DEMO') != demo:
        raise ValidationError('Enter the bank’s 8–35 character reference using letters and digits.'
                              if not demo else 'Use an 8–35 character test reference starting with DEMO.')
    return reference


def intent_uri(payment):
    account = payment.upi_configuration
    if payment.order.payment_demo or not account or not account.verified_vpa:
        return ''
    return 'upi://pay?' + urlencode({
        'pa': account.verified_vpa, 'pn': account.recipient, 'tr': payment.order.order_number,
        'tn': f'Cartify {payment.order.order_number}', 'am': f'{payment.amount:.2f}', 'cu': 'INR',
    })


def qr_bytes(payment):
    if payment.order.payment_demo:
        value = f'Cartify demonstration only - {payment.order.order_number} - no money'
    elif payment.upi_configuration and payment.upi_configuration.enabled:
        value = intent_uri(payment)
        if not value:
            account = payment.upi_configuration
            return bytes(account.qr_image), account.qr_content_type
    else:
        raise ValidationError('UPI payment instructions are unavailable.')
    image = qrcode.make(value, box_size=9, border=4)
    buffer = BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue(), 'image/png'


def begin(order, account, summary):
    payment = Payment.objects.create(
        order=order, payment_method='upi', user_id=order.user_id, amount=order.total_amount,
        status='awaiting', upi_configuration=account,
        expires_at=timezone.now() + timedelta(minutes=account.minutes if account else 15),
        delivery_charge=summary['delivery_charge'], tax_amount=summary['tax_amount'],
    )
    audit(payment, 'created')
    return payment


def audit(payment, action, actor=None, note=''):
    PaymentAudit.objects.create(payment=payment, actor=actor, action=action, note=note)


def notify(payment, subject):
    if payment.order.payment_demo or os.environ.get('CARTIFY_UPI_EMAIL', '').lower() != 'true':
        return
    recipient = payment.order.email

    def deliver():
        try:
            send_mail('Cartify · ' + subject, 'Open Cartify My Payments to see the latest information about your order.',
                      settings.DEFAULT_FROM_EMAIL, [recipient])
        except Exception:
            logger.warning('Cartify could not send a UPI notification for payment %s', payment.pk)

    transaction.on_commit(deliver)


def locked(payment_id):
    order_id = Payment.objects.filter(pk=payment_id, payment_method='upi').values_list('order_id', flat=True).get()
    order = Order.objects.select_for_update().get(pk=order_id)
    payment = Payment.objects.defer('receipt_pdf').select_for_update().get(pk=payment_id)
    payment.order = order
    return payment


def set_state(payment, status, customer_message=''):
    payment.status = status
    payment.customer_message = customer_message
    payment.save(update_fields=['status', 'customer_message', 'updated_at'])
    payment.order.payment_status = 'paid' if status == 'completed' else status
    payment.order.save(update_fields=['status', 'payment_status', 'updated_at'])


def release(payment):
    if payment.reservation_released_at or payment.order.status not in ('pending', 'cancelled', 'confirmed'):
        return
    if not payment.order.payment_demo:
        for line in payment.order.items.order_by('product_id', 'pk'):
            if line.product_id:
                Product.objects.filter(pk=line.product_id).update(stock=F('stock') + line.quantity)
            if line.reserved_flash_sale_id:
                FlashSale.objects.filter(pk=line.reserved_flash_sale_id).update(
                    sold_count=Greatest(0, F('sold_count') - line.quantity),
                )
    payment.reservation_released_at = timezone.now()
    payment.order.status = 'cancelled'
    payment.save(update_fields=['reservation_released_at', 'updated_at'])


def expire_locked(payment):
    if (payment.status in EXPIRABLE and payment.expires_at and payment.expires_at <= timezone.now()
            and payment.order.status in ('pending', 'cancelled')):
        release(payment)
        set_state(payment, 'expired', 'Reservation expired. If you already paid, submit your reference here for reconciliation.')
        audit(payment, 'expired')


@transaction.atomic
def check_expiry(payment_id):
    payment = locked(payment_id)
    expire_locked(payment)
    return payment


def release_expired_stock(product_ids):
    matching_orders = OrderItem.objects.filter(product_id__in=product_ids).values('order_id')
    expired = Payment.objects.filter(
        order_id__in=matching_orders, payment_method='upi', status__in=EXPIRABLE,
        expires_at__lte=timezone.now(), order__payment_demo=False,
    ).order_by('expires_at', 'pk').values_list('pk', flat=True)[:16]
    released = False
    for payment_id in list(expired):
        try:
            payment = check_expiry(payment_id)
        except OperationalError:
            break
        released |= payment.status == 'expired'
    return released


def report_pending(payment, actor, submission):
    duplicate = (UPISubmission.objects.filter(reference=submission.reference, payment__order__payment_demo=payment.order.payment_demo)
                 .exclude(payment=payment).exists())
    set_state(payment, 'pending_verification',
              'Cartify will check the transfer in the receiving account. Keep your bank reference.')
    audit(payment, 'late_submission' if submission.late else 'submitted', actor)
    if duplicate:
        audit(payment, 'duplicate_reference', actor)
    notify(payment, 'UPI details received for verification')


@transaction.atomic
def submit(payment_id, actor, *, reference, note='', image=None, image_type=''):
    payment = locked(payment_id)
    if payment.user_id != actor.pk or not actor.is_authenticated:
        raise PermissionDenied
    expire_locked(payment)
    if payment.status not in EVIDENCE_STATES:
        raise ValidationError('This payment is no longer accepting submissions.')
    reference = reference_for(reference, payment.order.payment_demo)
    fingerprint = hashlib.sha256(reference.encode() + b'\0' + note.encode() + b'\0' + (image or b'')).hexdigest()
    if payment.upi_submissions.filter(fingerprint=fingerprint).exists():
        return payment
    if payment.upi_submissions.count() >= 8:
        raise ValidationError('This payment has reached its submission limit. Contact Cartify for help.')
    submission = UPISubmission.objects.create(
        payment=payment, reference=reference, fingerprint=fingerprint, note=note, image=image, image_type=image_type,
        late=bool(payment.reservation_released_at or payment.expires_at <= timezone.now()),
    )
    report_pending(payment, actor, submission)
    return payment


@transaction.atomic
def customer_action(payment_id, actor, action):
    payment = locked(payment_id)
    if payment.user_id != actor.pk or not actor.is_authenticated:
        raise PermissionDenied
    expire_locked(payment)
    if action == 'cancel' and payment.status in EXPIRABLE | REVIEW and payment.order.status == 'pending':
        release(payment)
        if payment.status in REVIEW:
            set_state(payment, 'pending_verification', 'Order cancelled. The submitted transfer is still being reconciled.')
        else:
            set_state(payment, 'expired', 'Order cancelled. Submit a reference here if money already left your account.')
        audit(payment, 'customer_cancelled', actor)
    elif action == 'refund' and payment.status == 'completed':
        from orders.aftercare import ReturnRequest, RELEASED
        if payment.order.status == 'delivered':
            raise ValidationError('Open My Orders to request an item return or replacement.')
        if ReturnRequest.objects.filter(item__order=payment.order).exclude(status__in=RELEASED).exists():
            raise ValidationError('Use My Returns for this order. A separate payment refund would overlap.')
        set_state(payment, 'refund_pending', 'Refund requested. Cartify will review your request.')
        audit(payment, 'refund_requested', actor)
    elif not (action == 'cancel' and payment.status == 'expired'):
        raise ValidationError('That action is unavailable for this payment.')
    return payment


def settle(payment, actor, submission, received, notes, reconcile):
    if payment.status not in REVIEW or payment.verified_reference or not submission:
        raise ValidationError('Choose a submitted payment reference that has not been verified.')
    if received is None or not received.is_finite() or received <= 0:
        raise ValidationError('Record the positive amount actually credited by the bank.')
    if not reconcile and (payment.order.status != 'pending' or payment.reservation_released_at or received != payment.amount):
        raise ValidationError('Approval requires the exact amount and an active order reservation. Use reconciliation for a late or mismatched credit.')
    if reconcile and payment.order.status not in ('pending', 'cancelled'):
        raise ValidationError('This order cannot be reconciled as unfulfilled.')
    if reconcile and not payment.reservation_released_at and received == payment.amount:
        raise ValidationError('This exact payment still has a reservation. Use approval or cancel the order before reconciling it.')
    try:
        with transaction.atomic():
            payment.verified_reference = submission.reference
            payment.received_amount = received
            payment.verified_at = timezone.now()
            payment.verified_by = actor
            payment.save(update_fields=['verified_reference', 'received_amount', 'verified_at', 'verified_by', 'updated_at'])
    except IntegrityError as exc:
        raise ValidationError('This bank reference was already verified on another payment.') from exc
    if reconcile:
        release(payment)
        set_state(payment, 'refund_pending', 'Transfer verified. The order will not ship and a manual refund is pending.')
        audit(payment, 'credit_reconciled', actor, notes)
        notify(payment, 'UPI transfer reconciled for refund')
        return

    from .receipts import receipt_pdf
    from gamification.services import award_order_points

    payment.order.status = 'confirmed'
    payment.order.transaction_id = submission.reference
    payment.order.save(update_fields=['status', 'transaction_id', 'updated_at'])
    set_state(payment, 'completed', 'Payment verified and order confirmed. Your receipt is ready.')
    payment.receipt_pdf = receipt_pdf(payment)
    payment.save(update_fields=['receipt_pdf', 'updated_at'])
    audit(payment, 'approved', actor, notes)
    if not payment.order.payment_demo:
        award_order_points(payment.order.user, payment.order_id, payment.amount)
    notify(payment, 'UPI payment verified and order confirmed')


@transaction.atomic
def review(payment_id, actor, action, *, submission_id=None, received=None, checked=False, notes='',
           refund_reference='', customer_message=''):
    verify_access(actor)
    payment = locked(payment_id)
    expire_locked(payment)
    if not notes:
        raise ValidationError('Enter a review note for the audit log.')
    if action in ('approve', 'reconcile'):
        if not checked:
            raise ValidationError('Confirm that you verified the account, bank reference and actual credited amount.')
        submission = payment.upi_submissions.filter(pk=submission_id).first()
        settle(payment, actor, submission, received, notes, action == 'reconcile')
    elif action == 'refund' and payment.status == 'refund_pending' and not payment.refunded_at:
        if not checked or received != payment.received_amount:
            raise ValidationError('Confirm the completed manual refund and enter the exact verified amount returned.')
        reference = reference_for(refund_reference, payment.order.payment_demo)
        from orders.aftercare import RefundTransaction
        if RefundTransaction.objects.filter(reference=reference).exists():
            raise ValidationError('Refund reference already in use.')
        if reference == payment.verified_reference:
            raise ValidationError('Use the outgoing refund reference, separate from the incoming transfer.')
        try:
            with transaction.atomic():
                payment.refund_reference = reference
                payment.refunded_at = timezone.now()
                payment.save(update_fields=['refund_reference', 'refunded_at', 'updated_at'])
        except IntegrityError as exc:
            raise ValidationError('That refund reference has already been recorded.') from exc
        if payment.order.status in ('pending', 'confirmed'):
            release(payment)
        set_state(payment, 'refunded', 'Cartify verified the manual refund. Check your banking application.')
        audit(payment, 'refunded', actor, notes)
        notify(payment, 'UPI refund recorded')
    elif action == 'decline_refund' and payment.status == 'refund_pending' and payment.receipt_pdf:
        set_state(payment, 'completed', 'Cartify declined the refund request. Contact the store if you need help.')
        audit(payment, 'refund_declined', actor, notes)
        notify(payment, 'UPI refund request reviewed')
    elif action == 'refund_failed' and payment.status == 'refund_pending':
        set_state(payment, 'refund_pending', 'The refund is still pending. Cartify will update this page after verifying the refund.')
        audit(payment, 'refund_attempt_failed', actor, notes)
        notify(payment, 'UPI refund remains pending')
    elif action in ('review', 'reject', 'information') and payment.status in REVIEW:
        if action == 'reject':
            set_state(payment, 'rejected', 'The submitted transfer could not be verified. Review your bank reference before resubmitting.')
            expire_locked(payment)
        else:
            if action == 'information' and not customer_message:
                raise ValidationError('Add instructions explaining what the customer should provide.')
            set_state(payment, 'under_review',
                      customer_message if action == 'information'
                      else 'Cartify is comparing the submission against the receiving account.')
        audit(payment, action, actor, notes)
        if action != 'review':
            notify(payment, 'UPI payment review updated')
    else:
        raise ValidationError('That payment status transition is unavailable.')
    return payment

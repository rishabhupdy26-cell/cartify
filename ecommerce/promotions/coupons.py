from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from gamification.models import RewardRedemption

from .models import Coupon, DailyCoupon, SpinWheelSpin
from .pricing import quantize_price


COUPON_SESSION_KEY = 'applied_coupon'
ZERO = Decimal('0.00')


class CouponError(ValueError):
    pass


def visible_coupons(user):
    """Generated rewards are private to the customer who earned them."""
    spins = SpinWheelSpin.objects.exclude(coupon_code='')
    redemptions = RewardRedemption.objects.exclude(coupon_code='')
    return Coupon.objects.filter(
        (~Q(code__in=spins.values('coupon_code')) | Q(code__in=spins.filter(user=user).values('coupon_code')))
        & (~Q(code__in=redemptions.values('coupon_code')) | Q(code__in=redemptions.filter(user=user).values('coupon_code')))
    )


def active_coupons(user):
    now = timezone.now()
    return visible_coupons(user).filter(is_active=True, start_date__lte=now, expiry_date__gte=now)


def validate_coupon(user, code, subtotal, *, lock=False, source=None):
    code = code.strip()
    if not user.is_authenticated:
        raise CouponError(_('Sign in to use a coupon.'))
    if not code:
        raise CouponError(_('Enter a coupon code.'))

    daily = DailyCoupon.objects.filter(user=user)
    coupons = visible_coupons(user)
    if lock:
        daily = daily.select_for_update()
        coupons = coupons.select_for_update()

    if source != 'admin_coupon':
        coupon = daily.filter(code__iexact=code).first()
        if coupon:
            if coupon.redemption_status:
                raise CouponError(_('This Daily Lucky coupon has already been used or reserved.'))
            if coupon.expires_at <= timezone.now():
                raise CouponError(_('This Daily Lucky coupon has expired.'))
            return coupon
    if source != 'daily_coupon':
        # Prefer an exact match if existing data contains codes that differ by case.
        coupon = coupons.filter(code=code).first() or coupons.filter(code__iexact=code).first()
        if coupon:
            allowed, message = coupon.can_use(user, subtotal)
            if not allowed:
                raise CouponError(message)
            return coupon
    raise CouponError(_('Invalid coupon code.'))


def selected_coupon(request, subtotal, *, lock=False):
    selection = request.session.get(COUPON_SESSION_KEY)
    if not selection:
        return None
    if selection.get('user_id', request.user.pk) != request.user.pk:
        raise CouponError(_('This coupon selection belongs to another account.'))
    return validate_coupon(
        request.user, selection['code'], subtotal, lock=lock, source=selection.get('source'),
    )


def pricing_summary(subtotal, coupon=None):
    discount = ZERO
    if isinstance(coupon, DailyCoupon):
        discount = quantize_price(min(subtotal, subtotal * coupon.discount_percent / 100))
    elif coupon:
        discount = coupon.calculate_discount(subtotal)

    # Cartify currently includes delivery and has no separately calculated tax.
    delivery = taxes = ZERO
    total = subtotal - discount + delivery + taxes
    code = coupon.code if coupon else ''
    return {
        'has_coupon': coupon is not None,
        'coupon_code': code,
        'subtotal': subtotal,
        'discount_amount': discount,
        'delivery_charge': delivery,
        'tax_amount': taxes,
        'total_after_discount': total,
        'quote': f'{subtotal:.2f}|{discount:.2f}|{total:.2f}|{code}',
    }

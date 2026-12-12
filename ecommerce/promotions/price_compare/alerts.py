import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from promotions.marketplace_models import PriceAlert, PriceAlertNotice

from .service import collect_offers


logger = logging.getLogger(__name__)


@transaction.atomic
def evaluate_alert(alert, rows):
    chosen = [row for row in rows if row.eligible and row.total is not None and row.platform_key in alert.platform_slugs]
    best = min(chosen, key=lambda row: row.total, default=None)
    current = PriceAlert.objects.filter(pk=alert.pk, enabled=True, target=alert.target,
                                        platform_slugs=alert.platform_slugs, in_app=alert.in_app, email=alert.email)
    if best and best.total <= alert.target and current.filter(armed=True).update(armed=False):
        PriceAlertNotice.objects.create(alert=alert, platform=best.platform, total=best.total,
                                        in_app=alert.in_app, email_pending=alert.email)
        return 1
    if best and best.total > alert.target and {row.platform_key for row in chosen} >= set(alert.platform_slugs):
        current.filter(armed=False).update(armed=True)
    return 0


def process_alerts():
    offers = {}
    count = 0
    alerts = PriceAlert.objects.filter(enabled=True, product__is_active=True).select_related('product__category')
    for alert in alerts.iterator():
        if alert.product_id not in offers:
            offers[alert.product_id] = collect_offers(alert.product, presentation=False)
        count += evaluate_alert(alert, offers[alert.product_id])
    send_pending_email()
    return count


def send_pending_email():
    if not settings.MARKET_ALERT_EMAIL_ENABLED:
        return
    now = timezone.now()
    pending = PriceAlertNotice.objects.filter(email_pending=True, email_failed=False).filter(
        Q(email_claimed_until__isnull=True) | Q(email_claimed_until__lte=now),
    )
    for notice in pending.select_related('alert__user', 'alert__product').order_by('pk')[:50]:
        claim = now + timedelta(minutes=10)
        if not pending.filter(pk=notice.pk).update(email_claimed_until=claim, email_attempts=F('email_attempts') + 1):
            continue
        recipient = notice.alert.user.email
        state = {'email_pending': False, 'email_claimed_until': None}
        try:
            if not recipient or not notice.alert.user.is_active or not notice.alert.email or not notice.alert.enabled:
                state['email_failed'] = True
            else:
                delivered = send_mail(
                    'Cartify price alert',
                    f'{notice.alert.product.name} reached ₹{notice.total:.2f} including known shipping on {notice.platform}. '
                    'Open Cartify to view the latest offer.',
                    settings.DEFAULT_FROM_EMAIL, [recipient],
                )
                if delivered != 1:
                    raise RuntimeError('Mail backend did not accept the notification')
                state['emailed_at'] = timezone.now()
        except Exception:
            logger.warning('Price alert mail attempt failed for notice %s', notice.pk)
            if notice.email_attempts >= 2:
                state['email_failed'] = True
            else:
                state.update(email_pending=True, email_claimed_until=timezone.now() + timedelta(minutes=15))
        PriceAlertNotice.objects.filter(pk=notice.pk, email_claimed_until=claim).update(**state)

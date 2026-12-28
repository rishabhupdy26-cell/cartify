import hashlib
import logging
import os
import re
from uuid import uuid4
from urllib.parse import urlsplit

from django.db import DatabaseError, transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from orders.analytics_models import AnalyticsEvent
from orders.models import Order


logger = logging.getLogger(__name__)
Kind = AnalyticsEvent.Kind
SENSITIVE = re.compile(r'@|https?://|\d(?:[\s()-]*\d){5,}|\b(?:otp|password|pin code|pincode|card number)\b', re.I)


def recording_enabled():
    return os.environ.get('ANALYTICS_RECORD_EVENTS', 'true').lower() not in ('false', '0', 'no')


def safe_search(value):
    term = ' '.join(value.casefold().split())
    if not term or len(term) > 60 or SENSITIVE.search(term):
        return ''
    if any(not (char.isalnum() or char in ' &-+./') for char in term):
        return ''
    return term


def persist(**fields):
    try:
        with transaction.atomic():
            AnalyticsEvent.objects.get_or_create(dedupe=fields.pop('dedupe'), defaults=fields)
    except DatabaseError:
        logger.warning('Cartify could not record a business analytics event', exc_info=False)


def activity_allowed(request):
    """Apply the same privacy signals to shopping events and storefront personalisation."""
    return (
        recording_enabled() and not request.user.is_staff
        and request.headers.get('DNT') != '1' and request.headers.get('Sec-GPC') != '1'
        and 'prefetch' not in request.headers.get('Sec-Purpose', '')
        and not re.search(r'bot\b|crawler|spider', request.headers.get('User-Agent', ''), re.I)
    )


def record(request, kind, *, product=None, order=None, term='', has_results=None):
    if not activity_allowed(request):
        return
    if kind == Kind.SEARCH and not (term := safe_search(term)):
        return
    token = request.session.get('analytics_token')
    if not token:
        token = str(uuid4())
        request.session['analytics_token'] = token
    now = timezone.now()
    key = f'{kind}:order:{order.pk}' if order else (
        f'{token}:{kind}:{product.pk if product else ""}:{term}:{now:%Y-%m-%dT%H:%M}'
    )
    persist(kind=kind, occurred_at=now, session_token=token, product=product, order=order,
            term=term, has_results=has_results, dedupe=hashlib.sha256(key.encode()).hexdigest())


def record_product_view(request, product):
    if request.method != 'GET':
        return
    record(request, Kind.VIEW, product=product)
    try:
        referrer = urlsplit(request.headers.get('Referer', ''))
    except ValueError:
        return
    if referrer.netloc == request.get_host() and (
        referrer.path in ('/', '/products/', '/promo/price-compare/') or referrer.path.startswith('/product/')
    ):
        if referrer.path != request.path:
            record(request, Kind.CLICK, product=product)


@receiver(pre_save, sender=Order, dispatch_uid='cartify_check_delivered_transition')
def check_completion(sender, instance, raw, update_fields, using, **kwargs):
    instance._analytics_delivered = (
        not raw and instance.pk and instance.status == 'delivered'
        and (update_fields is None or 'status' in update_fields)
        and sender.objects.using(using).filter(pk=instance.pk).exclude(status='delivered').exists()
    )


@receiver(post_save, sender=Order, dispatch_uid='cartify_record_completed_order')
def record_completion(sender, instance, created, raw, **kwargs):
    if raw or created or instance.payment_demo or not getattr(instance, '_analytics_delivered', False):
        return
    when = timezone.now()
    order_id = instance.pk

    def complete():
        try:
            session = AnalyticsEvent.objects.filter(order_id=order_id, kind=Kind.ORDER).values_list(
                'session_token', flat=True,
            ).first()
        except DatabaseError:
            logger.warning('Cartify could not read analytics order attribution')
            return
        persist(kind=Kind.COMPLETE, order_id=order_id, occurred_at=when, session_token=session,
                dedupe=hashlib.sha256(f'complete:order:{order_id}'.encode()).hexdigest())

    transaction.on_commit(complete, using=kwargs.get('using'))

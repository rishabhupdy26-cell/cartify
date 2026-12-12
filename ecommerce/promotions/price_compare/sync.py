import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from catalog.models import Product
from promotions.marketplace_models import ExternalPriceHistory, ExternalProduct, PriceSyncLog, ProductMatch, ShoppingPlatform

from .matching import evaluate, identity, variant_key
from .providers import BUILTINS, FeedError, env_value, fetch_payload, parse_quote


logger = logging.getLogger(__name__)


def ensure_platforms():
    for slug, (name, mark, _) in BUILTINS.items():
        ShoppingPlatform.objects.get_or_create(
            slug=slug, defaults={'name': name, 'mark': mark, 'enabled': bool(env_value(slug, 'FEED_URL'))},
        )


def queue_refresh(platforms):
    now = timezone.now()
    return eligible_platforms(platforms, now).filter(next_sync_at__gt=now).update(next_sync_at=now)


def eligible_platforms(platforms, now):
    return platforms.filter(
        Q(last_sync_started_at__isnull=True) | Q(last_sync_started_at__lte=now - timedelta(minutes=15)),
        Q(retry_not_before__isnull=True) | Q(retry_not_before__lte=now),
        enabled=True,
    )


def save_match(product, listing, allow_auto=True):
    status, confidence, evidence, fingerprint = evaluate(product, listing.title, listing.identity)
    if status == ProductMatch.Status.APPROVED and not allow_auto:
        status = ProductMatch.Status.REVIEW
    match, created = ProductMatch.objects.get_or_create(product=product, listing=listing, defaults={
        'status': status, 'confidence': confidence, 'evidence': evidence, 'fingerprint': fingerprint,
    })
    if not created and match.fingerprint != fingerprint:
        match.status = status
        match.confidence = confidence
        match.evidence = evidence
        match.fingerprint = fingerprint
        match.reviewed_at = match.reviewed_by = None
        match.save()
    return match


def find_candidates(slug, fields, listing):
    products = Product.objects.filter(is_active=True).select_related('category')
    ids = set(listing.matches.values_list('product_id', flat=True))
    if slug:
        slug_id = products.filter(slug=slug).values_list('id', flat=True).first()
        if slug_id:
            ids.add(slug_id)
    if not ids:
        clues = fields['identity']
        if clues.get('gtin'):
            ids.update(products.filter(comparison_attributes__gtin__in=[
                clues['gtin'], clues['gtin'].lstrip('0'),
            ]).values_list('id', flat=True)[:4])
        # Exact titles can enter review. Title similarity alone cannot approve a listing.
        ids.update(products.filter(name__iexact=fields['title']).values_list('id', flat=True)[:4])
        title_candidates = products.none()
        if clues.get('brand') and clues.get('model'):
            title_candidates = products.filter(
                Q(brand__iexact=clues['brand']) | Q(comparison_attributes__brand__iexact=clues['brand']),
                Q(name__icontains=clues['model']) | Q(comparison_attributes__model__iexact=clues['model']),
            )[:10]
        ids.update(product.pk for product in title_candidates)
    # Never auto-assign a listing when discovery produces ambiguous candidates.
    return list(products.filter(pk__in=ids).order_by('pk')[:12])


@transaction.atomic
def store_observation(platform, mode, external_id, fields, product_slug):
    listing, created = ExternalProduct.objects.select_for_update().get_or_create(
        platform=platform, mode=mode, external_id=external_id, defaults=fields,
    )
    when = fields['observed_at']
    if not created and when > listing.observed_at:
        for name, value in fields.items():
            setattr(listing, name, value)
        listing.save()
    if when == listing.observed_at and listing.availability == ExternalProduct.Availability.AVAILABLE:
        day = timezone.localdate(when)
        daily, created = ExternalPriceHistory.objects.get_or_create(
            listing=listing, date=day, variant_key=variant_key(listing),
            defaults={'observed_at': when, 'price': listing.price, 'shipping': listing.shipping},
        )
        if not created and when > daily.observed_at:
            ExternalPriceHistory.objects.filter(pk=daily.pk).update(
                observed_at=when, price=listing.price, shipping=listing.shipping,
            )
    if when == listing.observed_at:
        candidates = find_candidates(product_slug, fields, listing)
        if len(candidates) == 1:
            save_match(candidates[0], listing)
        elif candidates and not listing.matches.filter(status=ProductMatch.Status.APPROVED).exists():
            for product in candidates:
                save_match(product, listing, allow_auto=False)
    return listing


def sync_enabled(platform_slug=None, force=False):
    ensure_platforms()
    platforms = ShoppingPlatform.objects.filter(enabled=True)
    if platform_slug:
        platforms = platforms.filter(slug=platform_slug)
    results = []
    for platform in platforms:
        now = timezone.now()
        available = eligible_platforms(ShoppingPlatform.objects.filter(pk=platform.pk), now)
        if not force:
            available = available.filter(next_sync_at__lte=now)
        with transaction.atomic():
            if not available.update(next_sync_at=now + timedelta(minutes=platform.refresh_minutes),
                                    last_sync_started_at=now):
                continue
            log = PriceSyncLog.objects.create(platform=platform)
        run_sync(platform, log)
        results.append(log)
    return results


def run_sync(platform, log):
    try:
        rows = fetch_payload(platform.slug, log)
        seen = set()
        for row in rows:
            try:
                quote, fields = parse_quote(platform.slug, row)
                if quote.external_id in seen:
                    raise FeedError('Duplicate offer identifier')
                seen.add(quote.external_id)
                store_observation(platform, ExternalProduct.Mode.LIVE, quote.external_id, fields, quote.cartify_slug)
            except FeedError:
                log.rejected += 1
            else:
                log.processed += 1
        log.status = 'partial' if log.rejected else 'succeeded'
        if log.rejected:
            log.detail = 'Some offers failed validation or repeated an identifier'
    except FeedError as error:
        log.status = 'failed'
        log.detail = str(error)[:160]
        if error.retry_after:
            resume = timezone.now() + timedelta(seconds=error.retry_after)
            ShoppingPlatform.objects.filter(pk=platform.pk).update(retry_not_before=resume)
            ShoppingPlatform.objects.filter(pk=platform.pk, next_sync_at__lt=resume).update(next_sync_at=resume)
    except Exception:
        log.status = 'failed'
        log.detail = 'Internal refresh error'
        logger.exception('Unable to synchronize marketplace %s', platform.slug)
    finally:
        log.save(update_fields=['status', 'detail', 'requests', 'processed', 'rejected'])


def seed_demo(product):
    ensure_platforms()
    now = timezone.now()
    attrs = identity(product.name, {'condition': 'new'}, product.features)
    for index, platform in enumerate(ShoppingPlatform.objects.filter(slug__in=BUILTINS).order_by('slug')):
        amount = (product.price * (Decimal('0.94') + Decimal(index) * Decimal('0.045'))).quantize(Decimal('.01'))
        listing = store_observation(
            platform, ExternalProduct.Mode.DEMO, f'demo-{product.pk}', {
                'title': product.name, 'identity': attrs, 'url': '', 'image_url': '', 'seller': 'Sample retailer',
                'rating': Decimal('4.20'), 'price': amount, 'original_price': amount * 2 if amount < 1000000 else None,
                'shipping': Decimal(index * 39), 'availability': ExternalProduct.Availability.AVAILABLE,
                'stock': index + 2, 'delivery_date': timezone.localdate() + timedelta(days=index + 2), 'observed_at': now,
            }, product.slug,
        )
        ProductMatch.objects.filter(product=product, listing=listing).update(
            status=ProductMatch.Status.APPROVED, confidence=100, evidence={'demonstration': True},
        )
        for offset in range(1, 91):
            date = timezone.localdate(now) - timedelta(days=offset)
            ExternalPriceHistory.objects.get_or_create(
                listing=listing, date=date, variant_key=variant_key(listing),
                defaults={'observed_at': now - timedelta(days=offset),
                                                     'price': (amount * (Decimal('1.01') + Decimal(offset % 13) / 100)).quantize(Decimal('.01')),
                                                     'shipping': listing.shipping},
            )

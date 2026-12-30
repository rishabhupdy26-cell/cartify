import json
import re
from datetime import datetime, time, timedelta
from math import isfinite
from statistics import median
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.core.signing import BadSignature, TimestampSigner
from django.db.models import F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from orders.analytics_models import AnalyticsEvent
from orders.models import Order
from .models import DeliveryLocation, OrderTracking


def receipt_signer(order):
    return TimestampSigner(salt=f'cartify.guest-status.{order.checkout_id}')


def _get_owned_order(request, order_id, *, allow_receipt=False):
    order = get_object_or_404(Order.objects.select_related('tracking__agent'), pk=order_id)
    if order.payment_demo or (order.payment_method == 'upi' and not order.can_track):
        raise Http404
    if request.user.is_staff or (order.user_id and order.user_id == request.user.pk):
        return order
    if not order.user_id and order.checkout_id:
        if order.pk in request.session.get('guest_checkout_orders', []):
            return order
        if allow_receipt:
            token = request.GET.get('receipt', request.session.get('guest_status_link', ''))
            try:
                if token and receipt_signer(order).unsign(token, max_age=30 * 86400) == str(order.pk):
                    if 'receipt' in request.GET:
                        request.session['guest_status_link'] = token
                    return order
            except BadSignature:
                pass
    raise Http404


def _confirmed(order):
    tracking = getattr(order, 'tracking', None)
    if tracking and tracking.details_confirmed and order.status not in ('cancelled', 'delivered'):
        return tracking
    return None


def _customer_map(request, order):
    return (request.user.is_authenticated and (request.user.is_staff or order.user_id == request.user.pk)
            and order.status in ('confirmed', 'packed', 'shipped', 'out_for_delivery'))


def _tracking_revision(tracking):
    if not tracking:
        return ''
    expired = bool(tracking.estimated_delivery_time and tracking.estimated_delivery_time <= timezone.now())
    return f"{tracking.updated_at.isoformat()}:{int(expired)}"


def _delivery_summary(order, tracking, show_map):
    end = tracking.estimated_delivery_time if tracking else None
    start = tracking.window_start if tracking else None
    late = bool(end and end <= timezone.now())
    partner = None
    if show_map and tracking and tracking.agent and tracking.agent.is_active:
        partner = tracking.agent
    contact = ''
    if partner and order.status == 'out_for_delivery' and re.fullmatch(r'\+?[0-9]{7,15}', partner.dispatch_phone):
        contact = partner.dispatch_phone

    local = ZoneInfo('Asia/Kolkata')
    return {
        'arrival_start': timezone.localtime(start, local) if start else None,
        'arrival_end': timezone.localtime(end, local) if end else None,
        'arrival_late': late,
        'partner': partner, 'contact': contact, 'revision': _tracking_revision(tracking),
    }


def _historical_date(order):
    """A planning estimate only, based on recent completed orders in the same state."""
    if not order.state.strip() or order.status not in ('confirmed', 'packed', 'shipped'):
        return None
    now = timezone.now()
    durations = AnalyticsEvent.objects.filter(
        kind=AnalyticsEvent.Kind.COMPLETE, order__status='delivered', order__payment_demo=False,
        order__state__iexact=order.state.strip(), occurred_at__range=(now - timedelta(days=90), now),
        occurred_at__gt=F('order__created_at'),
    ).order_by('-occurred_at').values_list('occurred_at', 'order__created_at')[:50]
    samples = [end - start for end, start in durations]
    if len(samples) < 5:
        return None
    local = ZoneInfo('Asia/Kolkata')
    date = timezone.localdate(order.created_at + median(samples), local)
    return date if date >= timezone.localdate(now, local) else None


def tracking_context(request, order):
    """Only the authenticated customer or staff can access courier data."""
    show_map = _customer_map(request, order)
    summary = _delivery_summary(order, _confirmed(order), show_map)
    if not summary['arrival_end'] and show_map:
        summary['expected_date'] = _historical_date(order)
    return {
        'order': order, 'steps': order.get_tracking_steps(), 'show_map': show_map,
        'overview_only': not show_map and order.can_track and order.status != 'delivered',
        'area': order.city if show_map else '',
        **summary,
    }


@never_cache
@require_GET
def track_latest(request):
    """Open the most recent active shipment belonging to this account or checkout session."""
    owner = Q(user__isnull=True, checkout_id__isnull=False,
              pk__in=request.session.get('guest_checkout_orders', []))
    if request.user.is_authenticated:
        owner |= Q(user=request.user)
    pk = Order.objects.filter(
        owner, payment_demo=False, status__in=('confirmed', 'packed', 'shipped', 'out_for_delivery'),
    ).order_by('-created_at', '-pk').values_list('pk', flat=True).first()
    if pk:
        return redirect('track_order', order_id=pk)
    if request.user.is_authenticated:
        return redirect('my_orders')
    return redirect('tracking_guide')


@never_cache
@require_GET
def tracking_guide(request):
    """Public explainer using an unsaved order, entirely separate from the location API."""
    local = ZoneInfo('Asia/Kolkata')
    today = timezone.localdate(timezone=local)
    checkout = request.GET.get('checkout') == '1'
    sample = Order(status='confirmed' if checkout else 'out_for_delivery')
    date = today + timedelta(days=2) if checkout else today
    return render(request, 'order_tracking/track_order.html', {
        'order': sample, 'steps': sample.get_tracking_steps(), 'show_map': True,
        'arrival_start': datetime.combine(date, time(9 if checkout else 15), local),
        'arrival_end': datetime.combine(date, time(23 if checkout else 17), local),
        'guide': True, 'area': 'Mumbai', 'checkout_stage': checkout,
        'partner': None if checkout else {'name': 'Cartify courier'},
    })


@never_cache
@require_GET
def track_order_view(request, order_id):
    order = _get_owned_order(request, order_id, allow_receipt=True)
    if 'receipt' in request.GET:
        # Remove the bearer link before rendering any page with third-party assets.
        response = redirect('track_order', order_id=order.pk)
        response['Referrer-Policy'] = 'no-referrer'
        return response
    response = render(request, 'order_tracking/track_order.html', tracking_context(request, order))
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Robots-Tag'] = 'noindex'
    return response


def _location(order):
    tracking = _confirmed(order)
    if not tracking or not tracking.agent_id or not tracking.agent.is_active or order.status not in ('shipped', 'out_for_delivery'):
        return None
    latest = DeliveryLocation.objects.filter(order=order, agent_id=tracking.agent_id).first()
    if (latest and -90 <= latest.latitude <= 90 and -180 <= latest.longitude <= 180
            and latest.timestamp <= timezone.now()):
        return {'lat': latest.latitude, 'lng': latest.longitude, 'speed': latest.speed,
                'timestamp': latest.timestamp.isoformat()}
    return None


@never_cache
@login_required
@require_GET
def api_tracking_data(request, order_id):
    order = _get_owned_order(request, order_id)
    tracking = _confirmed(order)
    destination = None
    if (_customer_map(request, order) and tracking and tracking.destination_confirmed
            and tracking.valid_destination):
        destination = {'lat': tracking.delivery_latitude, 'lng': tracking.delivery_longitude}
    return JsonResponse({
        'tracking_revision': _tracking_revision(tracking),
        'destination': destination,
        'status': order.status, 'status_display': order.get_status_display(),
        'estimated_delivery_time': tracking.estimated_delivery_time if tracking else None,
        'driver_location': _location(order),
        'updated_at': order.updated_at, 'checked_at': timezone.now(),
    })


@never_cache
@login_required
@require_GET
def api_latest_location(request, order_id):
    location = _location(_get_owned_order(request, order_id))
    if not location:
        return JsonResponse({'error': 'No confirmed location available.'}, status=404)
    return JsonResponse(location)


@require_POST
def api_update_driver_location(request, order_id):
    if not request.user.is_staff or not request.user.has_perm('order_tracking.add_deliverylocation'):
        return JsonResponse({'error': 'Forbidden'}, status=403)
    tracking = get_object_or_404(OrderTracking, order_id=order_id, details_confirmed=True,
                                 order__payment_demo=False, order__status__in=('shipped', 'out_for_delivery'))
    if not tracking.agent_id:
        return JsonResponse({'error': 'No delivery agent assigned'}, status=400)
    try:
        data = json.loads(request.body)
        lat, lng = float(data['latitude']), float(data['longitude'])
        speed = float(data.get('speed', 0))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180 and isfinite(speed) and speed >= 0):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        return JsonResponse({'error': 'Invalid coordinates'}, status=400)
    DeliveryLocation.objects.create(order_id=order_id, agent_id=tracking.agent_id, latitude=lat,
                                    longitude=lng, speed=speed)
    return JsonResponse({'success': True})

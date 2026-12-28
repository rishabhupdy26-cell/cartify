import json
from math import isfinite

from django.contrib.auth.decorators import login_required
from django.core.signing import BadSignature, TimestampSigner
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from orders.models import Order
from .models import DeliveryLocation, OrderTracking


def receipt_signer(order):
    return TimestampSigner(salt=f'cartify.guest-status.{order.checkout_id}')


def _get_owned_order(request, order_id, *, allow_receipt=False):
    order = get_object_or_404(Order.objects.select_related('tracking'), pk=order_id)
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


@never_cache
@require_GET
def track_order_view(request, order_id):
    order = _get_owned_order(request, order_id, allow_receipt=True)
    if 'receipt' in request.GET:
        # Remove the bearer link before rendering any page with third-party assets.
        response = redirect('track_order', order_id=order.pk)
        response['Referrer-Policy'] = 'no-referrer'
        return response
    confirmed = _confirmed(order)
    response = render(request, 'order_tracking/track_order.html', {
        'order': order, 'steps': order.get_tracking_steps(),
        'estimate': confirmed.estimated_delivery_time if confirmed else None,
    })
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Robots-Tag'] = 'noindex'
    return response


def _location(order):
    tracking = _confirmed(order)
    if not tracking or not tracking.agent_id or order.status not in ('shipped', 'out_for_delivery'):
        return None
    latest = DeliveryLocation.objects.filter(order=order, agent_id=tracking.agent_id).first()
    if latest:
        return {'lat': latest.latitude, 'lng': latest.longitude, 'speed': latest.speed,
                'timestamp': latest.timestamp.isoformat()}
    return None


@never_cache
@login_required
@require_GET
def api_tracking_data(request, order_id):
    order = _get_owned_order(request, order_id)
    tracking = _confirmed(order)
    return JsonResponse({
        'status': order.status, 'status_display': order.get_status_display(),
        'estimated_delivery_time': tracking.estimated_delivery_time if tracking else None,
        'driver_location': _location(order),
        'updated_at': order.updated_at,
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

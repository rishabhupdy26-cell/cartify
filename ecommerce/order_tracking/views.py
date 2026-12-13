import json
from datetime import timedelta
from math import radians, sin, cos, sqrt, atan2
from django.shortcuts import render, get_object_or_404
from django.http import Http404, JsonResponse
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from orders.models import Order
from .models import OrderTracking, DeliveryAgent, DeliveryLocation


def _get_owned_order(request, order_id):
    """
    Fetch an order making sure the requesting user actually owns it.
    Staff/admin users are allowed to view any order (useful for support/testing).
    Returns the Order instance or raises Http404 (via get_object_or_404).
    """
    orders = Order.objects.all() if request.user.is_staff else Order.objects.filter(user=request.user)
    order = get_object_or_404(orders, id=order_id)
    if order.payment_method == 'upi' and not order.can_track:
        raise Http404
    return order


def _sync_order_status_to_tracking(order, tracking):
    """
    Keep OrderTracking.status in sync with Order.status.
    Order.status uses:  pending, confirmed, packed, shipped, out_for_delivery, delivered, cancelled
    OrderTracking uses: placed, confirmed, packed, shipped, out_for_delivery, delivered
    """
    ORDER_TO_TRACKING = {
        'pending': 'placed',
        'confirmed': 'confirmed',
        'packed': 'packed',
        'shipped': 'shipped',
        'out_for_delivery': 'out_for_delivery',
        'delivered': 'delivered',
        # 'cancelled' has no tracking equivalent — leave tracking status as-is
    }
    mapped = ORDER_TO_TRACKING.get(order.status)
    if mapped and mapped != tracking.status:
        # Only advance forward (never go backwards due to race conditions)
        TRACKING_ORDER = ['placed', 'confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered']
        try:
            current_idx = TRACKING_ORDER.index(tracking.status)
            new_idx = TRACKING_ORDER.index(mapped)
        except ValueError:
            current_idx, new_idx = 0, 0
        if new_idx >= current_idx:
            tracking.status = mapped
            tracking.save(update_fields=['status'])


def _ensure_tracking_ready(order, tracking):
    """
    Shared setup logic used by both the HTML page view and the JSON API so
    the tracking record always has coordinates, an assigned agent, an ETA,
    and an initial driver location before we render/return anything.
    """
    # Sync Order.status → OrderTracking.status so admin changes propagate
    _sync_order_status_to_tracking(order, tracking)

    # Auto-set delivery coordinates based on order address (simulated geocoding)
    if not tracking.delivery_latitude:
        coords = _get_coords_for_address(order.city, order.state)
        tracking.delivery_latitude = coords['lat']
        tracking.delivery_longitude = coords['lng']
        tracking.save()

    # If no agent assigned, auto-assign using round-robin (least active deliveries)
    if not tracking.agent:
        from django.db.models import Count, Q
        agent = (
            DeliveryAgent.objects.filter(is_active=True)
            .annotate(active_count=Count(
                'deliveries',
                filter=Q(deliveries__status__in=['placed', 'confirmed', 'packed', 'shipped', 'out_for_delivery'])
            ))
            .order_by('active_count', 'id')
            .first()
        )
        if agent:
            tracking.agent = agent
            tracking.save()

    # Set estimated delivery time if not set
    if not tracking.estimated_delivery_time:
        tracking.estimated_delivery_time = timezone.now() + timedelta(hours=2)
        tracking.save()

    # Seed initial location for agent if none exists
    if tracking.agent and not tracking.agent.current_location:
        dlats = tracking.delivery_latitude or 19.0760
        dlngs = tracking.delivery_longitude or 72.8777
        DeliveryLocation.objects.create(
            agent=tracking.agent,
            latitude=dlats + 0.05,
            longitude=dlngs - 0.05,
            speed=0,
        )

    return tracking


@login_required
def track_order_view(request, order_id):
    """Render the live tracking page (map + timeline) for the order owner."""
    order = _get_owned_order(request, order_id)
    tracking, _created = OrderTracking.objects.get_or_create(order=order)
    tracking = _ensure_tracking_ready(order, tracking)

    # Build timeline steps with completed/active/pending state for server-side rendering
    status_keys = [s[0] for s in OrderTracking.ORDER_STATUS_CHOICES]
    current_idx = status_keys.index(tracking.status) if tracking.status in status_keys else 0
    timeline_steps = []
    icon_map = {
        'placed': 'fa-clipboard-list',
        'confirmed': 'fa-check-circle',
        'packed': 'fa-box',
        'shipped': 'fa-truck',
        'out_for_delivery': 'fa-truck-fast',
        'delivered': 'fa-house-circle-check',
    }
    for idx, (key, label) in enumerate(OrderTracking.ORDER_STATUS_CHOICES):
        if idx < current_idx:
            state = 'completed'
        elif idx == current_idx:
            state = 'active'
        else:
            state = ''
        timeline_steps.append({
            'key': key,
            'label': label,
            'state': state,
            'icon': icon_map.get(key, 'fa-circle'),
        })

    return render(request, 'order_tracking/track_order.html', {
        'order': order,
        'tracking': tracking,
        'timeline_steps': timeline_steps,
    })


@login_required
def api_tracking_data(request, order_id):
    """
    JSON API: full order tracking snapshot (status, ETA, driver, distance,
    delivery + driver coordinates). SECURITY: requires login and the
    requesting user must own the order (or be staff).
    """
    order = _get_owned_order(request, order_id)
    tracking, _created = OrderTracking.objects.get_or_create(order=order)
    tracking = _ensure_tracking_ready(order, tracking)

    agent_data = None
    driver_location = None
    if tracking.agent:
        latest = tracking.agent.current_location
        if latest:
            driver_location = {
                'lat': latest.latitude,
                'lng': latest.longitude,
                'speed': latest.speed,
            }
        agent_data = {
            'name': tracking.agent.name,
            'phone': tracking.agent.phone,
            'vehicle_number': tracking.agent.vehicle_number,
            'vehicle_type': tracking.agent.vehicle_type,
            'rating': float(tracking.agent.rating),
            'photo': tracking.agent.photo.url if tracking.agent.photo else '',
        }

    # Simulate driver movement only when order is actively in transit.
    # Early states (placed/confirmed/packed) should NOT move the driver.
    if (tracking.agent and tracking.delivery_latitude and driver_location
            and tracking.status in ('shipped', 'out_for_delivery')):
        _simulate_driver_movement(tracking)
        latest = tracking.agent.current_location
        if latest:
            driver_location = {
                'lat': latest.latitude,
                'lng': latest.longitude,
                'speed': latest.speed,
            }

    data = {
        'status': tracking.status,
        'status_display': tracking.get_status_display(),
        'progress': tracking.progress_percentage,
        'estimated_delivery_time': tracking.estimated_delivery_time.isoformat() if tracking.estimated_delivery_time else None,
        'distance_remaining': tracking.distance_remaining_km,
        'delivery_location': {
            'lat': tracking.delivery_latitude,
            'lng': tracking.delivery_longitude,
        },
        'driver': agent_data,
        'driver_location': driver_location,
        'status_icons': {
            s[0]: tracking.get_status_icon(s[0])
            for s in tracking.ORDER_STATUS_CHOICES
        },
    }
    return JsonResponse(data)


@login_required
def api_latest_location(request, order_id):
    """
    JSON API: lightweight endpoint returning ONLY the latest delivery
    driver's coordinates + speed + timestamp. Intended for fast, frequent
    polling separate from the heavier full-status endpoint.
    SECURITY: requires login and order ownership (or staff).
    """
    order = _get_owned_order(request, order_id)
    tracking = get_object_or_404(OrderTracking, order=order)

    if not tracking.agent:
        return JsonResponse({'error': 'No delivery agent assigned'}, status=404)

    latest = tracking.agent.current_location
    if not latest:
        return JsonResponse({'error': 'No location data yet'}, status=404)

    return JsonResponse({
        'lat': latest.latitude,
        'lng': latest.longitude,
        'speed': latest.speed,
        'timestamp': latest.timestamp.isoformat(),
    })


def api_update_driver_location(request, order_id):
    """
    API used to push an updated driver GPS location (e.g. from a delivery
    partner's phone/app, or an admin dashboard). SECURITY: only staff users
    may push location updates in this project (no separate driver-auth
    system exists yet).
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'Forbidden'}, status=403)

    order = get_object_or_404(Order, id=order_id)
    tracking = get_object_or_404(OrderTracking, order=order)

    if not tracking.agent:
        return JsonResponse({'error': 'No delivery agent assigned'}, status=400)

    try:
        data = json.loads(request.body)
        lat = float(data.get('latitude', 0))
        lng = float(data.get('longitude', 0))
        speed = float(data.get('speed', 0))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({'error': 'Invalid coordinates'}, status=400)

    DeliveryLocation.objects.create(
        agent=tracking.agent,
        latitude=lat,
        longitude=lng,
        speed=speed,
    )

    return JsonResponse({'success': True})


def _get_coords_for_address(city, state):
    """Return approximate coordinates for Indian cities (simulated geocoding)."""
    city_coords = {
        'mumbai': {'lat': 19.0760, 'lng': 72.8777},
        'delhi': {'lat': 28.7041, 'lng': 77.1025},
        'bangalore': {'lat': 12.9716, 'lng': 77.5946},
        'bengaluru': {'lat': 12.9716, 'lng': 77.5946},
        'hyderabad': {'lat': 17.3850, 'lng': 78.4867},
        'ahmedabad': {'lat': 23.0225, 'lng': 72.5714},
        'chennai': {'lat': 13.0827, 'lng': 80.2707},
        'kolkata': {'lat': 22.5726, 'lng': 88.3639},
        'pune': {'lat': 18.5204, 'lng': 73.8567},
        'jaipur': {'lat': 26.9124, 'lng': 75.7873},
        'lucknow': {'lat': 26.8467, 'lng': 80.9462},
        'noida': {'lat': 28.5355, 'lng': 77.3910},
        'gurgaon': {'lat': 28.4595, 'lng': 77.0266},
        'surat': {'lat': 21.1702, 'lng': 72.8311},
        'indore': {'lat': 22.7196, 'lng': 75.8577},
    }
    city_lower = city.lower().strip()
    if city_lower in city_coords:
        return city_coords[city_lower]
    # Default to Mumbai
    return {'lat': 19.0760, 'lng': 72.8777}


def _simulate_driver_movement(tracking):
    """Move the driver closer to the delivery address (fake GPS simulation)."""
    latest = tracking.agent.current_location
    if not latest or not tracking.delivery_latitude:
        return

    # Don't move if already delivered
    if tracking.status == 'delivered':
        return

    lat1, lon1 = latest.latitude, latest.longitude
    lat2, lon2 = tracking.delivery_latitude, tracking.delivery_longitude

    # Move 0.5% of the remaining distance each tick
    dlat = (lat2 - lat1) * 0.005
    dlon = (lon2 - lon1) * 0.005

    # Add slight randomness for realism
    import random
    dlat += random.uniform(-0.0002, 0.0002)
    dlon += random.uniform(-0.0002, 0.0002)

    new_lat = lat1 + dlat
    new_lng = lon1 + dlon

    # Calculate speed based on movement (km/h approximation)
    speed = round(sqrt(dlat**2 + dlon**2) * 111000 / 5, 1)
    speed = min(max(speed, 5), 60)  # Clamp between 5-60 km/h

    DeliveryLocation.objects.create(
        agent=tracking.agent,
        latitude=new_lat,
        longitude=new_lng,
        speed=round(speed, 1),
    )

    # NOTE: Status changes are controlled by admin (Order.status / OrderTracking.status).
    # The simulation only moves the driver marker — it never auto-advances status.

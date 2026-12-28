from django.db import models
from orders.models import Order


class DeliveryAgent(models.Model): 
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    vehicle_number = models.CharField(max_length=50, blank=True, help_text="Delivery vehicle registration number")
    vehicle_type = models.CharField(max_length=50, default='Bike', choices=[
        ('Bike', 'Bike'),
        ('Scooter', 'Scooter'),
        ('Van', 'Van'),
        ('Truck', 'Truck'),
        ('Car', 'Car'),
    ])
    rating = models.DecimalField(max_digits=2, decimal_places=1, default=4.5,
                                 help_text="Partner rating out of 5")
    is_active = models.BooleanField(default=True)
    photo = models.ImageField(upload_to='delivery_agents/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Delivery Partner'
        verbose_name_plural = 'Delivery Partners'

    def __str__(self):
        return f"{self.name} - {self.vehicle_number or 'No vehicle'}"

    @property
    def current_location(self):
        latest = self.locations.order_by('-timestamp').first()
        return latest

    @property
    def active_delivery_count(self):
        """Number of orders currently assigned to this partner (not yet delivered)."""
        return self.deliveries.exclude(status='delivered').count()


class DeliveryLocation(models.Model):
    # Legacy positions were generated per agent and cannot establish an order's location.
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.CASCADE, related_name='delivery_positions')
    agent = models.ForeignKey(DeliveryAgent, on_delete=models.CASCADE, related_name='locations')
    latitude = models.FloatField()
    longitude = models.FloatField()
    speed = models.FloatField(default=0, help_text="Speed in km/h")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.agent.name} @ ({self.latitude}, {self.longitude})"


class OrderTracking(models.Model):
    ORDER_STATUS_CHOICES = [
        ('placed', 'Order Placed'),
        ('confirmed', 'Confirmed'),
        ('packed', 'Packed'),
        ('shipped', 'Shipped'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
    ]

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='tracking')
    status = models.CharField(max_length=30, choices=ORDER_STATUS_CHOICES, default='placed')
    agent = models.ForeignKey(DeliveryAgent, on_delete=models.SET_NULL, null=True, blank=True, related_name='deliveries')
    
    # Store lat/lng for customer selected delivery location
    delivery_latitude = models.FloatField(null=True, blank=True)
    delivery_longitude = models.FloatField(null=True, blank=True)
    
    details_confirmed = models.BooleanField(default=False, help_text='Only enable after checking the assigned agent and delivery estimate.')
    estimated_delivery_time = models.DateTimeField(null=True, blank=True)
    driver_notes = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Tracking for Order #{self.order.id} - {self.get_status_display()}"

    @property
    def progress_percentage(self):
        status_order = [s[0] for s in self.ORDER_STATUS_CHOICES]
        current_idx = status_order.index(self.status) if self.status in status_order else 0
        total = len(status_order) - 1
        return int((current_idx / total) * 100) if total > 0 else 0

    @property
    def distance_remaining_km(self):
        """Calculate approximate distance from delivery agent to delivery address."""
        if (not self.details_confirmed or not self.agent_id or not self.order_id
                or self.delivery_latitude is None or self.delivery_longitude is None):
            return None
        latest = DeliveryLocation.objects.filter(order_id=self.order_id, agent_id=self.agent_id).first()
        if not latest:
            return None
        # Haversine approximation
        from math import radians, sin, cos, sqrt, atan2
        lat1, lon1 = radians(latest.latitude), radians(latest.longitude)
        lat2, lon2 = radians(self.delivery_latitude), radians(self.delivery_longitude)
        dlat, dlon = lat2 - lat1, lon2 - lon1
        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        c = 2 * atan2(sqrt(a), sqrt(1-a))
        return round(6371 * c, 1)

    def get_status_icon(self, status_key):
        icons = {
            'placed': 'fa-clipboard-list',
            'confirmed': 'fa-check-circle',
            'packed': 'fa-box',
            'shipped': 'fa-truck',
            'out_for_delivery': 'fa-truck-fast',
            'delivered': 'fa-house-circle-check',
        }
        return icons.get(status_key, 'fa-circle')
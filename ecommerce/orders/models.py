from django.db import models
from django.conf import settings
from catalog.models import Product

class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('packed', 'Packed'),
        ('shipped', 'Shipped'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]

    # Steps shown in the tracking stepper (excludes pending/cancelled)
    TRACKING_STEPS = [
        ('confirmed', 'Confirmed', 'fa-check-circle'),
        ('packed', 'Packed', 'fa-box'),
        ('shipped', 'Shipped', 'fa-truck'),
        ('out_for_delivery', 'Out for Delivery', 'fa-truck-fast'),
        ('delivered', 'Delivered', 'fa-house-circle-check'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    # Shipping details
    full_name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    
    # Payment
    payment_method = models.CharField(max_length=50, default='cod')
    payment_status = models.CharField(max_length=20, default='pending')
    transaction_id = models.CharField(max_length=200, blank=True)
    
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    coupon_code = models.CharField(max_length=50, blank=True, default='')
    daily_coupon = models.ForeignKey(
        'promotions.DailyCoupon', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='orders',
    )
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    checkout_id = models.UUIDField(null=True, unique=True, editable=False)
    payment_demo = models.BooleanField(default=False, editable=False, db_index=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f'Order #{self.id} - {self.full_name}'
    
    @property
    def order_number(self):
        return f'ORD{self.id:06d}'

    @property
    def payment_label(self):
        return self.payment_status.replace('_', ' ').title()

    @property
    def can_track(self):
        return not self.payment_demo and self.status not in ('pending', 'cancelled')

    def get_tracking_steps(self):
        """Return tracking steps with state (completed/active/pending) based
        on the current ``status``.  Used by the My-Orders stepper and order
        success page so the UI is always driven by the database value."""
        step_keys = [s[0] for s in self.TRACKING_STEPS]
        try:
            current_idx = step_keys.index(self.status)
        except ValueError:
            current_idx = -1  # pending / cancelled → no step is active

        steps = []
        for idx, (key, label, icon) in enumerate(self.TRACKING_STEPS):
            if current_idx >= 0 and idx < current_idx:
                state = 'completed'
            elif current_idx >= 0 and idx == current_idx:
                state = 'completed' if self.status == 'delivered' else 'active'
            else:
                state = 'pending'
            steps.append({
                'key': key,
                'label': label,
                'icon': icon,
                'state': state,
            })
        return steps

class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=300)  # Snapshot
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_unit_price = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    reserved_flash_sale = models.ForeignKey('promotions.FlashSale', null=True, on_delete=models.SET_NULL)
    quantity = models.PositiveIntegerField()
    
    @property
    def subtotal(self):
        return self.price * self.quantity
    
    def __str__(self):
        return f'{self.quantity}x {self.product_name}'


from . import aftercare
from . import analytics_models  # noqa: F401

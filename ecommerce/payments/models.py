from django.db import models
from django.conf import settings
from django.db.models import Q
from orders.models import Order

class UPIConfiguration(models.Model):
    recipient = models.CharField(max_length=120)
    verified_vpa = models.CharField(max_length=120, blank=True)
    qr_image = models.BinaryField(editable=False)
    qr_content_type = models.CharField(max_length=20, editable=False)
    enabled = models.BooleanField(default=False)
    minutes = models.PositiveSmallIntegerField(default=15)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['enabled'], condition=Q(enabled=True), name='one_enabled_upi_configuration'),
            models.CheckConstraint(condition=Q(minutes__gte=5, minutes__lte=120), name='valid_upi_session_minutes'),
        ]

    def __str__(self):
        return f'UPI configuration #{self.pk}'


class Payment(models.Model):
    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('awaiting', 'Awaiting payment'),
        ('pending_verification', 'Pending verification'),
        ('under_review', 'Under review'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
        ('refund_pending', 'Refund pending'),
        ('refunded', 'Refunded'),
    ]
    
    PAYMENT_METHOD_CHOICES = [
        ('cod', 'Cash on Delivery'),
        ('card', 'Credit/Debit Card'),
        ('upi', 'UPI'),
        ('wallet', 'Wallet'),
    ]
    
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='payment')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES)
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending', db_index=True)
    transaction_id = models.CharField(max_length=200, blank=True)
    gateway_order_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    payment_gateway_response = models.JSONField(blank=True, null=True)
    upi_configuration = models.ForeignKey(UPIConfiguration, on_delete=models.PROTECT, null=True, blank=True)
    expires_at = models.DateTimeField(null=True, db_index=True)
    reservation_released_at = models.DateTimeField(null=True)
    verified_reference = models.CharField(max_length=35, unique=True, null=True, blank=True)
    received_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    verified_at = models.DateTimeField(null=True, db_index=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name='verified_upi_payments')
    refunded_at = models.DateTimeField(null=True, db_index=True)
    refund_reference = models.CharField(max_length=35, unique=True, null=True, blank=True)
    receipt_pdf = models.BinaryField(null=True, editable=False)
    customer_message = models.CharField(max_length=400, blank=True)
    delivery_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
        permissions = [('verify_upi', 'Can reconcile manual UPI payments')]
        constraints = [
            models.CheckConstraint(condition=Q(received_amount__isnull=True) | Q(received_amount__gt=0),
                                   name='upi_verified_amount_positive'),
        ]
    
    def __str__(self):
        return f'Payment for Order #{self.order.id} - {self.status}'


class UPISubmission(models.Model):
    payment = models.ForeignKey(Payment, related_name='upi_submissions', on_delete=models.PROTECT)
    reference = models.CharField(max_length=35, db_index=True)
    fingerprint = models.CharField(max_length=64, editable=False)
    note = models.CharField(max_length=300, blank=True)
    image = models.BinaryField(null=True, editable=False)
    image_type = models.CharField(max_length=20, blank=True, editable=False)
    late = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.UniqueConstraint(fields=['payment', 'fingerprint'], name='upi_submission_idempotency')]


class PaymentAudit(models.Model):
    payment = models.ForeignKey(Payment, related_name='audit', on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=35)
    note = models.CharField(max_length=400, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

from uuid import uuid4

from django.conf import settings
from django.db import models


class ChatSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    guest_key = models.CharField(max_length=64, blank=True)
    title = models.CharField(max_length=80, default='New chat')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    active_turn = models.UUIDField(null=True, editable=False)
    turn_expires_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        indexes = [
            models.Index(fields=['owner', '-updated_at']),
            models.Index(fields=['guest_key', '-updated_at']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(owner__isnull=False, guest_key='', expires_at__isnull=True)
                           | (models.Q(owner__isnull=True, expires_at__isnull=False) & ~models.Q(guest_key=''))),
                name='assistant_session_has_one_owner',
            ),
        ]


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = 'user', 'User'
        ASSISTANT = 'assistant', 'Assistant'

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=Role.choices)
    text = models.TextField()
    data = models.JSONField(default=dict, blank=True)
    share_with_ai = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['session', '-id'])]


class ChatFeedback(models.Model):
    message = models.OneToOneField(ChatMessage, on_delete=models.CASCADE, related_name='feedback')
    liked = models.BooleanField()
    updated_at = models.DateTimeField(auto_now=True)


class ChatAction(models.Model):
    class Kind(models.TextChoices):
        CART = 'cart', 'Add to cart'
        WISHLIST = 'wishlist', 'Add to wishlist'
        REMOVE = 'remove', 'Remove from cart'
        UPDATE = 'update', 'Update cart quantity'

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE, related_name='actions')
    product = models.ForeignKey('catalog.Product', on_delete=models.CASCADE)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    quantity = models.PositiveSmallIntegerField(default=1)
    browser_key = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, editable=False)
    result = models.JSONField(default=dict, blank=True, editable=False)


class ChatbotUsage(models.Model):
    class Outcome(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESS = 'success', 'Gemini success'
        FAILED = 'failed', 'Gemini failed'
        LOCAL = 'local', 'Database answer'
        FALLBACK = 'fallback', 'Database fallback'

    session = models.ForeignKey(ChatSession, null=True, on_delete=models.SET_NULL)
    topic = models.CharField(max_length=32, default='general')
    outcome = models.CharField(max_length=10, choices=Outcome.choices, default=Outcome.PENDING)
    error_type = models.CharField(max_length=24, blank=True)
    model = models.CharField(max_length=100, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    elapsed_ms = models.PositiveIntegerField(default=0)
    estimated_usd = models.DecimalField(max_digits=12, decimal_places=8, default=0)
    products = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class ChatRateBucket(models.Model):
    key = models.CharField(max_length=64)
    window = models.DateTimeField(db_index=True)
    hits = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['key', 'window'], name='assistant_unique_rate_window')]


class ChatbotSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'AI assistant setting'
        verbose_name_plural = 'AI assistant settings'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='assistant_single_settings_row')]

    def __str__(self):
        return 'Cartify AI Assistant'

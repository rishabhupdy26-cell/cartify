import hashlib
import hmac
import math
import secrets
import string
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F
from django.utils import timezone


class User(AbstractUser):
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Use username for login (compatible with Django admin)
    # Email is still unique and available for email-based features

    def __str__(self):
        return self.email


# ============================================================
# FEATURE 1 : OTP LOGIN  (email-based, real SMTP delivery)
# ============================================================
def _otp_setting(name, default):
    """Read an OTP_* tunable from settings with a safe default."""
    return getattr(settings, name, default)


class OTPVerification(models.Model):
    """Stores a cryptographically-secure, single-use OTP for email login.

    Security properties:
      * The OTP itself is NEVER stored.  Only an HMAC-SHA256 of the code
        (keyed with SECRET_KEY) is persisted, so a database/admin leak does
        not reveal usable codes.  The plain code exists only in memory long
        enough to be emailed (see ``OTPVerification.issue``).
      * Codes expire after ``settings.OTP_EXPIRY_SECONDS`` (5 minutes).
      * Codes are single-use: ``verify`` succeeds at most once per record.
      * Wrong guesses are counted atomically in the database, so parallel
        requests cannot bypass ``max_attempts``.
      * Issuing a new OTP for an address invalidates all older pending ones.

    Records are kept after use for admin auditing (Admin > OTP Verifications).
    """
    identifier = models.CharField(max_length=150, db_index=True, help_text="Email address used to login")
    otp_hash = models.CharField(
        max_length=64, editable=False,
        help_text="HMAC-SHA256 of the OTP code. The plain code is never stored.",
    )
    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    last_sent_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(
        null=True, blank=True, help_text="Client IP that requested this OTP (for rate limiting / audit)."
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'OTP Verification'
        verbose_name_plural = 'OTP Verifications'
        indexes = [
            models.Index(fields=['identifier', 'created_at'], name='users_otp_ident_created_idx'),
            models.Index(fields=['ip_address', 'created_at'], name='users_otp_ip_created_idx'),
        ]

    def __str__(self):
        return f"OTP for {self.identifier} ({'verified' if self.is_verified else 'pending'})"

    # ------------------------------------------------------------------
    # Creation
    # ------------------------------------------------------------------
    def save(self, *args, **kwargs):
        if not self.otp_hash:
            # Defensive: a record must never exist without a hash.  Prefer
            # ``OTPVerification.issue`` which also returns the plain code.
            self.otp_hash = self.hash_code(self.generate_otp())
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(seconds=_otp_setting('OTP_EXPIRY_SECONDS', 300))
        if not self.max_attempts:
            self.max_attempts = _otp_setting('OTP_MAX_VERIFY_ATTEMPTS', 5)
        super().save(*args, **kwargs)

    @classmethod
    def issue(cls, identifier, ip_address=None, *, invalidate_previous=True):
        """Create a fresh OTP for ``identifier`` and return ``(record, plain_code)``.

        Any previous unverified OTPs for the same address are expired
        by default. Login defers expiry until the mail provider accepts delivery.
        """
        identifier = identifier.strip().lower()
        now = timezone.now()
        if invalidate_previous:
            cls.objects.filter(
                identifier=identifier, is_verified=False, expires_at__gt=now
            ).update(expires_at=now)

        plain_code = cls.generate_otp()
        record = cls.objects.create(
            identifier=identifier,
            otp_hash=cls.hash_code(plain_code),
            max_attempts=_otp_setting('OTP_MAX_VERIFY_ATTEMPTS', 5),
            expires_at=now + timedelta(seconds=_otp_setting('OTP_EXPIRY_SECONDS', 300)),
            last_sent_at=now,
            ip_address=ip_address or None,
        )
        return record, plain_code

    @staticmethod
    def generate_otp():
        """Generate a cryptographically-secure random 6-digit OTP."""
        return ''.join(secrets.choice(string.digits) for _ in range(6))

    @staticmethod
    def hash_code(code):
        """HMAC-SHA256 the code with SECRET_KEY so stored hashes are useless
        without the server secret (a 6-digit space is trivially brute-forced
        with a plain hash)."""
        key = settings.SECRET_KEY.encode('utf-8')
        return hmac.new(key, str(code).strip().encode('utf-8'), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_locked(self):
        return self.attempts >= self.max_attempts

    @property
    def is_usable(self):
        return not self.is_verified and not self.is_expired and not self.is_locked

    @property
    def seconds_until_expiry(self):
        return max(0, math.ceil((self.expires_at - timezone.now()).total_seconds()))

    @property
    def seconds_until_resend_allowed(self):
        cooldown = _otp_setting('OTP_RESEND_COOLDOWN_SECONDS', 60)
        elapsed = (timezone.now() - self.last_sent_at).total_seconds()
        return max(0, math.ceil(cooldown - elapsed))

    @property
    def can_resend(self):
        return self.seconds_until_resend_allowed <= 0

    @property
    def attempts_remaining(self):
        return max(0, self.max_attempts - self.attempts)

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------
    def verify(self, code):
        """Check ``code`` against this OTP.

        Returns True exactly once, on the first correct guess of a live,
        unlocked, unverified code.  Every wrong guess is counted with an
        atomic ``UPDATE ... SET attempts = attempts + 1`` so concurrent
        requests cannot exceed ``max_attempts``.
        """
        code = (code or '').strip()
        if len(code) != 6 or not code.isdigit():
            return False

        now = timezone.now()
        if self.is_verified or now >= self.expires_at or self.attempts >= self.max_attempts:
            return False

        if hmac.compare_digest(self.otp_hash, self.hash_code(code)):
            # Single-use: this UPDATE only succeeds for the first caller.
            updated = OTPVerification.objects.filter(
                pk=self.pk, is_verified=False,
                expires_at__gt=now, attempts__lt=F('max_attempts'),
            ).update(is_verified=True, verified_at=now)
            if updated:
                self.is_verified = True
                self.verified_at = now
                return True
            return False

        # Wrong code -> atomic increment, capped at max_attempts.
        OTPVerification.objects.filter(
            pk=self.pk, attempts__lt=F('max_attempts')
        ).update(attempts=F('attempts') + 1)
        self.refresh_from_db(fields=['attempts'])
        return False

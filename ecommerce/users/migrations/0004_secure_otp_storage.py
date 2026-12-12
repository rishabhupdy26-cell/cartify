# Hand-written migration — hardens OTPVerification storage.
#
# 1. otp_code  ->  otp_hash   (the plain 6-digit code is never stored again)
# 2. Existing rows: the old plain-text codes are wiped and the rows are
#    expired, so no previously issued code can be used or read after upgrade.
# 3. New audit / rate-limit fields: verified_at, ip_address.
# 4. Composite indexes used by the rate limiter queries.

from django.db import migrations, models
from django.utils import timezone


def _scrub_legacy_codes(apps, schema_editor):
    """Replace plain-text codes with a non-matching marker and expire them.

    Any value that is not a 64-char hex HMAC can never satisfy
    ``hmac.compare_digest`` in ``OTPVerification.verify``, and the row is
    expired as well, so legacy OTPs are doubly unusable.
    """
    OTPVerification = apps.get_model('users', 'OTPVerification')
    now = timezone.now()
    OTPVerification.objects.all().update(otp_hash='legacy-scrubbed')
    OTPVerification.objects.filter(is_verified=False, expires_at__gt=now).update(expires_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0003_alter_otpverification_identifier'),
    ]

    operations = [
        migrations.RenameField(
            model_name='otpverification',
            old_name='otp_code',
            new_name='otp_hash',
        ),
        migrations.AlterField(
            model_name='otpverification',
            name='otp_hash',
            field=models.CharField(
                editable=False,
                help_text='HMAC-SHA256 of the OTP code. The plain code is never stored.',
                max_length=64,
            ),
        ),
        migrations.RunPython(_scrub_legacy_codes, migrations.RunPython.noop),
        migrations.AddField(
            model_name='otpverification',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='otpverification',
            name='ip_address',
            field=models.GenericIPAddressField(
                blank=True,
                help_text='Client IP that requested this OTP (for rate limiting / audit).',
                null=True,
            ),
        ),
        migrations.AddIndex(
            model_name='otpverification',
            index=models.Index(fields=['identifier', 'created_at'], name='users_otp_ident_created_idx'),
        ),
        migrations.AddIndex(
            model_name='otpverification',
            index=models.Index(fields=['ip_address', 'created_at'], name='users_otp_ip_created_idx'),
        ),
    ]

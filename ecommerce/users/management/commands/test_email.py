"""
Management command to verify Gmail SMTP configuration.

Usage:
    python manage.py test_email                        # sends to EMAIL_HOST_USER
    python manage.py test_email someone@example.com    # sends to a specific address
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Send a test email to verify Gmail SMTP configuration for OTP login.'

    def add_arguments(self, parser):
        parser.add_argument(
            'recipient',
            nargs='?',
            default=None,
            help='Email address to send the test to (defaults to EMAIL_HOST_USER).',
        )

    def handle(self, *args, **options):
        self.stdout.write('')
        self.stdout.write(self.style.HTTP_INFO('=== Cartify Email Configuration Check ==='))
        self.stdout.write('')

        # ---- 1. Print current config (never print the password) ----
        host_user = settings.EMAIL_HOST_USER
        host_pass = settings.EMAIL_HOST_PASSWORD
        self.stdout.write(f'  EMAIL_BACKEND       : {settings.EMAIL_BACKEND}')
        self.stdout.write(f'  EMAIL_HOST          : {settings.EMAIL_HOST}')
        self.stdout.write(f'  EMAIL_PORT          : {settings.EMAIL_PORT}')
        self.stdout.write(f'  EMAIL_USE_TLS       : {settings.EMAIL_USE_TLS}')
        self.stdout.write(f'  EMAIL_TIMEOUT       : {getattr(settings, "EMAIL_TIMEOUT", None)}s')
        self.stdout.write(f'  GMAIL_EMAIL         : {host_user or self.style.ERROR("(empty)")}')
        pass_display = (
            f'{"*" * len(host_pass)}  ({len(host_pass)} chars, whitespace stripped)'
            if host_pass else self.style.ERROR('(empty)')
        )
        self.stdout.write(f'  GMAIL_APP_PASSWORD  : {pass_display}')
        self.stdout.write(f'  DEFAULT_FROM_EMAIL  : {settings.DEFAULT_FROM_EMAIL}')
        self.stdout.write('')

        # ---- 2. Validate ----
        errors = []
        if not host_user:
            errors.append('GMAIL_EMAIL is empty. Set it in your .env file.')
        elif '@' not in host_user:
            errors.append('GMAIL_EMAIL does not look like an email address.')
        if not host_pass:
            errors.append('GMAIL_APP_PASSWORD is empty. Set it in your .env file.')
        elif len(host_pass) != 16:
            errors.append(
                f'GMAIL_APP_PASSWORD should be a 16-character Google App Password '
                f'(got {len(host_pass)} characters after removing spaces). '
                'Generate one at https://myaccount.google.com/apppasswords'
            )

        if errors:
            for e in errors:
                self.stdout.write(self.style.ERROR(f'  ERROR: {e}'))
            self.stdout.write('')
            raise CommandError(
                'Email is not configured correctly. Create/update your .env file. '
                'See .env.example for instructions.'
            )

        self.stdout.write(self.style.SUCCESS('  Configuration looks good.'))
        self.stdout.write('')

        # ---- 3. Send test email ----
        recipient = options['recipient'] or host_user
        self.stdout.write(f'  Sending test email to: {recipient} ...')

        try:
            msg = EmailMultiAlternatives(
                subject='Cartify Test — Email OTP is Working!',
                body=(
                    'This is a test email from your Cartify application.\n\n'
                    'If you received this, your Gmail SMTP configuration is correct '
                    'and OTP login emails will work.\n\n'
                    '— Cartify'
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient],
            )
            msg.send(fail_silently=False)
        except Exception as exc:
            self.stdout.write('')
            self.stdout.write(self.style.ERROR(f'  FAILED: [{type(exc).__name__}] {exc}'))
            self.stdout.write('')
            raise CommandError(
                'Email send failed. Check the error above. '
                'Common fixes: verify App Password, enable 2-Step Verification, '
                'check internet connection.'
            )

        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS(
            f'  SUCCESS! Test email sent to {recipient}.'
        ))
        self.stdout.write(self.style.SUCCESS(
            '  Check your inbox (and spam folder) to confirm delivery.'
        ))
        self.stdout.write('')

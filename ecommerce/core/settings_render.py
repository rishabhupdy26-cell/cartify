import warnings

import dj_database_url
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .settings import *


DEBUG = False
SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
if not SECRET_KEY.strip():
    raise ValueError('DJANGO_SECRET_KEY must not be empty')

ALLOWED_HOSTS = ['localhost', '127.0.0.1', os.environ['RENDER_EXTERNAL_HOSTNAME']]
ALLOWED_HOSTS += os.environ.get('DJANGO_ALLOWED_HOSTS', '').split()
CSRF_TRUSTED_ORIGINS = [f'https://{host}' for host in ALLOWED_HOSTS[2:]]

DATABASES = {'default': dj_database_url.parse(os.environ['DATABASE_URL'], conn_health_checks=True)}

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# WhiteNoise serves the demo images bundled with the release.
WHITENOISE_ROOT = BASE_DIR / 'render_assets'

OTP_CLIENT_IP_HEADER = 'HTTP_CF_CONNECTING_IP'
CHATBOT_CLIENT_IP_HEADER = OTP_CLIENT_IP_HEADER

# Optional HTTPS delivery for password resets and login codes on Render.
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
BREVO_SENDER_EMAIL = os.environ.get('BREVO_SENDER_EMAIL', '').strip()

# Report incomplete account mail configuration without logging either value.
if 'BREVO_API_KEY' in os.environ or 'BREVO_SENDER_EMAIL' in os.environ:
    if not BREVO_API_KEY:
        warnings.warn('Cartify account mail: BREVO_API_KEY is missing or empty.', RuntimeWarning)
    if not BREVO_SENDER_EMAIL:
        warnings.warn('Cartify account mail: BREVO_SENDER_EMAIL is missing or empty.', RuntimeWarning)
    else:
        try:
            validate_email(BREVO_SENDER_EMAIL)
        except ValidationError:
            warnings.warn('Cartify account mail: BREVO_SENDER_EMAIL is invalid.', RuntimeWarning)

smtp_host = os.environ.get('SMTP_HOST', '').strip()
if smtp_host:
    EMAIL_HOST = smtp_host
    EMAIL_PORT = int(os.environ.get('SMTP_PORT', '2525'))
    EMAIL_HOST_USER = os.environ.get('SMTP_USER', '').strip()
    EMAIL_HOST_PASSWORD = os.environ.get('SMTP_PASSWORD', '')
    DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', '').strip()
else:
    DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', DEFAULT_FROM_EMAIL)

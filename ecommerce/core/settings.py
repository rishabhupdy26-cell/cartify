from pathlib import Path
import os
import sys
from dotenv import load_dotenv
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Load .env file (if present) — keeps secrets out of source code.
# Place a .env file next to manage.py or in the repo root.  See .env.example.
# Precedence (highest first):
#   1. real environment variables (shell / PythonAnywhere WSGI / OS settings)
#   2. ecommerce/.env       (project root, next to manage.py)
#   3. ecommerce shopdjango/.env (repo root)
# override=False means a .env file never clobbers a variable that is already
# set, so the first file loaded wins over the second.
# ---------------------------------------------------------------------------
load_dotenv(BASE_DIR / '.env', override=False)         # project root (ecommerce/.env)
load_dotenv(BASE_DIR.parent / '.env', override=False)  # repo root (ecommerce shopdjango/.env)

# ---------------------------------------------------------------------------
# Environment detection
# Set DJANGO_PRODUCTION=1 on PythonAnywhere to activate production settings.
# Locally this is unset, so everything works exactly as before.
# ---------------------------------------------------------------------------
IS_PRODUCTION = os.environ.get('DJANGO_PRODUCTION', '') == '1'

SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-local-dev-key-change-in-production',
)

DEBUG = not IS_PRODUCTION
RAZORPAY_TEST_KEY_ID = os.environ.get('RAZORPAY_TEST_KEY_ID', '').strip()
RAZORPAY_TEST_KEY_SECRET = os.environ.get('RAZORPAY_TEST_KEY_SECRET', '').strip()

ALLOWED_HOSTS = ['*'] if DEBUG else [
    '<YOUR_PA_USERNAME>.pythonanywhere.com',
    'localhost',
    '127.0.0.1',
]

if IS_PRODUCTION:
    CSRF_TRUSTED_ORIGINS = [
        'https://<YOUR_PA_USERNAME>.pythonanywhere.com',
    ]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    # Third party apps
    'crispy_forms',
    'crispy_bootstrap5',
    # Custom apps
    'users',
    'catalog',
    'cart',
    'orders',
    'payments',
    'wishlist',
    'order_tracking',
    'promotions',
    'gamification',
    'shopping_assistant',
]



CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'
AUTH_USER_MODEL = 'users.User'
LOGIN_URL = '/users/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'cart.context_processors.cart_count',
                'wishlist.context_processors.wishlist_count_processor',
                'promotions.context_processors.compare_count_processor',
                'promotions.context_processors.active_flash_sale_processor',
                'promotions.context_processors.admin_notifications_processor',
                'gamification.context_processors.gamification_processor',
                'shopping_assistant.context_processors.assistant_widget',
            ],

        },
    },
]

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if 'test' in sys.argv[1:2]
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '').strip()
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', '').strip() or 'gemini-3.5-flash-lite'
MARKET_ENABLE_DEMO = os.environ.get('MARKET_ENABLE_DEMO', '').lower() == 'true'
MARKET_ENABLE_FORECAST = os.environ.get('MARKET_ENABLE_FORECAST', '').lower() == 'true'
MARKET_ALERT_EMAIL_ENABLED = os.environ.get('MARKET_ALERT_EMAIL_ENABLED', '').lower() == 'true'
CHATBOT_DAILY_AI_LIMIT = int(os.environ.get('CHATBOT_DAILY_AI_LIMIT', '150'))
CHATBOT_CLIENT_IP_HEADER = 'HTTP_X_REAL_IP' if IS_PRODUCTION else ''

# ---------------------------------------------------------------------------
# Internationalization (i18n)
# ---------------------------------------------------------------------------
USE_I18N = True
USE_L10N = True

LANGUAGE_CODE = 'en'

LANGUAGES = [
    ('en', _('English')),
    ('hi', _('Hindi')),
    ('ta', _('Tamil')),
    ('te', _('Telugu')),
    ('kn', _('Kannada')),
    ('ml', _('Malayalam')),
    ('bn', _('Bengali')),
    ('mr', _('Marathi')),
]

LOCALE_PATHS = [
    BASE_DIR / 'locale',
]

# ---------------------------------------------------------------------------
# Time zones
# ---------------------------------------------------------------------------
# USE_TZ=True stores every DateTimeField in UTC and makes timezone.now()
# aware, so flash-sale / offer / coupon start-end comparisons are exact
# regardless of the server's local clock. TIME_ZONE controls how datetimes
# are *displayed* (admin forms, templates) and is set to India as the store
# prices in rupees. Override with the DJANGO_TIME_ZONE env var if needed.
USE_TZ = True
TIME_ZONE = os.environ.get('DJANGO_TIME_ZONE', 'Asia/Kolkata')

# Session for cart
SESSION_COOKIE_AGE = 86400  # 1 day

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {
            'min_length': 8,
        }
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# ---------------------------------------------------------------------------
# Email — Gmail SMTP for OTP delivery
# ---------------------------------------------------------------------------
# Credentials are read ONLY from environment variables (or the git-ignored
# .env file, see .env.example) — never hardcode them here:
#   GMAIL_EMAIL        = full Gmail address that sends the OTP emails
#   GMAIL_APP_PASSWORD = 16-character Google App Password (NOT the normal
#                        Gmail password; requires 2-Step Verification)
# EMAIL_HOST_USER / EMAIL_HOST_PASSWORD are still accepted as a deprecated
# fallback so older deployments keep working.
# If credentials are missing, the OTP views show a friendly error instead
# of crashing.
# ---------------------------------------------------------------------------
GMAIL_EMAIL = (
    os.environ.get('GMAIL_EMAIL') or os.environ.get('EMAIL_HOST_USER', '')
).strip()
# Google displays App Passwords in 4 groups ("abcd efgh ijkl mnop"); the
# spaces are not part of the password, so strip all whitespace.
GMAIL_APP_PASSWORD = ''.join(
    (os.environ.get('GMAIL_APP_PASSWORD') or os.environ.get('EMAIL_HOST_PASSWORD', '')).split()
)

# HTTPS account mail is available in both local and Render settings.
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
BREVO_SENDER_EMAIL = os.environ.get('BREVO_SENDER_EMAIL', '').strip()
if 'test' in sys.argv[1:2]:
    BREVO_API_KEY = BREVO_SENDER_EMAIL = ''  # HTTP mail bypasses Django's test outbox.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True          # STARTTLS on port 587
EMAIL_USE_SSL = False         # must be False when EMAIL_USE_TLS is True
EMAIL_TIMEOUT = 20            # seconds — never let a stuck SMTP call hang a request
EMAIL_HOST_USER = GMAIL_EMAIL
EMAIL_HOST_PASSWORD = GMAIL_APP_PASSWORD
DEFAULT_FROM_EMAIL = f'Cartify <{GMAIL_EMAIL}>' if GMAIL_EMAIL else 'Cartify <noreply@cartify.local>'

# ---------------------------------------------------------------------------
# Email OTP login — security limits (all values can be tuned here)
# ---------------------------------------------------------------------------
OTP_EXPIRY_SECONDS = 300                     # OTP valid for 5 minutes
OTP_MAX_VERIFY_ATTEMPTS = 5                  # wrong guesses allowed per OTP
OTP_RESEND_COOLDOWN_SECONDS = 60             # min gap between OTP emails per address
OTP_RATE_LIMIT_WINDOW_SECONDS = 3600         # sliding window for the limits below
OTP_MAX_REQUESTS_PER_EMAIL = 5               # OTP emails per address per window
OTP_MAX_REQUESTS_PER_IP = 20                 # OTP emails per client IP per window
OTP_MAX_FAILED_VERIFICATIONS_PER_EMAIL = 15  # wrong codes per address per window
# PythonAnywhere's load balancer puts the real client IP in X-Real-IP.
# Only trust that header in production (locally it could be spoofed).
OTP_TRUST_X_REAL_IP = IS_PRODUCTION

# ---------------------------------------------------------------------------
# Logging — ensure app-level loggers print to terminal in development
# ---------------------------------------------------------------------------
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {
            'format': '[{levelname}] {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'loggers': {
        'users': {
            'handlers': ['console'],
            'level': 'DEBUG' if DEBUG else 'WARNING',
            'propagate': False,
        },
    },
}

# ---------------------------------------------------------------------------
# Production security hardening (only when deployed)
# ---------------------------------------------------------------------------
if IS_PRODUCTION:
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = 'DENY'

# Return policy opt-in. Coupons are otherwise consumed by the original order.
RESTORE_VALID_DAILY_COUPON = os.environ.get('RESTORE_VALID_DAILY_COUPON','').lower() == 'true'
RETURN_SUPPORT_EMAIL = os.environ.get('RETURN_SUPPORT_EMAIL','').strip()

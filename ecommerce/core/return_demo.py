"""Local, separate database for a classroom walkthrough."""

from .settings import *  # noqa: F403

RETURNS_DEMO = True
DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "return-demo.sqlite3"}
}
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SESSION_COOKIE_NAME = "cartify_demo_session"
CSRF_COOKIE_NAME = "cartify_demo_csrf"
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "return-demo"}
}
MEDIA_ROOT = BASE_DIR / "return-demo-media"
GEMINI_API_KEY = ""
DEBUG = True
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def banner(request):
    return {"returns_demo": True}


TEMPLATES[0]["OPTIONS"]["context_processors"].append("core.return_demo.banner")

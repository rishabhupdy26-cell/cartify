"""Customer password recovery. All authority stays in the server-side session."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import BoundedSemaphore
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.middleware.csrf import rotate_token
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from . import account_mail
from .forms import OTPVerifyForm
from .models import OTPVerification, User
from .views import (
    _clear_otp_session,
    _client_ip,
    _email_configured,
    _mask_email,
    _otp_request_rate_limited,
    _otp_verify_rate_limited,
    _safe_next_url,
    _send_otp_email,
)

logger = logging.getLogger(__name__)
SESSION = "password_recovery"
# Bound mail work per process. Provider latency must not disclose account existence.
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="recovery-mail")
_slots = BoundedSemaphore(8)


class RecoveryEmail(forms.Form):
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "autofocus": True,
            }
        ),
    )


class ChoosePassword(SetPasswordForm):
    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        if self.user.check_password(password):
            raise forms.ValidationError("Choose a password different from your current one.")
        return password


def _deliver(recipient, code=None):
    if not recipient:
        return
    try:
        if code is not None:
            _send_otp_email(recipient, code, recovery=True)
        else:
            if not account_mail.send(
                recipient,
                "Your Cartify password was changed",
                "Your Cartify password has been changed. Your previous sessions are signed out.\n\n"
                "If you did not make this change, secure your email account and use Forgot password "
                "on Cartify immediately. Never share a verification code with anyone.",
            ):
                logger.warning("Password change alert was not accepted by the email service.")
    except Exception:
        # A mail outage must never roll back a password change or expose a credential in logs.
        logger.error("Password recovery mail delivery failed.")


def _queue_mail(recipient, code=None):
    if settings.EMAIL_BACKEND == "django.core.mail.backends.locmem.EmailBackend":
        _deliver(recipient, code)
        return True
    if not _slots.acquire(blocking=False):
        logger.warning("Recovery mail queue is full.")
        return False
    try:
        future = _executor.submit(_deliver, recipient, code)
    except RuntimeError:
        _slots.release()
        return False
    future.add_done_callback(lambda _: _slots.release())
    return True


def _identifier(email):
    # This namespace cannot be a login email. Avoid storing unknown recipients in the audit log.
    return "reset/" + salted_hmac("cartify.recovery", email, algorithm="sha256").hexdigest()


def _account(email, *, lock=False):
    qs = User.objects.filter(email__iexact=email).order_by("pk")
    if lock:
        qs = qs.select_for_update()
    matches = list(qs[:2])
    if len(matches) == 1:
        user = matches[0]
        if (
            user.email.lower() == email
            and user.is_active
            and user.has_usable_password()
            and not user.is_staff
            and not user.is_superuser
        ):
            return user
    return None


def _latest(state):
    if not state:
        return None
    otp = OTPVerification.objects.filter(identifier=_identifier(state["email"])).order_by("-pk").first()
    if otp and otp.pk == state["record"]:
        return otp
    return None


def _issue(request, email, target):
    if not _email_configured():
        return "Email recovery is temporarily unavailable. Please try again later."
    key, ip = _identifier(email), _client_ip(request)
    with transaction.atomic():
        user = _account(email, lock=True)
        limited = _otp_request_rate_limited(key, ip)
        if limited:
            return limited
        if _otp_verify_rate_limited(key):
            return "Too many incorrect attempts. Please try again later."
        # Ineligible addresses have the same timers, response, and rate limits as customers.
        otp, code = OTPVerification.issue(key, ip_address=ip)
        token = default_token_generator.make_token(user) if user else ""
    if not _queue_mail(user.email if user else None, code):
        otp.delete()
        return "Email recovery is busy. Please try again shortly."
    request.session.cycle_key()
    request.session[SESSION] = dict(email=email, record=otp.pk, token=token, next=target)
    return None


def _page(request, step, **context):
    state = request.session.get(SESSION, {})
    target = state.get("next") if step != 1 else request.GET.get("next")
    target = _safe_next_url(request, target, fallback="")
    suffix = "?" + urlencode({"next": target}) if target else ""
    return render(
        request,
        "users/recovery.html",
        {
            "step": step,
            "login_url": reverse("login") + suffix,
            "restart_url": reverse("password_reset") + suffix,
            "masked_email": _mask_email(state["email"]) if state else "",
            **context,
        },
    )


def _expired(request):
    state = request.session.pop(SESSION, {})
    target = _safe_next_url(request, state.get("next"), fallback="")
    params = {"expired": "1"}
    if target:
        params["next"] = target
    return redirect(reverse("password_reset") + "?" + urlencode(params))


@never_cache
@sensitive_post_parameters("email")
@require_http_methods(["GET", "POST"])
def start(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = RecoveryEmail(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        state = request.session.get(SESSION, {})
        otp = _latest(state)
        if state.get("email") == email and otp and otp.is_usable and not otp.can_resend:
            return redirect("password_reset_verify")
        error = _issue(request, email, _safe_next_url(request, request.GET.get("next"), fallback=""))
        if not error:
            return redirect("password_reset_verify")
        form.add_error(None, error)
    return _page(
        request,
        1,
        form=form,
        expired=request.method == "GET" and request.GET.get("expired"),
        configured=_email_configured(),
    )


def _code_page(request, otp, error=""):
    return _page(
        request,
        2,
        otp=otp,
        error=error,
        expires=otp.seconds_until_expiry,
        cooldown=otp.seconds_until_resend_allowed,
    )


@never_cache
@sensitive_post_parameters("otp_code")
@require_http_methods(["GET", "POST"])
def verify(request):
    if request.user.is_authenticated:
        return redirect("profile")
    state = request.session.get(SESSION)
    otp = _latest(state)
    if not otp:
        return _expired(request)
    if otp.is_verified:
        return redirect("password_reset_confirm")
    error = ""
    if request.method == "POST" and otp.is_usable:
        form = OTPVerifyForm(request.POST)
        if _otp_verify_rate_limited(otp.identifier):
            error = "Too many incorrect attempts. Please try again later."
        elif not form.is_valid() or not form.cleaned_data["otp_code"].isascii():
            error = "Enter all six digits from your email."
        elif otp.verify(form.cleaned_data["otp_code"]):
            request.session.cycle_key()
            rotate_token(request)
            request.session[SESSION] = {**state, "verified": True}
            return redirect("password_reset_confirm")
        else:
            error = f"Incorrect code. Attempts remaining: {otp.attempts_remaining}."
    return _code_page(request, otp, error)


@never_cache
@require_POST
def resend(request):
    if request.user.is_authenticated:
        return redirect("profile")
    state = request.session.get(SESSION)
    otp = _latest(state)
    if not otp or otp.is_verified:
        return _expired(request)
    error = _issue(request, state["email"], state["next"])
    if error:
        return _code_page(request, otp, error)
    return redirect("password_reset_verify")


@never_cache
@sensitive_post_parameters("new_password1", "new_password2")
@require_http_methods(["GET", "POST"])
def choose(request):
    if request.user.is_authenticated:
        return redirect("profile")
    state = request.session.get(SESSION, {})
    if not state.get("verified"):
        return _expired(request)
    saving = request.method == "POST"
    with transaction.atomic():
        user = _account(state["email"], lock=saving)
        otp = _latest(state)
        if (
            not user
            or not otp
            or not otp.is_verified
            or not otp.verified_at
            or otp.verified_at + timedelta(seconds=settings.OTP_EXPIRY_SECONDS) <= timezone.now()
            or not default_token_generator.check_token(user, state["token"])
        ):
            return _expired(request)
        form = ChoosePassword(user, request.POST if saving else None)
        if saving and form.is_valid():
            form.save()
            # Changing the password invalidates Django sessions and the reset token.
            OTPVerification.objects.filter(
                identifier=state["email"], is_verified=False, expires_at__gt=timezone.now()
            ).update(expires_at=timezone.now())
            transaction.on_commit(lambda: _queue_mail(user.email), robust=True)
            _clear_otp_session(request)
            request.session.cycle_key()
            rotate_token(request)
            response = _page(request, 4)
            request.session.pop(SESSION, None)
            return response
    return _page(request, 3, form=form)

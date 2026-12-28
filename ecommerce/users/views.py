import logging
import socket
import smtplib
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from django.utils.translation import gettext as _

from . import account_mail
from .forms import RegisterForm, ProfileForm, OTPRequestForm, OTPVerifyForm
from .models import User, OTPVerification

logger = logging.getLogger(__name__)


def register_view(request):
    if request.user.is_authenticated:
        return redirect('/')
    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save(commit=False)
        user.email = form.cleaned_data['email']
        user.save()
        login(request, user)
        messages.success(request, _('Account created! Welcome.'))
        return redirect(_safe_next_url(request, request.GET.get('next')))
    return render(request, 'users/register.html', {'form': form, 'next': request.GET.get('next', '')})

@never_cache
@sensitive_post_parameters('email', 'password')
def login_view(request):
    if request.user.is_authenticated:
        return redirect('/')
    if request.method == 'POST':
        login_input = request.POST.get('email', '').strip()  # Can be username or email
        password = request.POST.get('password')
        
        # Try to authenticate with username or email
        user = authenticate(request, username=login_input, password=password)
        
        # If username didn't work, try email lookup
        if not user and '@' in login_input:
            try:
                user_obj = User.objects.get(email=login_input)
                user = authenticate(request, username=user_obj.username, password=password)
            except User.DoesNotExist:
                # A reset can be requested with different casing. Only accept a unique match.
                matches = list(User.objects.filter(email__iexact=login_input)[:2])
                if len(matches) == 1:
                    user = authenticate(request, username=matches[0].username, password=password)
        
        if user:
            login(request, user)
            messages.success(request, _('Welcome back, {name}!').format(name=user.first_name or user.username))
            return redirect(_safe_next_url(request, request.GET.get('next')))
        messages.error(request, _('Invalid username/email or password.'))
    return render(request, 'users/login.html', {'next': request.GET.get('next', ''), 'identifier': request.POST.get('email','')})

def logout_view(request):
    logout(request)
    messages.info(request, _('Logged out successfully.'))
    return redirect('/')

@login_required
def profile_view(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, _('Profile updated!'))
    return render(request, 'users/profile.html', {'form': form})


# ============================================================
# FEATURE 1 : OTP LOGIN  (email-based)
# ============================================================
OTP_SESSION_KEY = 'otp_login_identifier'
OTP_RECORD_SESSION_KEY = 'otp_login_record_id'
OTP_NEXT_SESSION_KEY = 'otp_login_next'
OTP_SESSION_KEYS = (OTP_SESSION_KEY, OTP_RECORD_SESSION_KEY, OTP_NEXT_SESSION_KEY)


def _otp_setting(name, default):
    return getattr(settings, name, default)


def _safe_next_url(request, candidate, fallback='/'):
    """Only allow redirects to this site (prevents open-redirect phishing)."""
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return fallback


def _client_ip(request):
    """Use the deployment's trusted proxy header for the network limit."""
    header = _otp_setting('OTP_CLIENT_IP_HEADER', '')
    if not header and _otp_setting('OTP_TRUST_X_REAL_IP', False):
        header = 'HTTP_X_REAL_IP'
    for value in (request.META.get(header), request.META.get('REMOTE_ADDR')):
        try:
            return str(ip_address(value))
        except ValueError:
            continue
    return None


def _clear_otp_session(request):
    for key in OTP_SESSION_KEYS:
        request.session.pop(key, None)


def _otp_request_rate_limited(identifier, ip):
    """Return a user-facing message if the OTP *request* limits are hit, else None.

    Limits (configurable in settings):
      * per email  : OTP_MAX_REQUESTS_PER_EMAIL per OTP_RATE_LIMIT_WINDOW_SECONDS
      * per client : OTP_MAX_REQUESTS_PER_IP    per OTP_RATE_LIMIT_WINDOW_SECONDS
      * cooldown   : OTP_RESEND_COOLDOWN_SECONDS between emails to one address
    """
    window = timedelta(seconds=_otp_setting('OTP_RATE_LIMIT_WINDOW_SECONDS', 3600))
    since = timezone.now() - window

    latest = OTPVerification.objects.filter(identifier=identifier).order_by('-last_sent_at').first()
    if latest and not latest.can_resend:
        wait = latest.seconds_until_resend_allowed
        return _('Please wait {seconds} seconds before requesting another code.').format(seconds=wait)

    email_count = OTPVerification.objects.filter(identifier=identifier, created_at__gte=since).count()
    if email_count >= _otp_setting('OTP_MAX_REQUESTS_PER_EMAIL', 5):
        logger.warning('OTP request limit hit for %s', _mask_email(identifier))
        return _('Too many codes have been requested for this email. Please try again in about an hour.')

    if ip:
        ip_count = OTPVerification.objects.filter(ip_address=ip, created_at__gte=since).count()
        if ip_count >= _otp_setting('OTP_MAX_REQUESTS_PER_IP', 20):
            logger.warning('OTP request limit hit for IP %s', ip)
            return _('Too many OTP requests from your network. Please try again later.')

    return None


def _otp_verify_rate_limited(identifier):
    """Return True if this address has had too many wrong guesses recently.

    Sums failed attempts across all OTPs for the address in the window, so an
    attacker cannot reset the counter simply by requesting a new code.
    """
    window = timedelta(seconds=_otp_setting('OTP_RATE_LIMIT_WINDOW_SECONDS', 3600))
    since = timezone.now() - window
    failed = sum(
        OTPVerification.objects.filter(identifier=identifier, created_at__gte=since)
        .values_list('attempts', flat=True)
    )
    return failed >= _otp_setting('OTP_MAX_FAILED_VERIFICATIONS_PER_EMAIL', 15)


def _find_user_by_email(email):
    """Find a user by email address."""
    return User.objects.filter(email__iexact=email).order_by('id').first()


def _create_user_for_email(email):
    """Auto-create a brand new account for an email that has never logged in
    before.  No password is usable — the user can only log in via OTP until
    they explicitly set a password from their profile.
    """
    local_part = email.split('@')[0]
    base_username = local_part[:30]
    username = base_username
    suffix = 1
    while User.objects.filter(username=username).exists():
        username = f'{base_username}_{suffix}'
        suffix += 1

    user = User(username=username, email=email)
    user.set_unusable_password()
    user.save()
    return user


def _mask_email(email):
    """Mask an email for display: 'john.doe@gmail.com' -> 'jo***oe@gmail.com'"""
    try:
        local, domain = email.rsplit('@', 1)
        if len(local) <= 3:
            masked_local = local[0] + '***'
        else:
            masked_local = local[:2] + '***' + local[-2:]
        return f'{masked_local}@{domain}'
    except Exception:
        return email


def _email_configured():
    return account_mail.configured()


@sensitive_variables()
def _send_otp_email(email, otp_code, *, recovery=False):
    """Send a branded OTP email through the configured account mail provider.

    Returns (True, '') on success, or (False, user_message) on failure.
    The OTP is NEVER printed to console, logs, or returned to the browser.
    """
    # ---- Pre-flight: check credentials are loaded ----
    if not _email_configured():
        logger.error("OTP email configuration is incomplete reason=%s", account_mail.configuration_error())
        return False, _(
            'Email login is temporarily unavailable because the email service '
            'is not configured. Please use your password to log in or contact support.'
        )

    expiry_minutes = max(1, _otp_setting('OTP_EXPIRY_SECONDS', 300) // 60)
    subject = 'Your Cartify password reset code' if recovery else 'Your Cartify Login Code'
    purpose = 'password reset' if recovery else 'login'

    html_body = render_to_string('users/otp_email.html', {
        'otp_code': otp_code,
        'recovery': recovery,
        'email': email,
        'expiry_minutes': expiry_minutes,
    })
    plain_body = (
        f'Your Cartify {purpose} code is: {otp_code}\n\n'
        f'This code is valid for {expiry_minutes} minutes and can be used only once.\n'
        f'It was requested for {email}.\n\n'
        'If you did not request this code, you can safely ignore this email. '
        'Never share this code with anyone - Cartify staff will never ask for it.\n\n'
        '- Cartify'
    )

    try:
        if not account_mail.send(email, subject, plain_body, html_body):
            logger.error('OTP email backend did not accept the message')
            return False, _('Could not send the OTP email right now. Please try again shortly.')
        logger.info('OTP email accepted by provider')
        return True, ''

    except smtplib.SMTPAuthenticationError as exc:
        logger.error('OTP SMTP authentication failed (status %s)', exc.smtp_code)
        return False, _(
            'Email authentication failed. The site administrator needs to check '
            'the email service configuration.'
        )
    except smtplib.SMTPRecipientsRefused:
        logger.warning('SMTP recipient refused for %s', _mask_email(email))
        return False, _('That email address was rejected by the mail server. Please check it and try again.')
    except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        logger.error('SMTP connection problem [%s]', type(exc).__name__)
        return False, _('Could not connect to the email server. Please try again in a moment.')
    except Exception as exc:  # noqa: BLE001 - last resort, never leak details to the user
        logger.error('Unexpected error sending OTP email [%s]', type(exc).__name__)
        return False, _('Could not send the OTP email right now. Please try again shortly.')


def _issue_and_send_otp(request, identifier):
    """Rate-limit, create a fresh OTP, email it and bind it to this session.

    Returns (ok, error_message).  On success the session holds the email and
    the OTP record id, so only this browser session can verify this code.
    """
    ip = _client_ip(request)

    limited = _otp_request_rate_limited(identifier, ip)
    if limited:
        return False, limited

    # Refuse to email a deactivated account (don't reveal that it exists).
    user = _find_user_by_email(identifier)
    if user and not user.is_active:
        logger.warning('OTP requested for inactive account %s', _mask_email(identifier))
        return False, _('We could not send a code to that address. Please contact support.')

    # A failed resend must leave the previous session-bound code usable.
    otp, plain_code = OTPVerification.issue(identifier, ip_address=ip, invalidate_previous=False)
    sent, err_msg = _send_otp_email(identifier, plain_code)
    del plain_code  # keep the code in memory no longer than needed

    if not sent:
        otp.delete()  # unsent code must not count against the user or stay usable
        return False, err_msg

    OTPVerification.objects.filter(identifier=identifier, pk__lt=otp.pk, is_verified=False,
                                   expires_at__gt=timezone.now()).update(expires_at=timezone.now())
    # Bind the OTP to this session.  cycle_key() keeps session data but gives
    # the browser a brand-new session id (session-fixation protection).
    request.session.cycle_key()
    request.session[OTP_SESSION_KEY] = identifier
    request.session[OTP_RECORD_SESSION_KEY] = otp.id
    return True, ''


@never_cache
@sensitive_post_parameters('identifier')
def otp_login_view(request):
    """Step 1: user enters their email address, receives OTP via email."""
    if request.user.is_authenticated:
        return redirect('/')

    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    delivery_error = ""
    initial = {'next': request.GET.get('next', '')}
    form = OTPRequestForm(request.POST or None, initial=initial)

    if request.method == 'POST' and form.is_valid():
        identifier = form.cleaned_data['identifier']  # cleaned, lower-cased email
        next_url = _safe_next_url(request, form.cleaned_data.get('next'), fallback='')

        # Same browser re-submitting the same email while its code is still
        # live and the resend cooldown is running: just go back to the verify
        # page instead of showing a "please wait" error.  This only reuses an
        # OTP already bound to *this* session, never another user's.
        session_identifier, session_otp = _session_otp(request)
        if (session_identifier == identifier and session_otp is not None
                and session_otp.is_usable and not session_otp.can_resend):
            if next_url:
                request.session[OTP_NEXT_SESSION_KEY] = next_url
            messages.info(request, _('We already sent a code to {email}. Please check your inbox.').format(
                email=_mask_email(identifier)))
            return redirect('otp_verify')

        ok, err_msg = _issue_and_send_otp(request, identifier)
        if ok:
            if next_url:
                request.session[OTP_NEXT_SESSION_KEY] = next_url
            messages.success(
                request,
                _('We sent a 6-digit code to {email}. It expires in {minutes} minutes.').format(
                    email=_mask_email(identifier),
                    minutes=max(1, _otp_setting('OTP_EXPIRY_SECONDS', 300) // 60),
                ),
            )
            return redirect('otp_verify')
        delivery_error = err_msg

    return render(request, 'users/otp_login.html', {
        'delivery_error': delivery_error, 'expiry_minutes': max(1, _otp_setting('OTP_EXPIRY_SECONDS', 300) // 60),
        'form': form,
        'email_configured': _email_configured(),
    })


def _session_otp(request):
    """Load the OTP bound to this session.  Returns (identifier, otp) or (None, None)."""
    identifier = request.session.get(OTP_SESSION_KEY)
    record_id = request.session.get(OTP_RECORD_SESSION_KEY)
    if not identifier or not record_id:
        return None, None
    otp = OTPVerification.objects.filter(id=record_id, identifier=identifier).first()
    return identifier, otp


@never_cache
@sensitive_post_parameters('otp_code')
def otp_verify_view(request):
    """Step 2: user enters the 6-digit OTP they received via email."""
    if request.user.is_authenticated:
        return redirect('/')

    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    identifier, otp = _session_otp(request)

    if not identifier:
        messages.warning(request, _('Please request an OTP first.'))
        return redirect('otp_login')

    if otp is None:
        _clear_otp_session(request)
        messages.error(request, _('Your OTP session has expired. Please request a new code.'))
        return redirect('otp_login')

    if otp.is_verified:
        # Code already consumed (e.g. back button after login/logout).
        _clear_otp_session(request)
        messages.info(request, _('That code has already been used. Please request a new one.'))
        return redirect('otp_login')

    if otp.is_expired:
        _clear_otp_session(request)
        messages.error(request, _('Your code has expired. Please request a new one.'))
        return redirect('otp_login')

    if otp.is_locked:
        _clear_otp_session(request)
        messages.error(request, _('Too many incorrect attempts. Please request a new code.'))
        return redirect('otp_login')

    form = OTPVerifyForm(request.POST or None)

    if request.method == 'POST':
        if _otp_verify_rate_limited(identifier):
            _clear_otp_session(request)
            logger.warning('OTP verification rate limit hit for %s', _mask_email(identifier))
            messages.error(request, _('Too many incorrect attempts for this email. Please try again in about an hour.'))
            return redirect('otp_login')

        if form.is_valid() and otp.verify(form.cleaned_data['otp_code']):
            user = _find_user_by_email(identifier)
            is_new_user = False
            if user and not user.is_active:
                _clear_otp_session(request)
                messages.error(request, _('This account is disabled. Please contact support.'))
                return redirect('otp_login')
            if not user:
                user = _create_user_for_email(identifier)
                is_new_user = True

            next_url = request.session.get(OTP_NEXT_SESSION_KEY) or ''
            # login() rotates the session key itself (fixation protection)
            # and flushes data if a different user was previously logged in.
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            _clear_otp_session(request)
            logger.info('OTP login success for %s (new_user=%s)', _mask_email(identifier), is_new_user)

            if is_new_user:
                messages.success(request, _('Welcome to Cartify! Your account has been created.'))
            else:
                messages.success(request, _('Welcome back, {name}!').format(name=user.first_name or user.username))
            return redirect(_safe_next_url(request, next_url))

        if form.is_valid():
            # Wrong code (attempts already incremented atomically by verify()).
            if otp.is_locked:
                _clear_otp_session(request)
                messages.error(request, _('Too many incorrect attempts. Please request a new code.'))
                return redirect('otp_login')
            messages.error(
                request,
                _('Incorrect code. {remaining} attempt(s) remaining.').format(remaining=otp.attempts_remaining),
            )

    return render(request, 'users/otp_verify.html', {
        'form': form,
        'identifier': identifier,
        'masked_email': _mask_email(identifier),
        'otp': otp,
        'expires_in': otp.seconds_until_expiry,
        'resend_in': otp.seconds_until_resend_allowed,
    })


@never_cache
@require_POST  # CSRF is enforced by CsrfViewMiddleware (X-CSRFToken header)
def otp_resend_api(request):
    """AJAX endpoint to resend the OTP for the email bound to this session.

    Honours the per-address cooldown and the hourly request limits.  A new
    code is issued and all older codes for the address are invalidated.
    """
    if request.user.is_authenticated:
        return JsonResponse({'error': 'Already logged in.'}, status=400)

    identifier, otp = _session_otp(request)
    if not identifier or otp is None:
        _clear_otp_session(request)
        return JsonResponse({'error': _('No active OTP session. Please start again.')}, status=400)

    if not otp.can_resend:
        return JsonResponse({
            'error': _('Please wait before requesting another code.'),
            'seconds_remaining': otp.seconds_until_resend_allowed,
        }, status=429)

    ok, err_msg = _issue_and_send_otp(request, identifier)
    if not ok:
        status = 429 if _otp_request_rate_limited(identifier, _client_ip(request)) else 502
        return JsonResponse({'error': err_msg}, status=status)

    return JsonResponse({
        'success': True,
        'message': _('A new code has been sent to {email}.').format(email=_mask_email(identifier)),
        'expires_in': _otp_setting('OTP_EXPIRY_SECONDS', 300),
        'resend_in': _otp_setting('OTP_RESEND_COOLDOWN_SECONDS', 60),
        'attempts_remaining': _otp_setting('OTP_MAX_VERIFY_ATTEMPTS', 5),
    })


@never_cache
@require_GET
def otp_status_api(request):
    """AJAX polling endpoint for countdown timers on the verify page.

    Never exposes the code — only timing / attempt metadata for this session.
    """
    identifier, otp = _session_otp(request)
    if not identifier or otp is None:
        return JsonResponse({'error': 'No active OTP session.'}, status=400)

    return JsonResponse({
        'expires_in': otp.seconds_until_expiry,
        'resend_in': otp.seconds_until_resend_allowed,
        'attempts_remaining': otp.attempts_remaining,
        'is_expired': otp.is_expired,
        'is_locked': otp.is_locked,
        'is_verified': otp.is_verified,
    })

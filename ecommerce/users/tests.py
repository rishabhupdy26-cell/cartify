"""Tests for the email OTP login flow.

Email is captured with Django's in-memory backend, so these run without a
network connection.  SMTP delivery itself is verified separately with
``python manage.py test_email``.
"""
import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import OTPVerification, User

OTP_URL_LOGIN = reverse('otp_login')
OTP_URL_VERIFY = reverse('otp_verify')
OTP_URL_RESEND = reverse('otp_resend_api')
OTP_URL_STATUS = reverse('otp_status_api')

LOCMEM = 'django.core.mail.backends.locmem.EmailBackend'
TEST_EMAIL_SETTINGS = dict(
    EMAIL_BACKEND=LOCMEM,
    EMAIL_HOST_USER='sender@example.com',
    EMAIL_HOST_PASSWORD='x' * 16,
    OTP_RESEND_COOLDOWN_SECONDS=60,
    OTP_MAX_REQUESTS_PER_EMAIL=5,
    OTP_MAX_REQUESTS_PER_IP=20,
    OTP_MAX_VERIFY_ATTEMPTS=5,
    OTP_MAX_FAILED_VERIFICATIONS_PER_EMAIL=15,
)


def _code_from_outbox(index=-1):
    """Pull the 6-digit code out of the last email sent."""
    body = mail.outbox[index].body
    match = re.search(r'\b(\d{6})\b', body)
    assert match, 'no 6-digit code in email body'
    return match.group(1)


def _wrong(code):
    return '000000' if code != '000000' else '111111'


@override_settings(**TEST_EMAIL_SETTINGS)
class OTPModelTests(TestCase):
    def test_issue_hashes_code_and_never_stores_plain(self):
        otp, code = OTPVerification.issue('Alice@Example.com', ip_address='127.0.0.1')
        self.assertEqual(otp.identifier, 'alice@example.com')
        self.assertRegex(code, r'^\d{6}$')
        self.assertNotIn(code, otp.otp_hash)
        self.assertEqual(len(otp.otp_hash), 64)
        self.assertFalse(hasattr(otp, 'otp_code'))
        self.assertAlmostEqual((otp.expires_at - timezone.now()).total_seconds(), 300, delta=5)

    def test_verify_success_once_only(self):
        otp, code = OTPVerification.issue('a@example.com')
        self.assertTrue(otp.verify(code))
        self.assertTrue(otp.is_verified)
        # Reuse must fail even with the right code.
        self.assertFalse(otp.verify(code))
        self.assertFalse(OTPVerification.objects.get(pk=otp.pk).verify(code))

    def test_verify_rejects_wrong_and_locks_after_max_attempts(self):
        otp, code = OTPVerification.issue('a@example.com')
        for i in range(5):
            self.assertFalse(otp.verify(_wrong(code)))
            self.assertEqual(otp.attempts, i + 1)
        self.assertTrue(otp.is_locked)
        # Right code no longer works once locked.
        self.assertFalse(otp.verify(code))

    def test_verify_rejects_expired(self):
        otp, code = OTPVerification.issue('a@example.com')
        OTPVerification.objects.filter(pk=otp.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        otp.refresh_from_db()
        self.assertTrue(otp.is_expired)
        self.assertFalse(otp.verify(code))

    def test_verify_rejects_malformed(self):
        otp, code = OTPVerification.issue('a@example.com')
        for bad in ('', '12345', '1234567', 'abcdef', None):
            self.assertFalse(otp.verify(bad))
        self.assertEqual(otp.attempts, 0, 'malformed input must not burn attempts')

    def test_issue_invalidates_older_codes(self):
        old, old_code = OTPVerification.issue('a@example.com')
        new, new_code = OTPVerification.issue('a@example.com')
        old.refresh_from_db()
        self.assertTrue(old.is_expired)
        self.assertFalse(old.verify(old_code))
        self.assertTrue(new.verify(new_code))


@override_settings(**TEST_EMAIL_SETTINGS)
class OTPFlowTests(TestCase):
    def request_otp(self, email='shopper@example.com', **extra):
        return self.client.post(OTP_URL_LOGIN, {'identifier': email, **extra})

    def test_request_sends_email_and_redirects_to_verify(self):
        resp = self.request_otp()
        self.assertRedirects(resp, OTP_URL_VERIFY)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ['shopper@example.com'])
        self.assertIn('Cartify', msg.subject)
        self.assertRegex(msg.body, r'\b\d{6}\b')
        self.assertTrue(msg.alternatives and msg.alternatives[0][1] == 'text/html')
        self.assertEqual(self.client.session['otp_login_identifier'], 'shopper@example.com')

    def test_invalid_email_shows_error_and_sends_nothing(self):
        resp = self.request_otp(email='not-an-email')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'valid email address')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(OTPVerification.objects.count(), 0)

    def test_csrf_required_on_request(self):
        client = self.client_class(enforce_csrf_checks=True)
        resp = client.post(OTP_URL_LOGIN, {'identifier': 'shopper@example.com'})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_verify_logs_in_existing_user(self):
        user = User.objects.create_user(username='shopper', email='shopper@example.com', password='Passw0rd!x')
        self.request_otp()
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _code_from_outbox()})
        self.assertRedirects(resp, '/', fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertNotIn('otp_login_identifier', self.client.session)
        self.assertNotIn('otp_login_record_id', self.client.session)

    def test_verify_creates_account_for_new_email(self):
        self.request_otp(email='brand.new@example.com')
        self.client.post(OTP_URL_VERIFY, {'otp_code': _code_from_outbox()})
        user = User.objects.get(email='brand.new@example.com')
        self.assertFalse(user.has_usable_password())
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_wrong_code_shows_remaining_attempts(self):
        self.request_otp()
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _wrong(_code_from_outbox())}, follow=True)
        self.assertContains(resp, '4 attempt(s) remaining')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_lockout_after_max_attempts(self):
        self.request_otp()
        code = _code_from_outbox()
        for _ in range(4):
            self.client.post(OTP_URL_VERIFY, {'otp_code': _wrong(code)})
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _wrong(code)})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        # Session is cleared; the right code can no longer be used.
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': code})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_expired_code_rejected(self):
        self.request_otp()
        code = _code_from_outbox()
        OTPVerification.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': code})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_code_cannot_be_reused_after_login(self):
        User.objects.create_user(username='shopper', email='shopper@example.com', password='Passw0rd!x')
        self.request_otp()
        code = _code_from_outbox()
        self.client.post(OTP_URL_VERIFY, {'otp_code': code})
        self.client.logout()
        # Try to replay by re-seeding the session with the used record.
        otp = OTPVerification.objects.get()
        session = self.client.session
        session['otp_login_identifier'] = otp.identifier
        session['otp_login_record_id'] = otp.id
        session.save()
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': code})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_verify_without_session_redirects(self):
        self.assertRedirects(self.client.get(OTP_URL_VERIFY), OTP_URL_LOGIN)

    def test_other_session_cannot_use_code(self):
        self.request_otp()
        code = _code_from_outbox()
        other = self.client_class()
        resp = other.post(OTP_URL_VERIFY, {'otp_code': code})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        self.assertNotIn('_auth_user_id', other.session)

    def test_inactive_user_cannot_request(self):
        User.objects.create_user(username='x', email='off@example.com', password='Passw0rd!x', is_active=False)
        resp = self.request_otp(email='off@example.com')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_next_redirect_followed(self):
        self.request_otp(next='/cart/')
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _code_from_outbox()})
        self.assertRedirects(resp, '/cart/', fetch_redirect_response=False)
        self.assertIsNone(self.client.session.get('otp_login_next'))

    def test_open_redirect_blocked(self):
        self.request_otp(next='https://evil.example/phish')
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _code_from_outbox()})
        self.assertRedirects(resp, '/', fetch_redirect_response=False)

    def test_authenticated_user_redirected_away(self):
        User.objects.create_user(username='shopper', email='shopper@example.com', password='Passw0rd!x')
        self.client.login(username='shopper', password='Passw0rd!x')
        self.assertRedirects(self.client.get(OTP_URL_LOGIN), '/', fetch_redirect_response=False)
        self.assertRedirects(self.client.get(OTP_URL_VERIFY), '/', fetch_redirect_response=False)

    @override_settings(EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='')
    def test_unconfigured_email_shows_friendly_error(self):
        resp = self.request_otp(follow=True)
        self.assertContains(resp, 'not configured')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(OTPVerification.objects.count(), 0)

    def test_response_not_cached(self):
        self.assertIn('no-store', self.client.get(OTP_URL_LOGIN)['Cache-Control'])


@override_settings(**TEST_EMAIL_SETTINGS)
class OTPRateLimitTests(TestCase):
    def request_otp(self, email='shopper@example.com'):
        return self.client.post(OTP_URL_LOGIN, {'identifier': email}, follow=True)

    @override_settings(OTP_CLIENT_IP_HEADER='HTTP_CF_CONNECTING_IP', OTP_MAX_REQUESTS_PER_IP=1)
    def test_render_rate_limit_uses_trusted_client_address(self):
        for email, address in (('one@example.com', '192.0.2.1'), ('two@example.com', '192.0.2.2')):
            self.client.post(OTP_URL_LOGIN, {'identifier': email}, HTTP_CF_CONNECTING_IP=address)

        self.assertEqual(len(mail.outbox), 2)
        response = self.client.post(
            OTP_URL_LOGIN, {'identifier': 'three@example.com'}, HTTP_CF_CONNECTING_IP='192.0.2.1',
        )
        self.assertContains(response, 'Too many OTP requests from your network')
        self.assertEqual(len(mail.outbox), 2)

    @staticmethod
    def _age_last_send():
        """Pretend the cooldown has elapsed without touching the hourly window."""
        OTPVerification.objects.update(last_sent_at=timezone.now() - timedelta(minutes=2))

    def test_same_session_resubmit_reuses_pending_code(self):
        """Double-submit from the same browser goes back to the verify page
        without sending (or invalidating) another code."""
        self.request_otp()
        code = _code_from_outbox()
        resp = self.request_otp()
        self.assertRedirects(resp, OTP_URL_VERIFY)
        self.assertContains(resp, 'already sent')
        self.assertEqual(len(mail.outbox), 1)
        self.client.post(OTP_URL_VERIFY, {'otp_code': code})
        self.assertIn('_auth_user_id', self.client.session)

    def test_resend_cooldown_blocks_other_session(self):
        self.request_otp()
        other = self.client_class()
        resp = other.post(OTP_URL_LOGIN, {'identifier': 'shopper@example.com'}, follow=True)
        self.assertContains(resp, 'Please wait')
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn('otp_login_record_id', other.session)

    def test_per_email_hourly_limit(self):
        for _ in range(5):
            self.request_otp()
            self._age_last_send()
        self.assertEqual(len(mail.outbox), 5)
        resp = self.request_otp()
        self.assertContains(resp, 'Too many codes')
        self.assertEqual(len(mail.outbox), 5)

    def test_per_ip_hourly_limit(self):
        for i in range(20):
            self.request_otp(email=f'user{i}@example.com')
        self.assertEqual(len(mail.outbox), 20)
        resp = self.request_otp(email='user99@example.com')
        self.assertContains(resp, 'Too many OTP requests from your network')
        self.assertEqual(len(mail.outbox), 20)

    def test_failed_verification_limit_across_codes(self):
        """Requesting new codes must not reset the wrong-guess budget."""
        for _ in range(3):
            self.request_otp()
            code = _code_from_outbox()
            for _ in range(5):
                self.client.post(OTP_URL_VERIFY, {'otp_code': _wrong(code)})
            self._age_last_send()
        # 15 failures accumulated -> next verify attempt is refused outright.
        self.request_otp()
        resp = self.client.post(OTP_URL_VERIFY, {'otp_code': _code_from_outbox()})
        self.assertRedirects(resp, OTP_URL_LOGIN)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_resend_api_respects_cooldown_then_issues_new_code(self):
        self.request_otp()
        first_code = _code_from_outbox()
        self.assertEqual(self.client.post(OTP_URL_RESEND).status_code, 429)
        self._age_last_send()
        resp = self.client.post(OTP_URL_RESEND)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['success'])
        self.assertEqual(len(mail.outbox), 2)
        second_code = _code_from_outbox()
        # Old code is dead, new one works.
        self.client.post(OTP_URL_VERIFY, {'otp_code': first_code})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.post(OTP_URL_VERIFY, {'otp_code': second_code})
        self.assertIn('_auth_user_id', self.client.session)

    def test_resend_api_requires_post_and_session(self):
        self.assertEqual(self.client.get(OTP_URL_RESEND).status_code, 405)
        self.assertEqual(self.client.post(OTP_URL_RESEND).status_code, 400)

    def test_status_api_never_leaks_code(self):
        self.request_otp()
        code = _code_from_outbox()
        resp = self.client.get(OTP_URL_STATUS)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertNotIn(code, resp.content.decode())
        self.assertEqual(data['attempts_remaining'], 5)
        self.assertLessEqual(data['expires_in'], 300)
        self.assertEqual(self.client.post(OTP_URL_STATUS).status_code, 405)


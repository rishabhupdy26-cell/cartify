import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import OTPVerification, User
from .recovery import SESSION
from .tests import TEST_EMAIL_SETTINGS

START = reverse("password_reset")
VERIFY = reverse("password_reset_verify")
RESEND = reverse("password_reset_resend")
CHOOSE = reverse("password_reset_confirm")
OLD = "Cobalt+Sundial901"
NEW = "Birch-Anchor-7214!"
EMAIL = "buyer@example.test"


@override_settings(
    **TEST_EMAIL_SETTINGS, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
class RecoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("buyer-name", EMAIL, OLD)

    def issue(self):
        response = self.client.post(START, {"email": EMAIL.upper()})
        self.assertRedirects(response, VERIFY)
        return re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()

    def verify(self):
        code = self.issue()
        old_key = self.client.session.session_key
        response = self.client.post(VERIFY, {"otp_code": code})
        self.assertRedirects(response, CHOOSE)
        self.assertNotEqual(old_key, self.client.session.session_key)
        return code

    def save(self, password=NEW, confirmation=None):
        return self.client.post(
            CHOOSE, {"new_password1": password, "new_password2": confirmation or password}
        )

    def test_completed_reset_revokes_sessions_and_alerts_owner(self):
        other = Client()
        other.force_login(self.user)
        self.assertContains(self.client.get(reverse("login")), 'href="' + START + '"')
        self.verify()
        self.assertNotIn(SESSION_KEY, self.client.session)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.save()
        self.assertContains(response, "Password updated")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[1].to, [EMAIL])
        self.assertIn("password was changed", mail.outbox[1].subject)
        self.assertNotIn(NEW, mail.outbox[1].body)
        self.assertNotIn(SESSION, self.client.session)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(other.get(reverse("profile")).status_code, 302)
        self.assertFalse(self.client.login(username=self.user.username, password=OLD))
        self.assertRedirects(
            self.client.post(reverse("login"), {"email": EMAIL.upper(), "password": NEW}),
            "/",
            fetch_redirect_response=False,
        )

    def test_unknown_disabled_and_privileged_accounts_have_same_public_response(self):
        User.objects.create_user("inactive", "inactive@example.test", OLD, is_active=False)
        User.objects.create_user("operator", "staff@example.test", OLD, is_staff=True)
        User.objects.create_user("otp", "only@example.test", None)
        for email in [
            "missing@example.test",
            "inactive@example.test",
            "staff@example.test",
            "only@example.test",
        ]:
            c = Client()
            response = c.post(START, {"email": email})
            self.assertRedirects(response, VERIFY)
            self.assertContains(c.get(VERIFY), "Check your email")
            self.assertNotContains(c.get(VERIFY), email)
            self.assertEqual(
                c.post(CHOOSE, {"new_password1": NEW, "new_password2": NEW}).status_code, 302
            )
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(User.objects.count(), 4)

    def test_no_recovery_for_ambiguous_case_variants(self):
        User.objects.create_user("duplicate", EMAIL.upper(), OLD)
        self.assertRedirects(self.client.post(START, {"email": EMAIL}), VERIFY)
        self.assertFalse(mail.outbox)

    def test_no_secret_in_response_or_session(self):
        code = self.issue()
        self.assertEqual(mail.outbox[-1].to, [EMAIL])
        self.assertIn("password reset", mail.outbox[-1].subject)
        self.assertIn(code, mail.outbox[-1].alternatives[0].content)
        otp = OTPVerification.objects.get()
        self.assertNotEqual(otp.otp_hash, code)
        self.assertNotIn(EMAIL, otp.identifier)
        self.assertNotIn("otp_code", self.client.session[SESSION])
        for page in (START, VERIFY):
            response = self.client.get(page)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertNotContains(response, code)
            self.assertNotContains(response, self.client.session[SESSION]["token"])
        self.assertNotContains(self.client.get(VERIFY), EMAIL)

    def test_no_csrf_or_session_no_reset(self):
        code = self.issue()
        other = Client()
        self.assertRedirects(other.post(VERIFY, {"otp_code": code}), START + "?expired=1")
        self.assertRedirects(other.post(RESEND), START + "?expired=1")
        self.assertEqual(self.client.get(RESEND).status_code, 405)
        for url in (START, VERIFY, RESEND, CHOOSE):
            self.assertEqual(Client(enforce_csrf_checks=True).post(url, {}).status_code, 403)
        self.assertRedirects(self.save(), START + "?expired=1")
        self.assertTrue(User.objects.get().check_password(OLD))

    def test_cooldown_and_resend_invalidate_old_code(self):
        with patch.object(OTPVerification, "generate_otp", side_effect=["125401", "940124"]):
            code = self.issue()
            self.assertContains(self.client.post(RESEND), "Please wait")
            self.assertRedirects(self.client.post(START, {"email": EMAIL}), VERIFY)
            self.assertEqual(len(mail.outbox), 1)
            OTPVerification.objects.update(last_sent_at=timezone.now() - timedelta(seconds=65))
            self.assertRedirects(self.client.post(RESEND), VERIFY)
            self.assertEqual(len(mail.outbox), 2)
            self.assertContains(self.client.post(VERIFY, {"otp_code": code}), "Incorrect code")
            self.assertRedirects(self.client.post(VERIFY, {"otp_code": "940124"}), CHOOSE)

    def test_failed_attempts_and_expiry(self):
        code = self.issue()
        wrong = "111111" if code != "111111" else "222222"
        for _ in range(5):
            self.client.post(VERIFY, {"otp_code": wrong})
        self.assertContains(self.client.post(VERIFY, {"otp_code": code}), "Too many incorrect attempts")
        self.assertFalse(OTPVerification.objects.get().is_verified)
        OTPVerification.objects.update(attempts=0, expires_at=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.client.post(VERIFY, {"otp_code": code}), "code has expired")
        self.assertRedirects(self.save(), START + "?expired=1")

    def test_reset_grant_expires_and_cannot_be_replayed(self):
        self.verify()
        OTPVerification.objects.update(verified_at=timezone.now() - timedelta(minutes=6))
        self.assertRedirects(self.save(), START + "?expired=1")
        self.assertTrue(User.objects.get().check_password(OLD))

    def test_intervening_password_change_invalidates_grant(self):
        self.verify()
        self.user.set_password("Changed-Elsewhere3!")
        self.user.save()
        self.assertRedirects(self.save(), START + "?expired=1")
        self.assertTrue(User.objects.get().check_password("Changed-Elsewhere3!"))

    def test_password_validation_and_single_use(self):
        self.verify()
        for value, confirm in [(OLD, OLD), ("xx", "xx"), ("123456789", "123456789"), (NEW, OLD)]:
            response = self.save(value, confirm)
            self.assertTrue(response.context["form"].errors)
            self.assertNotContains(response, value if len(value) > 3 else 'value="xx"')
            self.assertTrue(User.objects.get().check_password(OLD))
        self.assertContains(self.save(), "Password updated")
        self.assertRedirects(self.save(OLD), START + "?expired=1")
        self.assertTrue(User.objects.get().check_password(NEW))

    def test_login_codes_separate_and_revoked_after_password_change(self):
        login_client = Client()
        with patch.object(OTPVerification, "generate_otp", side_effect=["114455", "990088"]):
            login_client.post(reverse("otp_login"), {"identifier": EMAIL})
            reset_code = self.issue()
        self.assertContains(self.client.post(VERIFY, {"otp_code": "114455"}), "Incorrect code")
        self.assertContains(
            login_client.post(reverse("otp_verify"), {"otp_code": reset_code}),
            "Incorrect code",
            html=False,
        )
        self.assertRedirects(self.client.post(VERIFY, {"otp_code": reset_code}), CHOOSE)
        self.save()
        self.assertTrue(OTPVerification.objects.get(identifier=EMAIL).is_expired)
        self.assertNotIn(SESSION_KEY, login_client.session)

    @override_settings(OTP_MAX_REQUESTS_PER_IP=1)
    def test_network_limit_includes_unknown_emails(self):
        self.client.post(START, {"email": "unknown@example.test"})
        self.assertContains(Client().post(START, {"email": EMAIL}), "Too many OTP requests")
        self.assertFalse(mail.outbox)

    @override_settings(EMAIL_HOST_PASSWORD="")
    def test_unconfigured_service(self):
        self.assertContains(self.client.get(START), "<fieldset disabled>")
        self.assertContains(self.client.post(START, {"email": EMAIL}), "temporarily unavailable")
        self.assertFalse(OTPVerification.objects.exists())

    def test_safe_next_and_authenticated_redirect(self):
        response = self.client.post(START + "?next=https://outside.invalid/", {"email": EMAIL})
        self.assertRedirects(response, VERIFY)
        self.assertEqual(self.client.session[SESSION]["next"], "")
        self.client.force_login(self.user)
        for url in (START, VERIFY, RESEND, CHOOSE):
            self.assertRedirects(
                self.client.post(url), reverse("profile"), fetch_redirect_response=False
            )

    @override_settings(OTP_RESEND_COOLDOWN_SECONDS=0)
    def test_newer_code_in_another_session_revokes_verified_grant(self):
        self.verify()
        other = Client()
        self.assertRedirects(other.post(START, {"email": EMAIL}), VERIFY)
        self.assertRedirects(self.save(), START + "?expired=1")
        self.assertTrue(User.objects.get().check_password(OLD))

    @override_settings(OTP_RESEND_COOLDOWN_SECONDS=0, OTP_MAX_REQUESTS_PER_EMAIL=2)
    def test_email_limits_across_sessions(self):
        self.issue()
        self.assertRedirects(Client().post(START, {"email": EMAIL}), VERIFY)
        self.assertContains(Client().post(START, {"email": EMAIL}), "Too many codes")
        self.assertEqual(len(mail.outbox), 2)

    @override_settings(OTP_RESEND_COOLDOWN_SECONDS=0, OTP_MAX_FAILED_VERIFICATIONS_PER_EMAIL=1)
    def test_attempt_limit_survives_resend(self):
        code = self.issue()
        self.client.post(VERIFY, {"otp_code": "999999" if code != "999999" else "888888"})
        self.assertContains(self.client.post(RESEND), "Too many incorrect attempts")
        self.assertContains(self.client.post(VERIFY, {"otp_code": code}), "Too many incorrect attempts")

    @patch("users.recovery._queue_mail", return_value=False)
    def test_busy_queue_does_not_create_a_session(self, dispatch):
        self.assertContains(self.client.post(START, {"email": EMAIL}), "busy")
        self.assertFalse(OTPVerification.objects.exists())
        self.assertNotIn(SESSION, self.client.session)

    @override_settings(
        BREVO_API_KEY="test-token", BREVO_SENDER_EMAIL="sender@example.test", EMAIL_HOST_PASSWORD=""
    )
    @patch("users.account_mail.requests.post")
    def test_https_reset_email_and_change_alert(self, post):
        post.return_value.status_code = 201
        post.return_value.json.return_value = {"messageId": "123"}
        self.assertRedirects(self.client.post(START, {"email": EMAIL}), VERIFY)
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.brevo.com/v3/smtp/email")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["headers"]["api-key"], "test-token")
        self.assertEqual(kwargs["json"]["to"], [{"email": EMAIL}])
        code = re.search(r"\b\d{6}\b", kwargs["json"]["textContent"]).group()
        self.assertIn(code, kwargs["json"]["htmlContent"])
        self.assertNotContains(self.client.get(VERIFY), "test-token")
        self.assertRedirects(self.client.post(VERIFY, {"otp_code": code}), CHOOSE)
        with self.captureOnCommitCallbacks(execute=True):
            self.save()
        self.assertEqual(post.call_count, 2)
        self.assertIn("was changed", post.call_args.kwargs["json"]["subject"])
        self.assertFalse(mail.outbox)

    @override_settings(BREVO_API_KEY="test-token", BREVO_SENDER_EMAIL="sender@example.test")
    @patch("users.account_mail.requests.post")
    def test_provider_error_does_not_expose_external_content_or_credential(self, post):
        post.return_value.status_code = 401
        post.return_value.text = "private rejection"
        with self.assertLogs("users", level="WARNING") as logs:
            response = self.client.post(START, {"email": EMAIL})
        self.assertRedirects(response, VERIFY)
        self.assertNotIn("private rejection", str(logs.output))
        self.assertNotIn("test-token", str(logs.output))
        self.assertFalse(mail.outbox)

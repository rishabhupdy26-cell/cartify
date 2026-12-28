"""Only simulated HTTP responses and test database accounts."""
import io
import os
from datetime import timedelta
from unittest.mock import patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import OTPVerification, User


@override_settings(BREVO_API_KEY="synthetic-key", BREVO_SENDER_EMAIL="sender@example.test",
                   OTP_RESEND_COOLDOWN_SECONDS=60)
@patch("users.account_mail.requests.post")
class LoginDeliveryTests(TestCase):
    def request_code(self):
        return self.client.post(reverse("otp_login"), {"identifier": "buyer@example.test"})

    def test_failure_classes_are_safe_and_do_not_bind_unsent_codes(self, post):
        for status, reason in [(400, "request"), (401, "authentication"), (403, "forbidden"),
                               (429, "rate_limit"), (500, "http_error"), (201, "missing_message_id"),
                               (None, "timeout")]:
            with self.subTest(status=status):
                post.return_value.status_code = status
                post.return_value.json.return_value = {"message": "private-provider-response"}
                post.side_effect = requests.Timeout("private-provider-response") if not status else None
                with self.assertLogs("users.account_mail", "WARNING") as captured:
                    response = self.request_code()
                self.assertContains(response, "Could not send the OTP email right now")
                self.assertContains(response, "Try again")
                self.assertContains(response, "buyer@example.test")
                self.assertNotContains(response, "private-provider-response")
                logs = " ".join(captured.output)
                self.assertIn("failure=" + reason, logs)
                for sensitive in ("private-provider-response", "buyer@", "synthetic-key"):
                    self.assertNotIn(sensitive, logs)
                self.assertNotIn("otp_login_record_id", self.client.session)
                self.assertFalse(OTPVerification.objects.exists())

    def test_accepted_then_failed_resend_preserves_first_challenge(self, post):
        post.return_value.status_code = 201
        post.return_value.json.return_value = {"messageId": "accepted"}
        self.assertRedirects(self.request_code(), reverse("otp_verify"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("otp_verify")), 'autocomplete="one-time-code"')
        pk = self.client.session["otp_login_record_id"]
        OTPVerification.objects.filter(pk=pk).update(last_sent_at=timezone.now() - timedelta(seconds=65))
        post.return_value.status_code = 502
        self.assertEqual(self.client.post(reverse("otp_resend_api")).status_code, 502)
        self.assertEqual(self.client.session["otp_login_record_id"], pk)
        self.assertTrue(OTPVerification.objects.get(pk=pk).is_usable)
        self.assertEqual(OTPVerification.objects.count(), 1)

    @override_settings(BREVO_SENDER_EMAIL="", EMAIL_HOST_USER="fallback@example.test",
                       EMAIL_HOST_PASSWORD="synthetic")
    def test_incomplete_brevo_configuration_never_falls_through_to_smtp(self, post):
        with patch("users.account_mail.EmailMultiAlternatives") as smtp:
            self.assertFalse(self.request_code().context["email_configured"])
            smtp.assert_not_called()
            post.assert_not_called()

    def test_invalid_response_and_transport_do_not_leak_details(self, post):
        post.return_value.status_code = 201
        post.return_value.json.side_effect = ValueError("private-response")
        for error in (None, requests.ConnectionError("private-response")):
            post.side_effect = error
            response = self.request_code()
            self.assertNotContains(response, "private-response")
            self.assertContains(response, "Try again")


class AdminBootstrapTests(TestCase):
    def test_existing_customer_and_admin_are_unchanged(self):
        customer = User.objects.create_user(username="buyer", email="buyer@example.test")
        with patch.dict(os.environ, ADMIN_USERNAME="buyer", ADMIN_EMAIL=customer.email,
                        ADMIN_PASSWORD="synthetic-test-only"):
            with self.assertRaises(CommandError):
                call_command("reset_admin", stdout=io.StringIO())
            admin = User.objects.create_superuser("staff-test", "admin@example.test", None)
            call_command("reset_admin", create_only=True, stdout=io.StringIO())
        customer.refresh_from_db()
        self.assertFalse(customer.is_staff)
        self.assertTrue(User.objects.filter(pk=admin.pk, is_superuser=True).exists())

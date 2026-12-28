"""Transactional account mail and order receipts, using Brevo or configured SMTP."""

import logging

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.views.decorators.debug import sensitive_variables

logger = logging.getLogger(__name__)


def configuration_error():
    key = getattr(settings, "BREVO_API_KEY", "")
    sender = getattr(settings, "BREVO_SENDER_EMAIL", "")
    if key or sender:
        if not key:
            return "brevo_missing_key"
        try:
            validate_email(sender)
        except ValidationError:
            return "brevo_invalid_sender"
    elif not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD and settings.DEFAULT_FROM_EMAIL):
        return "smtp_incomplete"
    return ""


def configured():
    return not configuration_error()


@sensitive_variables()
def send(recipient, subject, text, html=None):
    if not configured():
        return False
    if getattr(settings, "BREVO_API_KEY", ""):
        payload = {
            "sender": {"email": settings.BREVO_SENDER_EMAIL, "name": "Cartify"},
            "to": [{"email": recipient}],
            "subject": subject,
            "textContent": text,
        }
        if html:
            payload["htmlContent"] = html
        try:
            response = requests.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": settings.BREVO_API_KEY, "Accept": "application/json"},
                json=payload,
                timeout=(3, 8),
                allow_redirects=False,
            )
            if response.status_code == 201:
                data = response.json()
                if isinstance(data, dict) and isinstance(data.get("messageId"), str) and data["messageId"].strip():
                    return True
                logger.warning("Account email provider=brevo failure=missing_message_id")
            else:
                reason = {400: "request", 401: "authentication", 403: "forbidden",
                          429: "rate_limit"}.get(response.status_code, "http_error")
                logger.warning("Account email provider=brevo failure=%s status=%s", reason, response.status_code)
        except requests.Timeout:
            logger.warning("Account email provider=brevo failure=timeout")
        except (requests.exceptions.JSONDecodeError, ValueError):
            logger.warning("Account email provider=brevo failure=invalid_response")
        except requests.RequestException:
            logger.warning("Account email provider=brevo failure=transport")
        return False

    message = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient],
        headers={"X-Auto-Response-Suppress": "All", "Auto-Submitted": "auto-generated"},
    )
    if html:
        message.attach_alternative(html, "text/html")
    return message.send(fail_silently=False) == 1

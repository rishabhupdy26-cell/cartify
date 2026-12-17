"""Transactional account mail. Other store email continues using its existing backend."""

import logging

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.views.decorators.debug import sensitive_variables

logger = logging.getLogger(__name__)


def configured():
    if getattr(settings, "BREVO_API_KEY", ""):
        try:
            validate_email(getattr(settings, "BREVO_SENDER_EMAIL", ""))
        except ValidationError:
            return False
        return True
    return bool(
        settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD and settings.DEFAULT_FROM_EMAIL
    )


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
                if isinstance(data, dict) and data.get("messageId"):
                    return True
            logger.warning("Account email rejected (HTTP %s)", response.status_code)
        except (requests.RequestException, ValueError):
            logger.warning("Account email service unreachable or invalid response")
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

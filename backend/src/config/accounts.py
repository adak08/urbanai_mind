"""Accounts application logic."""

import os
from urllib.parse import urlsplit

from email_validator import validate_email

from backend.src.services.authentication.crypto import encryption

def environment():
    return os.getenv("APP_ENV", "development")


def public_origin(settings=None):
    settings = os.environ if settings is None else settings
    return settings.get("APP_PUBLIC_ORIGIN", "http://localhost:3000").rstrip("/")


def account_mail_transport(settings=None):
    settings = os.environ if settings is None else settings
    development = settings.get("APP_ENV", "development") == "development"
    transport = settings.get("ACCOUNT_MAIL_TRANSPORT", "capture" if development else "brevo")
    if transport not in {"capture", "brevo"} or (transport == "capture" and not development):
        raise RuntimeError("Invalid ACCOUNT_MAIL_TRANSPORT. Capture is available only in development.")
    return transport


def brevo_sender(value):
    try:
        if not value or "\r" in value or "\n" in value:
            raise ValueError
        return validate_email(value, check_deliverability=False, allow_display_name=True).normalized
    except ValueError:
        raise RuntimeError("ACCOUNT_MAIL_FROM must specify one valid sender email address.") from None


def validate_configuration():
    mode = environment()
    parsed = urlsplit(public_origin())
    if (mode not in {"development", "staging", "production"} or parsed.scheme not in {"http", "https"}
            or not parsed.hostname or parsed.username or parsed.path or parsed.query or parsed.fragment):
        raise RuntimeError("Invalid APP_ENV or APP_PUBLIC_ORIGIN")
    transport = account_mail_transport()
    if mode != "development" and parsed.scheme != "https":
        raise RuntimeError("Staging and production require HTTPS.")
    if transport == "brevo":
        required = ("ACCOUNT_CRYPTO_KEY", "BREVO_API_KEY", "ACCOUNT_MAIL_FROM")
        if any(not os.getenv(key) for key in required):
            raise RuntimeError("Brevo delivery requires ACCOUNT_CRYPTO_KEY, BREVO_API_KEY and ACCOUNT_MAIL_FROM.")
        brevo_sender(os.environ["ACCOUNT_MAIL_FROM"])
        encryption()

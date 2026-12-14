"""Brevo application logic."""

import os
import re

import requests

from backend.src.config.accounts import brevo_sender

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"


SUBJECT = "UrbanMind AI account request"


class BrevoRejected(RuntimeError):
    """Brevo rejected the request with a non-retryable status."""


class BrevoAccessBlocked(OSError):
    """Brevo denied the current IP, which can be authorized before a retry."""


def rejection_reason(status, payload):
    if status not in {401, 403}:
        return "provider_rejected"
    message = str(payload.get("message", "")).casefold() if isinstance(payload, dict) else ""
    if re.search(r"\bip\b", message) and re.search(r"allowlist|whitelist|authori[sz]|unrecogni[sz]|block", message):
        return "ip_restriction"
    if re.search(r"api[- ]?key", message) and re.search(r"invalid|missing|not found|expired|revoked|not valid", message):
        return "invalid_api_key"
    if "permission" in message or "scope" in message:
        return "insufficient_permissions"
    return "authorization_rejected"


def deliver_brevo(job, body):
    with requests.post(
        BREVO_SEND_URL,
        headers={"api-key": os.environ["BREVO_API_KEY"], "Accept": "application/json"},
        json={
            "sender": {"email": brevo_sender(os.environ["ACCOUNT_MAIL_FROM"]), "name": "UrbanMind AI"},
            "to": [{"email": job["recipient"], "removeTrackingPixel": True}],
            "subject": SUBJECT,
            "textContent": body,
            "headers": {"idempotencyKey": str(job["id"])},
        },
        timeout=(3, 8),
        allow_redirects=False,
    ) as response:
        payload = None
        if response.status_code in (201, 400, 401, 403, 409):
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if response.status_code == 201:
                if isinstance(payload, dict) and payload.get("messageId"):
                    return
                raise OSError("Brevo returned an incomplete acceptance response")
            if isinstance(payload, dict) and payload.get("code") == "duplicate_parameter":
                return
        if response.status_code in (408, 429) or response.status_code >= 500:
            raise OSError("Brevo delivery must be retried")
        reason = rejection_reason(response.status_code, payload)
        if reason == "ip_restriction":
            raise BrevoAccessBlocked(reason)
        raise BrevoRejected(reason)

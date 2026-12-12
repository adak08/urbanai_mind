"""Durable account-message delivery with a local-only capture adapter."""

import os
from email.message import EmailMessage
from pathlib import Path

import requests
from cryptography.fernet import InvalidToken
from sqlalchemy import text

from backend.account_security import encryption, environment


BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"
SUBJECT = "UrbanMind AI account request"


class BrevoRejected(RuntimeError):
    """Brevo rejected the request with a non-retryable status."""


def deliver_brevo(job, body):
    with requests.post(
        BREVO_SEND_URL,
        headers={"api-key": os.environ["BREVO_API_KEY"], "Accept": "application/json"},
        json={
            "sender": {"email": os.environ["ACCOUNT_MAIL_FROM"], "name": "UrbanMind AI"},
            "to": [{"email": job["recipient"], "removeTrackingPixel": True}],
            "subject": SUBJECT,
            "textContent": body,
            "headers": {"idempotencyKey": str(job["id"])},
        },
        timeout=(3, 8),
        allow_redirects=False,
    ) as response:
        if response.status_code in (201, 400, 409):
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
        raise BrevoRejected("Brevo did not accept the account message")


def deliver(job):
    link = encryption().decrypt(bytes(job["payload"])).decode()
    body = ("Open this one-time link to complete the account request:\n\n" + link +
            "\n\nIf you did not request this, you can ignore this message.")
    if environment() != "development":
        deliver_brevo(job, body)
        return

    message = EmailMessage()
    message["From"] = os.getenv("ACCOUNT_MAIL_FROM") or "urbanmind@localhost"
    message["To"] = job["recipient"]
    message["Subject"] = SUBJECT
    message["Message-ID"] = f"<{job['id']}@urbanmind.accounts>"
    message.set_content(body)
    inbox = Path(os.getenv("ACCOUNT_LOCAL_MAIL_DIR", "data/private/account-mail"))
    inbox.mkdir(parents=True, exist_ok=True)
    destination = inbox / f"{job['id']}.eml"
    try:
        with destination.open("xb") as handle:
            handle.write(message.as_bytes())
    except FileExistsError:
        pass


def deliver_account_mail(engine, limit=8):
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for _ in range(limit):
        with engine.begin() as connection:
            job = connection.execute(text("""SELECT id,recipient,payload,attempts FROM account_email_jobs
                WHERE sent_at IS NULL AND failed_at IS NULL AND due_at<=now()
                ORDER BY due_at LIMIT 1 FOR UPDATE SKIP LOCKED
            """)).mappings().first()
            if not job:
                break
            try:
                deliver(job)
            except (OSError, RuntimeError, ValueError, KeyError, InvalidToken) as error:
                attempts = job["attempts"] + 1
                failed = isinstance(error, BrevoRejected) or attempts >= 6
                connection.execute(text("""UPDATE account_email_jobs SET attempts=:attempts,
                    due_at=now()+make_interval(secs=>:delay),
                    failed_at=CASE WHEN :failed THEN now() END WHERE id=:id
                """), {"attempts": attempts, "delay": min(480, 30 * 2**attempts), "failed": failed, "id": job["id"]})
                counts["failed" if failed else "retry"] += 1
            else:
                connection.execute(text("UPDATE account_email_jobs SET sent_at=now(),payload=''::bytea WHERE id=:id"),
                                   {"id": job["id"]})
                counts["sent"] += 1
    return counts

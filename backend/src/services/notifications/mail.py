"""Durable account-message delivery with a local-only capture adapter."""

import logging
import os
from email.message import EmailMessage
from pathlib import Path
from cryptography.fernet import InvalidToken
from backend.src.repositories.notifications import claim_due_mail, mark_mail_delivered, record_mail_failure
from backend.src.services.authentication.crypto import encryption
from backend.src.config.accounts import account_mail_transport

from backend.src.integrations.brevo import BrevoAccessBlocked, BrevoRejected, SUBJECT, deliver_brevo

LOG = logging.getLogger("urbanmind.account_mail")

def deliver(job):
    link = encryption().decrypt(bytes(job["payload"])).decode()
    body = ("Open this one-time link to complete the account request:\n\n" + link +
            "\n\nIf you did not request this, you can ignore this message.")
    if account_mail_transport() == "brevo":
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
            job = claim_due_mail(connection)
            if not job:
                break
            try:
                deliver(job)
            except (OSError, RuntimeError, ValueError, KeyError, InvalidToken) as error:
                attempts = job["attempts"] + 1
                rejected = isinstance(error, BrevoRejected)
                if isinstance(error, (BrevoAccessBlocked, BrevoRejected)):
                    LOG.warning("Brevo mail rejected reason=%s", error)
                failed = rejected or attempts >= 6
                record_mail_failure(connection, job["id"], attempts, min(480, 30 * 2**attempts), failed)
                counts["failed" if failed else "retry"] += 1
            else:
                mark_mail_delivered(connection, job["id"])
                counts["sent"] += 1
    return counts

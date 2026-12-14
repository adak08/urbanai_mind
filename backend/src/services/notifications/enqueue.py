"""Enqueue application logic."""

from uuid import uuid4
from backend.src.repositories.notifications import queue_mail
from backend.src.services.authentication.crypto import encryption
from backend.src.config.accounts import public_origin

from backend.src.services.authentication.challenges import issue_challenge

def account_mail(connection, account_id, email, purpose):
    # Rate-limited requests remain indistinguishable even when the address is unknown.
    cipher = encryption()
    token = issue_challenge(connection, account_id, purpose, 86400 if purpose == "activate" else 1800)
    link = f"{public_origin()}/account?mode={purpose}#{token}"
    queue_mail(connection, uuid4(), email, cipher.encrypt(link.encode()))

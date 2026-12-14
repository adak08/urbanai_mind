"""Challenges application logic."""

from secrets import token_urlsafe
from fastapi import HTTPException
from backend.src.services.authentication.crypto import digest

from backend.src.repositories.accounts import (
    get_valid_challenge,
    insert_challenge,
    mark_challenge_consumed,
)

def issue_challenge(connection, account_id, purpose, seconds, payload=None):
    token = token_urlsafe(32)
    insert_challenge(connection, {"digest": digest(token), "id": account_id, "purpose": purpose, "seconds": seconds, "payload": payload})
    return token


def challenge(connection, purpose, token):
    data = get_valid_challenge(connection, {"digest": digest(token), "purpose": purpose}).mappings().one_or_none()
    if data is None:
        raise HTTPException(400, "This link or challenge is invalid or expired.")
    return data


def consume(connection, purpose, token):
    saved = mark_challenge_consumed(connection, {"digest": digest(token), "purpose": purpose})
    if not saved.rowcount:
        raise HTTPException(400, "This link or challenge is invalid or expired.")

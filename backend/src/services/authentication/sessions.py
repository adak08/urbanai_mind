"""Account security primitives shared by browser authentication and the worker."""

from secrets import token_urlsafe
from uuid import uuid4
from fastapi import HTTPException

from backend.src.repositories.account_audit import audit
from backend.src.services.authentication.crypto import digest

from backend.src.repositories.accounts import (
    increment_throttle,
    insert_account_session,
    insert_refresh_credential,
    lock_refresh_credential,
    mark_refresh_used,
    revoke_all_sessions,
    revoke_session,
    rotate_session_access,
)

ACCESS_SECONDS = 600


REFRESH_SECONDS = 14 * 86400


def throttle(engine, namespace, value, limit, seconds=900):
    with engine.begin() as connection:
        count = increment_throttle(connection, {"bucket": digest(f"{namespace}:{value}"), "seconds": seconds}).scalar_one()
    if count > limit:
        raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After": str(seconds)})


def revoke_sessions(connection, account_id):
    revoke_all_sessions(connection, {"id": account_id})


def new_session(connection, account_id, *, mfa=False):
    session_id = uuid4()
    access, refresh = "uma_" + token_urlsafe(32), "umr_" + token_urlsafe(32)
    insert_account_session(connection, {"id": session_id, "account": account_id, "digest": digest(access), "access": ACCESS_SECONDS,
           "refresh": REFRESH_SECONDS, "mfa": mfa})
    insert_refresh_credential(connection, {"digest": digest(refresh), "id": session_id})
    return {"access_token": access, "refresh_token": refresh, "expires_in": ACCESS_SECONDS, "refresh_expires_in": REFRESH_SECONDS}


def rotate_session(engine, refresh):
    hashed = digest(refresh)
    result = None
    with engine.begin() as connection:
        row = lock_refresh_credential(connection, {"digest": hashed}).mappings().one_or_none()
        if row and row["active"] and row["revoked_at"] is None:
            if row["used_at"] is not None:
                revoke_session(connection, {"id": row["id"]})
                audit(connection, "refresh_replay", row["account_id"])
            elif row["suspended_at"] is None:
                access, next_refresh = "uma_" + token_urlsafe(32), "umr_" + token_urlsafe(32)
                mark_refresh_used(connection, {"digest": hashed})
                rotate_session_access(connection, {"digest": digest(access), "seconds": ACCESS_SECONDS, "id": row["id"]})
                insert_refresh_credential(connection, {"digest": digest(next_refresh), "id": row["id"]})
                result = {"access_token": access, "refresh_token": next_refresh,
                          "expires_in": ACCESS_SECONDS, "refresh_expires_in": REFRESH_SECONDS}
    return result

"""Account security primitives shared by browser authentication and the worker."""

import os
from functools import lru_cache
from hashlib import sha256
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import text


ACCESS_SECONDS = 600
REFRESH_SECONDS = 14 * 86400
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


def environment():
    return os.getenv("APP_ENV", "development")


def public_origin():
    return os.getenv("APP_PUBLIC_ORIGIN", "http://127.0.0.1:3000").rstrip("/")


def validate_configuration():
    mode = environment()
    parsed = urlsplit(public_origin())
    if (mode not in {"development", "staging", "production"} or parsed.scheme not in {"http", "https"}
            or not parsed.hostname or parsed.username or parsed.path or parsed.query or parsed.fragment):
        raise RuntimeError("Invalid APP_ENV or APP_PUBLIC_ORIGIN")
    if mode != "development":
        required = ("ACCOUNT_CRYPTO_KEY", "BREVO_API_KEY", "ACCOUNT_MAIL_FROM")
        if parsed.scheme != "https" or any(not os.getenv(key) for key in required):
            raise RuntimeError("Staging and production require HTTPS, ACCOUNT_CRYPTO_KEY, BREVO_API_KEY and ACCOUNT_MAIL_FROM")
        encryption()
    if bool(os.getenv("GOOGLE_CLIENT_ID")) != bool(os.getenv("GOOGLE_CLIENT_SECRET")):
        raise RuntimeError("Google sign-in requires both OAuth credentials")


def encryption():
    try:
        return Fernet(os.environ["ACCOUNT_CRYPTO_KEY"].encode("ascii"))
    except (KeyError, ValueError) as error:
        raise RuntimeError("Set ACCOUNT_CRYPTO_KEY to a Fernet key") from error


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def dummy_password():
    return PASSWORDS.hash(token_urlsafe(32))


def verify_password(password, password_hash):
    dummy = dummy_password()
    try:
        valid = PASSWORDS.verify(password_hash or dummy, password)
    except VerificationError:
        return False
    return valid and password_hash is not None


def audit(connection, action, actor=None, target=None):
    connection.execute(text("INSERT INTO security_audit(actor_id,target_id,action) VALUES (:actor,:target,:action)"),
                       {"actor": actor, "target": target, "action": action})


def throttle(engine, namespace, value, limit, seconds=900):
    with engine.begin() as connection:
        count = connection.execute(text("""INSERT INTO account_throttles(bucket,window_start,attempts)
            VALUES (:bucket,to_timestamp(floor(extract(epoch FROM now())/:seconds)*:seconds),1)
            ON CONFLICT (bucket,window_start) DO UPDATE SET attempts=account_throttles.attempts+1 RETURNING attempts
        """), {"bucket": digest(f"{namespace}:{value}"), "seconds": seconds}).scalar_one()
    if count > limit:
        raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After": str(seconds)})


def revoke_sessions(connection, account_id):
    connection.execute(text("UPDATE account_sessions SET revoked_at=now() WHERE account_id=:id AND revoked_at IS NULL"),
                       {"id": account_id})


def new_session(connection, account_id, *, mfa=False):
    session_id = uuid4()
    access, refresh = "uma_" + token_urlsafe(32), "umr_" + token_urlsafe(32)
    connection.execute(text("""INSERT INTO account_sessions(id,account_id,access_digest,access_until,expires_at,mfa_at)
        VALUES (:id,:account,:digest,now()+make_interval(secs=>:access),now()+make_interval(secs=>:refresh),
                CASE WHEN :mfa THEN now() END)
    """), {"id": session_id, "account": account_id, "digest": digest(access), "access": ACCESS_SECONDS,
           "refresh": REFRESH_SECONDS, "mfa": mfa})
    connection.execute(text("INSERT INTO account_refresh_credentials(digest,session_id) VALUES (:digest,:id)"),
                       {"digest": digest(refresh), "id": session_id})
    return {"access_token": access, "refresh_token": refresh, "expires_in": ACCESS_SECONDS, "refresh_expires_in": REFRESH_SECONDS}


def rotate_session(engine, refresh):
    hashed = digest(refresh)
    result = None
    with engine.begin() as connection:
        row = connection.execute(text("""SELECT session.id,session.account_id,session.revoked_at,
            session.expires_at>now() AS active,identity.suspended_at,token.used_at
            FROM account_refresh_credentials token JOIN account_sessions session ON session.id=token.session_id
            JOIN account_identities identity ON identity.account_id=session.account_id
            WHERE token.digest=:digest FOR UPDATE OF session,token
        """), {"digest": hashed}).mappings().one_or_none()
        if row and row["active"] and row["revoked_at"] is None:
            if row["used_at"] is not None:
                connection.execute(text("UPDATE account_sessions SET revoked_at=now() WHERE id=:id"), {"id": row["id"]})
                audit(connection, "refresh_replay", row["account_id"])
            elif row["suspended_at"] is None:
                access, next_refresh = "uma_" + token_urlsafe(32), "umr_" + token_urlsafe(32)
                connection.execute(text("UPDATE account_refresh_credentials SET used_at=now() WHERE digest=:digest"), {"digest": hashed})
                connection.execute(text("""UPDATE account_sessions SET access_digest=:digest,last_used_at=now(),
                    access_until=LEAST(expires_at,now()+make_interval(secs=>:seconds)) WHERE id=:id
                """), {"digest": digest(access), "seconds": ACCESS_SECONDS, "id": row["id"]})
                connection.execute(text("INSERT INTO account_refresh_credentials(digest,session_id) VALUES (:digest,:id)"),
                                   {"digest": digest(next_refresh), "id": row["id"]})
                result = {"access_token": access, "refresh_token": next_refresh,
                          "expires_in": ACCESS_SECONDS, "refresh_expires_in": REFRESH_SECONDS}
    return result

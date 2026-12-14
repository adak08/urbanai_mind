"""Request orchestration for account oauth."""

import json
from secrets import compare_digest, token_urlsafe
import jwt
import requests
from cryptography.fernet import InvalidToken
from email_validator import EmailNotValidError
from fastapi import HTTPException, Request
from backend.src.repositories.account_audit import audit
from backend.src.services.authentication.crypto import encryption
from backend.src.services.authentication.sessions import new_session, throttle
from backend.src.repositories.accounts import identity
from backend.src.services.authentication.identities import add_identity
from backend.src.integrations.google_oauth import (
    AUTHORIZATION, exchange_verified_identity, google_redirect_uri, oauth_client, oauth_state,
)
from backend.src.schemas.account_oauth import Callback

from backend.src.repositories.accounts import (
    attach_google_subject,
    google_identity,
    lock_email,
    lock_google_subject,
)

def create_oauth_handlers(engine):
    def status():
        state = oauth_state()
        return {"enabled": state == "configured", "state": "failed" if state == "missing" else state}

    def start(request: Request):
        if oauth_state() != "configured":
            raise HTTPException(503, "Google sign-in is unavailable.")
        throttle(engine, "oauth_start", request.client.host if request.client else "unknown", 90, 60)
        nonce, verifier, state = token_urlsafe(32), token_urlsafe(48), token_urlsafe(32)
        redirect_uri = google_redirect_uri()
        with oauth_client(redirect_uri) as oauth:
            url, state = oauth.create_authorization_url(AUTHORIZATION, state=state, code_verifier=verifier, nonce=nonce)
        sealed = encryption().encrypt(json.dumps({
            "state": state, "nonce": nonce, "verifier": verifier, "redirect_uri": redirect_uri,
        }).encode())
        return {"authorization_url": url, "context": sealed.decode()}

    def finish(payload: Callback, request: Request):
        throttle(engine, "oauth_finish", request.client.host if request.client else "unknown", 90, 60)
        try:
            saved = json.loads(encryption().decrypt(payload.context.encode(), ttl=300))
            redirect_uri = saved["redirect_uri"]
            if not compare_digest(saved["state"], payload.state) or redirect_uri != google_redirect_uri():
                raise ValueError
            subject, email, name = exchange_verified_identity(payload.code, saved["verifier"], saved["nonce"], redirect_uri)
        except (jwt.PyJWTError, InvalidToken, ValueError, KeyError, TypeError, requests.RequestException, EmailNotValidError):
            raise HTTPException(401, "Google sign-in could not be verified.") from None
        except Exception:
            raise HTTPException(503, "Google sign-in is temporarily unavailable.") from None
        with engine.begin() as connection:
            lock_google_subject(connection, {"subject": subject})
            lock_email(connection, {"email": email})
            account = google_identity(connection, {"subject": subject}).mappings().one_or_none()
            if account is None:
                if identity(connection, email):
                    raise HTTPException(409, "Use the existing sign-in method for this email address.")
                account_id = add_identity(connection, email, name)
                attach_google_subject(connection, {"id": account_id, "subject": subject})
            elif account["role"] != "citizen" or account["suspended_at"]:
                raise HTTPException(401, "Google sign-in is unavailable for this account.")
            else:
                account_id = account["account_id"]
            audit(connection, "google_sign_in", account_id)
            return new_session(connection, account_id)

    return {
        "status": status,
        "start": start,
        "finish": finish,
    }

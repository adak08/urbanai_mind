"""Optional citizen Google OIDC using Authlib and fixed provider endpoints."""

import json
import os
from base64 import urlsafe_b64encode
from secrets import compare_digest, token_urlsafe

import jwt
import requests
from authlib.integrations.requests_client import OAuth2Session
from cryptography.fernet import InvalidToken
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.account_security import audit, encryption, new_session, public_origin, throttle
from backend.accounts import add_identity, identity


ISSUER = "https://accounts.google.com"
AUTHORIZATION = ISSUER + "/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS = "https://www.googleapis.com/oauth2/v3/certs"


class Callback(BaseModel, extra="forbid"):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=128)
    context: str = Field(min_length=1, max_length=2048)


def oauth_client():
    key, secret = os.getenv("GOOGLE_CLIENT_ID"), os.getenv("GOOGLE_CLIENT_SECRET")
    if not key or not secret:
        raise HTTPException(404, "Google sign-in is unavailable.")
    return OAuth2Session(key, secret, scope="openid email profile", code_challenge_method="S256",
                         redirect_uri=public_origin() + "/api/account/google/callback", default_timeout=6,
                         token_endpoint_auth_method="client_secret_post")


def oauth_state():
    client = os.getenv("GOOGLE_CLIENT_ID")
    secret = os.getenv("GOOGLE_CLIENT_SECRET")
    if not client and not secret:
        return "disabled"
    if not client or not secret or not os.getenv("ACCOUNT_CRYPTO_KEY"):
        return "missing"
    try:
        encryption()
    except RuntimeError:
        return "failed"
    return "configured"


def create_oauth_router(engine):
    router = APIRouter(prefix="/api/account/google")

    @router.get("/status")
    def status():
        state = oauth_state()
        return {"enabled": state == "configured", "state": "failed" if state == "missing" else state}

    @router.post("/start")
    def start(request: Request):
        if oauth_state() != "configured":
            raise HTTPException(503, "Google sign-in is unavailable.")
        throttle(engine, "oauth_start", request.client.host if request.client else "unknown", 90, 60)
        nonce, verifier, state = token_urlsafe(32), token_urlsafe(48), token_urlsafe(32)
        with oauth_client() as oauth:
            url, state = oauth.create_authorization_url(AUTHORIZATION, state=state, code_verifier=verifier, nonce=nonce)
        sealed = encryption().encrypt(json.dumps({"state": state, "nonce": nonce, "verifier": verifier}).encode())
        return {"authorization_url": url, "context": sealed.decode()}

    @router.post("/finish")
    def finish(payload: Callback, request: Request):
        throttle(engine, "oauth_finish", request.client.host if request.client else "unknown", 90, 60)
        try:
            saved = json.loads(encryption().decrypt(payload.context.encode(), ttl=300))
            if not compare_digest(saved["state"], payload.state):
                raise ValueError
            with oauth_client() as oauth:
                token = oauth.fetch_token(TOKEN_URL, code=payload.code, code_verifier=saved["verifier"], allow_redirects=False)
                with requests.get(JWKS, timeout=5, allow_redirects=False) as key_response:
                    key_response.raise_for_status()
                    keys = key_response.json()
                encoded = token["id_token"]
                header = jwt.get_unverified_header(encoded)
                key = jwt.PyJWKSet.from_dict(keys)[header["kid"]]
                claims = jwt.decode(encoded, key.key, algorithms=["RS256"], audience=oauth.client_id, issuer=ISSUER, leeway=30,
                                    options={"require": ["exp", "iat", "aud", "iss", "sub", "nonce"], "strict_aud": True})
                if not isinstance(claims["nonce"], str) or not compare_digest(claims["nonce"], saved["nonce"]):
                    raise ValueError
                if claims.get("azp", oauth.client_id) != oauth.client_id:
                    raise ValueError
                if "at_hash" in claims:
                    hashed = jwt.get_algorithm_by_name("RS256").compute_hash_digest(token["access_token"].encode())
                    expected = urlsafe_b64encode(hashed[:len(hashed) // 2]).rstrip(b"=").decode()
                    if not compare_digest(claims["at_hash"], expected):
                        raise ValueError
                if claims.get("email_verified") is not True or not claims["sub"]:
                    raise ValueError
                email = validate_email(claims["email"], check_deliverability=False).normalized.casefold()
                name = "".join(char for char in str(claims.get("name", "Citizen")) if char.isprintable()).strip()[:100] or "Citizen"
        except (jwt.PyJWTError, InvalidToken, ValueError, KeyError, TypeError, requests.RequestException, EmailNotValidError):
            raise HTTPException(401, "Google sign-in could not be verified.") from None
        except Exception:
            raise HTTPException(503, "Google sign-in is temporarily unavailable.") from None
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:subject, 1))"), {"subject": claims["sub"]})
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email})
            account = connection.execute(text("""SELECT i.*,a.role FROM account_identities i JOIN report_accounts a ON a.id=i.account_id
                WHERE i.google_subject=:subject FOR UPDATE OF i"""), {"subject": claims["sub"]}).mappings().one_or_none()
            if account is None:
                if identity(connection, email):
                    raise HTTPException(409, "Use the existing sign-in method for this email address.")
                account_id = add_identity(connection, email, name)
                connection.execute(text("UPDATE account_identities SET google_subject=:subject,verified_at=now() WHERE account_id=:id"),
                                   {"id": account_id, "subject": claims["sub"]})
            elif account["role"] != "citizen" or account["suspended_at"]:
                raise HTTPException(401, "Google sign-in is unavailable for this account.")
            else:
                account_id = account["account_id"]
            audit(connection, "google_sign_in", account_id)
            return new_session(connection, account_id)

    return router

"""Google oauth application logic."""

import os
from base64 import urlsafe_b64encode
from secrets import compare_digest

import jwt
import requests
from email_validator import validate_email
from authlib.integrations.requests_client import OAuth2Session
from fastapi import HTTPException
from backend.src.services.authentication.crypto import encryption
from backend.src.config.accounts import public_origin

ISSUER = "https://accounts.google.com"


AUTHORIZATION = ISSUER + "/o/oauth2/v2/auth"


TOKEN_URL = "https://oauth2.googleapis.com/token"


JWKS = "https://www.googleapis.com/oauth2/v3/certs"


def google_redirect_uri(settings=None):
    return public_origin(settings) + "/api/account/google/callback"


def oauth_client(redirect_uri):
    key, secret = os.getenv("GOOGLE_CLIENT_ID"), os.getenv("GOOGLE_CLIENT_SECRET")
    if not key or not secret:
        raise HTTPException(404, "Google sign-in is unavailable.")
    return OAuth2Session(key, secret, scope="openid email profile", code_challenge_method="S256",
                         redirect_uri=redirect_uri, default_timeout=6,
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


def exchange_verified_identity(code, verifier, nonce, redirect_uri):
    with oauth_client(redirect_uri) as oauth:
        token = oauth.fetch_token(TOKEN_URL, code=code, code_verifier=verifier,
                                  redirect_uri=redirect_uri, allow_redirects=False)
        with requests.get(JWKS, timeout=5, allow_redirects=False) as key_response:
            key_response.raise_for_status()
            keys = key_response.json()
        encoded = token["id_token"]
        header = jwt.get_unverified_header(encoded)
        key = jwt.PyJWKSet.from_dict(keys)[header["kid"]]
        claims = jwt.decode(encoded, key.key, algorithms=["RS256"], audience=oauth.client_id, issuer=ISSUER, leeway=30,
                            options={"require": ["exp", "iat", "aud", "iss", "sub", "nonce"], "strict_aud": True})
        if not isinstance(claims["nonce"], str) or not compare_digest(claims["nonce"], nonce):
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
    return claims["sub"], email, name

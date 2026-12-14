"""Sign and verify locally provisioned JWTs for report requests."""

import os
import re
from hashlib import sha256
from typing import Annotated
from uuid import UUID
import jwt
from fastapi import Depends, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.src.services.authorization.tokens import ALGORITHM, AUDIENCE, ISSUER, TOKEN_FORMAT
from backend.src.models.accounts import ReportAccount
from backend.src.repositories.access import active_account, legacy_account

bearer = HTTPBearer(bearerFormat="JWT", auto_error=False)


def require_role(account, *roles):
    if account.role not in roles:
        raise HTTPException(403, "This action requires an authorized account.")
    return account


def create_report_authenticator(engine: Engine, signing_key: bytes | None):
    def authenticate(credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]) -> ReportAccount:
        unauthorized = HTTPException(
            status_code=401, detail="Valid reporting access required", headers={"WWW-Authenticate": "Bearer"},
        )
        if credentials is None:
            raise unauthorized
        token = credentials.credentials
        if re.fullmatch(r"uma_[A-Za-z0-9_-]{43}", token):
            try:
                with engine.connect() as connection:
                    account = active_account(connection, sha256(token.encode("ascii")).hexdigest())
            except SQLAlchemyError:
                raise HTTPException(503, "Account access unavailable") from None
            if account is None:
                raise unauthorized
            return ReportAccount(account.id, account.role, account.session_id)
        if os.getenv("APP_ENV", "development") != "development":
            raise unauthorized
        if len(token) > 1024 or not TOKEN_FORMAT.fullmatch(token):
            raise unauthorized
        if signing_key is None:
            raise HTTPException(status_code=503, detail="Reporting token verification is not configured")
        try:
            claims = jwt.decode(
                token, signing_key, algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER,
                options={"require": ["sub", "iss", "aud", "iat", "nbf", "exp", "jti"], "strict_aud": True},
            )
            account_id = UUID(claims["sub"])
        except (jwt.InvalidTokenError, ValueError):
            raise unauthorized from None
        digest = sha256(token.encode("ascii")).hexdigest()
        try:
            with engine.connect() as connection:
                account = legacy_account(connection, digest, account_id)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Reporting access unavailable") from None
        if account is None:
            raise unauthorized
        return ReportAccount(id=account.id, role=account.role)

    return authenticate


def create_browser_account_dependency(engine, signing_key):
    authenticate = create_report_authenticator(engine, signing_key)

    def browser_account(account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.session_id is None:
            raise HTTPException(401, "Account sign-in required.")
        return account

    return browser_account

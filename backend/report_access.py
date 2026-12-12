"""Sign and verify locally provisioned JWTs for report requests."""

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

import jwt
from fastapi import HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError


ReportRole = Literal["citizen", "official", "admin"]
bearer = HTTPBearer(bearerFormat="JWT", auto_error=False)
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
ISSUER = "urbanmind-reporting"
AUDIENCE = "urbanmind-reporting-api"
ALGORITHM = "HS256"


@dataclass(frozen=True)
class ReportAccount:
    id: UUID
    role: ReportRole


def load_report_jwt_key() -> bytes | None:
    configured = os.environ.get("REPORT_JWT_SECRET", "").strip()
    return bytes.fromhex(configured) if re.fullmatch(r"[0-9a-fA-F]{64}", configured) else None


def encode_report_token(account_id: UUID, expires_at: datetime, signing_key: bytes) -> str:
    issued_at = datetime.now(UTC)
    return jwt.encode({
        "sub": str(account_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued_at,
        "nbf": issued_at,
        "exp": expires_at,
        "jti": str(uuid4()),
    }, signing_key, algorithm=ALGORITHM)


def create_report_authenticator(engine: Engine, signing_key: bytes | None):
    def authenticate(credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]) -> ReportAccount:
        unauthorized = HTTPException(
            status_code=401, detail="Valid reporting access required", headers={"WWW-Authenticate": "Bearer"},
        )
        if credentials is None:
            raise unauthorized
        token = credentials.credentials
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
                account = connection.execute(text("""
                    SELECT account.id, account.role
                    FROM report_access_tokens AS token
                    JOIN report_accounts AS account ON account.id = token.account_id
                    WHERE token.token_sha256 = :digest AND token.account_id = :account_id AND token.expires_at > now()
                """), {"digest": digest, "account_id": account_id}).one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Reporting access unavailable") from None
        if account is None:
            raise unauthorized
        return ReportAccount(id=account.id, role=account.role)

    return authenticate

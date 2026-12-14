"""Tokens application logic."""

import os
import re
from datetime import UTC, datetime
from uuid import UUID, uuid4
import jwt

TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


ISSUER = "urbanmind-reporting"


AUDIENCE = "urbanmind-reporting-api"


ALGORITHM = "HS256"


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

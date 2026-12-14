"""Crypto application logic."""

import os
from functools import lru_cache
from hashlib import sha256
from secrets import token_urlsafe
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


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

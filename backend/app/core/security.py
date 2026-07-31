"""Password hashing and JWT issuance/verification."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings

# Argon2id — memory-hard, the current OWASP recommendation.
_hasher = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2, hash_len=32, salt_len=16)


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, plain)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except Exception:  # pragma: no cover - defensive
        return False


TokenType = Literal["access", "refresh"]


def _create_token(subject: str, token_type: TokenType, expires: timedelta, **claims: Any) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires).timestamp()),
        "jti": uuid.uuid4().hex,
        **claims,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user_id: uuid.UUID | str, role: str, **claims: Any) -> str:
    return _create_token(
        str(user_id),
        "access",
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        role=role,
        **claims,
    )


def create_refresh_token(user_id: uuid.UUID | str) -> tuple[str, str, datetime]:
    """Returns (raw_token, sha256_hash, expiry) — only the hash is stored."""
    expires = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    raw = _create_token(str(user_id), "refresh", expires, nonce=secrets.token_urlsafe(16))
    return raw, hash_token(raw), datetime.now(timezone.utc) + expires


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def decode_token(token: str, expected_type: TokenType | None = None) -> dict[str, Any]:
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    if expected_type and payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"expected {expected_type} token")
    return payload


def chain_hash(prev_hash: str | None, body: str) -> str:
    """Hash-link a custody event to its predecessor."""
    return hashlib.sha256(f"{prev_hash or 'GENESIS'}|{body}".encode()).hexdigest()

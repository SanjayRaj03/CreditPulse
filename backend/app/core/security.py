"""Password hashing (Argon2 defaults) and JWT (HS256, 30-minute expiry) helpers.

Implements SECURITY_AND_DATA_FLOW.md section 4:
- Argon2 library defaults; minimum 12-character password policy.
- PyJWT with HS256 fixed in code (never read from token header).
- 30-minute access token lifetime, no refresh token.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12
JWT_FIXED_ALGORITHM = "HS256"

_password_hasher = PasswordHasher()
# Pre-computed Argon2 hash used when an unknown email attempts login so verification
# performs real Argon2 work and does not leak account existence via response timing.
DUMMY_PASSWORD_HASH: str = _password_hasher.hash("creditpulse-dummy-timing-guard-password")


def validate_password_policy(password: str) -> None:
    """Enforce minimum 12-character password policy."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2 library defaults."""
    validate_password_policy(plain_password)
    return _password_hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against an Argon2 hash safely."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    user_id: int,
    *,
    secret_key: str,
    expires_minutes: int = 30,
) -> tuple[str, int]:
    """Create a signed HS256 JWT containing user subject and UTC expiry."""
    now = datetime.now(timezone.utc)
    expires_seconds = int(expires_minutes * 60)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_seconds)).timestamp()),
    }
    token = jwt.encode(payload, secret_key, algorithm=JWT_FIXED_ALGORITHM)
    return token, expires_seconds


def decode_access_token(token: str, *, secret_key: str) -> int:
    """Decode and verify an HS256 JWT, returning the integer user_id.

    Raises:
        ValueError: If the token is invalid, expired, tampered, or missing 'sub'.
    """
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[JWT_FIXED_ALGORITHM],
            options={"require": ["sub", "exp", "iat"]},
        )
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise ValueError("Invalid or expired access token.") from exc

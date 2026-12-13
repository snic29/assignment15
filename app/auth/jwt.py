# app/auth/jwt.py
"""
Password hashing and JWT creation.

- Passwords are hashed with bcrypt (cost factor BCRYPT_ROUNDS) and never stored
  in plain text.
- Access and refresh tokens are signed with different secrets, so one can never
  be used as the other.
- Access tokens carry a password fingerprint ("pwd" claim, see
  password_fingerprint). Changing the password changes the fingerprint, which
  revokes every token issued before the change.

Token *checking* happens in app.auth.dependencies.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union
from uuid import UUID

from fastapi import HTTPException, status
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.schemas.token import TokenType

settings = get_settings()

# Password hashing
pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
    bcrypt__rounds=settings.BCRYPT_ROUNDS
)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its bcrypt hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt."""
    return pwd_context.hash(password)


def password_fingerprint(hashed_password: str) -> str:
    """
    A short keyed digest of the stored password hash, put in access tokens.

    It changes whenever the password changes, so a token minted before a
    password change no longer matches and is rejected. It is an HMAC keyed with
    the server secret, so the token reveals nothing about the hash itself.
    """
    return hmac.new(
        settings.JWT_SECRET_KEY.encode(),
        hashed_password.encode(),
        hashlib.sha256,
    ).hexdigest()[:32]


def create_token(
    user_id: Union[str, UUID],
    token_type: TokenType,
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Create a signed JWT (access or refresh) for a user.

    Standard claims: sub (user id), type, exp, iat and a random jti.
    extra_claims are added as-is (used for the password fingerprint).
    """
    now = datetime.now(timezone.utc)
    if expires_delta is None:
        if token_type == TokenType.ACCESS:
            expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        else:
            expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    to_encode: Dict[str, Any] = {
        **(extra_claims or {}),
        "sub": str(user_id),
        "type": token_type.value,
        "exp": now + expires_delta,
        "iat": now,
        "jti": secrets.token_hex(16),
    }

    secret = (
        settings.JWT_SECRET_KEY
        if token_type == TokenType.ACCESS
        else settings.JWT_REFRESH_SECRET_KEY
    )

    try:
        return jwt.encode(to_encode, secret, algorithm=settings.ALGORITHM)
    except Exception as e:  # pragma: no cover - only on a misconfigured algorithm/secret
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not create token: {str(e)}"
        )


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Verify an access token's signature, expiry and type.

    Returns the payload, or None if the token is invalid, expired, a refresh
    token, or has no subject.
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
    if payload.get("type") != TokenType.ACCESS.value or not payload.get("sub"):
        return None
    return payload

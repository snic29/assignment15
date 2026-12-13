# app/auth/dependencies.py
"""
Authentication dependencies for the API routes.

get_current_user checks the bearer token *and* the database on every request:
- the token must be a valid, unexpired access token;
- its user must still exist;
- its password fingerprint must match the user's current password, so tokens
  issued before a password change are rejected.

get_current_active_user additionally rejects deactivated accounts.
"""
import hmac
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth.jwt import decode_access_token, password_fingerprint
from app.database import get_db
from app.models.user import User

# tokenUrl is the form login used by the Swagger "Authorize" button.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="users/token")


def _credentials_exception(detail: str = "Could not validate credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Return the User row the access token belongs to, or raise 401."""
    payload = decode_access_token(token)
    if payload is None:
        raise _credentials_exception()

    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError:
        raise _credentials_exception()

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise _credentials_exception()

    # A missing or different fingerprint means the token predates the current password.
    token_fingerprint = str(payload.get("pwd", ""))
    if not hmac.compare_digest(token_fingerprint, password_fingerprint(user.password)):
        raise _credentials_exception("Token is no longer valid, please log in again")

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Like get_current_user, but a deactivated account gets 403."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user"
        )
    return current_user

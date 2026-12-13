"""
Integration tests for the authentication dependencies (app.auth.dependencies).

They use real users in the test database and real tokens, and check that a
token is only accepted while its user exists, is active, and still has the
password the token was issued for.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException, status

from app.auth.dependencies import get_current_active_user, get_current_user
from app.auth.jwt import create_token, password_fingerprint
from app.models.user import User
from app.schemas.token import TokenType


@pytest.fixture
def user(db_session, fake_user_data) -> User:
    fake_user_data["password"] = "OldPass123!"
    user = User.register(db_session, fake_user_data)
    db_session.commit()
    db_session.refresh(user)
    return user


def login_token(user: User) -> str:
    """An access token as issued by the login endpoint."""
    return User.create_access_token({"sub": str(user.id)}, user=user)


def assert_401(exc_info, detail="Could not validate credentials"):
    assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert exc_info.value.detail == detail
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


def test_valid_token_returns_database_user(db_session, user):
    current = get_current_user(token=login_token(user), db=db_session)
    assert isinstance(current, User)
    assert current.id == user.id
    assert current.username == user.username


def test_garbage_token_rejected(db_session):
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token="invalid.token.string", db=db_session)
    assert_401(exc_info)


def test_expired_token_rejected(db_session, user):
    token = create_token(
        user.id,
        TokenType.ACCESS,
        expires_delta=timedelta(seconds=-1),
        extra_claims={"pwd": password_fingerprint(user.password)},
    )
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=token, db=db_session)
    assert_401(exc_info)


def test_refresh_token_rejected_as_access_token(db_session, user):
    refresh = User.create_refresh_token({"sub": str(user.id)})
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=refresh, db=db_session)
    assert_401(exc_info)


def test_token_with_non_uuid_subject_rejected(db_session, user):
    token = create_token("not-a-uuid", TokenType.ACCESS)
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=token, db=db_session)
    assert_401(exc_info)


def test_token_for_unknown_user_rejected(db_session):
    token = create_token(uuid4(), TokenType.ACCESS, extra_claims={"pwd": "x"})
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=token, db=db_session)
    assert_401(exc_info)


def test_token_for_deleted_user_rejected(db_session, user):
    token = login_token(user)
    db_session.delete(user)
    db_session.commit()
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=token, db=db_session)
    assert_401(exc_info)


def test_token_without_password_fingerprint_rejected(db_session, user):
    token = User.create_access_token({"sub": str(user.id)})  # no user= -> no "pwd" claim
    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=token, db=db_session)
    assert_401(exc_info, "Token is no longer valid, please log in again")


def test_password_change_revokes_earlier_tokens(db_session, user):
    old_token = login_token(user)
    user.change_password("OldPass123!", "NewPass456!")
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(token=old_token, db=db_session)
    assert_401(exc_info, "Token is no longer valid, please log in again")

    # A token issued after the change works.
    assert get_current_user(token=login_token(user), db=db_session).id == user.id


def test_active_user_passes(db_session, user):
    current = get_current_user(token=login_token(user), db=db_session)
    assert get_current_active_user(current_user=current) is current


def test_inactive_user_forbidden(db_session, user):
    token = login_token(user)
    user.is_active = False
    db_session.commit()

    current = get_current_user(token=token, db=db_session)
    with pytest.raises(HTTPException) as exc_info:
        get_current_active_user(current_user=current)
    assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
    assert exc_info.value.detail == "Inactive user"

"""
Unit tests for the profile and password-change logic.

No database or server is involved: these call the Pydantic schemas, the shared
password-strength rule and User.change_password on an in-memory User.
"""
import pytest
from pydantic import ValidationError

from app.auth.jwt import verify_password
from app.models.user import User
from app.schemas.user import (
    PasswordUpdate,
    UserCreate,
    UserUpdate,
    validate_password_strength,
)

OLD = "OldPass123!"
NEW = "NewPass456@"


def _user_with_password(password: str) -> User:
    """A User object (not saved anywhere) whose stored password is the bcrypt hash."""
    return User(
        username="alice",
        email="alice@example.com",
        first_name="Alice",
        last_name="Smith",
        password=User.hash_password(password),
    )


# ---------------------------------------------------------------------------
# validate_password_strength
# ---------------------------------------------------------------------------
def test_strong_password_passes():
    assert validate_password_strength("GoodPass1!") == "GoodPass1!"


@pytest.mark.parametrize(
    "password, message",
    [
        ("Ab1!", "at least 8 characters"),
        ("lowercase1!", "uppercase"),
        ("UPPERCASE1!", "lowercase"),
        ("NoDigits!!", "digit"),
        ("NoSpecial12", "special character"),
    ],
)
def test_weak_password_is_rejected_with_reason(password, message):
    with pytest.raises(ValueError, match=message):
        validate_password_strength(password)


def test_registration_uses_the_same_strength_rules():
    with pytest.raises(ValidationError, match="special character"):
        UserCreate(
            first_name="A", last_name="B", email="a@example.com", username="abc",
            password="NoSpecial12", confirm_password="NoSpecial12",
        )


# ---------------------------------------------------------------------------
# PasswordUpdate schema
# ---------------------------------------------------------------------------
def test_password_update_valid():
    data = PasswordUpdate(current_password=OLD, new_password=NEW, confirm_new_password=NEW)
    assert data.new_password == NEW


def test_password_update_confirmation_must_match():
    with pytest.raises(ValidationError, match="do not match"):
        PasswordUpdate(current_password=OLD, new_password=NEW, confirm_new_password="Other123!")


def test_password_update_new_must_differ_from_current():
    with pytest.raises(ValidationError, match="different from current"):
        PasswordUpdate(current_password=OLD, new_password=OLD, confirm_new_password=OLD)


def test_password_update_new_must_be_strong():
    with pytest.raises(ValidationError, match="uppercase"):
        PasswordUpdate(
            current_password=OLD, new_password="weakpass1!", confirm_new_password="weakpass1!"
        )


def test_password_update_rejects_short_current_password():
    """Every stored password has at least 8 characters, so a shorter one is rejected up front."""
    with pytest.raises(ValidationError, match="at least 8 characters"):
        PasswordUpdate(current_password="x", new_password=NEW, confirm_new_password=NEW)


def test_password_update_requires_current_password():
    with pytest.raises(ValidationError):
        PasswordUpdate(current_password="", new_password=NEW, confirm_new_password=NEW)


# ---------------------------------------------------------------------------
# UserUpdate schema
# ---------------------------------------------------------------------------
def test_user_update_allows_partial_changes():
    data = UserUpdate(email="new@example.com")
    assert data.model_dump(exclude_none=True) == {"email": "new@example.com"}


def test_user_update_rejects_empty_body():
    with pytest.raises(ValidationError, match="at least one field"):
        UserUpdate()


def test_user_update_rejects_bad_email():
    with pytest.raises(ValidationError):
        UserUpdate(email="not-an-email")


@pytest.mark.parametrize("username", ["ab", "x" * 51])
def test_user_update_rejects_bad_username_length(username):
    with pytest.raises(ValidationError):
        UserUpdate(username=username)


# ---------------------------------------------------------------------------
# User.change_password
# ---------------------------------------------------------------------------
def test_change_password_stores_a_new_hash():
    user = _user_with_password(OLD)
    old_hash = user.password

    user.change_password(OLD, NEW)

    assert user.password != old_hash
    assert user.password != NEW, "the new password must be hashed, not stored as plain text"
    assert user.password.startswith("$2"), "expected a bcrypt hash"
    assert verify_password(NEW, user.password)
    assert not verify_password(OLD, user.password)


def test_change_password_refreshes_updated_at():
    user = _user_with_password(OLD)
    user.change_password(OLD, NEW)
    assert user.updated_at is not None


def test_change_password_rejects_wrong_current_password():
    user = _user_with_password(OLD)
    old_hash = user.password

    with pytest.raises(ValueError, match="Current password is incorrect"):
        user.change_password("WrongPass123!", NEW)
    assert user.password == old_hash


def test_change_password_rejects_same_password():
    user = _user_with_password(OLD)
    with pytest.raises(ValueError, match="different"):
        user.change_password(OLD, OLD)


def test_change_password_rejects_short_new_password():
    """The model enforces the 8-character minimum even without the schema."""
    user = _user_with_password(OLD)
    old_hash = user.password
    with pytest.raises(ValueError, match="at least 8 characters"):
        user.change_password(OLD, "Ab1!xyz")
    assert user.password == old_hash

"""
Integration tests for profile updates and password changes.

Part 1 calls User.update_profile / User.change_password against the test database.
Part 2 calls the routes (PATCH /users/me, POST /users/me/password) in-process with
FastAPI's TestClient and then reads the users table to check what was stored.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt import verify_password
from app.main import app
from app.models.user import User
from tests.conftest import TestingSessionLocal

PASSWORD = "SecurePass123!"
NEW_PASSWORD = "BrandNew456@"


def _user_data(prefix: str = "prof") -> dict:
    suffix = uuid4().hex[:10]
    return {
        "first_name": "Pro",
        "last_name": "File",
        "email": f"{prefix}.{suffix}@example.com",
        "username": f"{prefix}_{suffix}",
        "password": PASSWORD,
    }


def _stored_user(user_id) -> User:
    """Read the row fresh from the database, in a new session."""
    with TestingSessionLocal() as session:
        user = session.query(User).filter(User.id == user_id).one()
        session.expunge(user)
        return user


# ===========================================================================
# Part 1: model methods against the database
# ===========================================================================
@pytest.fixture
def registered_user(db_session) -> User:
    user = User.register(db_session, _user_data())
    db_session.commit()
    db_session.refresh(user)
    return user


def test_update_profile_persists_changes(db_session, registered_user):
    new = _user_data("upd")
    registered_user.update_profile(
        db_session, username=new["username"], email=new["email"], first_name="Changed"
    )
    db_session.commit()

    stored = _stored_user(registered_user.id)
    assert stored.username == new["username"]
    assert stored.email == new["email"]
    assert stored.first_name == "Changed"
    assert stored.last_name == "File"  # untouched


def test_update_profile_ignores_non_profile_fields(db_session, registered_user):
    original_hash = registered_user.password
    registered_user.update_profile(db_session, password="plain", is_active=False, last_name="New")
    db_session.commit()

    stored = _stored_user(registered_user.id)
    assert stored.password == original_hash
    assert stored.is_active is True
    assert stored.last_name == "New"


def test_update_profile_keeping_own_username_is_allowed(db_session, registered_user):
    registered_user.update_profile(
        db_session, username=registered_user.username, email=registered_user.email
    )
    db_session.commit()
    assert _stored_user(registered_user.id).username == registered_user.username


def test_update_profile_rejects_taken_username(db_session, registered_user):
    other = User.register(db_session, _user_data("other"))
    db_session.commit()

    with pytest.raises(ValueError, match="Username already taken"):
        registered_user.update_profile(db_session, username=other.username)
    db_session.rollback()
    assert _stored_user(registered_user.id).username != other.username


def test_update_profile_rejects_taken_email(db_session, registered_user):
    other = User.register(db_session, _user_data("other"))
    db_session.commit()

    with pytest.raises(ValueError, match="Email already registered"):
        registered_user.update_profile(db_session, email=other.email)
    db_session.rollback()
    assert _stored_user(registered_user.id).email != other.email


def test_change_password_persists_new_hash(db_session, registered_user):
    old_hash = registered_user.password
    registered_user.change_password(PASSWORD, NEW_PASSWORD)
    db_session.commit()

    stored = _stored_user(registered_user.id)
    assert stored.password != old_hash
    assert stored.password != NEW_PASSWORD
    assert verify_password(NEW_PASSWORD, stored.password)

    # Authentication now uses the new password only.
    assert User.authenticate(db_session, stored.username, NEW_PASSWORD) is not None
    assert User.authenticate(db_session, stored.username, PASSWORD) is None


# ===========================================================================
# Part 2: routes, in-process, checking the database afterwards
# ===========================================================================
@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _register_and_login(client: TestClient, prefix: str = "api") -> dict:
    data = _user_data(prefix)
    r = client.post("/users/register", json={**data, "confirm_password": PASSWORD})
    assert r.status_code == 201, r.text
    r = client.post("/users/login", json={"username": data["username"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {**data, **r.json()}


def _auth(user: dict) -> dict:
    return {"Authorization": f"Bearer {user['access_token']}"}


# ---- GET/PATCH /users/me ---------------------------------------------------
def test_patch_me_updates_username_and_email(client):
    user = _register_and_login(client)
    new = _user_data("new")

    r = client.patch("/users/me", json={"username": new["username"], "email": new["email"]},
                     headers=_auth(user))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == new["username"]
    assert body["email"] == new["email"]
    assert body["first_name"] == user["first_name"]

    stored = _stored_user(user["user_id"])
    assert stored.username == new["username"]
    assert stored.email == new["email"]

    # GET /users/me reflects the change, and the new username works for login.
    assert client.get("/users/me", headers=_auth(user)).json()["username"] == new["username"]
    r = client.post("/users/login", json={"username": new["username"], "password": PASSWORD})
    assert r.status_code == 200


def test_patch_me_updates_names_only(client):
    user = _register_and_login(client)
    r = client.patch("/users/me", json={"first_name": "Ada", "last_name": "Lovelace"},
                     headers=_auth(user))
    assert r.status_code == 200, r.text
    stored = _stored_user(user["user_id"])
    assert (stored.first_name, stored.last_name) == ("Ada", "Lovelace")
    assert stored.username == user["username"]


def test_patch_me_duplicate_username_returns_400(client):
    user = _register_and_login(client)
    other = _register_and_login(client, "taken")

    r = client.patch("/users/me", json={"username": other["username"]}, headers=_auth(user))
    assert r.status_code == 400
    assert r.json()["detail"] == "Username already taken"
    assert _stored_user(user["user_id"]).username == user["username"]


def test_patch_me_duplicate_email_returns_400(client):
    user = _register_and_login(client)
    other = _register_and_login(client, "taken")

    r = client.patch("/users/me", json={"email": other["email"]}, headers=_auth(user))
    assert r.status_code == 400
    assert r.json()["detail"] == "Email already registered"
    assert _stored_user(user["user_id"]).email == user["email"]


@pytest.mark.parametrize(
    "payload",
    [{}, {"email": "not-an-email"}, {"username": "ab"}, {"first_name": ""}],
)
def test_patch_me_invalid_payload_returns_422(client, payload):
    user = _register_and_login(client)
    r = client.patch("/users/me", json=payload, headers=_auth(user))
    assert r.status_code == 422


def test_patch_me_requires_token(client):
    assert client.patch("/users/me", json={"first_name": "X"}).status_code == 401
    r = client.patch("/users/me", json={"first_name": "X"},
                     headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


# ---- POST /users/me/password ----------------------------------------------
def _change(client, user, current=PASSWORD, new=NEW_PASSWORD, confirm=None):
    return client.post(
        "/users/me/password",
        json={"current_password": current, "new_password": new,
              "confirm_new_password": new if confirm is None else confirm},
        headers=_auth(user),
    )


def test_change_password_updates_hash_and_login(client):
    user = _register_and_login(client)
    old_hash = _stored_user(user["user_id"]).password

    r = _change(client, user)
    assert r.status_code == 200, r.text
    assert r.json() == {"message": "Password updated successfully"}

    stored = _stored_user(user["user_id"])
    assert stored.password != old_hash
    assert stored.password != NEW_PASSWORD
    assert verify_password(NEW_PASSWORD, stored.password)

    old_login = client.post("/users/login", json={"username": user["username"], "password": PASSWORD})
    assert old_login.status_code == 401
    new_login = client.post("/users/login",
                            json={"username": user["username"], "password": NEW_PASSWORD})
    assert new_login.status_code == 200


def test_change_password_wrong_current_returns_400(client):
    user = _register_and_login(client)
    old_hash = _stored_user(user["user_id"]).password

    r = _change(client, user, current="WrongPass999!")
    assert r.status_code == 400
    assert r.json()["detail"] == "Current password is incorrect"
    assert _stored_user(user["user_id"]).password == old_hash


@pytest.mark.parametrize(
    "new, confirm",
    [
        (NEW_PASSWORD, "Mismatch456@"),  # confirmation differs
        ("weakpass1!", "weakpass1!"),     # no uppercase
        ("Short1!", "Short1!"),           # too short
        (PASSWORD, PASSWORD),             # same as current
    ],
)
def test_change_password_invalid_new_password_returns_422(client, new, confirm):
    user = _register_and_login(client)
    old_hash = _stored_user(user["user_id"]).password

    r = _change(client, user, new=new, confirm=confirm)
    assert r.status_code == 422
    assert _stored_user(user["user_id"]).password == old_hash


def test_change_password_short_current_password_returns_422(client):
    user = _register_and_login(client)
    old_hash = _stored_user(user["user_id"]).password

    r = _change(client, user, current="short")
    assert r.status_code == 422
    assert _stored_user(user["user_id"]).password == old_hash


def test_change_password_revokes_existing_tokens(client):
    """Tokens issued before a password change stop working; new ones work."""
    user = _register_and_login(client)
    # A second session (e.g. another device), logged in before the change.
    other_session = client.post(
        "/users/login", json={"username": user["username"], "password": PASSWORD}
    ).json()

    assert _change(client, user).status_code == 200

    for stale in (user, other_session):
        for method, path in (("GET", "/users/me"), ("GET", "/calculations")):
            r = client.request(method, path, headers=_auth(stale))
            assert r.status_code == 401, (path, r.text)
            assert r.json()["detail"] == "Token is no longer valid, please log in again"

    fresh = client.post(
        "/users/login", json={"username": user["username"], "password": NEW_PASSWORD}
    ).json()
    assert client.get("/users/me", headers=_auth(fresh)).status_code == 200


def test_token_of_deleted_user_returns_401(client):
    user = _register_and_login(client)
    with TestingSessionLocal() as session:
        session.query(User).filter(User.id == user["user_id"]).delete()
        session.commit()

    r = client.post("/calculations", json={"type": "addition", "inputs": [1, 2]}, headers=_auth(user))
    assert r.status_code == 401


def test_token_of_deactivated_user_returns_403(client):
    user = _register_and_login(client)
    with TestingSessionLocal() as session:
        session.query(User).filter(User.id == user["user_id"]).update({User.is_active: False})
        session.commit()

    r = client.get("/users/me", headers=_auth(user))
    assert r.status_code == 403
    assert r.json()["detail"] == "Inactive user"


def test_change_password_requires_token(client):
    r = client.post("/users/me/password", json={
        "current_password": PASSWORD, "new_password": NEW_PASSWORD,
        "confirm_new_password": NEW_PASSWORD,
    })
    assert r.status_code == 401


def test_profile_page_is_served(client):
    r = client.get("/profile")
    assert r.status_code == 200
    assert 'id="profileForm"' in r.text
    assert 'id="passwordForm"' in r.text

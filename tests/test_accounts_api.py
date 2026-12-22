"""Accounts of the platform: sign-up, bcrypt hashes, admin validation, refusals."""

import pytest
from fastapi.testclient import TestClient

from backend.app.alerts.accounts import (
    AccountRow,
    AccountStore,
    get_account_store,
    password_problems,
)
from backend.app.config import get_settings
from backend.app.main import app

STRONG = "foret-nord-2026"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ACCOUNTS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    get_settings.cache_clear()
    get_account_store.cache_clear()
    with TestClient(app) as client:
        yield client
    get_account_store.cache_clear()
    get_settings.cache_clear()


def login(client, username, password):
    return client.post("/auth/login", json={"username": username, "password": password})


def admin(client):
    token = login(client, "admin", "emberwatch-admin").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def register(client, email="amel@example.org", password=STRONG, role="operator"):
    return client.post(
        "/auth/register",
        json={"name": "Amel B.", "email": email, "password": password, "requested_role": role},
    )


def test_password_rules():
    assert password_problems(STRONG) == []
    assert password_problems("court1") == ["au moins 10 caractères"]
    assert password_problems("sanschiffreici") == ["au moins un chiffre"]
    assert password_problems("1234567890") == ["au moins une lettre"]
    assert "au plus 72 octets" in password_problems("a1" * 40)


def test_sign_up_waits_for_an_admin_before_login(client):
    response = register(client, email="  Amel@Example.org ", role="admin")
    assert response.status_code == 201
    user = response.json()
    assert (user["username"], user["status"], user["role"], user["requested_role"]) == (
        "amel@example.org",
        "pending",
        "operator",
        "admin",
    )
    refused = login(client, "amel@example.org", STRONG)
    assert refused.status_code == 403
    assert "attente" in refused.json()["detail"]


def test_password_is_stored_as_a_bcrypt_hash(client):
    register(client)
    store = get_account_store()
    with store._session() as session:
        row = session.query(AccountRow).filter_by(username="amel@example.org").one()
    assert row.password_hash.startswith("$2") and STRONG not in row.password_hash


def test_weak_password_bad_email_and_duplicate_are_refused(client):
    assert register(client, password="faible").status_code == 422
    assert register(client, email="pas-une-adresse").status_code == 422
    assert register(client).status_code == 201
    duplicate = register(client, email="AMEL@example.org")
    assert duplicate.status_code == 409
    assert "existe déjà" in duplicate.json()["detail"]


def test_admin_validates_then_changes_role_then_disables(client):
    register(client)
    headers = admin(client)
    pending = [u for u in client.get("/users", headers=headers).json() if u["status"] == "pending"]
    assert [u["username"] for u in pending] == ["amel@example.org"]

    validated = client.patch(
        "/users/amel@example.org", json={"status": "active"}, headers=headers
    ).json()
    assert validated["status"] == "active" and validated["reviewed_by"] == "admin"
    session = login(client, "amel@example.org", STRONG)
    assert session.status_code == 200
    user_headers = {"Authorization": f"Bearer {session.json()['token']}"}
    assert client.get("/users", headers=user_headers).status_code == 403

    client.patch("/users/amel@example.org", json={"role": "admin"}, headers=headers)
    assert client.get("/users", headers=user_headers).status_code == 200

    client.patch("/users/amel@example.org", json={"status": "disabled"}, headers=headers)
    assert client.get("/auth/me", headers=user_headers).status_code == 401
    assert "désactivé" in login(client, "amel@example.org", STRONG).json()["detail"]


def test_rejected_request_cannot_log_in(client):
    register(client)
    client.patch("/users/amel@example.org", json={"status": "rejected"}, headers=admin(client))
    assert "refusée" in login(client, "amel@example.org", STRONG).json()["detail"]


def test_admin_cannot_remove_own_rights_and_operators_cannot_review(client):
    headers = admin(client)
    assert (
        client.patch("/users/admin", json={"status": "disabled"}, headers=headers).status_code
        == 400
    )
    assert (
        client.patch("/users/admin", json={"role": "operator"}, headers=headers).status_code == 400
    )
    assert (
        client.patch("/users/inconnu", json={"status": "active"}, headers=headers).status_code
        == 404
    )
    token = login(client, "operateur", "emberwatch-operateur").json()["token"]
    operator = {"Authorization": f"Bearer {token}"}
    assert (
        client.patch("/users/admin", json={"role": "operator"}, headers=operator).status_code == 403
    )


def test_logout_revokes_the_token(client):
    headers = admin(client)
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_password_reset_says_mail_is_not_configured(client):
    response = client.post("/auth/password-reset", json={"email": "amel@example.org"})
    assert response.status_code == 503
    assert "e-mails n'est pas configuré" in response.json()["detail"]


def test_accounts_survive_a_new_store_on_the_same_database(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBERWATCH_BCRYPT_ROUNDS", "4")
    url = f"sqlite:///{(tmp_path / 'accounts.sqlite3').as_posix()}"
    AccountStore(url).register("Amel B.", "amel@example.org", STRONG, "operator")
    again = AccountStore(url)  # same file: no second seeding, the sign-up is still there
    assert [a.username for a in again.list()] == ["operateur", "admin", "amel@example.org"]
    again.engine.dispose()


def test_demo_accounts_can_be_turned_off():
    store = AccountStore("sqlite://", seed_demo=False)
    assert store.list() == []

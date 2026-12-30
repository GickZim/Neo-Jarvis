"""Authentication, permission and workspace isolation tests.

Runs on SQLite by default. Set TEST_DATABASE_URL to a throwaway PostgreSQL database whose
name ends in "_test" to run the same tests against real migrations.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool

from app import cli
from app.config import Settings
from app.main import create_app
from app.models import (
    AuditEvent,
    Permission,
    Role,
    RolePermission,
    User,
    UserSession,
    WorkspaceMembership,
)
from app.models.base import Base

PASSWORD = "correct-horse-battery"
BACKEND = Path(__file__).resolve().parents[1]


def _seed_roles(db):
    read = Permission(key="workspace.read", description="read")
    manage = Permission(key="workspace.manage", description="manage")
    owner = Role(name="owner", description="owner")
    viewer = Role(name="read_only", description="viewer")
    agent = [Permission(key=k, description=k) for k in ("agent.run", "agent.read")]
    crm = [
        Permission(key=k, description=k)
        for k in ("prospect.read", "prospect.create", "prospect.update",
                  "contact.create", "activity.create")
    ]
    db.add_all([read, manage, owner, viewer, *agent, *crm])
    db.flush()
    db.add_all(
        [
            RolePermission(role_id=owner.id, permission_id=read.id),
            RolePermission(role_id=owner.id, permission_id=manage.id),
            RolePermission(role_id=viewer.id, permission_id=read.id),
            *[RolePermission(role_id=owner.id, permission_id=p.id) for p in agent + crm],
            RolePermission(role_id=viewer.id, permission_id=crm[0].id),
        ]
    )
    db.commit()


@pytest.fixture
def app(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        if not (make_url(url).database or "").endswith("_test"):
            pytest.fail("Refusing to wipe a database whose name does not end in _test.")
        engine = create_engine(url)
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.chdir(BACKEND)
        command.upgrade(Config("alembic.ini"), "head")
    else:
        url = "sqlite+pysqlite://"
        engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)

    application = create_app(Settings(_env_file=None, database_url=url), engine_factory=lambda _: engine)
    with TestClient(application):
        with application.state.session_factory() as db:
            if not db.scalar(select(Role)):
                _seed_roles(db)
        yield application


@pytest.fixture
def db(app):
    with app.state.session_factory() as session:
        yield session


@pytest.fixture
def world(db):
    """An owner of NeoTech, and an outsider who owns a different business."""
    cli.create_owner(db, "Owner@Example.com", "Owner", PASSWORD)
    neotech = cli.create_workspace(db, "owner@example.com", "neotech", "NeoTech", "technology", "Africa/Harare")
    coaching = cli.create_workspace(db, "owner@example.com", "neocoaching", "NeoCoaching", "coaching", "Africa/Harare")
    owner_hash = db.scalar(select(User.password_hash))
    db.add(User(email="other@example.com", display_name="Other", password_hash=owner_hash))
    db.commit()
    other = cli.create_workspace(db, "other@example.com", "other-co", "Other Co", "retail", "UTC")
    return {"neotech": str(neotech.id), "neocoaching": str(coaching.id), "other": str(other.id)}


def login(app, email="owner@example.com", password=PASSWORD) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client


def test_password_is_hashed_and_token_is_not_stored(app, db, world):
    client = login(app)
    assert PASSWORD not in db.scalars(select(User.password_hash)).first()
    assert client.cookies["jarvis_session"] not in db.scalars(select(UserSession.token_hash)).all()


def test_login_cookie_is_protected(app, world):
    response = TestClient(app).post(
        "/api/v1/auth/login", json={"email": "OWNER@example.com", "password": PASSWORD}
    )
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_wrong_password_and_unknown_email_look_the_same(app, world):
    client = TestClient(app)
    answers = [
        client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
        for email in ("owner@example.com", "nobody@example.com")
    ]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json()["error"]["message"] == answers[1].json()["error"]["message"]


def test_repeated_attempts_are_rate_limited(app, world):
    client = TestClient(app)
    body = {"email": "owner@example.com", "password": "wrong"}
    assert [client.post("/api/v1/auth/login", json=body).status_code for _ in range(5)] == [401] * 5
    blocked = client.post("/api/v1/auth/login", json={**body, "password": PASSWORD})
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "900"


@pytest.mark.parametrize("path", ["/api/v1/auth/me", "/api/v1/workspaces"])
def test_logged_out_requests_are_rejected(app, path):
    response = TestClient(app).get(path)
    assert response.status_code == 401
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


def test_logout_ends_the_session_even_if_the_cookie_is_replayed(app, world):
    client = login(app)
    token = client.cookies["jarvis_session"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("jarvis_session", token)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_expired_session_is_rejected(app, db, world):
    client = login(app)
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_change_ends_sessions(app, db, world):
    client = login(app)
    cli.set_password(db, "owner@example.com", "a-brand-new-password")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_owner_sees_only_their_workspaces(app, world):
    client = login(app)
    slugs = [w["slug"] for w in client.get("/api/v1/workspaces").json()["data"]]
    assert slugs == ["neocoaching", "neotech"]
    assert len(client.get("/api/v1/auth/me").json()["data"]["memberships"]) == 2


def test_pagination(app, world):
    client = login(app)
    first = client.get("/api/v1/workspaces?limit=1").json()
    assert first["pagination"]["has_more"] is True
    second = client.get(f"/api/v1/workspaces?limit=1&cursor={first['pagination']['next_cursor']}").json()
    assert second["data"][0]["slug"] == "neotech"
    assert second["pagination"]["has_more"] is False


def test_cannot_read_or_change_another_business(app, world):
    client = login(app)
    path = f"/api/v1/workspaces/{world['other']}"
    assert client.get(path).status_code == 404
    assert client.patch(path, json={"name": "Taken over"}).status_code == 404
    assert login(app, "other@example.com").get(path).json()["data"]["name"] == "Other Co"


def test_revoked_membership_loses_access(app, db, world):
    client = login(app)
    db.execute(update(WorkspaceMembership).values(status="revoked"))
    db.commit()
    assert client.get(f"/api/v1/workspaces/{world['neotech']}").status_code == 404
    assert client.get("/api/v1/workspaces").json()["data"] == []


def test_read_only_role_cannot_change(app, db, world):
    viewer = db.scalar(select(Role.id).where(Role.name == "read_only"))
    db.execute(update(WorkspaceMembership).values(role_id=viewer))
    db.commit()
    client = login(app)
    path = f"/api/v1/workspaces/{world['neotech']}"
    assert client.get(path).status_code == 200
    assert client.patch(path, json={"name": "New"}).status_code == 403
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "access.denied"))


def test_owner_updates_profile_and_settings_stay_isolated(app, db, world):
    client = login(app)
    path = f"/api/v1/workspaces/{world['neotech']}"
    for tone in ("friendly", "formal"):  # insert, then update
        response = client.patch(path, json={"name": "Neo Tech", "settings": {"brand": {"tone": tone}}})
        assert response.status_code == 200, response.text
    assert client.get(path).json()["data"]["settings"] == {"brand": {"tone": "formal"}}
    coaching = client.get(f"/api/v1/workspaces/{world['neocoaching']}").json()["data"]
    assert coaching["settings"] == {}
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "workspace.updated"))


@pytest.mark.parametrize(
    "body",
    [
        {"status": "archived"},
        {"slug": "hijack"},
        {"name": None},
        {"timezone": "Mars/Base"},
        {"settings": {"email": {"api_key": "abc"}}},
    ],
)
def test_invalid_updates_are_rejected(app, world, body):
    response = login(app).patch(f"/api/v1/workspaces/{world['neotech']}", json=body)
    assert response.status_code == 422


def test_validation_errors_do_not_echo_passwords(app):
    response = TestClient(app).post("/api/v1/auth/login", json={"password": "my-secret-value"})
    assert response.status_code == 422
    assert "my-secret-value" not in response.text


def test_foreign_origin_is_blocked(app, world):
    client = login(app)
    response = client.patch(
        f"/api/v1/workspaces/{world['neotech']}",
        json={"name": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_only_one_owner_can_be_bootstrapped(db, world):
    with pytest.raises(cli.CommandError):
        cli.create_owner(db, "second@example.com", "Second", PASSWORD)

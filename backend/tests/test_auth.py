from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app import auth
from app.db import Login, User
from conftest import OWNER, make

WRONG = {"username": "steve", "password": "wrong-password"}


def test_first_visit_asks_for_setup(stranger):
    assert stranger.get("/api/account").json() == {"setup_needed": True, "username": None}


def test_setup_makes_the_account_and_logs_in(stranger):
    resp = stranger.post("/api/setup", json=OWNER)
    assert resp.json() == {"setup_needed": False, "username": "steve"}
    cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert stranger.get("/api/worlds").status_code == 200


def test_signup_closes_after_the_first_account(client, stranger):
    client.cookies.clear()
    resp = stranger.post("/api/setup", json={"username": "alex", "password": "another-password"})
    assert resp.status_code == 409
    assert stranger.get("/api/worlds").status_code == 401


@pytest.mark.parametrize(
    "bad", [{"username": "steve", "password": "short"}, {"username": "a b", "password": "long-enough"}]
)
def test_setup_checks_the_input(stranger, bad):
    assert stranger.post("/api/setup", json=bad).status_code == 422


def test_password_isnt_saved_as_is(client, engine):
    with Session(engine) as db:
        saved = db.scalar(select(User.password_hash))
    assert OWNER["password"] not in saved
    assert auth.check_password(OWNER["password"], saved)
    assert not auth.check_password("wrong-password", saved)


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/worlds"),
        ("post", "/api/worlds"),
        ("get", "/api/worlds/1"),
        ("post", "/api/worlds/1/start"),
        ("post", "/api/worlds/1/stop"),
        ("delete", "/api/worlds/1"),
        ("get", "/api/worlds/1/backups"),
        ("post", "/api/worlds/1/backups"),
        ("post", "/api/worlds/1/backups/x/restore"),
        ("get", "/api/worlds/1/health"),
        ("post", "/api/worlds/1/command"),
    ],
)
def test_everything_needs_a_login(client, method, path):
    make(client)
    client.cookies.clear()
    assert getattr(client, method)(path).status_code == 401


def test_every_world_route_is_covered(client):
    # if someone adds a route to app instead of api it would skip the login. this catches that
    from app.main import app

    open_routes = {"/api/health", "/api/account", "/api/setup", "/api/login", "/api/logout"}
    for route in app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/api") and path not in open_routes:
            assert any(d.dependency is auth.current_user for d in route.dependant.dependencies), path


def test_websocket_needs_a_login(client):
    world = make(client).json()["id"]
    client.cookies.clear()
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/api/worlds/{world}/live", headers={"origin": "http://testserver"}):
            pass
    assert e.value.code == 1008


def test_health_is_open(stranger):
    assert stranger.get("/api/health").json() == {"ok": True}


def test_log_out_and_back_in(client):
    old = client.cookies.get(auth.COOKIE)
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/worlds").status_code == 401

    # the old cookie is dead too, not just deleted from this browser
    client.cookies.set(auth.COOKIE, old)
    assert client.get("/api/worlds").status_code == 401
    client.cookies.clear()

    assert client.post("/api/login", json=WRONG).status_code == 401
    assert client.post("/api/login", json={**OWNER, "username": "nobody"}).status_code == 401
    assert client.post("/api/login", json=OWNER).json()["username"] == "steve"
    assert client.get("/api/worlds").status_code == 200


def test_old_logins_run_out(client, engine):
    with Session(engine) as db:
        db.execute(update(Login).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        db.commit()
    assert client.get("/api/worlds").status_code == 401


def test_too_many_wrong_passwords(client):
    client.post("/api/logout")
    for _ in range(auth.LoginLimit.MAX_TRIES):
        assert client.post("/api/login", json=WRONG).status_code == 401
    # now even the right password has to wait
    assert client.post("/api/login", json=OWNER).status_code == 429


def test_limit_wears_off():
    limit = auth.LoginLimit()
    for second in range(5):
        limit.failed("me", now=second)
    assert limit.blocked("me", now=10)
    assert not limit.blocked("someone else", now=10)
    assert not limit.blocked("me", now=10 * 60 + 5)


def test_right_password_resets_the_count():
    limit = auth.LoginLimit()
    for second in range(4):
        limit.failed("me", now=second)
    limit.clear("me")
    limit.failed("me", now=5)
    assert not limit.blocked("me", now=6)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import servers
from app.db import Base, get_db
from app.main import app


@pytest.fixture
def running(monkeypatch):
    """Fake docker. Just remembers which world ids are running."""
    ids = set()
    monkeypatch.setattr(servers, "start", lambda w: ids.add(w.id))
    monkeypatch.setattr(servers, "stop", lambda w: ids.discard(w.id))
    monkeypatch.setattr(servers, "delete", lambda w: ids.discard(w.id))
    monkeypatch.setattr(servers, "get_status", lambda w: "online" if w.id in ids else "offline")
    return ids


@pytest.fixture
def client(running):
    # in memory database. StaticPool keeps it on one connection so it doesn't disappear
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def make(client, name="my world", **extra):
    return client.post("/api/worlds", json={"name": name, **extra})


def test_create_world(client):
    resp = make(client, mode="creative")
    assert resp.status_code == 201
    world = resp.json()
    assert world["mode"] == "creative"
    assert world["status"] == "offline"
    assert world["address"] == "localhost:25565"


def test_every_world_gets_its_own_port(client):
    make(client, "one")
    assert make(client, "two").json()["address"] == "localhost:25566"


def test_port_gets_reused_after_delete(client):
    first = make(client, "one").json()
    make(client, "two")
    client.delete(f"/api/worlds/{first['id']}")
    assert make(client, "three").json()["address"] == "localhost:25565"


def test_world_ids_never_get_reused(client):
    first = make(client, "one").json()
    client.delete(f"/api/worlds/{first['id']}")
    assert make(client, "two").json()["id"] != first["id"]


def test_same_name_twice(client):
    make(client, "base")
    assert make(client, "BASE").status_code == 409


@pytest.mark.parametrize(
    "bad",
    [{"name": "   "}, {"name": "a\nb"}, {"version": "latest; rm"}, {"mode": "god"}, {"memory_mb": 99999}],
)
def test_bad_input(client, bad):
    assert client.post("/api/worlds", json={"name": "ok", **bad}).status_code == 422


def test_start_and_stop(client):
    url = f"/api/worlds/{make(client).json()['id']}"
    assert client.post(f"{url}/start").json()["status"] == "online"
    assert client.get(url).json()["status"] == "online"
    assert client.post(f"{url}/stop").json()["status"] == "offline"


def test_delete(client):
    url = f"/api/worlds/{make(client).json()['id']}"
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get("/api/worlds").json() == []


def test_docker_not_running(client, monkeypatch):
    world_id = make(client).json()["id"]

    def broken(world):
        raise servers.ServerError("can't reach docker")

    monkeypatch.setattr(servers, "start", broken)
    resp = client.post(f"/api/worlds/{world_id}/start")
    assert resp.status_code == 503
    assert "docker" in resp.json()["detail"]


def test_other_websites_are_blocked(client):
    world_id = make(client).json()["id"]
    resp = client.post(f"/api/worlds/{world_id}/start", headers={"sec-fetch-site": "cross-site"})
    assert resp.status_code == 403

import io
import tarfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import servers
from app.config import settings
from app.db import Base, get_db
from app.main import app


def tar_of(files):
    """A tar like the one docker sends, from a dict of file name to text."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(text)
            tar.addfile(info, io.BytesIO(text.encode()))
    return out.getvalue()


@pytest.fixture
def running(monkeypatch, tmp_path):
    """Fake docker. Just remembers which world ids are running."""
    ids = set()
    monkeypatch.setattr(servers, "start", lambda w: ids.add(w.id))
    monkeypatch.setattr(servers, "stop", lambda w: ids.discard(w.id))
    monkeypatch.setattr(servers, "delete", lambda w: ids.discard(w.id))
    monkeypatch.setattr(servers, "run_command", lambda w, c: "ok")
    monkeypatch.setattr(servers, "read_world_files", lambda w: [tar_of({"world/level.dat": "hi"})])
    monkeypatch.setattr(settings, "backup_dir", str(tmp_path / "backups"))
    monkeypatch.setattr(servers, "get_status", lambda w: "online" if w.id in ids else "offline")
    return ids


@pytest.fixture
def engine():
    # in memory database. StaticPool keeps it on one connection so it doesn't disappear
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def client(running, engine):

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def make(client, name="my world", **extra):
    return client.post("/api/worlds", json={"name": name, **extra})

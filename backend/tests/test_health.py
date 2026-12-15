from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from app import backups, health, servers
from app.config import settings
from app.db import Sample, World
from conftest import make

MINUTE = 60


@pytest.fixture
def timer(monkeypatch):
    monkeypatch.setattr(settings, "auto_stop_minutes", 15)
    return health.EmptyTimer()


# the clock is just a number passed in, so 15 minutes takes no time at all


def test_stops_after_15_empty_minutes(timer):
    assert not timer.check(1, "online", [], now=0)
    assert not timer.check(1, "online", [], now=15 * MINUTE - 1)
    assert timer.check(1, "online", [], now=15 * MINUTE)


def test_someone_joining_starts_the_count_over(timer):
    timer.check(1, "online", [], now=0)
    timer.check(1, "online", ["Steve"], now=10 * MINUTE)
    assert not timer.check(1, "online", [], now=20 * MINUTE)
    assert timer.check(1, "online", [], now=35 * MINUTE)


def test_a_failed_player_check_is_not_empty(timer):
    # None means the server didn't answer, so we don't know if anyone's on
    for minute in range(0, 60, 1):
        assert not timer.check(1, "online", None, now=minute * MINUTE)
    # and it starts the count over, it doesn't keep going in the background
    timer.check(1, "online", [], now=0)
    timer.check(1, "online", None, now=14 * MINUTE)
    assert not timer.check(1, "online", [], now=15 * MINUTE)


@pytest.mark.parametrize("status", ["starting", "not responding", "offline", "crashed"])
def test_only_online_worlds_get_stopped(timer, status):
    for minute in range(0, 120, 5):
        assert not timer.check(1, status, [], now=minute * MINUTE)


def test_worlds_have_their_own_count(timer):
    timer.check(1, "online", [], now=0)
    timer.check(2, "online", [], now=10 * MINUTE)
    assert timer.check(1, "online", [], now=15 * MINUTE)
    assert not timer.check(2, "online", [], now=15 * MINUTE)


def test_zero_minutes_turns_it_off(timer, monkeypatch):
    monkeypatch.setattr(settings, "auto_stop_minutes", 0)
    timer.check(1, "online", [], now=0)
    assert not timer.check(1, "online", [], now=24 * 60 * MINUTE)
    assert timer.stops_in(1, now=0) is None


def test_stops_in_counts_down(timer):
    assert timer.stops_in(1, now=0) is None
    timer.check(1, "online", [], now=100)
    assert timer.stops_in(1, now=100 + 5 * MINUTE) == 10 * MINUTE
    timer.check(1, "online", ["Alex"], now=200)
    assert timer.stops_in(1, now=200) is None


STATS = {
    "cpu_stats": {"cpu_usage": {"total_usage": 3_000}, "system_cpu_usage": 20_000, "online_cpus": 4},
    "precpu_stats": {"cpu_usage": {"total_usage": 2_000}, "system_cpu_usage": 10_000},
    "memory_stats": {"usage": 600 * 1024 * 1024, "stats": {"inactive_file": 100 * 1024 * 1024}},
}


def test_usage_from_docker_stats():
    # used 1000 of 10000 across 4 cores is 40% of one core. the page cache doesn't count
    assert servers.usage_from_stats(STATS) == (40.0, 500.0)


def test_usage_with_no_earlier_reading():
    # the first reading from docker has nothing to compare to
    stats = STATS | {"precpu_stats": {"cpu_usage": {}}, "memory_stats": {"usage": 1024 * 1024}}
    assert servers.usage_from_stats(stats) == (0.0, 1.0)


@pytest.fixture
def game(monkeypatch, running, engine, timer):
    """Fake docker that knows who's on. The loop uses the same test database as the api."""
    game = SimpleNamespace(players=[])
    monkeypatch.setattr(servers, "get_players", lambda w: game.players)
    monkeypatch.setattr(servers, "get_usage", lambda w: (12.5, 1500.0))
    monkeypatch.setattr(health, "engine", engine)
    monkeypatch.setattr(health, "timer", timer)
    return game


@pytest.fixture
def world(client, game):
    world_id = make(client).json()["id"]
    client.post(f"/api/worlds/{world_id}/start")
    return world_id


def test_empty_world_gets_stopped_and_backed_up(client, world, game):
    health.check_all(now=0)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "online"
    health.check_all(now=15 * MINUTE)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "offline"
    assert [b["kind"] for b in client.get(f"/api/worlds/{world}/backups").json()] == ["stop"]


def test_world_with_players_keeps_running(client, world, game):
    game.players = ["Steve"]
    for minute in range(0, 60, 5):
        health.check_all(now=minute * MINUTE)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "online"


def test_someone_joins_right_before_it_stops(client, world, game, monkeypatch):
    health.check_all(now=0)
    # the first ask says nobody, then they join before the last check
    answers = iter([[], ["Alex"]])
    monkeypatch.setattr(servers, "get_players", lambda w: next(answers))
    health.check_all(now=15 * MINUTE)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "online"


def test_busy_world_is_left_alone(client, world, game, engine):
    health.check_all(now=0)
    with Session(engine) as db:
        with backups.only_job(db.get(World, world)):  # like a backup being made right now
            health.check_all(now=15 * MINUTE)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "online"
    # and it gets stopped next time
    health.check_all(now=16 * MINUTE)
    assert client.get(f"/api/worlds/{world}").json()["status"] == "offline"


def test_one_broken_world_doesnt_stop_the_others(client, game, monkeypatch):
    first = make(client, "one").json()["id"]
    second = make(client, "two").json()["id"]
    client.post(f"/api/worlds/{first}/start")
    client.post(f"/api/worlds/{second}/start")

    def usage(world):
        if world.id == first:
            raise servers.ServerError("docker hiccup")
        return (1.0, 100.0)

    monkeypatch.setattr(servers, "get_usage", usage)
    health.check_all(now=0)
    assert client.get(f"/api/worlds/{first}/health").json()["samples"] == []
    assert len(client.get(f"/api/worlds/{second}/health").json()["samples"]) == 1


def test_health_has_samples_and_countdown(client, world, game):
    health.check_all(now=0)
    game.players = ["Steve", "Alex"]
    health.check_all(now=MINUTE)
    data = client.get(f"/api/worlds/{world}/health").json()
    assert [s["players"] for s in data["samples"]] == [0, 2]
    assert data["samples"][0]["cpu_percent"] == 12.5
    assert data["memory_limit_mb"] == 2048 + 1024
    assert data["auto_stop_minutes"] == 15
    assert data["stops_in_seconds"] is None  # somebody's on


def test_stopped_world_gets_no_samples(client, game):
    world_id = make(client).json()["id"]
    health.check_all(now=0)
    assert client.get(f"/api/worlds/{world_id}/health").json()["samples"] == []


def test_old_samples_get_removed(client, world, game, engine):
    with Session(engine) as db:
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        db.add(Sample(world_id=world, taken_at=old, cpu_percent=1, memory_mb=1, players=0))
        db.commit()
    health.check_all(now=0)
    with Session(engine) as db:
        assert db.query(Sample).count() == 1


def test_deleting_a_world_deletes_its_samples(client, world, game, engine):
    health.check_all(now=0)
    client.delete(f"/api/worlds/{world}")
    with Session(engine) as db:
        assert db.query(Sample).count() == 0

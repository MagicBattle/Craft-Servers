import tarfile
from types import SimpleNamespace

import pytest

from app import backups, servers
from conftest import make, tar_of


@pytest.fixture
def game(monkeypatch, running):
    """A fake world. Its files are a dict, and it remembers the commands it got."""
    game = SimpleNamespace(files={"world/level.dat": "day 1"}, commands=[])
    monkeypatch.setattr(servers, "read_world_files", lambda w: [tar_of(game.files)])
    monkeypatch.setattr(servers, "run_command", lambda w, c: game.commands.append(c))

    def replace(world, archive):
        with tarfile.open(fileobj=archive) as tar:
            game.files = {m.name: tar.extractfile(m).read().decode() for m in tar.getmembers()}

    monkeypatch.setattr(servers, "replace_world_files", replace)
    return game


@pytest.fixture
def url(client, game):
    return f"/api/worlds/{make(client).json()['id']}"


def files_on_disk(tmp_path):
    return [p for p in (tmp_path / "backups").rglob("*") if p.is_file()]


def test_backup_then_restore(client, url, game):
    name = client.post(f"{url}/backups").json()[0]["name"]
    game.files = {"world/level.dat": "day 2", "world/oops": "lava"}

    resp = client.post(f"{url}/backups/{name}/restore")
    assert game.files == {"world/level.dat": "day 1"}
    assert [b["kind"] for b in resp.json()] == ["before-restore", "manual"]

    # and the safety backup takes you back to where you were
    client.post(f"{url}/backups/{resp.json()[0]['name']}/restore")
    assert game.files == {"world/level.dat": "day 2", "world/oops": "lava"}


def test_stopped_world_doesnt_get_commands(client, url, game):
    client.post(f"{url}/backups")
    assert game.commands == []


def test_autosave_is_off_while_copying(client, url, game, monkeypatch):
    client.post(f"{url}/start")

    def read(world):
        game.commands.append("(copy)")
        return [tar_of(game.files)]

    monkeypatch.setattr(servers, "read_world_files", read)
    assert client.post(f"{url}/backups").status_code == 201
    assert game.commands == ["save-off", "save-all flush", "(copy)", "save-on"]


def test_autosave_comes_back_when_the_backup_fails(client, url, game, monkeypatch, tmp_path):
    client.post(f"{url}/start")

    def broken(world):
        yield b"half a file"
        raise servers.ServerError("docker died")

    monkeypatch.setattr(servers, "read_world_files", broken)
    assert client.post(f"{url}/backups").status_code == 503
    assert game.commands[-1] == "save-on"
    assert files_on_disk(tmp_path) == []  # no half written backup left behind


def test_save_on_gets_tried_again(client, url, game, monkeypatch):
    client.post(f"{url}/start")
    tries = []

    def flaky(world, command):
        if command == "save-on":
            tries.append(command)
            if len(tries) < 3:
                raise servers.ServerError("no answer")

    monkeypatch.setattr(servers, "run_command", flaky)
    monkeypatch.setattr(backups.time, "sleep", lambda s: None)
    assert client.post(f"{url}/backups").status_code == 201
    assert len(tries) == 3


def test_cant_back_up_while_starting(client, url, game, monkeypatch):
    monkeypatch.setattr(servers, "get_status", lambda w: "starting")
    assert client.post(f"{url}/backups").status_code == 409
    assert game.commands == []


def test_stopping_makes_a_backup(client, url):
    client.post(f"{url}/start")
    client.post(f"{url}/stop")
    client.post(f"{url}/stop")  # it's already stopped, so this doesn't make another one
    assert [b["kind"] for b in client.get(f"{url}/backups").json()] == ["stop"]


def test_failed_backup_still_stops_the_world(client, url, monkeypatch):
    client.post(f"{url}/start")

    def broken(world):
        raise servers.ServerError("disk problem")

    monkeypatch.setattr(servers, "read_world_files", broken)
    resp = client.post(f"{url}/stop")
    assert resp.status_code == 503
    assert "stopped fine" in resp.json()["detail"]
    assert client.get(url).json()["status"] == "offline"


def test_stopping_before_the_world_exists(client, url, monkeypatch):
    client.post(f"{url}/start")

    def nothing(world):
        raise servers.NoWorldFiles("nothing yet")

    monkeypatch.setattr(servers, "read_world_files", nothing)
    assert client.post(f"{url}/stop").status_code == 200


def test_keeps_the_newest_ten(client, url):
    names = [client.post(f"{url}/backups").json()[0]["name"] for _ in range(12)]
    left = [b["name"] for b in client.get(f"{url}/backups").json()]
    assert left == names[:1:-1]


def test_can_restore_the_oldest_one(client, url, game):
    # the safety backup makes 11, and the oldest can't go before it's been restored
    oldest = client.post(f"{url}/backups").json()[0]["name"]
    game.files = {"world/level.dat": "day 2"}
    for _ in range(9):
        client.post(f"{url}/backups")
    assert client.post(f"{url}/backups/{oldest}/restore").status_code == 200
    assert game.files == {"world/level.dat": "day 1"}


def test_cant_restore_while_running(client, url, game):
    name = client.post(f"{url}/backups").json()[0]["name"]
    client.post(f"{url}/start")
    game.files = {"world/level.dat": "day 2"}
    assert client.post(f"{url}/backups/{name}/restore").status_code == 409
    assert game.files == {"world/level.dat": "day 2"}


def cut_in_half(path):
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


def flip_a_byte(path):
    data = bytearray(path.read_bytes())
    data[-6] ^= 1  # in the checksum at the end
    path.write_bytes(data)


def not_a_backup(path):
    path.write_bytes(b"hello")


@pytest.mark.parametrize("damage", [cut_in_half, flip_a_byte, not_a_backup])
def test_damaged_backup_doesnt_touch_the_world(client, url, game, tmp_path, damage):
    name = client.post(f"{url}/backups").json()[0]["name"]
    damage(files_on_disk(tmp_path)[0])
    game.files = {"world/level.dat": "day 2"}
    resp = client.post(f"{url}/backups/{name}/restore")
    assert resp.status_code == 503
    assert "damaged" in resp.json()["detail"]
    assert game.files == {"world/level.dat": "day 2"}


@pytest.mark.parametrize("files", [{"world/../../evil": "x"}, {"server.jar": "x"}, {"world/region": "x"}])
def test_wont_save_something_that_isnt_a_world(client, url, game, files):
    game.files = files
    assert client.post(f"{url}/backups").status_code == 503
    assert client.get(f"{url}/backups").json() == []


@pytest.mark.parametrize("name", ["nope.tar.gz", "..%2F..%2Fcraft.db", "..%5Ccraft.db"])
def test_only_restores_names_from_the_list(client, url, name):
    assert client.post(f"{url}/backups/{name}/restore").status_code == 404


def test_cant_restore_another_worlds_backup(client, url):
    name = client.post(f"{url}/backups").json()[0]["name"]
    other = make(client, "other").json()["id"]
    assert client.post(f"/api/worlds/{other}/backups/{name}/restore").status_code == 404


def test_one_job_at_a_time(client, url):
    world = SimpleNamespace(id=int(url.split("/")[-1]))
    with backups.only_job(world):
        for path in ("/start", "/stop", "/backups"):
            assert client.post(url + path).status_code == 409
        assert client.delete(url).status_code == 409
    assert client.post(f"{url}/start").status_code == 200


def test_deleting_a_world_deletes_its_backups(client, url, tmp_path):
    client.post(f"{url}/backups")
    assert client.delete(url).status_code == 204
    assert files_on_disk(tmp_path) == []

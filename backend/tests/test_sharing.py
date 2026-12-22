import pytest

from app import health, servers, sharing
from app.db import World
from conftest import make

ADDRESS = "abc.run.pinggy-free.link:12345"


class FakeGame:
    """Answers the whitelist commands like minecraft does, and remembers what happened in order."""

    def __init__(self):
        self.names = []
        self.address = None
        self.did = []

    def run_command(self, world, command):
        self.did.append(command)
        words = command.split()
        if command == "whitelist list":
            if not self.names:
                return "There are no whitelisted players"
            return f"There are {len(self.names)} whitelisted player(s): {', '.join(self.names)}"
        if words[:2] == ["whitelist", "add"]:
            if words[2] == "nobody":
                return "That player does not exist"
            if words[2] in self.names:
                return "Player is already whitelisted"
            self.names.append(words[2])
            return f"Added {words[2]} to the whitelist"
        if words[:2] == ["whitelist", "remove"]:
            self.names.remove(words[2])
        if command == "whitelist on":
            return "Whitelist is now turned on"
        return ""

    def open_tunnel(self, world):
        self.did.append("open tunnel")
        self.address = ADDRESS
        return ADDRESS

    def close_tunnel(self, world):
        self.address = None


@pytest.fixture
def game(client, monkeypatch):
    game = FakeGame()
    monkeypatch.setattr(servers, "run_command", game.run_command)
    monkeypatch.setattr(servers, "open_tunnel", game.open_tunnel)
    monkeypatch.setattr(servers, "close_tunnel", game.close_tunnel)
    monkeypatch.setattr(servers, "tunnel_address", lambda w: game.address)
    return game


@pytest.fixture
def url(client, game):
    world = f"/api/worlds/{make(client).json()['id']}"
    client.post(f"{world}/start")
    return f"{world}/share"


def add(client, url, name):
    return client.post(f"{url}/players", json={"name": name})


def test_share_and_stop_sharing(client, url, game):
    assert client.get(url).json() == {"address": None, "players": []}
    add(client, url, "Steve")
    assert client.post(url).json() == {"address": ADDRESS, "players": ["Steve"]}
    assert client.delete(url).json() == {"address": None, "players": ["Steve"]}


def test_whitelist_is_on_before_the_tunnel_opens(client, url, game):
    add(client, url, "Steve")
    client.post(url)
    assert game.did.index("whitelist on") < game.did.index("open tunnel")


def test_not_shared_when_the_whitelist_wont_turn_on(client, url, game, monkeypatch):
    add(client, url, "Steve")
    normal = game.run_command
    monkeypatch.setattr(
        servers, "run_command", lambda w, c: "Unknown command" if c == "whitelist on" else normal(w, c)
    )
    assert client.post(url).status_code == 503
    assert game.address is None


def test_cant_share_with_an_empty_whitelist(client, url, game):
    assert client.post(url).status_code == 409
    assert game.address is None


def test_cant_share_a_stopped_world(client, url, game):
    add(client, url, "Steve")
    client.post(url.removesuffix("share") + "stop")
    assert client.post(url).status_code == 409
    assert client.get(url).json() == {"address": None, "players": None}


def test_wrong_name(client, url):
    resp = add(client, url, "nobody")
    assert resp.status_code == 409
    assert "nobody" in resp.json()["detail"]


def test_adding_twice_is_fine(client, url):
    add(client, url, "Steve")
    assert add(client, url, "Steve").json()["players"] == ["Steve"]


@pytest.mark.parametrize("bad", ["", "@a", "Steve\nstop", "two words", "a" * 17, "ñame"])
def test_only_real_names_get_into_the_command(client, url, game, bad):
    assert add(client, url, bad).status_code == 422
    assert game.did == []


def test_removed_players_get_kicked(client, url, game):
    add(client, url, "Steve")
    add(client, url, "Alex")
    client.post(url)
    resp = client.post(f"{url}/players/remove", json={"name": "Alex"})
    assert resp.json()["players"] == ["Steve"]
    assert "kick Alex" in game.did
    # nobody left on the list doesn't make sense while it's shared
    assert client.post(f"{url}/players/remove", json={"name": "steve"}).status_code == 409


def test_sharing_needs_a_login(client, url):
    client.cookies.clear()
    assert client.post(url).status_code == 401
    assert add(client, url, "Steve").status_code == 401


@pytest.mark.parametrize(
    "answer, names",
    [
        ("There are no whitelisted players", []),
        ("There are 2 whitelisted player(s): Alex, Steve", ["Alex", "Steve"]),
    ],
)
def test_parse_whitelist(answer, names):
    assert sharing.parse_whitelist(answer) == names


def test_address_from_log():
    output = (
        b"Allocated port 9 for remote forward to localhost:25565\r\n"
        b"Your tunnel will expire in 60 minutes. https://dashboard.pinggy.io\r\n"
        b"tcp://abc.run.pinggy-free.link:40123\r\n"
    )
    assert servers.address_from_log(output) == "abc.run.pinggy-free.link:40123"
    assert servers.address_from_log(b"ssh: connect to host free.pinggy.io port 443: timed out") is None


def test_a_crashed_world_stops_being_shared(game, monkeypatch):
    game.address = ADDRESS
    monkeypatch.setattr(servers, "get_status", lambda w: "crashed")
    health.check_world(None, World(id=1), now=0)
    assert game.address is None

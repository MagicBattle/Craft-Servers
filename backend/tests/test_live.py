import asyncio
import threading

import pytest
from starlette.websockets import WebSocketDisconnect

from app import live, servers
from conftest import make

OURS = {"origin": "http://testserver"}


class FakeLog:
    """A log that stays open until something closes it, like a running server's."""

    def __init__(self, *lines, ends=False):
        self.lines = lines
        self.closed = threading.Event()
        if ends:
            self.closed.set()

    def __iter__(self):
        for text in self.lines:
            yield f"2026-12-13T18:12:16Z [18:12:16] [Server thread/INFO]: {text}\n".encode()
        self.closed.wait(5)

    def close(self):
        self.closed.set()


@pytest.fixture
def world(client):
    return f"/api/worlds/{make(client).json()['id']}"


def use_log(monkeypatch, log, players=("Steve",)):
    monkeypatch.setattr(servers, "open_logs", lambda w: log)
    monkeypatch.setattr(servers, "get_players", lambda w: list(players))


def read_until_closed(ws):
    messages = []
    with pytest.raises(WebSocketDisconnect):
        while True:
            messages.append(ws.receive_json())
    return messages


def test_sends_lines_and_players(client, world, monkeypatch):
    log = FakeLog("Steve joined the game", "<Steve> hi")
    use_log(monkeypatch, log)
    lines, players = [], None
    with client.websocket_connect(f"{world}/live", headers=OURS) as ws:
        while len(lines) < 2 or players is None:
            message = ws.receive_json()
            lines += message.get("lines", [])
            players = message.get("players", players)
    assert [e["type"] for e in lines] == ["join", "chat"]
    assert players == ["Steve"]
    assert log.closed.wait(2)  # leaving the page has to let go of docker


def test_lets_go_of_docker_when_cancelled(monkeypatch):
    # this is what happens to open pages when the api shuts down
    log = FakeLog("<Steve> hi")
    use_log(monkeypatch, log)

    class FakeSocket:
        async def send_json(self, data):
            pass

        async def receive_text(self):
            await asyncio.sleep(60)

    async def cancel_it():
        task = asyncio.create_task(live.stream_world(FakeSocket(), None))
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()  # again, while it's cleaning up
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_it())
    assert log.closed.wait(2)


def test_closes_when_the_server_stops(client, world, monkeypatch):
    use_log(monkeypatch, FakeLog("Stopping server", ends=True))
    with client.websocket_connect(f"{world}/live", headers=OURS) as ws:
        messages = read_until_closed(ws)
    assert any("lines" in m for m in messages)


def test_never_started_world_has_no_log(client, world, monkeypatch):
    use_log(monkeypatch, None)
    with client.websocket_connect(f"{world}/live", headers=OURS) as ws:
        assert read_until_closed(ws) == []


@pytest.mark.parametrize(
    "headers", [{}, {"origin": "https://evil.example"}, {"origin": "http://testserver:9999"}]
)
def test_websocket_blocks_other_websites(client, world, monkeypatch, headers):
    use_log(monkeypatch, FakeLog("secret"))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"{world}/live", headers=headers):
            pass


def test_world_that_doesnt_exist(client):
    with client.websocket_connect("/api/worlds/999/live", headers=OURS) as ws:
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4404


def test_command(client, world, monkeypatch):
    sent = []
    monkeypatch.setattr(servers, "run_command", lambda w, c: sent.append(c) or "done")
    resp = client.post(f"{world}/command", json={"command": " /time set day "})
    assert resp.json() == {"output": "done"}
    assert sent == ["time set day"]


@pytest.mark.parametrize("bad", ["", "  ", "/", "say hi\nstop", "a" * 257])
def test_bad_commands(client, world, bad):
    assert client.post(f"{world}/command", json={"command": bad}).status_code == 422


class FakeContainer:
    status = "running"

    def __init__(self, exit_code=0):
        self.exit_code = exit_code

    def exec_run(self, args):
        self.args = args
        return type("Result", (), {"exit_code": self.exit_code, "output": b"ok\n"})


def test_command_never_goes_through_a_shell(monkeypatch):
    container = FakeContainer()
    monkeypatch.setattr(servers, "get_client", lambda: None)
    monkeypatch.setattr(servers, "find_container", lambda c, w: container)
    assert servers.run_command(None, "say $(whoami); ls") == "ok"
    assert container.args == ["rcon-cli", "--", "say $(whoami); ls"]


def test_failed_player_check_isnt_an_empty_server(monkeypatch):
    monkeypatch.setattr(servers, "get_client", lambda: None)
    monkeypatch.setattr(servers, "find_container", lambda c, w: FakeContainer(exit_code=1))
    assert servers.get_players(None) is None

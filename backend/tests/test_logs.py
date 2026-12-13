import pytest

from app import logs, servers

TIME = "2026-12-13T18:12:16.123456789Z"


def parse(text, level="INFO"):
    return logs.parse_line(f"{TIME} [18:12:16] [Server thread/{level}]: {text}")


@pytest.mark.parametrize(
    "text, kind, player, shown",
    [
        ("Steve joined the game", "join", "Steve", "Steve joined the game"),
        ("Steve left the game", "leave", "Steve", "Steve left the game"),
        ("<Steve> hello there", "chat", "Steve", "hello there"),
        ("[Not Secure] <Steve> hi", "chat", "Steve", "hi"),
        ("[Not Secure] [Rcon] dinner time", "chat", None, "dinner time"),
        ("Steve was slain by Zombie", "death", "Steve", "Steve was slain by Zombie"),
        ("Steve fell from a high place", "death", "Steve", "Steve fell from a high place"),
        ("Steve tried to swim in lava", "death", "Steve", "Steve tried to swim in lava"),
        # how 26.3 writes them
        ("System chat: Steve joined the game", "join", "Steve", "Steve joined the game"),
        ("System chat: Steve was killed", "death", "Steve", "Steve was killed"),
        ("Saving the game", "log", None, "Saving the game"),
    ],
)
def test_parse_line(text, kind, player, shown):
    event = parse(text)
    assert (event["type"], event["player"], event["text"]) == (kind, player, shown)
    assert event["time"] == TIME


@pytest.mark.parametrize(
    "fake",
    [
        "Steve joined the game",
        "System chat: Steve left the game",
        "Steve was slain by Zombie",
        "<Steve> I'm Steve",
        "[Rcon] hi",
    ],
)
def test_chat_cant_fake_other_events(fake):
    event = parse(f"<Alex> {fake}")
    assert (event["type"], event["player"], event["text"]) == ("chat", "Alex", fake)


def test_not_every_line_with_a_name_is_a_death():
    assert parse("Steve was kicked for floating too long!")["type"] == "log"
    assert parse("Steve lost connection: Disconnected")["type"] == "log"


def test_level_and_lines_without_a_header():
    assert parse("Can't keep up!", level="WARN")["level"] == "WARN"
    assert logs.parse_line(f"{TIME} [init] Running as uid=1000")["text"] == "[init] Running as uid=1000"
    # only minecraft can say somebody joined
    assert logs.parse_line(f"{TIME} Steve joined the game")["type"] == "log"


def test_skips_empty_lines_and_rcon_noise():
    assert logs.parse_line(f"{TIME} ") is None
    assert parse("Thread RCON Client /127.0.0.1 started") is None


def test_removes_colors():
    assert parse("\x1b[33mhello §cred")["text"] == "hello red"


@pytest.mark.parametrize(
    "output, expected",
    [
        ("There are 0 of a max of 20 players online: ", []),
        ("There are 2 of a max of 20 players online: Steve, Alex_99", ["Steve", "Alex_99"]),
        ("There are 1/20 players online:\nSteve", ["Steve"]),
        ("something went wrong", None),
    ],
)
def test_parse_players(output, expected):
    assert logs.parse_players(output) == expected


def test_split_lines_when_chunks_cut_lines():
    # the é is two bytes and gets cut in half here
    chunks = [b"one\ntw", b"o\ncaf\xc3", b"\xa9\nlast"]
    assert list(servers.split_lines(chunks)) == ["one", "two", "café", "last"]

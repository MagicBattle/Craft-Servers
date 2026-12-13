"""Turns minecraft's log lines into events the website can use.

Player names and chat are typed by other people, so nothing in here trusts them.
Chat always has <name> in front of it in the log, so somebody typing
"Steve joined the game" in chat still gets read as chat and not as a real join.
"""

import re

# [18:12:16] [Server thread/INFO]: the actual message
HEADER = re.compile(r"^\[\d\d:\d\d:\d\d\] \[[^\]]*/(?P<level>[A-Z]+)\]: (?P<text>.*)$")

# newer versions put this in front of joins, leaves and deaths
SYSTEM = "System chat: "

NAME = r"(?P<player>\w{1,16})"
# servers add [Not Secure] when the message isn't signed by a real account
CHAT = re.compile(rf"^(?:\[Not Secure\] )?<{NAME}> (?P<message>.*)$")
# what the server says with /say. it shows up as Rcon when it's typed on the website
SAY = re.compile(r"^(?:\[Not Secure\] )?\[(?:Server|Rcon)\] (?P<message>.*)$")
JOIN = re.compile(rf"^{NAME} joined the game$")
LEAVE = re.compile(rf"^{NAME} left the game$")

# there's no tag on death messages, so the only way is knowing how they start
DEATH = re.compile(
    rf"^{NAME} (?:"
    r"was (?:slain|shot|killed|blown up|pricked|fireballed|pummeled|stung|squashed|smashed|squished|"
    r"skewered|impaled|poked|struck by lightning|burned|burnt|obliterated|roasted|frozen|"
    r"doomed to fall|knocked|speared|too soft for)|"
    r"died|drowned|blew up|starved|suffocated|burned to death|froze to death|withered away|"
    r"hit the ground too hard|fell (?:from|off|out|while|too far)|went up in flames|"
    r"went off with a bang|walked into|tried to swim in lava|discovered the floor was lava|"
    r"experienced kinetic energy|left the confines of this world|didn't want to live"
    r")\b"
)

# minecraft logs this every time we run a command, it would bury everything else
NOISE = re.compile(r"^Thread RCON Client ")

# color codes, from the terminal or from minecraft
COLORS = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|§.")


def clean(text):
    return COLORS.sub("", text).strip()


def parse_line(raw):
    """One line from docker (it puts a timestamp first) to an event, or None to skip it."""
    time, _, line = raw.partition(" ")
    line = clean(line)
    header = HEADER.match(line)
    # the first lines come from the container setup and not from minecraft
    level = header["level"] if header else "INFO"
    text = header["text"].removeprefix(SYSTEM) if header else line
    if not text or NOISE.match(text):
        return None

    event = {"type": "log", "time": time, "level": level, "player": None, "text": text}
    if not header:
        return event

    if match := CHAT.match(text):
        return event | {"type": "chat", "player": match["player"], "text": match["message"]}
    if match := SAY.match(text):
        return event | {"type": "chat", "text": match["message"]}
    for kind, pattern in (("join", JOIN), ("leave", LEAVE), ("death", DEATH)):
        if match := pattern.match(text):
            return event | {"type": kind, "player": match["player"]}
    return event


def parse_players(output):
    """Reads the answer to /list. None means we couldn't tell, which isn't the same as nobody."""
    _, found, names = clean(output).partition("online:")
    if not found:
        return None
    return [n.strip() for n in re.split(r"[,\n]", names) if n.strip()]

"""Lets friends join over the internet. Only people on the world's whitelist can get in."""

import re

from app import backups, servers

ADDED = re.compile(r"^Added \w+ to the whitelist|already whitelisted")


def parse_whitelist(output):
    """Reads the answer to "whitelist list", like "There are 2 whitelisted player(s): Alex, Steve"."""
    _, _, names = output.partition(":")
    return [n.strip() for n in names.split(",") if n.strip()]


def get_whitelist(world):
    return parse_whitelist(servers.run_command(world, "whitelist list"))


def add_player(world, name):
    # minecraft looks the name up, so a typo gets caught here
    answer = servers.run_command(world, f"whitelist add {name}")
    if not ADDED.search(answer):
        raise backups.Conflict(f"minecraft couldn't find a player called {name}")


def remove_player(world, name):
    if [n.lower() for n in get_whitelist(world)] == [name.lower()] and servers.tunnel_address(world):
        raise backups.Conflict("that's the last player, stop sharing first")
    servers.run_command(world, f"whitelist remove {name}")
    # the whitelist only gets checked when someone joins, so if they're on they'd just stay
    servers.run_command(world, f"kick {name}")


def share(world):
    """Opens the world to the internet and returns the address."""
    if servers.get_status(world) != "online":
        raise backups.Conflict("start the world and wait until it's online first")
    if not get_whitelist(world):
        raise backups.Conflict("add at least one player first, or nobody could join")
    # always before the tunnel. strangers scan the internet for open minecraft servers
    if "turned on" not in servers.run_command(world, "whitelist on"):
        raise servers.ServerError("couldn't turn the whitelist on, so it isn't shared")
    return servers.open_tunnel(world)

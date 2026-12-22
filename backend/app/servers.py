"""Everything that talks to docker. One world = one container + one volume."""

import re
import time

import docker
from docker.errors import APIError, DockerException, NotFound
from requests.exceptions import RequestException

from app import logs
from app.config import settings

SECOND = 1_000_000_000  # docker wants healthcheck times in nanoseconds


class ServerError(Exception):
    pass


class NoWorldFiles(ServerError):
    pass


def get_client(**options):
    try:
        return docker.from_env(**options)
    except DockerException as e:
        raise ServerError("can't reach docker, is docker desktop running?") from e


def container_name(world):
    return f"craft-{world.id}"


def volume_name(world):
    return f"craft-{world.id}-data"


def find_container(client, world):
    try:
        return client.containers.get(container_name(world))
    except NotFound:
        return None


def memory_limit_mb(world):
    # java uses more than just its heap, so leave some room on top
    return world.memory_mb + 1024


def create_container(client, world):
    return client.containers.create(
        settings.image,
        name=container_name(world),
        environment={
            "EULA": "TRUE",
            "VERSION": world.version,
            "MODE": world.mode,
            "DIFFICULTY": world.difficulty,
            "MOTD": world.name,
            "MEMORY": f"{world.memory_mb}M",
        },
        ports={"25565/tcp": (settings.game_host, world.port)},
        # the world lives in the volume, so deleting the container doesn't delete the world
        volumes={volume_name(world): {"bind": "/data", "mode": "rw"}},
        mem_limit=f"{memory_limit_mb(world)}m",
        healthcheck={
            "test": ["CMD-SHELL", "mc-health"],
            "interval": 5 * SECOND,
            "timeout": 5 * SECOND,
            "start_period": 180 * SECOND,
            "retries": 5,
        },
        labels={"craft-servers": "true"},
    )


def start(world):
    if not settings.eula:
        raise ServerError("set EULA=true in backend/.env first (read it at minecraft.net/eula)")

    close_tunnel(world)  # could be left over from a crash. sharing always gets turned on by hand
    client = get_client()
    try:
        container = find_container(client, world) or create_container(client, world)
        container.start()
    except APIError as e:
        raise ServerError(f"docker couldn't start the server: {e.explanation}") from e


def stop(world):
    close_tunnel(world)
    client = get_client()
    try:
        container = find_container(client, world)
        if container:
            # minecraft saves the world when it gets asked to stop, so give it time
            container.stop(timeout=60)
    except APIError as e:
        raise ServerError(f"docker couldn't stop the server: {e.explanation}") from e


def delete(world):
    """Removes the server AND the world files. No undo."""
    close_tunnel(world)
    client = get_client()
    try:
        container = find_container(client, world)
        if container:
            container.stop(timeout=60)
            container.remove()
        try:
            client.volumes.get(volume_name(world)).remove()
        except NotFound:
            pass  # never started, so it never got a volume
    except APIError as e:
        raise ServerError(f"docker couldn't delete the server: {e.explanation}") from e


def status_from_state(state):
    """Turns docker's state dict into one word for the website."""
    if state["Status"] == "running":
        health = state.get("Health", {}).get("Status", "starting")
        return {"healthy": "online", "unhealthy": "not responding"}.get(health, "starting")
    if state["Status"] == "restarting":
        return "starting"
    # 143 is what you get from a normal stop signal, so it's not a crash
    if state["Status"] == "exited" and state["ExitCode"] not in (0, 143):
        return "crashed"
    return "offline"


def get_status(world):
    client = get_client()
    try:
        container = find_container(client, world)
    except APIError as e:
        raise ServerError(f"docker error: {e.explanation}") from e
    if container is None:
        return "offline"
    return status_from_state(container.attrs["State"])


def open_logs(world):
    """The last 5000 lines, then new ones as they happen. None if it never started."""
    # no timeout, because a server with nobody on can go a long time without logging
    client = get_client(timeout=None)
    try:
        container = find_container(client, world)
        if container is None:
            return None
        # most of these are from our own checks and get skipped, so ask for a lot of them.
        # with only a few hundred, old chat was gone after about half an hour
        return container.logs(stream=True, follow=True, tail=5000, timestamps=True)
    except APIError as e:
        raise ServerError(f"docker couldn't read the log: {e.explanation}") from e


def close_logs(stream):
    stream.close()


def split_lines(chunks):
    """Docker sends chunks of bytes, and a chunk can be half a line or a few lines."""
    rest = b""
    for chunk in chunks:
        *lines, rest = (rest + chunk).split(b"\n")
        for line in lines:
            yield line.decode("utf-8", errors="replace")
    if rest:
        yield rest.decode("utf-8", errors="replace")


def read_world_files(world):
    """The world folder as a tar, in chunks. Works if the server is running or not."""
    client = get_client()
    try:
        container = find_container(client, world)
        if container is None:
            raise NoWorldFiles("there's nothing to back up, start the world first")
        chunks, _ = container.get_archive("/data/world")
        yield from chunks
    except NotFound as e:
        raise NoWorldFiles("there's nothing to back up, start the world first") from e
    except (APIError, RequestException) as e:
        raise ServerError("docker couldn't read the world files") from e


# the new world is completely there before the old one moves. if something goes wrong
# before that (like a full disk) set -e stops the script and the old world is still in place
SWAP_WORLD = """
set -e
cd /data
rm -rf world-new world-old
cp -a /tmp/world world-new
chown -R --reference=/data world-new
if [ -e world ]; then mv world world-old; fi
mv world-new world || { mv world-old world; exit 1; }
rm -rf world-old
"""


def replace_world_files(world, archive):
    """Swaps the world folder for the one in the archive. The server has to be stopped."""
    client = get_client(timeout=600)
    name = f"{container_name(world)}-restore"
    try:
        try:
            client.containers.get(name).remove(force=True)  # left over if the api died last time
        except NotFound:
            pass
        # you can't run anything in a stopped container, so a small one does the work
        helper = client.containers.create(
            settings.image,
            name=name,
            entrypoint=["sh", "-c", SWAP_WORLD],
            volumes={volume_name(world): {"bind": "/data", "mode": "rw"}},
            network_mode="none",
        )
        try:
            helper.put_archive("/tmp", archive)
            helper.start()
            failed = helper.wait()["StatusCode"] != 0
        finally:
            helper.remove(force=True)
    except (APIError, RequestException) as e:
        raise ServerError("docker couldn't restore the world") from e
    if failed:
        raise ServerError("couldn't restore the world")


def run_command(world, command):
    """Runs a minecraft command and returns what the server answered."""
    client = get_client()
    try:
        container = find_container(client, world)
        if container is None or container.status != "running":
            raise ServerError("the server isn't running")
        # a list and not a string, so no shell ever sees what was typed.
        # the -- stops a command like "--host" from being read as an option
        result = container.exec_run(["rcon-cli", "--", command])
    except APIError as e:
        raise ServerError(f"docker couldn't run the command: {e.explanation}") from e
    if result.exit_code != 0:
        raise ServerError("the server isn't taking commands right now")
    return logs.clean(result.output.decode("utf-8", errors="replace"))


def get_players(world):
    """Names of everyone online, or None if the server didn't answer."""
    try:
        return logs.parse_players(run_command(world, "list"))
    except ServerError:
        return None


# pinggy prints this once it's connected
TUNNEL_ADDRESS = re.compile(r"tcp://(\S+:\d+)")

# -R means "whatever comes in on your side, send it to localhost:25565 on mine".
# nobody can type an answer in there, so it can't ask anything (BatchMode)
TUNNEL_COMMAND = [
    "ssh", "-T", "-p", "443",
    "-o", "BatchMode=yes",
    "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=30",
    # it's a new container every time, so there's no saved key to compare with.
    # minecraft encrypts what it sends by itself
    "-o", "StrictHostKeyChecking=accept-new",
    "-o", "UserKnownHostsFile=/dev/null",
    "-R", "0:localhost:25565",
    f"tcp@{settings.tunnel_server}",
]  # fmt: skip


def find_tunnel(client, world):
    try:
        return client.containers.get(f"{container_name(world)}-tunnel")
    except NotFound:
        return None


def address_from_log(output):
    match = TUNNEL_ADDRESS.search(logs.COLORS.sub("", output.decode("utf-8", errors="replace")))
    return match[1] if match else None


def tunnel_address(world):
    """The public address, or None if the world isn't shared."""
    client = get_client()
    try:
        tunnel = find_tunnel(client, world)
        if tunnel is None or tunnel.status != "running":
            return None
        return address_from_log(tunnel.logs())
    except APIError as e:
        raise ServerError(f"docker error: {e.explanation}") from e


def open_tunnel(world):
    """Starts ssh next to the world and returns the public address."""
    close_tunnel(world)
    client = get_client()
    try:
        # it uses the world container's network, where "localhost" is only that one
        # minecraft server. so it can't reach anything else on this computer
        client.containers.run(
            settings.tunnel_image,
            entrypoint=TUNNEL_COMMAND,
            user="nobody",
            name=f"{container_name(world)}-tunnel",
            network_mode=f"container:{container_name(world)}",
            mem_limit="64m",
            cap_drop=["ALL"],
            read_only=True,
            labels={"craft-servers": "true"},
            detach=True,
        )
    except (APIError, DockerException) as e:
        close_tunnel(world)
        raise ServerError("docker couldn't start the tunnel") from e

    for _ in range(20):
        if address := tunnel_address(world):
            return address
        time.sleep(0.5)
    close_tunnel(world)
    raise ServerError(f"couldn't connect to {settings.tunnel_server}, it might be down")


def close_tunnel(world):
    client = get_client()
    try:
        tunnel = find_tunnel(client, world)
        if tunnel:
            tunnel.remove(force=True)
    except NotFound:
        pass  # something else just removed it
    except APIError as e:
        raise ServerError(f"docker couldn't stop sharing: {e.explanation}") from e


def usage_from_stats(stats):
    """Turns docker's stats into (cpu percent, memory in MB), worked out the same way as `docker stats`."""
    cpu, before = stats["cpu_stats"], stats["precpu_stats"]
    # docker gives running totals, so compare them to the ones from a moment earlier
    used = cpu["cpu_usage"]["total_usage"] - before["cpu_usage"].get("total_usage", 0)
    total = cpu.get("system_cpu_usage", 0) - before.get("system_cpu_usage", 0)
    cores = cpu.get("online_cpus", 1)
    # 100 means one whole core, so a busy server on 4 cores can show up to 400.
    # with no earlier reading it would be an average since the server started, so skip it
    has_before = "system_cpu_usage" in before
    cpu_percent = used / total * cores * 100 if has_before and used > 0 and total > 0 else 0.0

    memory = stats["memory_stats"]
    # the page cache counts as used, but linux hands it back as soon as something needs it
    cache = memory.get("stats", {}).get("inactive_file", 0)
    memory_mb = (memory.get("usage", 0) - cache) / 1024 / 1024
    return round(cpu_percent, 1), round(max(memory_mb, 0), 1)


def get_usage(world):
    """(cpu percent, memory MB) for a running world, or None if docker couldn't say."""
    client = get_client()
    try:
        container = find_container(client, world)
        if container is None or container.status != "running":
            return None
        # this waits about a second, so docker has two readings to compare
        return usage_from_stats(container.stats(stream=False))
    except (APIError, KeyError, RequestException):
        return None

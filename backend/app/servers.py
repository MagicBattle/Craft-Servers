"""Everything that talks to docker. One world = one container + one volume."""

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

    client = get_client()
    try:
        container = find_container(client, world) or create_container(client, world)
        container.start()
    except APIError as e:
        raise ServerError(f"docker couldn't start the server: {e.explanation}") from e


def stop(world):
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
    """The last 300 lines, then new ones as they happen. None if it never started."""
    # no timeout, because a server with nobody on can go a long time without logging
    client = get_client(timeout=None)
    try:
        container = find_container(client, world)
        if container is None:
            return None
        return container.logs(stream=True, follow=True, tail=300, timestamps=True)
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

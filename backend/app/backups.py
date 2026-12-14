"""Backups of the world folder. Each one is a .tar.gz on this computer, outside the world's volume."""

import gzip
import shutil
import tarfile
import threading
import time
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app import servers
from app.config import settings

KEEP = 10
STOPPED = ("offline", "crashed")
TIME_FORMAT = "%Y%m%d-%H%M%S-%f"


class Conflict(Exception):
    """Can't do that right now, but nothing is broken."""


_busy = set()
_busy_lock = threading.Lock()


@contextmanager
def only_job(world):
    """One job per world at a time, so nobody can start a world halfway through a restore."""
    world_id = world.id  # saved now, because after a delete you can't read it anymore
    with _busy_lock:
        if world_id in _busy:
            raise Conflict("that world is busy with something else, try again in a bit")
        _busy.add(world_id)
    try:
        yield
    finally:
        with _busy_lock:
            _busy.discard(world_id)


def folder(world):
    return Path(settings.backup_dir) / str(world.id)


def list_backups(world):
    """Newest first. The file name has the time and the reason, so there's no table for this."""
    found = []
    for path in folder(world).glob("*.tar.gz"):
        made, _, kind = path.name.removesuffix(".tar.gz").rpartition("_")
        found.append(
            {
                "name": path.name,
                "kind": kind,
                "created_at": datetime.strptime(made, TIME_FORMAT).replace(tzinfo=timezone.utc),
                "size_bytes": path.stat().st_size,
            }
        )
    return sorted(found, key=lambda b: b["name"], reverse=True)


def check_archive(path):
    """Reads the whole file, so a cut off or damaged backup gets caught here."""
    try:
        with gzip.open(path) as f:
            while f.read(1024 * 1024):
                pass  # gzip compares a checksum when it gets to the end
        with tarfile.open(path) as tar:
            members = tar.getmembers()
    except (OSError, EOFError, tarfile.TarError, zlib.error) as e:
        raise servers.ServerError("that backup is damaged") from e

    # only normal files inside the world folder, so unpacking can't write anywhere else
    for m in members:
        parts = m.name.split("/")
        if parts[0] != "world" or ".." in parts or not (m.isfile() or m.isdir()):
            raise servers.ServerError("that backup has files in it that don't belong")
    if "world/level.dat" not in [m.name for m in members]:
        raise servers.ServerError("that backup doesn't have a world in it")


def save_archive(world, kind):
    folder(world).mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(timezone.utc):{TIME_FORMAT}}_{kind}.tar.gz"
    path = folder(world) / name
    # it only gets its real name once it's finished and checked, so a half written
    # file never shows up in the list
    unfinished = path.with_name(name + ".part")
    try:
        # minecraft already compresses most of its files, so trying harder is just slower
        with gzip.open(unfinished, "wb", compresslevel=1) as f:
            for chunk in servers.read_world_files(world):
                f.write(chunk)
        check_archive(unfinished)
        unfinished.rename(path)
    except OSError as e:
        raise servers.ServerError("couldn't write the backup, is the disk full?") from e
    finally:
        unfinished.unlink(missing_ok=True)
    return name


def remove_old(world):
    for backup in list_backups(world)[KEEP:]:
        (folder(world) / backup["name"]).unlink()


def turn_saving_on(world):
    # really important, with saving off a crash loses everything since the last save
    for _ in range(3):
        try:
            servers.run_command(world, "save-on")
            return
        except servers.ServerError:
            if servers.get_status(world) in STOPPED:
                return  # it stopped, and saving is always on after a start
            time.sleep(1)
    raise servers.ServerError("couldn't turn autosave back on, restart the world to fix it")


def backup(world, kind="manual"):
    status = servers.get_status(world)
    if status in STOPPED:
        name = save_archive(world, kind)
    elif status == "online":
        # minecraft writes to these files all the time, so stop that while they get copied
        try:
            servers.run_command(world, "save-off")
            servers.run_command(world, "save-all flush")
            name = save_archive(world, kind)
        finally:
            turn_saving_on(world)
    else:
        raise Conflict("wait until the world is online, or stop it first")
    remove_old(world)
    return name


def stop(world):
    """Stops the world and backs it up, if it was running."""
    was_running = servers.get_status(world) not in STOPPED
    servers.stop(world)
    if not was_running:
        return
    try:
        backup(world, "stop")
    except servers.NoWorldFiles:
        pass  # stopped before minecraft made the world
    except servers.ServerError as e:
        raise servers.ServerError(f"the world stopped fine, but the backup failed: {e}") from e


def restore(world, name):
    if servers.get_status(world) not in STOPPED:
        raise Conflict("stop the world before restoring a backup")
    path = folder(world) / name
    check_archive(path)
    # so you can go back if you picked the wrong one
    try:
        save_archive(world, "before-restore")
    except servers.NoWorldFiles:
        pass
    with open(path, "rb") as f:
        servers.replace_world_files(world, f)
    # last, because the one being restored could be the oldest
    remove_old(world)


def delete_all(world):
    if folder(world).exists():
        shutil.rmtree(folder(world))

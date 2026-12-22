"""Every so often, write down how busy each running world is, and stop the ones nobody is on."""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import backups, servers
from app.config import settings
from app.db import Sample, World, engine

KEEP = timedelta(hours=1)

# uvicorn already prints this one, so messages show up next to the requests
log = logging.getLogger("uvicorn.error")


class EmptyTimer:
    """Remembers since when each world has had nobody on.

    The time always gets passed in, so the tests can use a fake clock
    and don't have to wait 15 real minutes.
    """

    def __init__(self):
        self.empty_since = {}

    def check(self, world_id, status, players, now):
        """True once the world has been online with nobody on for long enough."""
        if status != "online" or players != []:
            # still starting, somebody's on, or we couldn't ask (players is None).
            # none of those mean empty, so the count starts over
            self.empty_since.pop(world_id, None)
            return False
        since = self.empty_since.setdefault(world_id, now)
        minutes = settings.auto_stop_minutes
        return minutes > 0 and now - since >= minutes * 60

    def stops_in(self, world_id, now):
        """Seconds until it stops by itself, or None if it isn't counting down."""
        since = self.empty_since.get(world_id)
        if since is None or settings.auto_stop_minutes <= 0:
            return None
        return max(0, round(since + settings.auto_stop_minutes * 60 - now))

    def forget(self, world_id):
        self.empty_since.pop(world_id, None)


timer = EmptyTimer()


def stop_if_still_empty(world):
    try:
        with backups.only_job(world):
            # ask one last time, somebody could have joined a few seconds ago
            if servers.get_players(world) != []:
                return
            backups.stop(world)  # this one also makes a backup
            timer.forget(world.id)
            log.info("stopped %s, nobody was on for %s minutes", world.name, settings.auto_stop_minutes)
    except backups.Conflict:
        pass  # someone is starting, stopping or restoring it right now, try next time


def check_world(db, world, now):
    status = servers.get_status(world)
    if status in backups.STOPPED:
        timer.forget(world.id)
        servers.close_tunnel(world)  # if it crashed while it was shared
        return

    usage = servers.get_usage(world)
    # rcon only works once it's fully up, so don't even ask before that
    players = servers.get_players(world) if status == "online" else None
    if usage:
        cpu_percent, memory_mb = usage
        db.add(
            Sample(
                world_id=world.id,
                taken_at=datetime.now(timezone.utc),
                cpu_percent=cpu_percent,
                memory_mb=memory_mb,
                players=None if players is None else len(players),
            )
        )
        # saved now, because stopping takes a while and sqlite only lets one thing write at a time
        db.commit()

    if timer.check(world.id, status, players, now):
        stop_if_still_empty(world)


def check_all(now):
    with Session(engine) as db:
        for world in db.scalars(select(World)).all():
            try:
                check_world(db, world, now)
            except servers.ServerError as e:
                log.warning("couldn't check %s: %s", world.name, e)
        db.execute(delete(Sample).where(Sample.taken_at < datetime.now(timezone.utc) - KEEP))
        db.commit()


async def watch_worlds():
    """Runs for as long as the api does."""
    while True:
        try:
            # docker calls block, so they go in a thread and the site stays fast.
            # monotonic is a clock that never jumps, even if the computer's time changes
            await asyncio.to_thread(check_all, time.monotonic())
        except Exception:
            log.exception("checking the worlds failed, trying again next time")
        await asyncio.sleep(settings.sample_seconds)

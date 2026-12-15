import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.websockets import WebSocketState

from app import backups, health, live, servers
from app.config import settings
from app.db import Base, Sample, World, engine, get_db
from app.schemas import BackupOut, Command, CommandOut, HealthOut, SampleOut, WorldCreate, WorldOut


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    watcher = asyncio.create_task(health.watch_worlds())
    yield
    watcher.cancel()


app = FastAPI(title="craft servers", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def block_other_sites(request: Request, call_next):
    # there's no login yet, so don't let some random website the browser has open
    # send requests here. the browser sets this header and pages can't fake it
    if request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "cross site requests aren't allowed"}, status_code=403)
    return await call_next(request)


@app.exception_handler(servers.ServerError)
def docker_problem(request: Request, exc: servers.ServerError):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(backups.Conflict)
def not_right_now(request: Request, exc: backups.Conflict):
    return JSONResponse({"detail": str(exc)}, status_code=409)


def get_world(world_id: int, db: Session = Depends(get_db)):
    world = db.get(World, world_id)
    if world is None:
        raise HTTPException(404, "world not found")
    return world


def to_out(world):
    return WorldOut(
        id=world.id,
        name=world.name,
        version=world.version,
        mode=world.mode,
        difficulty=world.difficulty,
        memory_mb=world.memory_mb,
        address=f"localhost:{world.port}",
        status=servers.get_status(world),
    )


def next_free_port(db):
    used = set(db.scalars(select(World.port)))
    port = settings.first_port
    while port in used:
        port += 1
    return port


# these are normal "def" and not "async def" on purpose. docker calls are slow and
# fastapi runs normal functions in a thread, so one slow stop doesn't freeze the site


@app.get("/api/worlds", response_model=list[WorldOut])
def list_worlds(db: Session = Depends(get_db)):
    return [to_out(w) for w in db.scalars(select(World).order_by(World.id))]


@app.post("/api/worlds", response_model=WorldOut, status_code=201)
def create_world(data: WorldCreate, db: Session = Depends(get_db)):
    names = [n.lower() for n in db.scalars(select(World.name))]
    if data.name.lower() in names:
        raise HTTPException(409, "you already have a world with that name")
    if len(names) >= settings.max_worlds:
        raise HTTPException(409, f"you can only have {settings.max_worlds} worlds")

    world = World(**data.model_dump(), port=next_free_port(db))
    db.add(world)
    db.commit()
    return to_out(world)


@app.get("/api/worlds/{world_id}", response_model=WorldOut)
def read_world(world: World = Depends(get_world)):
    return to_out(world)


@app.post("/api/worlds/{world_id}/start", response_model=WorldOut)
def start_world(world: World = Depends(get_world)):
    with backups.only_job(world):
        servers.start(world)
    return to_out(world)


@app.post("/api/worlds/{world_id}/stop", response_model=WorldOut)
def stop_world(world: World = Depends(get_world)):
    with backups.only_job(world):
        backups.stop(world)
    return to_out(world)


@app.delete("/api/worlds/{world_id}", status_code=204)
def delete_world(world: World = Depends(get_world), db: Session = Depends(get_db)):
    # docker first. if that fails the world stays in the list so you can try again
    with backups.only_job(world):
        servers.delete(world)
        backups.delete_all(world)
        health.timer.forget(world.id)
        db.execute(delete(Sample).where(Sample.world_id == world.id))
        db.delete(world)
        db.commit()


@app.get("/api/worlds/{world_id}/backups", response_model=list[BackupOut])
def list_backups(world: World = Depends(get_world)):
    return backups.list_backups(world)


@app.post("/api/worlds/{world_id}/backups", response_model=list[BackupOut], status_code=201)
def make_backup(world: World = Depends(get_world)):
    with backups.only_job(world):
        backups.backup(world)
    return backups.list_backups(world)


@app.post("/api/worlds/{world_id}/backups/{name}/restore", response_model=list[BackupOut])
def restore_backup(name: str, world: World = Depends(get_world)):
    # only names from the list, so nobody can send a path to some other file
    if name not in [b["name"] for b in backups.list_backups(world)]:
        raise HTTPException(404, "backup not found")
    with backups.only_job(world):
        backups.restore(world, name)
    return backups.list_backups(world)


@app.get("/api/worlds/{world_id}/health", response_model=HealthOut)
def world_health(world: World = Depends(get_world), db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - health.KEEP
    samples = db.scalars(
        select(Sample).where(Sample.world_id == world.id, Sample.taken_at >= since).order_by(Sample.taken_at)
    )
    return HealthOut(
        auto_stop_minutes=settings.auto_stop_minutes,
        stops_in_seconds=health.timer.stops_in(world.id, time.monotonic()),
        # the same limit docker has, so the graph shows how close it is to running out
        memory_limit_mb=servers.memory_limit_mb(world),
        samples=[
            SampleOut(
                # sqlite forgets the time zone, and these were saved in utc
                taken_at=s.taken_at.replace(tzinfo=timezone.utc),
                cpu_percent=s.cpu_percent,
                memory_mb=s.memory_mb,
                players=s.players,
            )
            for s in samples
        ],
    )


@app.post("/api/worlds/{world_id}/command", response_model=CommandOut)
def send_command(data: Command, world: World = Depends(get_world)):
    # in the game you type /time set day, the console wants it without the slash
    return CommandOut(output=servers.run_command(world, data.command.removeprefix("/")))


@app.websocket("/api/worlds/{world_id}/live")
async def live_world(ws: WebSocket, world_id: int, db: Session = Depends(get_db)):
    if not live.from_our_site(ws):
        await ws.close()  # closing before accept sends back a plain 403
        return
    world = db.get(World, world_id)
    db.close()  # this can stay open for hours, so don't hold on to the database
    await ws.accept()
    if world is None:
        await ws.close(4404, "world not found")
        return
    try:
        await live.stream_world(ws, world)
        if ws.client_state is WebSocketState.CONNECTED:
            await ws.close()  # the server stopped, the page is still there
    except servers.ServerError as e:
        await ws.close(1011, str(e)[:100])
    except WebSocketDisconnect:
        pass  # they closed the page

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.websockets import WebSocketState

from app import live, servers
from app.config import settings
from app.db import Base, World, engine, get_db
from app.schemas import Command, CommandOut, WorldCreate, WorldOut


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    yield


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
    servers.start(world)
    return to_out(world)


@app.post("/api/worlds/{world_id}/stop", response_model=WorldOut)
def stop_world(world: World = Depends(get_world)):
    servers.stop(world)
    return to_out(world)


@app.delete("/api/worlds/{world_id}", status_code=204)
def delete_world(world: World = Depends(get_world), db: Session = Depends(get_db)):
    # docker first. if that fails the world stays in the list so you can try again
    servers.delete(world)
    db.delete(world)
    db.commit()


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

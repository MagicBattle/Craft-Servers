"""Sends one world's log and player list to the browser over a websocket."""

import asyncio
import threading
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect

from app import logs, servers


def from_our_site(ws: WebSocket):
    # browsers let any website open a websocket to localhost, and the check in main.py
    # only runs for normal requests. the browser always sends where the page came from
    # in Origin, so that has to be the same host and port as the one it's connecting to
    origin = ws.headers.get("origin", "")
    return urlsplit(origin).netloc == ws.headers.get("host")


async def stream_world(ws: WebSocket, world):
    stream = await asyncio.to_thread(servers.open_logs, world)
    if stream is None:
        return  # never been started, so there's no log

    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    players_changed = asyncio.Event()
    players_changed.set()  # so it asks once at the start

    def read_logs():
        # waiting on docker blocks, so it gets its own thread and passes lines back.
        # None at the end means the server stopped
        try:
            for line in servers.split_lines(stream):
                loop.call_soon_threadsafe(queue.put_nowait, line)
        except Exception:
            pass  # closing the stream while it's waiting makes it raise
        try:
            loop.call_soon_threadsafe(queue.put_nowait, None)
        except RuntimeError:
            pass  # the whole api is shutting down

    async def send_lines():
        while True:
            # wait for one line, then grab whatever else is there so the old lines
            # go out as one message and not hundreds
            waiting = [await queue.get()]
            while not queue.empty():
                waiting.append(queue.get_nowait())

            events = [e for e in (logs.parse_line(line) for line in waiting if line) if e]
            if events:
                await ws.send_json({"lines": events})
            if any(
                e["type"] in ("join", "leave") or e["text"].startswith("RCON running") for e in events
            ):
                players_changed.set()
            if None in waiting:
                return

    async def send_players():
        # ask the server who's on and don't count joins and leaves ourselves,
        # because the part of the log we have might start after somebody joined
        while True:
            await players_changed.wait()
            players_changed.clear()
            await ws.send_json({"players": await asyncio.to_thread(servers.get_players, world)})

    async def wait_for_disconnect():
        while True:
            await ws.receive_text()  # the page never sends anything, this raises when it leaves

    threading.Thread(target=read_logs, daemon=True).start()
    lines = asyncio.create_task(send_lines())
    players = asyncio.create_task(send_players())
    gone = asyncio.create_task(wait_for_disconnect())
    try:
        await asyncio.wait([lines, gone], return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (lines, players, gone):
            task.cancel()
        # its own thread, because an await here can get cancelled too (like when the api
        # shuts down) and then the log would never be closed
        threading.Thread(target=servers.close_logs, args=(stream,), daemon=True).start()
        await asyncio.wait([lines, players, gone])

    for task in (lines, players, gone):
        error = None if task.cancelled() else task.exception()
        if error and not isinstance(error, WebSocketDisconnect):
            raise error

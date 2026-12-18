"""Jack's UI backend: local WebSocket server between ui/ and the Antigravity brain."""

import asyncio
import contextlib
import json
import mimetypes
import secrets
import socket
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import asdict
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any, Protocol

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from .brain import BrainDied, Done, Event, LimitHit, Partial, Text, ToolCall
from .config import ROOT
from .confirm import CONFIRM_TIMEOUT, Confirm
from .history import Chat, History
from .launch import open_app_window
from .limits import LimitTracker
from .local import OllamaBrain, handover
from .voice import StreamedReply

UI_DIST = ROOT / "ui" / "dist"
DEFAULT_PORT = 8775
VITE_DEV = ["http://localhost:5174", "http://127.0.0.1:5174", "http://localhost:5173", "http://127.0.0.1:5173"]
MAX_MESSAGE = 64 * 1024


class BrainLike(Protocol):
    def ask(self, text: str) -> AsyncIterator[Event]: ...


OpenBrain = Callable[[Confirm, str | None, bool], AbstractAsyncContextManager[BrainLike]]
OpenFallback = Callable[[], AbstractAsyncContextManager[BrainLike]]


def ui_origins(port: int) -> list[str]:
    return [f"http://127.0.0.1:{port}", f"http://localhost:{port}", *VITE_DEV]


def tool_label(name: str) -> str:
    return (
        name.removeprefix("mcp__cua-driver__")
        .removeprefix("mcp_cua-driver_")
        .removeprefix("cua-driver:")
    )


class Session:
    def __init__(
        self,
        open_brain: OpenBrain,
        speaker=None,
        ears=None,
        confirm_timeout: float = CONFIRM_TIMEOUT,
        open_fallback: OpenFallback | None = None,
        now: Callable[[], datetime] = datetime.now,
        history: History | None = None,
    ):
        self._open_brain = open_brain
        self._open_fallback = open_fallback
        self._now = now
        self._speaker = speaker
        self._ears = ears
        self._confirm_timeout = confirm_timeout
        self._clients: set[ServerConnection] = set()
        self._turn = asyncio.Lock()
        self._pending: dict[str, asyncio.Future[bool]] = {}
        self._tasks: set[asyncio.Task] = set()
        self._stack: AsyncExitStack | None = None
        self._brain: BrainLike | None = None
        self._fallback: BrainLike | None = None
        self._tracker = LimitTracker()
        self._ready = False
        self._history = history
        self._chat: Chat | None = None
        self._session: str | None = None
        self._recording = False

    async def start(self, resume: bool = False) -> None:
        self._stack = AsyncExitStack()
        try:
            self._brain = await self._stack.enter_async_context(self._open_brain(self.confirm, self._session, resume))
            if self._open_fallback:
                self._fallback = await self._stack.enter_async_context(self._open_fallback())
        except BaseException:
            await self._close_brain()
            raise
        self._ready = True

    async def boot(self, speaker, ears) -> None:
        self._speaker, self._ears = speaker, ears
        try:
            await self.start()
        finally:
            self._ready = True
            await self.broadcast(self.hello())

    def hello(self) -> dict[str, Any]:
        return {
            "type": "hello",
            "voice": self._speaker is not None,
            "mic": self._ears is not None,
            "busy": self._turn.locked(),
            "starting": not self._ready,
        }

    async def _refuse_if_not_ready(self) -> bool:
        if self._ready:
            return False
        await self._refuse("Still warming up. Give me a few seconds.")
        return True

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        for fut in self._pending.values():
            if not fut.done():
                fut.set_result(False)
        await self._close_brain()

    async def _close_brain(self) -> None:
        if self._stack:
            stack, self._stack, self._brain, self._fallback = self._stack, None, None, None
            with contextlib.suppress(Exception):
                await stack.aclose()

    async def _restart_brain(self, resume: bool = False) -> None:
        await self._close_brain()
        if not resume:
            self._session = None
            if self._chat:
                self._chat.session = None
        try:
            await self.start(resume)
        except Exception as e:
            print(f"Brain restart failed: {e}", file=sys.stderr)

    async def _refuse(self, message: str) -> None:
        await self.broadcast({"type": "error", "message": message}, record=False)

    async def broadcast(self, msg: dict[str, Any], record: bool = True) -> None:
        if record and self._recording:
            self._record(msg)
        data = json.dumps(msg)
        for conn in list(self._clients):
            with contextlib.suppress(ConnectionClosed):
                await conn.send(data)

    def _record(self, msg: dict[str, Any]) -> None:
        if self._history is None:
            return
        if self._chat is None:
            if msg.get("type") != "user":
                return
            self._chat = self._history.new()
        sid = getattr(self._brain, "session_id", None)
        if sid:
            self._session = sid
            self._chat.session = sid
        try:
            self._history.record(self._chat, msg)
        except OSError as e:
            print(f"Couldn't save the chat: {e}", file=sys.stderr)

    async def confirm(self, action: str) -> bool:
        if not self._clients:
            return False
        qid = secrets.token_hex(8)
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending[qid] = fut
        allow = False
        try:
            await self.broadcast({"type": "confirm", "id": qid, "action": action})
            allow = await asyncio.wait_for(fut, self._confirm_timeout)
        except asyncio.TimeoutError:
            allow = False
        finally:
            self._pending.pop(qid, None)
            await self.broadcast({"type": "confirm_end", "id": qid, "allow": allow})
        return allow

    def answer(self, qid: str, allow: Any) -> None:
        fut = self._pending.get(qid)
        if fut and not fut.done():
            fut.set_result(allow is True)

    async def ask(self, text: str, spoken: bool = False) -> None:
        if await self._refuse_if_not_ready():
            return
        if self._turn.locked():
            await self._refuse("Still working on the last request. Give me a second.")
            return
        async with self._turn:
            await self._run_turn(text, spoken)

    async def _stream_fallback(self, prompt: str) -> None:
        if self._fallback is None:
            return
        reply = StreamedReply(self._speaker)
        try:
            async for event in self._fallback.ask(prompt):
                if isinstance(event, Partial):
                    reply.feed(event.text)
                elif isinstance(event, Text):
                    await self.broadcast({"type": "text", "text": event.text})
                    reply.finish(event.text)
                elif isinstance(event, ToolCall):
                    await self.broadcast({"type": "tool", "name": tool_label(event.name)})
                elif isinstance(event, Done):
                    await self.broadcast({
                        "type": "done",
                        "seconds": round(event.seconds, 1),
                        "error": event.error,
                        "usage": asdict(event.usage),
                    })
        except BrainDied as e:
            print(e, file=sys.stderr)
            await self.broadcast({"type": "error", "message": str(e)})

    async def _run_turn(self, text: str, spoken: bool, cut_speech: bool = True) -> None:
        self._recording = True
        try:
            await self._turn_body(text, spoken, cut_speech)
        finally:
            self._recording = False

    async def _turn_body(self, text: str, spoken: bool, cut_speech: bool = True) -> None:
        if self._speaker and cut_speech:
            self._speaker.stop()
        await self.broadcast({"type": "user", "text": text, "spoken": spoken})
        await self.broadcast({"type": "state", "state": "thinking"})
        hit: LimitHit | None = None
        acted = False
        try:
            if self._brain is None:
                await self._restart_brain()
                if self._brain is None:
                    raise BrainDied("brain did not start")
            now = self._now()
            self._tracker.check_reset(now)
            if self._tracker.limited(now) and self._fallback is not None:
                await self._stream_fallback(text)
                return

            reply = StreamedReply(self._speaker)
            async for event in self._brain.ask(text):
                if isinstance(event, Partial):
                    reply.feed(event.text)
                elif isinstance(event, LimitHit):
                    hit = event
                    self._tracker.hit(event.limit, now)
                    when = event.limit.resets_text()
                    if self._fallback is None:
                        msg = "Antigravity quota ran out" + (f", resets at {when}." if when else ".")
                        await self.broadcast({"type": "error", "message": msg})
                    else:
                        until = f" until {when}" if when else ""
                        notice = f"Antigravity quota spent{until}. Switching to local Ollama."
                        await self.broadcast({"type": "text", "text": notice})
                        if self._speaker:
                            self._speaker.say(notice)
                elif isinstance(event, Text):
                    await self.broadcast({"type": "text", "text": event.text})
                    reply.finish(event.text)
                elif isinstance(event, ToolCall):
                    acted = True
                    await self.broadcast({"type": "tool", "name": tool_label(event.name)})
                elif isinstance(event, Done):
                    if hit is not None and self._fallback is not None:
                        await self._stream_fallback(handover(text, acted))
                    else:
                        error = None if hit is not None else event.error
                        await self.broadcast({
                            "type": "done",
                            "seconds": round(event.seconds, 1),
                            "error": error,
                            "usage": asdict(event.usage),
                        })
        except BrainDied as e:
            print(e, file=sys.stderr)
            await self.broadcast({"type": "error", "message": "The brain crashed. Restarting it, try again in a moment."})
            await self._restart_brain()
        finally:
            await self.broadcast({"type": "state", "state": "ready"})

    async def reset(self) -> None:
        if await self._refuse_if_not_ready():
            return
        if self._turn.locked():
            await self._refuse("Still working on the last request. Give me a second.")
            return
        async with self._turn:
            if self._speaker:
                self._speaker.stop()
            await self.broadcast({"type": "state", "state": "thinking"})
            self._chat = None
            await self._restart_brain()
            await self.broadcast({"type": "reset"})
            await self.broadcast({"type": "state", "state": "ready"})

    def history_msg(self) -> dict[str, Any]:
        chats = self._history.list() if self._history else []
        return {"type": "history", "chats": chats, "current": self._chat.id if self._chat else None}

    def load_msg(self) -> dict[str, Any] | None:
        if self._chat is None:
            return None
        return {"type": "load", "id": self._chat.id, "messages": self._chat.messages}

    async def open_chat(self, chat_id: str) -> None:
        if await self._refuse_if_not_ready():
            return
        chat = self._history.load(chat_id) if self._history else None
        if chat is None:
            await self._refuse("That chat is gone.")
            return
        if self._turn.locked():
            await self._refuse("Still working on the last request. Give me a second.")
            return
        async with self._turn:
            if self._speaker:
                self._speaker.stop()
            await self.broadcast({"type": "state", "state": "thinking"})
            self._chat = chat
            if chat.session:
                self._session = chat.session
                await self._restart_brain(resume=True)
            else:
                await self._restart_brain()
            await self.broadcast(self.load_msg())
            await self.broadcast({"type": "state", "state": "ready"})

    async def delete_chat(self, conn: ServerConnection, chat_id: str) -> None:
        if self._history and self._history.delete(chat_id) and self._chat and self._chat.id == chat_id:
            self._chat = None
        with contextlib.suppress(ConnectionClosed):
            await conn.send(json.dumps(await asyncio.to_thread(self.history_msg)))

    async def wake(self, text: str = "") -> None:
        if not self._ready or self._turn.locked():
            return
        if not text:
            await self.listen()
            return
        async with self._turn:
            if self._speaker:
                self._speaker.stop()
                self._speaker.ack()
            await self._run_turn(text, spoken=True, cut_speech=False)

    async def listen(self) -> None:
        if await self._refuse_if_not_ready():
            return
        if not self._ears:
            await self._refuse("Mic is off. Set JACK_STT_MODEL in .env to turn it on.")
            return
        if self._turn.locked():
            await self._refuse("Still working on the last request. Give me a second.")
            return
        async with self._turn:
            if self._speaker:
                self._speaker.stop()
            await self.broadcast({"type": "state", "state": "listening"})
            try:
                text = await self._ears.hear(on_heard=self._speaker.ack if self._speaker else None)
            except Exception as e:
                await self.broadcast({"type": "error", "message": f"Mic error: {e}"})
                text = ""
            if not text:
                await self.broadcast({"type": "error", "message": "Heard nothing."})
                await self.broadcast({"type": "state", "state": "ready"})
                return
            await self._run_turn(text, spoken=True, cut_speech=False)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def handle(self, conn: ServerConnection) -> None:
        self._clients.add(conn)
        try:
            await conn.send(json.dumps(self.hello()))
            if load := self.load_msg():
                await conn.send(json.dumps(load))
            async for raw in conn:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                if kind == "ask" and isinstance(msg.get("text"), str) and msg["text"].strip():
                    self._spawn(self.ask(msg["text"].strip()))
                elif kind == "listen":
                    self._spawn(self.listen())
                elif kind == "wake" and isinstance(msg.get("text", ""), str):
                    self._spawn(self.wake(msg.get("text", "").strip()))
                elif kind == "reset":
                    self._spawn(self.reset())
                elif kind == "history":
                    await conn.send(json.dumps(await asyncio.to_thread(self.history_msg)))
                elif kind == "open" and isinstance(msg.get("id"), str):
                    self._spawn(self.open_chat(msg["id"]))
                elif kind == "delete" and isinstance(msg.get("id"), str):
                    self._spawn(self.delete_chat(conn, msg["id"]))
                elif kind == "confirm":
                    self.answer(str(msg.get("id")), msg.get("allow"))
        except ConnectionClosed:
            pass
        finally:
            self._clients.discard(conn)


def resolve_static(dist: Path, url_path: str) -> Path | None:
    rel = url_path.split("?", 1)[0].split("#", 1)[0].lstrip("/") or "index.html"
    root = dist.resolve()
    try:
        target = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if not target.is_relative_to(root) or not target.is_file():
        return None
    return target


def static_files(dist: Path):
    def process_request(conn: ServerConnection, request: Request) -> Response | None:
        if request.path.split("?", 1)[0] == "/ws":
            return None
        target = resolve_static(dist, request.path)
        if target is None:
            if not (dist / "index.html").exists():
                return conn.respond(HTTPStatus.NOT_FOUND, "UI not built. Run: cd ui && npm run build\n")
            return conn.respond(HTTPStatus.NOT_FOUND, "Not found\n")
        body = target.read_bytes()
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        headers = Headers([("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-cache")])
        return Response(HTTPStatus.OK, "OK", headers, body)

    return process_request


def serve_ui(session: Session, port: int, origins: list[str] | None = None, dist: Path = UI_DIST):
    return serve(
        session.handle,
        "127.0.0.1",
        port,
        origins=origins if origins is not None else ui_origins(port),
        process_request=static_files(dist),
        max_size=MAX_MESSAGE,
    )


def port_in_use(port: int) -> bool:
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.5):
        return True
    return False


async def main(
    quiet: bool, no_mic: bool, port: int | None = None, open_window: bool = False, listen: bool = False
) -> int:
    import os

    from .brain import Brain
    from .cli import open_ears, open_speaker
    from .config import ConfigError, load_settings

    try:
        settings = load_settings()
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1
    try:
        port = port or int(os.environ.get("JACK_UI_PORT", DEFAULT_PORT))
    except ValueError:
        print("Config error: JACK_UI_PORT must be a number", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{port}"

    if port_in_use(port):
        if open_window:
            print(f"Jack is already running on {url}: opening its window.")
            open_app_window(url)
            return 0
        print(f"Port {port} is already in use. Is Jack already running? (Set JACK_UI_PORT to change it.)", file=sys.stderr)
        return 1

    open_fallback = (
        (lambda: OllamaBrain(settings.ollama_model, settings.ollama_url))
        if settings.ollama_model
        else None
    )
    session = Session(
        lambda confirm, session_id, resume: Brain(settings, confirm, session_id, resume),
        open_fallback=open_fallback,
        history=History(),
    )
    speaker = None
    try:
        server: Server
        async with serve_ui(session, port) as server:
            print(f"Jack UI on {url}  (dev: cd ui && npm run dev, then http://localhost:5174)")
            print("Ctrl+C or close this window to quit.")
            if open_window:
                open_app_window(url)
            speaker = await open_speaker(settings, quiet)
            ears = await open_ears(settings, no_mic)
            try:
                await session.boot(speaker, ears)
                print("Jack is ready.")
                if listen:
                    request = os.environ.pop("JACK_WAKE_REQUEST", "").strip()
                    if speaker:
                        speaker.say("I'm up." if request else "I'm up. Go ahead.")
                        await speaker.wait_until_done()
                    if request or ears:
                        session._spawn(session.wake(request))
            except Exception as e:
                print(f"Brain failed to start: {e}", file=sys.stderr)
                await session.broadcast({"type": "error", "message": f"The brain failed to start: {e}"})
            await server.serve_forever()
    finally:
        await session.close()
        if speaker:
            with contextlib.suppress(Exception):
                await speaker.__aexit__(None, None, None)
    return 0

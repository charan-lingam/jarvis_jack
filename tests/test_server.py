import contextlib
import json

import pytest
from websockets.asyncio.client import connect

from jack.brain import Done, Text, ToolCall
from jack.history import History
from jack.limits import TokenUsage
from jack.server import Session, serve_ui


class _FakeBrain:
    def __init__(self, confirm):
        self._confirm = confirm
        self.session_id = "conv-server-1"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def ask(self, text: str):
        yield ToolCall("run_command")
        allowed = await self._confirm("run: echo test")
        yield Text("Allowed." if allowed else "Denied.")
        yield Done(seconds=0.5, error=None, usage=TokenUsage(input_tokens=100, output_tokens=10, total_tokens=110))


@pytest.mark.asyncio
async def test_server_streams_turn_confirm_and_usage(tmp_path):
    @contextlib.asynccontextmanager
    async def open_brain(confirm, session_id, resume):
        async with _FakeBrain(confirm) as b:
            yield b

    session = Session(open_brain, history=History(tmp_path))
    await session.start()
    async with serve_ui(session, 0, origins=["http://127.0.0.1"]) as server:
        port = server.sockets[0].getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}/ws", origin="http://127.0.0.1") as ws:
            hello = json.loads(await ws.recv())
            assert hello["type"] == "hello"

            await ws.send(json.dumps({"type": "ask", "text": "hello"}))
            seen = []
            while True:
                msg = json.loads(await ws.recv())
                seen.append(msg)
                if msg["type"] == "confirm":
                    await ws.send(json.dumps({"type": "confirm", "id": msg["id"], "allow": True}))
                if msg["type"] == "state" and msg["state"] == "ready":
                    break

            assert any(m["type"] == "text" and m["text"] == "Allowed." for m in seen)
            done = next(m for m in seen if m["type"] == "done")
            assert done["usage"]["total_tokens"] == 110
    await session.close()

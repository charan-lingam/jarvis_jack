"""Confirmation channel between the PreToolUse hook (run by agy) and the Jack process."""

import asyncio
import json
import socket
from typing import Awaitable, Callable

Confirm = Callable[[str], Awaitable[bool]]

PORT_ENV = "JACK_CONFIRM_PORT"
TOKEN_ENV = "JACK_CONFIRM_TOKEN"

HOOK_TIMEOUT = 600
ASK_TIMEOUT = HOOK_TIMEOUT - 30
CONFIRM_TIMEOUT = ASK_TIMEOUT - 30


async def start_confirm_server(confirm: Confirm, token: str) -> tuple[asyncio.Server, int]:
    lock = asyncio.Lock()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        allow = False
        try:
            req = json.loads(await reader.readline())
            if isinstance(req, dict) and req.get("token") == token:

                async def ask_in_turn() -> bool:
                    async with lock:
                        return await confirm(str(req.get("action", "")))

                allow = await asyncio.wait_for(ask_in_turn(), CONFIRM_TIMEOUT)
        except (ValueError, ConnectionError, asyncio.TimeoutError):
            pass
        finally:
            try:
                writer.write((json.dumps({"allow": allow}) + "\n").encode())
                await writer.drain()
            except ConnectionError:
                pass
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, port


def ask_jack(action: str, port: int, token: str, timeout: float = ASK_TIMEOUT) -> bool:
    """Called from the hook process. Any failure counts as no."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps({"token": token, "action": action}) + "\n").encode())
            data = b""
            while not data.endswith(b"\n"):
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
        return bool(json.loads(data).get("allow"))
    except (OSError, ValueError):
        return False

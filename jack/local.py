"""Fallback brain: a local Ollama model, used while Antigravity's quota is spent."""

import asyncio
import json
import time
import urllib.error
import urllib.request
from typing import AsyncIterator

from .brain import BrainDied, Done, Event, Text
from .limits import TokenUsage

SYSTEM = (
    "You are Jack, Charan's assistant, running on a small local model because "
    "Antigravity's quota is spent. You cannot run tools, open apps, or touch files: "
    "if a request needs that, say so in one sentence and tell him what to do himself. "
    "Answer briefly in plain spoken sentences, no markdown."
)


def handover(text: str, acted: bool) -> str:
    if not acted:
        return text
    return (
        "Antigravity was working on this request and stopped partway when its quota ran out. "
        "Explain briefly what you can answer from here without tools, or what Charan should finish himself.\n\n"
        + text
    )


class OllamaBrain:
    name = "Ollama"

    def __init__(self, model: str, url: str = "http://127.0.0.1:11434"):
        self.model = model
        self._url = url.rstrip("/")
        self._history: list[dict] = [{"role": "system", "content": SYSTEM}]

    async def __aenter__(self) -> "OllamaBrain":
        return self

    async def __aexit__(self, *exc) -> None:
        pass

    def _chat(self, messages: list[dict]) -> tuple[str, TokenUsage]:
        body = json.dumps({
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "5m",
            "options": {"num_gpu": 0, "num_ctx": 4096},
        }).encode()
        req = urllib.request.Request(f"{self._url}/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read())
        in_tok = int(data.get("prompt_eval_count") or 0)
        out_tok = int(data.get("eval_count") or 0)
        return data["message"]["content"], TokenUsage(
            input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok
        )

    async def ask(self, text: str) -> AsyncIterator[Event]:
        started = time.monotonic()
        messages = [*self._history, {"role": "user", "content": text}]
        try:
            raw_reply, usage = await asyncio.to_thread(self._chat, messages)
            reply = raw_reply.strip()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace").strip() or str(e)
            raise BrainDied(f"Local Ollama model failed ({self.model}): {detail}") from e
        except Exception as e:
            raise BrainDied(f"Local Ollama model failed ({self.model}): {e}. Is Ollama running?") from e
        turns = [*messages[1:], {"role": "assistant", "content": reply}][-20:]
        self._history = [messages[0], *turns]
        if reply:
            yield Text(reply)
        yield Done(seconds=time.monotonic() - started, error=None, usage=usage)

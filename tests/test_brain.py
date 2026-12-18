"""Brain.ask against a fake Antigravity stream-json process."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from jack.brain import Brain, Done, Partial, Text, ToolCall


class _Stdin:
    def __init__(self):
        self.sent: list[dict] = []

    def write(self, data: bytes) -> None:
        self.sent.append(json.loads(data))

    async def drain(self) -> None:
        pass


def _turn(text: str, cid: str = "conv-1", tool: str | None = None) -> list[dict]:
    events = [{"event": "init", "conversation_id": cid, "init": {"model": "gemini-4-hydrogen-low"}}]
    if tool:
        events.append({
            "event": "step_update",
            "step_update": {
                "conversation_id": cid,
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": tool,
                "tool_info": {"name": tool, "parameters": {"CommandLine": "echo hi"}},
            },
        })
    events += [
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": cid,
                "step_index": 2,
                "state": "ACTIVE",
                "step_type": "agent_response",
                "text_delta": text,
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": cid,
                "step_index": 2,
                "state": "DONE",
                "step_type": "agent_response",
                "text_delta": "\n",
            },
        },
        {
            "event": "result",
            "result": {
                "conversation_id": cid,
                "status": "SUCCESS",
                "response": text + "\n",
                "duration_seconds": 1.2,
                "num_turns": 1,
                "usage": {
                    "input_tokens": 1440,
                    "output_tokens": 20,
                    "thinking_tokens": 0,
                    "cache_read_tokens": 1100,
                    "total_tokens": 1460,
                },
            },
        },
    ]
    return events


def _brain(events: list[dict]) -> Brain:
    brain = Brain(settings=None, confirm=None)
    stdout = asyncio.StreamReader()
    stdout.feed_data(b"".join(json.dumps(e).encode() + b"\n" for e in events))
    stdout.feed_eof()
    brain._proc = SimpleNamespace(stdin=_Stdin(), stdout=stdout)
    return brain


@pytest.mark.asyncio
async def test_streams_partials_tools_text_and_usage():
    brain = _brain(_turn("Done.", cid="c-42", tool="run_command"))
    events = [e async for e in brain.ask("do thing")]
    assert Partial("Done.") in events
    assert ToolCall("run_command") in events
    assert Text("Done.") in events
    done = events[-1]
    assert isinstance(done, Done)
    assert done.usage.total_tokens == 1460
    assert brain.session_id == "c-42"


@pytest.mark.asyncio
async def test_a_turn_left_early_does_not_leak_into_the_next():
    brain = _brain(_turn("first reply") + _turn("second reply"))

    async for event in brain.ask("one"):
        if isinstance(event, Text):
            assert event == Text("first reply")
            break

    events = [e async for e in brain.ask("two")]
    texts = [e for e in events if isinstance(e, Text)]
    assert texts == [Text("second reply")]
    assert isinstance(events[-1], Done)

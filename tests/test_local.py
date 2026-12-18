import json

import pytest

from jack.brain import Done, Text
from jack.local import OllamaBrain, handover


def test_handover_explains_when_acted():
    assert "quota ran out" in handover("do x", True).lower()
    assert handover("do x", False) == "do x"


@pytest.mark.asyncio
async def test_ollama_brain_parses_reply(monkeypatch):
    brain = OllamaBrain("llama3.2:3b")

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self):
            return json.dumps({"message": {"content": "Hi there."}, "prompt_eval_count": 25, "eval_count": 5}).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=600: _Resp())
    events = [e async for e in brain.ask("hi")]
    assert events[0] == Text("Hi there.")
    assert isinstance(events[1], Done)
    assert events[1].usage.total_tokens == 30

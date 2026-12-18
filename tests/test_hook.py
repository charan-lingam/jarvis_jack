"""Antigravity PreToolUse hook tests."""

import asyncio
import json
import os
import subprocess
import sys

import pytest

from jack.config import ROOT
from jack.confirm import PORT_ENV, TOKEN_ENV, start_confirm_server
from jack.hook import evaluate


def _event(name: str, args: dict) -> dict:
    return {"hookEventName": "PreToolUse", "toolCall": {"id": "call_1", "name": name, "args": args}}


def test_allow_and_deny_need_no_jack():
    assert evaluate(_event("view_file", {"Path": "D:/AI_OS/README.md"}), {})["decision"] == "allow"
    assert evaluate(_event("call_mcp_tool", {"ServerName": "omniroute", "ToolName": "x", "Arguments": {}}), {})["decision"] == "deny"


def test_ask_without_jack_is_deny():
    assert evaluate(_event("run_command", {"CommandLine": "rm x"}), {})["decision"] == "deny"


async def _run_hook(event: dict, env: dict) -> dict:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "jack.hook",
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": str(ROOT), **env},
    )
    out, _ = await proc.communicate(json.dumps(event).encode())
    assert proc.returncode == 0
    return json.loads(out)


@pytest.mark.asyncio
@pytest.mark.parametrize("answer, expected", [(True, "allow"), (False, "deny")])
async def test_hook_process_asks_jack(answer, expected):
    asked = []

    async def confirm(action):
        asked.append(action)
        return answer

    server, port = await start_confirm_server(confirm, "secret")
    try:
        out = await _run_hook(
            _event("run_command", {"CommandLine": "rm x"}),
            {PORT_ENV: str(port), TOKEN_ENV: "secret"},
        )
    finally:
        server.close()
    assert out["decision"] == expected
    assert asked == ["run: rm x"]


@pytest.mark.asyncio
async def test_wrong_token_is_refused_without_asking():
    asked = []

    async def confirm(action):
        asked.append(action)
        return True

    server, port = await start_confirm_server(confirm, "secret")
    try:
        out = await _run_hook(
            _event("run_command", {"CommandLine": "rm x"}),
            {PORT_ENV: str(port), TOKEN_ENV: "wrong"},
        )
    finally:
        server.close()
    assert out["decision"] == "deny" and asked == []


def test_hook_fails_closed_on_bad_input():
    proc = subprocess.run(
        [sys.executable, "-m", "jack.hook"], input=b"not json", capture_output=True, cwd=ROOT, timeout=30
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["decision"] == "deny"

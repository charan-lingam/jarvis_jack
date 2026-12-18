"""The brain: one long-running Antigravity CLI (`agy`) process in stream-json mode.

Jack configures a lean custom agent (`excludeDefaultComponents: true` + minimal tools)
and a PreToolUse hook (`jack/hook.py`) inside `.agents/` so:
1. Per-step input tokens stay minimal (~1.4k instead of ~13k+).
2. Global interactive rules don't stall Jack.
3. Sensitive/destructive steps still route through `jack/permissions.py` + `jack/confirm.py`.
"""

import asyncio
import json
import os
import secrets
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import AsyncIterator

from .config import ROOT, Settings
from .confirm import HOOK_TIMEOUT, PORT_ENV, TOKEN_ENV, Confirm, start_confirm_server
from .limits import TokenUsage, UsageLimit, usage_limit
from .projects import load_projects, render_registry

AGENT_TOOLS = [
    "run_command",
    "command_status",
    "send_command_input",
    "read_file",
    "write_file",
    "edit_file",
    "list_dir",
    "find_by_name",
    "grep_search",
    "search_web",
    "read_url_content",
]

SYSTEM_PROMPT = """\
You are Jack, Charan's Windows 11 assistant. Today is {today}. Default project root: {workdir}.

Style
- Direct, sharp, reliable, zero fluff. Act immediately when asked; never ask confirmation before starting work (the hook handles sensitive approvals).
- Spoken TTS output: reply in 1-3 plain sentences. No markdown, no bullet lists, no code blocks, no raw paths or URLs unless asked.
- Understand English and Telugu words (in Latin script); reply in concise English. If speech-to-text is ambiguous in a consequential way, ask one short question.

Token efficiency & tool order (cheapest first)
1. Shell / API / Web: `run_command` (PowerShell, filter noisy output e.g. `Select-Object -First 40`, `git status -s`), `search_web`, `read_url_content`.
   - Open apps/files/URLs with `& "{python}" -m jack.launch <target> [args...]` (do NOT use `Start-Process`; `run_command` kills child processes when it exits).
2. Files: `grep_search`, `find_by_name`, `list_dir`, `read_file` with targeted `StartLine`/`EndLine`, `edit_file`, `write_file`. Never dump large files.
3. Desktop (`cua-driver`): last resort for native Windows apps or OS dialogs via `cua-driver` (pass `"session": "jack-1"` if using MCP, or run `cua-driver` commands via `run_command`).
- Never open messaging, email, banking, or UPI apps unless explicitly asked.

Projects
{registry}
"""


@dataclass
class Text:
    text: str


@dataclass
class Partial:
    """Streaming text chunk for early TTS synthesis."""

    text: str


@dataclass
class ToolCall:
    name: str


@dataclass
class Done:
    seconds: float
    error: str | None
    usage: TokenUsage = field(default_factory=TokenUsage)


@dataclass
class LimitHit:
    limit: UsageLimit


Event = Text | Partial | ToolCall | LimitHit | Done


class BrainDied(RuntimeError):
    pass


def system_prompt(settings: Settings) -> str:
    return SYSTEM_PROMPT.format(
        today=date.today().isoformat(),
        workdir=settings.workdir.as_posix(),
        python=Path(sys.executable).as_posix(),
        registry=render_registry(load_projects(settings.projects_file)),
    )


def write_agent_config(settings: Settings, root: Path = ROOT) -> None:
    """Write lean agent, PreToolUse hook, and optional cua-driver MCP config into `<root>/.agents/`."""
    agents_dir = root / ".agents" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)

    tools_yaml = "\n".join(f"  - {t}" for t in AGENT_TOOLS)
    agent_md = (
        "---\n"
        "name: jack\n"
        "description: Jack, Charan's fast low-token Windows assistant.\n"
        f"tools:\n{tools_yaml}\n"
        "excludeDefaultComponents: true\n"
        "mainAgent: true\n"
        "subagent: false\n"
        "---\n\n"
        f"{system_prompt(settings)}"
    )
    (agents_dir / "jack.md").write_text(agent_md, encoding="utf-8")

    hook_cmd = f'"{Path(sys.executable).as_posix()}" -m jack.hook'
    hooks_cfg = {
        "jack-permissions": {
            "PreToolUse": [
                {
                    "matcher": ".*",
                    "hooks": [{"type": "command", "command": hook_cmd, "timeout": HOOK_TIMEOUT}],
                }
            ]
        }
    }
    (root / ".agents" / "hooks.json").write_text(json.dumps(hooks_cfg, indent=2), encoding="utf-8")

    mcp_servers: dict = {}
    if settings.cua_driver_exe:
        args = ["mcp", *(["--cursor-theme", settings.cursor_theme] if settings.cursor_theme else [])]
        mcp_servers["cua-driver"] = {
            "command": settings.cua_driver_exe.as_posix(),
            "args": args,
            "env": {"CUA_DRIVER_RS_TELEMETRY_ENABLED": "0"},
        }
    (root / ".agents" / "mcp_config.json").write_text(
        json.dumps({"mcpServers": mcp_servers}, indent=2), encoding="utf-8"
    )


def build_command(settings: Settings, session_id: str | None = None, resume: bool = False) -> list[str]:
    write_agent_config(settings)
    cmd = [
        str(settings.agy_exe),
        "--agent", "jack",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--disable-slash-commands",
        "--dangerously-skip-permissions",
        "--no-server",
        "--add-dir", str(settings.workdir),
        "--add-dir", str(Path.home()),
        "-p=",
    ]
    if settings.model:
        cmd += ["--model", settings.model]
    if settings.effort:
        cmd += ["--effort", settings.effort]
    if session_id and resume:
        cmd += ["--conversation", session_id]
    return cmd


def _tool_display_name(su: dict) -> str:
    info = su.get("tool_info") or {}
    name = str(su.get("tool_name") or info.get("name") or "?")
    if name == "call_mcp_tool":
        params = info.get("parameters") or {}
        server = params.get("ServerName") or params.get("server_name") or "mcp"
        tool = params.get("ToolName") or params.get("tool_name") or "?"
        return f"{server}:{tool}"
    return name


class Brain:
    def __init__(self, settings: Settings, confirm: Confirm, session_id: str | None = None, resume: bool = False):
        self._settings = settings
        self._confirm = confirm
        self.session_id = session_id
        self._resume = resume
        self._proc: asyncio.subprocess.Process | None = None
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_task: asyncio.Task | None = None
        self._server: asyncio.Server | None = None
        self._mid_turn = False

    async def __aenter__(self) -> "Brain":
        token = secrets.token_hex(16)
        self._server, port = await start_confirm_server(self._confirm, token)

        env = dict(os.environ)
        env.update({PORT_ENV: str(port), TOKEN_ENV: token, "PYTHONPATH": str(ROOT)})

        try:
            self._proc = await asyncio.create_subprocess_exec(
                *build_command(self._settings, self.session_id, self._resume),
                cwd=ROOT,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=64 * 1024 * 1024,
            )
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        return self

    async def __aexit__(self, *exc) -> None:
        if self._proc and self._proc.returncode is None:
            if self._proc.stdin:
                self._proc.stdin.close()
            try:
                await asyncio.wait_for(self._proc.wait(), 5)
            except asyncio.TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        if self._stderr_task:
            self._stderr_task.cancel()
        if self._server:
            self._server.close()

    async def _drain_stderr(self) -> None:
        assert self._proc and self._proc.stderr
        async for line in self._proc.stderr:
            self._stderr.append(line.decode(errors="replace").rstrip())

    async def _read_event(self) -> dict | None:
        assert self._proc and self._proc.stdout
        line = await self._proc.stdout.readline()
        if not line:
            raise BrainDied(self._why_dead())
        try:
            event = json.loads(line)
        except ValueError:
            return None
        return event if isinstance(event, dict) else None

    async def _skip_unfinished_turn(self) -> None:
        while self._mid_turn:
            event = await self._read_event()
            if event and event.get("event") == "result":
                self._mid_turn = False

    async def ask(self, text: str) -> AsyncIterator[Event]:
        await self._skip_unfinished_turn()
        msg = {"event": "user", "message": {"content": text}}
        try:
            assert self._proc and self._proc.stdin
            self._proc.stdin.write((json.dumps(msg) + "\n").encode())
            await self._proc.stdin.drain()
        except (ConnectionError, BrokenPipeError) as e:
            raise BrainDied(self._why_dead()) from e

        self._mid_turn = True
        limited = False
        emitted_text = False
        step_bufs: dict[int, list[str]] = {}
        seen_tools: set[int] = set()

        while True:
            event = await self._read_event()
            if event is None:
                continue

            kind = event.get("event")
            if isinstance(event.get("conversation_id"), str) and event["conversation_id"]:
                self.session_id = event["conversation_id"]

            limit = usage_limit(event)
            if limit and not limited:
                limited = True
                yield LimitHit(limit)

            if kind == "step_update":
                su = event.get("step_update") or {}
                if isinstance(su.get("conversation_id"), str) and su["conversation_id"]:
                    self.session_id = su["conversation_id"]

                step_idx = int(su.get("step_index") or 0)
                step_type = su.get("step_type")
                state = su.get("state")

                if step_type == "agent_response" and not limit:
                    delta = su.get("text_delta")
                    if isinstance(delta, str) and delta:
                        step_bufs.setdefault(step_idx, []).append(delta)
                        if state == "ACTIVE":
                            yield Partial(delta)
                    if state == "DONE":
                        full = "".join(step_bufs.pop(step_idx, [])).strip()
                        if full:
                            emitted_text = True
                            yield Text(full)

                elif step_type == "tool" and state == "ACTIVE" and step_idx not in seen_tools:
                    seen_tools.add(step_idx)
                    yield ToolCall(_tool_display_name(su))

            elif kind == "result":
                res = event.get("result") or {}
                if isinstance(res.get("conversation_id"), str) and res["conversation_id"]:
                    self.session_id = res["conversation_id"]

                status = str(res.get("status") or "")
                error = res.get("error") or (f"Antigravity returned {status}" if status and status != "SUCCESS" else None)

                if not emitted_text and not error and not limit:
                    fallback = str(res.get("response") or "").strip()
                    if fallback:
                        yield Text(fallback)

                self._mid_turn = False
                yield Done(
                    seconds=float(res.get("duration_seconds") or 0),
                    error=error,
                    usage=TokenUsage.from_dict(res.get("usage")),
                )
                return

    def _why_dead(self) -> str:
        return "Antigravity CLI exited. Last output:\n" + "\n".join(self._stderr)

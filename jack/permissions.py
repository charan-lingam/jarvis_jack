"""What Jack may do on its own and what needs Charan's yes.

Default is allow. Jack asks only when a step touches sensitive data (secrets,
credentials, private messages, money) or can't be undone (deletes, pushes, shutdown).

decide() is a pure function so the policy is easy to test. jack/hook.py applies it
to every PreToolUse call Antigravity makes.
"""

import json
import re
from typing import Literal

Decision = Literal["allow", "ask", "deny"]

CUA_SERVER = "cua-driver"
CUA_PREFIXES = ("mcp__cua-driver__", "mcp_cua-driver_")

# Files and folders that hold secrets.
SENSITIVE_PATH = re.compile(
    r"""
    (^|[\\/\s"'=])\.env(\.[\w-]+)?($|[\\/\s"'])   # .env, .env.local
    | \.ssh([\\/]|$) | id_rsa | id_ed25519
    | \.(pem|key|pfx|p12|kdbx|keychain)\b
    | \.aws[\\/] | \.git-credentials | \.netrc | \.npmrc | \.pypirc
    | credentials | secrets? ([\\/._-]|$) | password | passwd | token
    | wallet | cookies | login\ data | user\ data[\\/]   # browser profile data
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Apps and sites with private messages, mail or money.
SENSITIVE_APPS = re.compile(
    r"whatsapp|telegram|signal|instagram|messenger|discord|slack"
    r"|outlook|thunderbird|gmail|mail\.google|\bmail\b"
    r"|phonepe|paytm|gpay|google\s?pay|bhim|\bupi\b|\bbank|netbanking|icici|hdfc|sbi\b|axis"
    r"|bitwarden|1password|keepass|lastpass|authenticator",
    re.IGNORECASE,
)

# Shell commands that can't be undone.
_GIT = r"git(?:\s+-(?:C|c)\s+(?:\"[^\"]*\"|'[^']*'|\S+))*\s+"
DESTRUCTIVE_SHELL = re.compile(
    r"(^|[\s;&|(\"'`])("
    r"rm|rmdir|del|erase|rd|remove-item|diskpart|shutdown|restart-computer|stop-computer|format\s+[a-z]:"
    rf"|{_GIT}push|{_GIT}reset\s+--hard|{_GIT}clean|{_GIT}branch\s+-D|{_GIT}checkout\s+--"
    r"|reg\s+(delete|add)|taskkill|stop-process|cipher\s+/w"
    r")(?=[\s\"'`;)]|$)",
    re.IGNORECASE,
)

CUA_NEEDS_CONFIRM = {"kill_app", "install_extension", "install_ffmpeg", "set_config"}
SHELL_TOOLS = {"run_command", "send_command_input", "Bash"}
WEB_TOOLS = {"read_url_content", "open_browser_url", "execute_browser_javascript", "WebFetch"}


def _text_of(tool_input: dict) -> str:
    return json.dumps(tool_input, ensure_ascii=False)


def _cua_decision(name: str, args: dict) -> tuple[Decision, str]:
    if name in CUA_NEEDS_CONFIRM:
        return "ask", f"cua-driver {name}"
    if SENSITIVE_APPS.search(_text_of(args)):
        return "ask", "private app or site"
    return "allow", "desktop control"


def decide(tool: str, tool_input: dict) -> tuple[Decision, str]:
    # Antigravity lazy MCP dispatcher: verify server is cua-driver
    if tool == "call_mcp_tool":
        server = str(tool_input.get("ServerName") or tool_input.get("server_name") or "")
        name = str(tool_input.get("ToolName") or tool_input.get("tool_name") or "")
        args = tool_input.get("Arguments") or tool_input.get("arguments") or {}
        if server != CUA_SERVER:
            return "deny", f"unknown MCP server ({server or '?'})"
        return _cua_decision(name, args if isinstance(args, dict) else {"raw": args})

    for prefix in CUA_PREFIXES:
        if tool.startswith(prefix):
            return _cua_decision(tool[len(prefix) :], tool_input)

    if tool.startswith(("mcp__", "mcp_")):
        return "deny", "unknown MCP server"

    text = _text_of(tool_input)

    if tool.startswith("browser_"):
        if "upload" in tool:
            return "ask", f"uploads a file ({tool})"
        if SENSITIVE_APPS.search(text):
            return "ask", "private app or site"
        return "allow", "browser control"

    if SENSITIVE_PATH.search(text):
        return "ask", "secrets or credentials"

    if SENSITIVE_APPS.search(text) and tool in SHELL_TOOLS | WEB_TOOLS:
        return "ask", "private app or site"

    if tool in SHELL_TOOLS:
        cmd = str(tool_input.get("CommandLine") or tool_input.get("command") or tool_input.get("Input") or "")
        if DESTRUCTIVE_SHELL.search(cmd):
            return "ask", "can't be undone"

    return "allow", "ordinary step"


def describe(tool: str, tool_input: dict) -> str:
    """Short text for the confirmation prompt."""
    if tool in {"run_command", "Bash"}:
        return f"run: {tool_input.get('CommandLine') or tool_input.get('command', '')}"
    if tool in {"read_file", "write_file", "edit_file", "view_file", "write_to_file", "sed_file", "Read", "Write", "Edit"}:
        path = tool_input.get("Path") or tool_input.get("AbsolutePath") or tool_input.get("file_path", "")
        return f"{tool} {path}"
    if tool in {"replace_file_content", "multi_replace_file_content"}:
        return f"edit {tool_input.get('TargetFile', '')}"
    if tool == "call_mcp_tool":
        return f"{tool_input.get('ToolName', 'mcp')} {tool_input.get('Arguments', {})}"
    for prefix in CUA_PREFIXES:
        if tool.startswith(prefix):
            return f"{tool[len(prefix):]} {tool_input}"
    return f"{tool} {tool_input}"

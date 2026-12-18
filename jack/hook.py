"""Antigravity PreToolUse hook: `python -m jack.hook`.

Reads Antigravity's PreToolUse JSON on stdin (`toolCall: {name, args}`) and prints
`{"decision": "allow"|"deny", "reason": ...}` on stdout. Always exits 0 and fails
closed because Antigravity hooks fail open on non-zero exit or invalid JSON.
"""

import json
import os
import sys

from jack.confirm import PORT_ENV, TOKEN_ENV, ask_jack
from jack.permissions import decide, describe


def _extract_tool(event: dict) -> tuple[str, dict]:
    call = event.get("toolCall")
    if isinstance(call, dict):
        name = str(call.get("name") or "")
        args = call.get("args")
        return name, args if isinstance(args, dict) else {}
    name = str(event.get("tool_name") or "")
    args = event.get("tool_input")
    return name, args if isinstance(args, dict) else {}


def resolve(tool: str, tool_input: dict, env: dict) -> tuple[str, str]:
    """allow or deny, after asking Charan when the policy says ask."""
    decision, reason = decide(tool, tool_input)
    if decision == "ask":
        port, token = env.get(PORT_ENV), env.get(TOKEN_ENV)
        allowed = bool(port and token) and ask_jack(describe(tool, tool_input), int(port), token)
        decision, reason = ("allow", "Charan approved") if allowed else ("deny", "Charan said no")
    return decision, reason


def evaluate(event: dict, env: dict) -> dict:
    """Antigravity PreToolUse output format."""
    tool, tool_input = _extract_tool(event)
    decision, reason = resolve(tool, tool_input, env)
    return {"decision": decision, "reason": reason}


def deny(reason: str) -> dict:
    return {"decision": "deny", "reason": reason}


def main() -> None:
    try:
        event = json.loads(sys.stdin.buffer.read() or b"{}")
        out = evaluate(event if isinstance(event, dict) else {}, dict(os.environ))
    except Exception as e:
        out = deny(f"permission hook failed: {e}")
    print(json.dumps(out))


if __name__ == "__main__":
    main()

# Security & Permissions Model

Jarvis Jack runs with Antigravity's `--dangerously-skip-permissions` flag **solely** so interactive CLI prompts do not stall voice/UI sessions—every tool call is instead intercepted and enforced by Jack's own fail-closed `PreToolUse` hook ([jack/hook.py](../jack/hook.py)) and policy engine ([jack/permissions.py](../jack/permissions.py)).

---

## 1. Approval Architecture

```mermaid
sequenceDiagram
    participant Agy as "agy.exe"
    participant Hook as "jack.hook (PreToolUse)"
    participant Policy as "jack.permissions.decide()"
    participant TCP as "confirm.py (127.0.0.1:ephemeral)"
    participant User as "Terminal / UI Approval"

    Agy->>Hook: JSON on stdin: {"toolCall": {"name", "args"}}
    Hook->>Policy: decide(tool, args)
    alt "allow"
        Hook-->>Agy: {"decision": "allow", "reason": "..."}
    else "deny"
        Hook-->>Agy: {"decision": "deny", "reason": "..."}
    else "ask"
        Hook->>TCP: {"token": JACK_CONFIRM_TOKEN, "action": describe()}
        TCP->>TCP: Verify token & serialize via asyncio.Lock
        TCP->>User: Prompt ("Allow? [y/N]" or UI confirm card)
        User-->>TCP: true / false
        TCP-->>Hook: {"allow": true/false}
        Hook-->>Agy: {"decision": "allow"|"deny", "reason": "..."}
    end
```

### Fail-Closed Guarantees

- Antigravity treats non-zero hook exits or malformed JSON as fail-open. [jack/hook.py](../jack/hook.py) therefore wraps execution in `try/except`, **always exits `0`**, and returns `{"decision": "deny", "reason": "permission hook failed: ..."}` on any exception.
- Missing `JACK_CONFIRM_PORT` or `JACK_CONFIRM_TOKEN`, socket errors, invalid responses, timeouts, or disconnected UI clients all resolve to **deny** (`False`).
- Approval requests are serialized with an `asyncio.Lock` so concurrent tool calls never overwrite or confuse user prompts.

### Timeout Chain

| Layer | Constant | Timeout |
| --- | --- | --- |
| Antigravity hook runner | `HOOK_TIMEOUT` | `600s` |
| Hook TCP client | `ASK_TIMEOUT` | `570s` |
| Server confirmation wait | `CONFIRM_TIMEOUT` | `540s` |

Each inner timeout ends strictly before its outer layer so denials propagate cleanly before `agy` kills the hook process.

---

## 2. Permission Policy Matrix

`decide(tool, tool_input)` evaluates rules in order (first match wins):

| Rule / Category | Matched Patterns / Tools | Decision |
| --- | --- | --- |
| **Unknown MCP server** | `call_mcp_tool` where `ServerName != "cua-driver"`, or any `mcp__*` / `mcp_*` tool outside `cua-driver` | `deny` |
| **Sensitive `cua-driver` actions** | `kill_app`, `install_extension`, `install_ffmpeg`, `set_config` | `ask` |
| **Private apps via desktop/browser/shell/web** | `SENSITIVE_APPS`: `whatsapp`, `telegram`, `signal`, `instagram`, `messenger`, `discord`, `slack`, `outlook`, `thunderbird`, `gmail`, `mail.google`, `\bmail\b`, `phonepe`, `paytm`, `gpay`, `google pay`, `bhim`, `\bupi\b`, `\bbank`, `netbanking`, `icici`, `hdfc`, `sbi`, `axis`, `bitwarden`, `1password`, `keepass`, `lastpass`, `authenticator` | `ask` |
| **Browser file uploads** | `browser_*` containing `"upload"` | `ask` |
| **Secrets & credential paths** | `SENSITIVE_PATH`: `.env*`, `.ssh/`, `id_rsa`, `id_ed25519`, `.pem`/`.key`/`.pfx`/`.p12`/`.kdbx`/`.keychain`, `.aws/`, `.git-credentials`, `.netrc`, `.npmrc`, `.pypirc`, `credentials`, `secret(s)`, `password`, `passwd`, `token`, `wallet`, `cookies`, `login data`, `user data/` | `ask` |
| **Destructive shell commands** | `DESTRUCTIVE_SHELL`: `rm`, `rmdir`, `del`, `erase`, `rd`, `remove-item`, `diskpart`, `shutdown`, `restart-computer`, `stop-computer`, `format <drive>:`, `git push`, `git reset --hard`, `git clean`, `git branch -D`, `git checkout --`, `reg delete/add`, `taskkill`, `stop-process`, `cipher /w` | `ask` |
| **Ordinary steps** | Everything else (reads, edits, non-destructive shell commands, launching ordinary apps) | `allow` |

> **App launching remains guarded:** Because `run_command` passes the target name directly to `python -m jack.launch <target>`, asking Jack to open WhatsApp or Gmail still matches `SENSITIVE_APPS` and triggers user confirmation.

---

## 3. Local Network & Static File Security

- **Loopback-only binding:** Both the UI server (`jack.server`, default `127.0.0.1:8775`), the confirmation TCP server (`127.0.0.1:<ephemeral>`), and the wake-word single-instance lock (`127.0.0.1:8774`) bind exclusively to loopback.
- **WebSocket origin allowlist:** `ui_origins(port)` restricts connections to `http://127.0.0.1:<port>`, `http://localhost:<port>`, and Vite dev origins (`localhost`/`127.0.0.1` on ports `5173` and `5174`).
- **Message size cap:** Incoming WebSocket frames are capped at `64 KiB` (`MAX_MESSAGE`).
- **Path-traversal protection:** `resolve_static()` resolves candidate paths and verifies `target.is_relative_to(dist.resolve())` before serving any file.
- **Chat ID validation:** `History._path()` strictly matches `^[0-9a-f]{32}$`, preventing arbitrary file reads or deletes via WebSocket `open` or `delete` commands.
- **Confirmation authentication:** Every TCP approval request requires a matching per-session `secrets.token_hex(16)` token.

---

## 4. Data & Privacy Boundaries

- **Local speech processing:** Microphone audio, Silero VAD, Whisper transcription, and Piper TTS run entirely on local CPU. Audio is never uploaded to a speech API.
- **Prompt & tool context:** Text requests and tool outputs are processed by Antigravity CLI (`agy`) under your signed-in account. When quota fallback activates, chat text is sent only to your local Ollama instance (`http://127.0.0.1:11434`).
- **Secrets hygiene:** `.env`, `data/` (chat transcripts and `wake.log`), `models/`, and generated `.agents/` config files are excluded in [.gitignore](../.gitignore).

---

## 5. Security Limitations & Operational Notes

- **Hook dependency:** Policy enforcement relies on `.agents/hooks.json` being loaded by `agy`. Keep the workspace root intact when launching Jack and do not disable `jack-permissions`.
- **Regex-based detection:** `SENSITIVE_PATH`, `SENSITIVE_APPS`, and `DESTRUCTIVE_SHELL` are pragmatic heuristics, not an OS sandbox. Indirection (e.g., running an opaque script) can bypass string inspection—review scripts before approving them.
- **Local-machine trust:** Because Jack binds to `127.0.0.1` without user login, any local process running under the same Windows user account could connect to port `8775` (assuming an allowed origin) or read `data/chats/`.
- **System prompt restriction:** `SYSTEM_PROMPT` instructs Jack never to open messaging, email, banking, or UPI apps unless explicitly asked; `jack.permissions` enforces this programmatically as a second layer.

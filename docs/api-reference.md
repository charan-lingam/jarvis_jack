# API & Protocol Reference

This document specifies Jack's local HTTP/WebSocket UI protocol, the internal confirmation hook IPC protocol, and `jack.launch` exit codes.

---

## 1. Local UI Server (`jack/server.py`)

- **Bind address:** `127.0.0.1`
- **Default port:** `8775` (overridable with `--port` or `JACK_UI_PORT`)
- **HTTP static assets:** Any path other than `/ws` serves files from `ui/dist/` (`/` maps to `index.html`) with `Cache-Control: no-cache`. Missing `ui/dist/index.html` returns `404` with `UI not built. Run: cd ui && npm run build`.
- **WebSocket endpoint:** `ws://127.0.0.1:<port>/ws`
- **Allowed `Origin` headers:**
  - `http://127.0.0.1:<port>`
  - `http://localhost:<port>`
  - `http://localhost:5174`, `http://127.0.0.1:5174` (Vite dev)
  - `http://localhost:5173`, `http://127.0.0.1:5173`
- **Max message size:** `65536` bytes (`64 KiB`).
- **Format:** UTF-8 JSON objects discriminated by `"type"`.

---

## 2. Client → Server Messages

| `type` | Payload | Behavior |
| --- | --- | --- |
| `ask` | `{"type": "ask", "text": "..."}` | Runs a turn with the trimmed prompt text. Rejected with `error` if still booting or busy. |
| `listen` | `{"type": "listen"}` | Records one microphone utterance via Whisper, then runs a turn with `spoken: true`. |
| `wake` | `{"type": "wake", "text": "..."}` | Used by `jack.wake`. If `text` is empty, behaves like `listen` (silently ignored if busy/starting). Otherwise plays an ack and runs a turn with `spoken: true`. |
| `reset` | `{"type": "reset"}` | Stops speech, clears active chat, restarts `agy` with a fresh session, and broadcasts `reset`. |
| `history` | `{"type": "history"}` | Replies **only to sender** with a `history` message listing saved chats (newest first). |
| `open` | `{"type": "open", "id": "<32-hex>"}` | Loads the saved chat, restarts `agy` with `--conversation <session>` if available, and broadcasts `load`. |
| `delete` | `{"type": "delete", "id": "<32-hex>"}` | Deletes the chat JSON file and replies **only to sender** with updated `history`. |
| `confirm` | `{"type": "confirm", "id": "<qid>", "allow": true}` | Resolves a pending permission prompt (`allow` must be strictly `true` to approve). |

Invalid JSON or unknown message types are ignored.

---

## 3. Server → Client Events

On connect, the server immediately sends `hello`, followed by `load` if a chat is currently active.

| `type` | Payload | Recorded in History | Description |
| --- | --- | --- | --- |
| `hello` | `{"type": "hello", "voice": bool, "mic": bool, "busy": bool, "starting": bool}` | No | Initial capability & readiness handshake (re-broadcast after boot completes). |
| `state` | `{"type": "state", "state": "starting"\|"ready"\|"thinking"\|"listening"}` | No | Updates UI activity indicator. |
| `user` | `{"type": "user", "text": "...", "spoken": bool}` | Yes | Echoes user message; sets chat title (truncated to 60 chars) on first turn. |
| `text` | `{"type": "text", "text": "..."}` | Yes | Completed assistant text message or fallback switch notice. |
| `tool` | `{"type": "tool", "name": "..."}` | Yes | Tool invoked by `agy` (with `mcp__cua-driver__`, `mcp_cua-driver_`, and `cua-driver:` prefixes stripped). |
| `done` | `{"type": "done", "seconds": float, "error": string\|null, "usage": TokenUsage}` | Yes (if `error` or `usage`) | End of turn with duration rounded to 1 decimal place and token metrics. |
| `confirm` | `{"type": "confirm", "id": "<16-hex>", "action": "..."}` | No | Requests user approval for a sensitive tool call. |
| `confirm_end` | `{"type": "confirm_end", "id": "<16-hex>", "allow": bool}` | No | Closes a pending confirmation prompt across all connected clients. |
| `error` | `{"type": "error", "message": "..."}` | Yes (when broadcast during a turn) | Operational error, refusal, or quota warning (refusals set `record=False`). |
| `reset` | `{"type": "reset"}` | No | Signals UI to clear messages and token totals. |
| `history` | `{"type": "history", "chats": ChatSummary[], "current": string\|null}` | No | Saved chat summaries sorted by `updated` descending. |
| `load` | `{"type": "load", "id": "<32-hex>", "messages": ServerMsg[]}` | No | Replays messages of an opened chat. |

### Shared Object Shapes

**`TokenUsage`**

```json
{
  "input_tokens": 1440,
  "output_tokens": 20,
  "thinking_tokens": 0,
  "cache_read_tokens": 1100,
  "total_tokens": 1460
}
```

**`ChatSummary`**

```json
{
  "id": "3b9c4c72cfef47e0acbd9135273e4931",
  "title": "open chrome",
  "started": "2026-12-18T22:09:00.821294",
  "updated": "2026-12-18T22:10:48.369376",
  "turns": 4
}
```

---

## 4. Confirmation Hook IPC (`jack/confirm.py`)

Newline-delimited JSON over `127.0.0.1:<JACK_CONFIRM_PORT>`:

- **Request (`jack.hook` → Jack):**
  ```json
  {"token": "<32-hex>", "action": "run: git push"}
  ```
- **Response (Jack → `jack.hook`):**
  ```json
  {"allow": false}
  ```

Invalid tokens, JSON errors, disconnects, and timeouts always return `{"allow": false}`.

---

## 5. `jack.hook` Stdin/Stdout Contract

- **Input (from `agy`):** Supports `{"toolCall": {"name": "...", "args": {...}}}` (and fallback `{"tool_name": "...", "tool_input": {...}}`).
- **Output (stdout, always exit `0`):**
  ```json
  {"decision": "allow" | "deny", "reason": "..."}
  ```

---

## 6. `jack.launch` Exit Codes

| Exit Code | Meaning |
| --- | --- |
| `0` | Target launched (`ShellExecuteW` returned `> 32`, or WMI fallback returned `0`). Prints `Opened <target>.` to stdout. |
| `1` | Launch failed. Prints human-readable reason to stderr. |
| `2` | Missing target argument. Prints usage to stderr. |

Mapped `ShellExecuteW` error codes (internal worker → user message):

| Code | Message |
| --- | --- |
| `0` | out of memory or resources |
| `2` | file not found |
| `3` | path not found |
| `5` | access denied |
| `8` | not enough memory |
| `26` | sharing violation |
| `27` | incomplete file association |
| `31` | no application associated with this target |

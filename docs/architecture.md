# Architecture Guide

This document describes Jarvis Jack's system architecture, design rationale, module responsibilities, data models, and performance characteristics. It is written for engineers maintaining, extending, or reviewing the product.

---

## 1. Executive Summary

Jarvis Jack is a single-user, local-first Windows assistant that wraps the Antigravity CLI (`agy`) with:

- **Minimal token overhead** per turn through a custom lean agent definition and a warm persistent `stream-json` subprocess.
- **Local CPU voice I/O** (`faster-whisper` + Silero VAD for input, `piper-tts` for sentence-streamed output) with zero cloud speech cost.
- **Fail-closed tool governance** via an Antigravity `PreToolUse` hook backed by an authenticated localhost TCP approval channel.
- **Resilient degraded mode** through automatic quota/rate-limit detection and CPU-local Ollama chat fallback.
- **Reliable Windows app launching** via a Job Object breakaway helper so desktop apps survive tool exit.

---

## 2. System Boundaries & Component Map

```mermaid
flowchart TB
    subgraph WindowsHost["Windows 11 User Session"]
        subgraph Frontends["Entry Points"]
            CLI["jack/cli.py<br/>Terminal REPL"]
            Wake["jack/wake.py<br/>Wake-Word Daemon (:8774 lock)"]
            UI["ui/src/ (React 19 + Three.js)<br/>Served at 127.0.0.1:8775"]
        end

        subgraph Runtime["Jack Core Runtime"]
            Server["jack/server.py<br/>HTTP + WebSocket Session"]
            Brain["jack/brain.py<br/>stream-json Process Manager"]
            Limits["jack/limits.py<br/>Usage & Quota Tracker"]
            Local["jack/local.py<br/>Ollama Fallback Client"]
            History["jack/history.py<br/>Atomic Chat Store"]
            Confirm["jack/confirm.py<br/>TCP Approval Server"]
            Projects["jack/projects.py<br/>YAML Project Registry"]
            Config["jack/config.py<br/>Settings Loader"]
        end

        subgraph Speech["Local CPU Speech Pipeline"]
            Ears["jack/ears.py<br/>Silero VAD + Whisper"]
            Voice["jack/voice.py<br/>Piper TTS + StreamedReply"]
        end

        subgraph Subprocess["Antigravity Tool Execution"]
            Agy["agy.exe<br/>--agent jack (stream-json)"]
            Hook["jack/hook.py<br/>PreToolUse Hook"]
            Perms["jack/permissions.py<br/>Policy Engine"]
            Launch["jack/launch.py<br/>Breakaway ShellExecuteW"]
            CUA["cua-driver.exe (optional)<br/>Lazy MCP Desktop Control"]
        end

        Ollama["Ollama Server<br/>127.0.0.1:11434"]
    end

    Wake -->|ws://127.0.0.1:8775/ws| Server
    UI <-->|WebSocket /ws| Server
    CLI --> Brain
    CLI --> Local
    CLI --> Ears
    CLI --> Voice
    Server --> Brain
    Server --> Local
    Server --> History
    Server --> Ears
    Server --> Voice
    Server --> Limits
    CLI --> Limits
    Brain --> Config
    Brain --> Projects
    Brain --> Confirm
    Brain <-->|NDJSON stdin/stdout| Agy
    Agy -->|PreToolUse stdin JSON| Hook
    Hook --> Perms
    Hook -->|TCP + random token| Confirm
    Agy -->|run_command| Launch
    Agy -.->|MCP| CUA
    Local -->|HTTP /api/chat| Ollama
```

### Module Responsibilities

| Path | Responsibility |
| --- | --- |
| [jack/\_\_main\_\_.py](../jack/__main__.py) | Package entrypoint invoking `jack.cli.run()`. |
| [jack/cli.py](../jack/cli.py) | Argument parser (`--quiet`, `--no-mic`, `--ui`, `--port`, `--open`, `--listen`), terminal REPL, speaker/ears bootstrap, and quota handover. |
| [jack/server.py](../jack/server.py) | Async WebSocket/HTTP server serving `ui/dist/`, `Session` turn locking, chat history wiring, confirmation prompts, and wake-word intake. |
| [jack/brain.py](../jack/brain.py) | Generates `.agents/` config (`jack.md`, `hooks.json`, `mcp_config.json`), spawns one warm `agy` process, parses NDJSON `step_update` / `result` events, and tracks `session_id`. |
| [jack/config.py](../jack/config.py) | Loads `.env` and validates typed `Settings` (paths, models, effort, voice/STT parameters, Ollama fallback, cursor theme). |
| [jack/projects.py](../jack/projects.py) | Loads `projects.yaml` and renders a compact one-line-per-project prompt registry. |
| [jack/permissions.py](../jack/permissions.py) | Pure policy function `decide(tool, tool_input)` returning `"allow"`, `"ask"`, or `"deny"`, plus `describe()` for user prompts. |
| [jack/hook.py](../jack/hook.py) | Antigravity `PreToolUse` CLI hook; parses tool events, calls `decide()`, escalates `"ask"` over TCP, and fails closed on any error. |
| [jack/confirm.py](../jack/confirm.py) | Localhost TCP confirmation server (`127.0.0.1:0`) authenticated by a per-session 32-hex-char token (`JACK_CONFIRM_TOKEN`). |
| [jack/launch.py](../jack/launch.py) | Opens Jack's own app window (`open_app_window`), registers Windows Startup shortcuts (`add_startup_shortcut`), and launches user apps detached from `agy`'s Job Object (`open_app` / `python -m jack.launch`). |
| [jack/ears.py](../jack/ears.py) | Captures 16 kHz mono audio (`sounddevice`), detects speech bounds with `SileroVad` + `Endpointer`, and transcribes locally via `faster-whisper` `int8` on CPU with project-alias hints. |
| [jack/voice.py](../jack/voice.py) | Cleans markdown/URLs, splits replies into sentences, synthesizes via `PiperEngine`, plays interruptible audio blocks, and streams partial sentences with `StreamedReply`. |
| [jack/wake.py](../jack/wake.py) | Always-on wake-word listener using Silero VAD + `tiny.en`, filler-aware `parse_wake()`, single-instance TCP lock (`127.0.0.1:8774`), and Startup shortcut installer. |
| [jack/limits.py](../jack/limits.py) | `TokenUsage` accounting, regex-based quota/rate-limit detection (`usage_limit()`), ISO reset-time parsing, and `LimitTracker` cooldown state. |
| [jack/local.py](../jack/local.py) | `OllamaBrain` calling `/api/chat` on CPU (`num_gpu: 0`, `num_ctx: 4096`) and `handover()` prompt wrapping when quota runs out mid-turn. |
| [jack/history.py](../jack/history.py) | Stores chats as atomic JSON files in `data/chats/<32-hex>.json`, supporting list, load, resume (`--conversation`), and delete. |
| [ui/src/jack.ts](../ui/src/jack.ts) | React reducer and reconnecting WebSocket client (`useJack`) implementing the `/ws` protocol. |
| [ui/src/three/buildJackCore.ts](../ui/src/three/buildJackCore.ts) | Three.js animated centerpiece rendered in `JackStage`. |

---

## 3. Turn Lifecycle

```mermaid
sequenceDiagram
    actor User
    participant UI as "UI / CLI"
    participant Sess as "Session (server.py)"
    participant Brain as "Brain (brain.py)"
    participant Agy as "agy.exe"
    participant Hook as "jack.hook"
    participant TTS as "Speaker / Piper"

    User->>UI: Speak or type request
    UI->>Sess: {"type": "ask", "text": "..."}
    Sess->>UI: user + state("thinking")
    Sess->>Brain: ask(text)
    Brain->>Agy: {"event":"user","message":{"content":text}}

    loop step_update events
        Agy->>Hook: PreToolUse JSON (stdin)
        alt decision == "allow"
            Hook-->>Agy: {"decision":"allow"}
        else decision == "ask"
            Hook->>Sess: TCP {"token":..., "action":...}
            Sess->>UI: confirm(id, action)
            User->>UI: Allow / Deny
            UI->>Sess: {"type":"confirm","id":id,"allow":bool}
            Sess-->>Hook: {"allow":bool}
            Hook-->>Agy: {"decision":"allow"|"deny"}
        end
        Agy-->>Brain: tool / agent_response text_delta
        Brain-->>Sess: ToolCall / Partial / Text
        Sess-->>TTS: StreamedReply.feed(delta)
        Sess-->>UI: tool / text
    end

    Agy-->>Brain: result (usage, status, duration)
    Brain-->>Sess: Done
    Sess-->>UI: done + state("ready")
```

---

## 4. Key Design Decisions

### 4.1 Token-Efficiency Architecture

Jack is explicitly optimized to keep Antigravity input tokens and quota consumption minimal:

1. **Custom lean agent (`excludeDefaultComponents: true`)**: Drops unused default prompt boilerplate from `agy`, reducing per-step baseline input tokens from roughly ~13.2k down to ~1.4k.
2. **Restricted tool surface (`AGENT_TOOLS`)**: Exposes only 11 core tools (`run_command`, `command_status`, `send_command_input`, `read_file`, `write_file`, `edit_file`, `list_dir`, `find_by_name`, `grep_search`, `search_web`, `read_url_content`).
3. **Cost-effective default model**: Defaults to `gemini-4-hydrogen-low` (`JACK_MODEL`).
4. **Warm persistent session**: One `agy --input-format stream-json --output-format stream-json --no-server` subprocess remains alive across turns, preserving prompt caching and avoiding cold-start latency.
5. **Cheapest-route prompt policy**: Instructs the agent to prefer shell/web/API calls first, targeted file slices second, and `cua-driver` desktop automation last.
6. **Compact project registry**: `render_registry()` formats each `projects.yaml` entry as a single line.

> **Why `write_agent_config()` runs on startup:** Every `build_command()` call regenerates `.agents/agents/jack.md`, `.agents/hooks.json`, and `.agents/mcp_config.json` from current Python paths, `projects.yaml`, and `.env` settings. Those generated files are gitignored so environment-specific paths never leak into version control.

### 4.2 Windows Job Object Breakaway (`jack/launch.py`)

Antigravity's `run_command` executes PowerShell inside a Windows Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK` (`0x2800`). Running `Start-Process chrome` or `Start-Process calc` returns exit code `0`, yet Windows terminates the child app as soon as `run_command` finishes.

`python -m jack.launch <target> [args...]` solves this by:

1. Spawning a short-lived Python worker (`--_exec`) with `CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW` and `close_fds=True` (no inherited stdio pipes that could stall `run_command`).
2. Falling back to `Invoke-CimMethod Win32_Process Create` if `CreateProcess` returns `ERROR_ACCESS_DENIED` (`5`).
3. Calling Win32 `ShellExecuteW(None, "open", target, params, None, SW_SHOWNORMAL)` outside the job object so `App Paths` (`chrome`), `PATH` tools (`calc`, `notepad`), URI schemes (`ms-settings:`), full paths, URLs, and CLI flags all open visibly and survive command exit.
4. Returning the real exit code (`0` when `ShellExecuteW > 32`, `1` with a readable error message otherwise) so Jack never falsely reports that a missing app opened.

### 4.3 Quota Exhaustion & Local Fallback

```mermaid
stateDiagram-v2
    [*] --> Antigravity
    Antigravity --> OllamaFallback: "LimitHit detected<br/>(429 / quota / usage limit)"
    OllamaFallback --> OllamaFallback: "Until resets_at<br/>(or +30 min default)"
    OllamaFallback --> Antigravity: "tracker.check_reset(now) == True"
```

- `usage_limit()` inspects `result` (`status == "ERROR"`) and `step_update` (`state == "ERROR"`) messages for quota/rate-limit phrases and extracts any ISO-8601 reset timestamp.
- When triggered mid-turn after tools have already run (`acted=True`), `handover()` tells the local Ollama model that Antigravity stopped partway and it should explain what can be answered without tools or finished manually.
- `OllamaBrain` intentionally runs on CPU (`num_gpu: 0`, `num_ctx: 4096`) and retains up to 20 recent messages (`[-20:]`) plus the system prompt.

### 4.4 Streaming Voice Pipeline

- **Input (`jack/ears.py`)**: 16 kHz / 512-sample frames pass through `SileroVad` and `Endpointer` (`start_threshold=0.5`, `end_threshold=0.35`, `min_speech_s=0.15`, `end_silence_s` configurable `0.2–3.0s`, `no_speech_timeout_s=6.0`, `max_s=30.0`, `pad_s=0.3`). Transcription uses `beam_size=1` and filters out segments with `no_speech_prob >= 0.6`.
- **Output (`jack/voice.py`)**: `StreamedReply` splits incoming `Partial` deltas at sentence or newline boundaries and queues synthesis on a background thread while playback runs on a separate thread (`maxsize=2` audio buffer). Calling `speaker.stop()` increments a generation counter to cancel stale audio instantly for barge-in.

### 4.5 Atomic Persistence & Session Resume

- Chats save to `data/chats/<32-hex>.json` via write-to-`.tmp` followed by `Path.replace()` (with up to 5 brief retries for Windows file-lock contention).
- Only `user`, `text`, `tool`, `error`, and meaningful `done` events (those with `error` or `usage`) are persisted.
- Reopening a saved chat passes `--conversation <session_id>` to a restarted `agy` process so Antigravity resumes its native conversation context.

---

## 5. On-Disk Data Layout

| Path | Gitignored | Contents |
| --- | --- | --- |
| `.env` | Yes | Local environment overrides. |
| `.agents/agents/jack.md` | Yes | Generated custom Antigravity agent definition. |
| `.agents/hooks.json` | Yes | Generated `PreToolUse` hook config pointing to `jack.hook`. |
| `.agents/mcp_config.json` | Yes | Generated MCP config (`cua-driver` if installed). |
| `data/chats/<id>.json` | Yes | Saved conversations with Antigravity `session` ID and token usage. |
| `data/wake.log` | Yes | Wake-word daemon log file. |
| `models/piper/` | Yes | Local Piper `.onnx` and `.onnx.json` voice files. |
| `models/whisper/` | Yes | Local `faster-whisper` model cache (`base`, `tiny.en`, etc.). |
| `ui/dist/` | Yes | Production Vite bundle served by `jack.server`. |

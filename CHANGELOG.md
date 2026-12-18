# Changelog

All notable changes to Jarvis Jack are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.1.0] - 2026-12-18

### Added
- **Minimal-token Antigravity brain (`jack/brain.py`):** Warm persistent `agy --input-format stream-json --output-format stream-json` session with custom lean agent (`excludeDefaultComponents: true`, 11 core tools), `gemini-4-hydrogen-low` default model, and session resumption (`--conversation`).
- **Terminal & UI entrypoints (`jack/cli.py`, `jack/server.py`, `Jack.cmd`):** Interactive REPL (`--quiet`, `--no-mic`) plus loopback-only HTTP/WebSocket server (`127.0.0.1:8775`) serving the React 19 + Three.js UI (`ui/`).
- **Local CPU voice pipeline (`jack/ears.py`, `jack/voice.py`):** Offline `faster-whisper` (`int8`) dictation with `SileroVad` endpointing and project-alias vocabulary hints, paired with sentence-streamed `piper-tts` output, spoken acknowledgments, and barge-in cancellation.
- **Hands-free wake-word daemon (`jack/wake.py`):** Always-on listener using `tiny.en`, English/Telugu filler stripping (`parse_wake()`), single-instance TCP lock (`127.0.0.1:8774`), mic hot-plugging, and Windows Startup shortcut installer (`--install` / `--uninstall`).
- **Fail-closed permission system (`jack/permissions.py`, `jack/hook.py`, `jack/confirm.py`):** `PreToolUse` hook enforcing secret-path, sensitive-app, destructive-shell, and MCP server allowlist policies over a token-authenticated localhost TCP confirmation channel.
- **Quota fallback (`jack/limits.py`, `jack/local.py`):** Automatic rate-limit/quota detection with ISO reset parsing and CPU-local Ollama chat fallback (`llama3.2:3b`).
- **Chat history (`jack/history.py`):** Atomic JSON conversation storage in `data/chats/` with list, reopen, resume, and delete operations.
- **Project registry (`projects.yaml`, `jack/projects.py`):** Spoken-name alias registry injected into both the system prompt and Whisper hints.
- **Detached Windows app launcher (`jack/launch.py`):** `python -m jack.launch <target> [args...]` helper using `CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW` (with `Win32_Process.Create` fallback) and `ShellExecuteW(..., SW_SHOWNORMAL)` so launched apps remain open after `run_command` exits and report real errors.
- **Commercial documentation suite:** Rewritten [README.md](README.md), guides under `docs/` ([architecture.md](docs/architecture.md), [configuration.md](docs/configuration.md), [security.md](docs/security.md), [user-guide.md](docs/user-guide.md), [api-reference.md](docs/api-reference.md)), [CONTRIBUTING.md](CONTRIBUTING.md), and this changelog.
- **Automated tests (`tests/`):** 69 unit/integration tests covering brain streaming, config, ears, history, hook, launch, limits, local fallback, permissions, projects, server, voice, and wake word.

### Fixed
- **Apps failing to stay open when launched by Jack:** Replaced implicit `Start-Process` guidance with `python -m jack.launch <target> [args...]` in `SYSTEM_PROMPT` so Windows apps survive `run_command`'s `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` Job Object.
- **Documentation drift:** Removed obsolete references to a nonexistent `jack.board` module from [README.md](README.md).

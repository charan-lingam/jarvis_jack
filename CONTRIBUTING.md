# Contributing to Jarvis Jack

Thank you for contributing to Jarvis Jack. This guide covers local development setup, repository layout, testing, and documentation standards.

---

## 1. Repository Layout

```text
jarvis_jack/
├── jack/                  # Python 3.12+ backend, voice pipeline, hook, CLI, launcher
│   ├── brain.py           # Warm Antigravity CLI stream-json manager & agent config writer
│   ├── cli.py             # Terminal REPL and argument parsing
│   ├── config.py          # .env loading and validated Settings
│   ├── confirm.py         # Localhost TCP approval channel
│   ├── ears.py            # Silero VAD + faster-whisper local STT
│   ├── history.py         # Atomic JSON chat history store
│   ├── hook.py            # Fail-closed PreToolUse hook entrypoint
│   ├── launch.py          # Detached Windows app launcher & Startup shortcut helpers
│   ├── limits.py          # Token usage & quota/rate-limit tracker
│   ├── local.py           # CPU-local Ollama fallback brain
│   ├── permissions.py     # Pure permission policy engine
│   ├── projects.py        # projects.yaml loader & prompt renderer
│   ├── server.py          # HTTP static + WebSocket /ws backend
│   ├── voice.py           # Piper TTS & sentence-streaming Speaker
│   └── wake.py            # Always-on wake-word daemon
├── ui/                    # React 19 + TypeScript + Vite + Three.js frontend
├── tests/                 # pytest / pytest-asyncio unit & integration tests
├── docs/                  # Product & technical documentation
├── projects.yaml          # Project registry & Whisper alias vocabulary
├── Jack.cmd               # Windows double-click launcher (--ui --open)
├── pyproject.toml         # Python dependencies & pytest configuration
└── .env.example           # Documented configuration template
```

Generated or local-only directories (`.venv/`, `.env`, `data/`, `models/`, `ui/dist/`, `ui/node_modules/`, and `.agents/{agents/jack.md,hooks.json,mcp_config.json}`) are gitignored.

---

## 2. Development Setup

```powershell
# Backend
uv sync
Copy-Item .env.example .env   # Optional local overrides

# Frontend
cd ui
npm install
cd ..
```

### Live UI Development

Run the backend and Vite dev server in two terminals:

```powershell
# Terminal 1: backend on :8775 (add --quiet --no-mic for fast restart)
uv run python -m jack --ui --quiet --no-mic

# Terminal 2: frontend hot-reload on :5174 (proxies /ws -> ws://127.0.0.1:8775)
cd ui
npm run dev
```

Override the proxy target with `JACK_BACKEND` if your backend runs on a different port.

---

## 3. Running Tests & Builds

```powershell
# Full Python test suite
uv run pytest

# Single test module
uv run pytest tests/test_launch.py

# Frontend type-check & production build
cd ui
npm run build
```

All tests in `tests/` use fakes/mocks for Antigravity, audio hardware, and Win32 calls so the suite runs quickly without network access, microphones, or `agy` login.

---

## 4. Design Principles to Preserve

- **Low token budget:** Keep `SYSTEM_PROMPT` and `AGENT_TOOLS` in [jack/brain.py](jack/brain.py) concise. Avoid re-enabling default Antigravity prompt components unless strictly justified.
- **Fail-closed security:** Any change to [jack/hook.py](jack/hook.py), [jack/confirm.py](jack/confirm.py), or [jack/permissions.py](jack/permissions.py) must keep exit code `0` on errors, deny on failure/timeout, and include unit tests in [tests/test_hook.py](tests/test_hook.py) and [tests/test_permissions.py](tests/test_permissions.py).
- **Local-first speech:** Keep Whisper loading offline (`local_files_only=True`) and avoid blocking the asyncio event loop with audio I/O or synthesis.
- **Windows reliability:** Use `jack.launch` for opening apps from `run_command`; do not rely on `Start-Process` inside Job Object-managed tool shells.
- **Generated config discipline:** Edit `SYSTEM_PROMPT`, hook settings, or MCP config in [jack/brain.py](jack/brain.py)—not directly in the gitignored `.agents/` files.

---

## 5. Documentation Standards

When changing CLI flags, `.env` variables, WebSocket messages, or permission rules, update the corresponding documentation in the same change:

- CLI flags / `.env` variables → [docs/configuration.md](docs/configuration.md) and [.env.example](.env.example)
- WebSocket / IPC contracts → [docs/api-reference.md](docs/api-reference.md)
- Policy rules / security boundaries → [docs/security.md](docs/security.md)
- Architecture / module changes → [docs/architecture.md](docs/architecture.md)
- User-visible releases → [CHANGELOG.md](CHANGELOG.md)

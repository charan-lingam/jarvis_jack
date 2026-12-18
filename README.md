# Jarvis Jack

**Low-token standalone Windows voice and desktop assistant powered by Antigravity (`agy`).**

`v0.1.0` · Windows 11 · Python 3.12+ · React 19 / Vite UI · Local CPU Speech (Whisper + Piper)

Jarvis Jack (**Jack**) connects a warm, persistent Antigravity CLI session to local speech recognition, sentence-streamed text-to-speech, a wake-word daemon, a browser/app UI, and a fail-closed permission hook—engineered to keep per-turn token usage low while keeping sensitive actions behind explicit user approval.

---

## Key Capabilities

| Capability | What It Does |
| --- | --- |
| **Token-Efficient Brain** | Keeps one `agy --input-format stream-json --output-format stream-json` process warm across turns with a lean custom agent (`excludeDefaultComponents: true`, 11 tools) and prompt caching, defaulting to `gemini-4-hydrogen-low`. |
| **Local Voice I/O** | Runs speech-to-text (`faster-whisper` `int8` + Silero VAD) and sentence-streamed text-to-speech (`piper-tts`) locally on CPU with spoken acknowledgments and barge-in interruption. |
| **Hands-Free Wake Word** | Background listener (`jack.wake`) watches for *"jack"* / *"hey jack"* (including conversational English and Telugu fillers), auto-starts Jack if closed, and supports Windows sign-in startup. |
| **Browser & App UI** | React 19 + Three.js interface served locally on `http://127.0.0.1:8775` over HTTP and WebSocket (`/ws`), with conversation history, session resume, token counters, and live approval prompts. |
| **Fail-Closed Permissions** | Every tool call passes through a `PreToolUse` hook ([jack/hook.py](jack/hook.py)) enforcing policy rules ([jack/permissions.py](jack/permissions.py)) over an authenticated localhost TCP confirmation channel. |
| **Quota Fallback** | Detects Antigravity quota and rate-limit errors, tracks reset timestamps, and hands chat-only replies off to a local Ollama model (`llama3.2:3b` by default) until quota recovers. |
| **Persistent App Launching** | Launches Windows apps, files, URLs, and URI schemes via `python -m jack.launch`, breaking out of the tool runner's Windows Job Object so launched windows stay open visibly. |
| **Multi-Project Registry** | Maps spoken names and aliases in [projects.yaml](projects.yaml) into both the agent prompt and Whisper's vocabulary hint. |

---

## Architecture at a Glance

```mermaid
flowchart LR
    U["User (Voice / Text / Wake Word)"]
    Wake["jack.wake<br/>(Silero VAD + tiny.en)"]
    UI["Browser / App UI<br/>(React + Three.js, :8775)"]
    CLI["Terminal CLI<br/>(jack.cli)"]
    Core["Session / Brain<br/>(jack.server / jack.brain)"]
    Speech["Local Speech<br/>(faster-whisper + Piper)"]
    Agy["Antigravity CLI (agy)<br/>warm stream-json"]
    Hook["PreToolUse Hook<br/>(jack.hook + permissions)"]
    Confirm["Local TCP Confirm<br/>(127.0.0.1 + token)"]
    Launch["Detached Launcher<br/>(jack.launch)"]
    Ollama["Local Ollama<br/>(quota fallback)"]

    U --> Wake
    U --> UI
    U --> CLI
    Wake -->|ws://127.0.0.1:8775/ws| Core
    UI <-->|WebSocket /ws| Core
    CLI <--> Core
    Core <--> Speech
    Core <-->|NDJSON stdin/stdout| Agy
    Agy -->|tool check| Hook
    Hook -->|ask if sensitive| Confirm
    Confirm --> Core
    Agy -->|open apps| Launch
    Core -.->|quota exhausted| Ollama
```

For design rationale, sequence diagrams, data models, and token-efficiency mechanics, see [docs/architecture.md](docs/architecture.md).

---

## Quick Start

### Prerequisites

- **Windows 11** (app launching, `Jack.cmd`, startup shortcuts, and `winsound` cues target Windows).
- **Python 3.12+** and **[uv](https://docs.astral.sh/uv/)** for environment and dependency management.
- **Antigravity CLI (`agy`)**, installed and signed in (`agy login`). No Gemini API key is required.
- **Optional:**
  - **Node.js & npm** to build or develop the browser UI under [ui/](ui/).
  - **Ollama** running locally on `http://127.0.0.1:11434` for quota fallback (`JACK_FALLBACK=ollama`).
  - **`cua-driver`** at `%USERPROFILE%\AppData\Local\Programs\Cua\cua-driver\bin\cua-driver.exe` (or `JACK_CUA_DRIVER`) for optional desktop UI automation.

### 1. Install Dependencies

```powershell
uv sync
```

### 2. Configure Environment (Optional)

Copy the template and adjust any settings you want to override:

```powershell
Copy-Item .env.example .env
```

By default, Jack uses `gemini-4-hydrogen-low`, `D:/` as the workspace root, Piper voice `en_US-lessac-medium`, Whisper model `base`, and Ollama fallback `llama3.2:3b`. See [docs/configuration.md](docs/configuration.md) for the full variable reference.

### 3. Prepare Local Voice Models (Optional)

Voice input and output run strictly from local files (`local_files_only=True` for Whisper):

- **Piper TTS** (`models/piper/<voice>.onnx` + `.onnx.json`):
  ```powershell
  uv run python -m piper_tts.download_voices --download-dir models/piper en_US-lessac-medium
  ```
- **faster-whisper STT** (`models/whisper/`): ensure the configured model (`base` for dictation, `tiny.en` for wake word) is present in `models/whisper/`.

To run without downloading voice models, use `--quiet --no-mic` or set `JACK_VOICE=off` and `JACK_STT_MODEL=off` in `.env`.

### 4. Build the UI (Optional, Required for `--ui` / `Jack.cmd`)

```powershell
cd ui
npm install
npm run build
cd ..
```

### 5. Run Jack

```powershell
uv run python -m jack                  # Terminal loop (voice + text)
uv run python -m jack --quiet          # Terminal text output only
uv run python -m jack --no-mic         # Terminal typed input only
uv run python -m jack --ui             # Local UI server on http://127.0.0.1:8775
uv run python -m jack --ui --open      # Serve UI and open Chrome/Edge app window
```

Or double-click [Jack.cmd](Jack.cmd) to launch the UI server in a dedicated app window (errors are written to `%TEMP%\jack-error.log`).

---

## Modes & CLI Summary

| Command | Purpose |
| --- | --- |
| `uv run python -m jack` | Interactive terminal assistant (speech or keyboard input, spoken + printed output). |
| `uv run python -m jack --ui [--open] [--listen] [--port N]` | Serves the web UI and WebSocket backend (default port `8775`). |
| `uv run python -m jack.wake` | Runs the single-instance wake-word listener (`data/wake.log`). |
| `uv run python -m jack.wake --install` | Adds a Startup shortcut (`Jack wake word.lnk`) and starts the listener in the background. |
| `uv run python -m jack.wake --uninstall` | Removes the wake-word Startup shortcut. |
| `uv run python -m jack.launch <target> [args...]` | Opens an app, path, URL, or URI scheme detached from the caller's Windows Job Object. |
| `uv run pytest` | Runs the automated test suite. |

---

## Documentation

| Guide | Audience | Contents |
| --- | --- | --- |
| [docs/setup.md](docs/setup.md) | New Users & Operators | End-to-end Windows 11 installation, model downloads, UI build, verification checklist, updates, and uninstall. |
| [docs/user-guide.md](docs/user-guide.md) | End Users | Modes, voice & barge-in, wake word, UI history, launching apps, troubleshooting. |
| [docs/configuration.md](docs/configuration.md) | Operators & Users | All `.env` variables, `projects.yaml` schema, CLI flags, model paths. |
| [docs/architecture.md](docs/architecture.md) | Engineers & Architects | Diagrams, module map, token-efficiency design, fallback flow, data layout. |
| [docs/security.md](docs/security.md) | Security Reviewers | Fail-closed hook, approval matrix, IPC auth, local network boundary, privacy. |
| [docs/api-reference.md](docs/api-reference.md) | Integrators | WebSocket `/ws` schema, static HTTP serving, confirmation TCP & launcher exit codes. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contributors | Dev setup, UI dev proxy, testing, conventions, documentation standards. |
| [CHANGELOG.md](CHANGELOG.md) | Everyone | Release history (`v0.1.0`). |

---

## Project Status & License

- **Version:** `0.1.0` (matches [pyproject.toml](pyproject.toml)).
- **Platform Support:** Windows 11 (core voice/UI modules are portable Python, while app launching, `Jack.cmd`, startup shortcuts, and wake-word chimes rely on Windows APIs).
- **License:** No `LICENSE` file is currently included in this repository. All rights reserved by the project owner unless a license is added.

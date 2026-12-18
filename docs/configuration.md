# Configuration & CLI Reference

Jack works out of the box with defaults tuned for low token usage and local CPU speech. Override settings by copying `.env.example` to `.env` in the repository root.

For a fresh-machine walkthrough from prerequisites through verification, see the [Setup Guide](setup.md).

---

## 1. Environment Variables

Variables are loaded from `.env` via `python-dotenv` (existing shell environment variables take precedence).

### Core & Antigravity

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_MODEL` | `gemini-4-hydrogen-low` | Antigravity model ID (run `agy models` to list available models). |
| `JACK_EFFORT` | *(empty)* | Optional reasoning effort override: `low`, `medium`, `high`, `xhigh`, or `max`. Leave empty when the model ID encodes its tier. |
| `JACK_WORKDIR` | `D:/` | Primary directory passed to `agy` via `--add-dir` (alongside the user's home directory). |
| `JACK_AGY_EXE` | *(auto-detected)* | Explicit path to `agy.exe`. Auto-detection order: `JACK_AGY_EXE` → `PATH` (`agy`) → `~/.gemini/bin/agy.exe` → `ANTIGRAVITY_AGENTAPI_EXE`. |
| `JACK_CUA_DRIVER` | `%USERPROFILE%\AppData\Local\Programs\Cua\cua-driver\bin\cua-driver.exe` | Optional path to `cua-driver.exe` for lazy MCP desktop control. If set explicitly and missing, startup raises `ConfigError`. |
| `JACK_CURSOR_THEME` | `off` | Optional `cua-driver` cursor theme ID passed via `--cursor-theme`. Use `off`, `none`, `default`, or empty to disable. |

### Voice Output (Piper TTS)

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_VOICE` | `en_US-lessac-medium` | Voice stem inside `models/piper/` (expects `<voice>.onnx`). Set to `off`, `none`, or empty for text-only replies. |
| `JACK_VOICE_SPEED` | `1.15` | Speaking speed multiplier (must be `> 0`; passed to Piper as `length_scale = 1 / speed`). |
| `JACK_VOICE_EXPRESSION` | `0.8` | Piper `noise_scale` expressiveness parameter. |
| `JACK_ACK` | `on` | Plays a pre-synthesized short acknowledgment (`"On it."`, `"Got it."`, `"Right away."`, `"Checking."`, `"Sure."`) as soon as speech ends. Disable with `off`, `0`, `false`, or `no`. |

### Speech Input (faster-whisper STT)

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_STT_MODEL` | `base` | Whisper model name inside `models/whisper/`. Set to `off`, `none`, or empty to disable microphone input. |
| `JACK_STT_LANGUAGE` | `en` | Language code for Whisper. Set to `auto` or empty for automatic language detection. |
| `JACK_STT_END_SILENCE` | `0.6` | Seconds of trailing silence before ending an utterance. Must be between `0.2` and `3.0`. |
| `JACK_MIC` | *(Windows default)* | Case-insensitive substring matched against Windows MME input device names. Falls back to the system default if not found. |

### Wake-Word Listener (`jack.wake`)

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_WAKE_STT_MODEL` | `tiny.en` | Whisper model loaded from `models/whisper/` for wake-word detection (`cpu_threads=2`). |
| `JACK_WAKE_DEBUG` | `0` | Set to `1`, `true`, or `on` to log all transcribed utterances to `data/wake.log`. |

### Quota Fallback (Ollama)

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_FALLBACK` | `ollama` | Fallback mode when Antigravity hits a quota/rate limit: `ollama` (or `on`) or `off` (or `none`). |
| `JACK_OLLAMA_MODEL` | `llama3.2:3b` | Local Ollama model used for chat-only fallback. Set to `off`/`none`/empty to disable. |
| `JACK_OLLAMA_URL` | `http://127.0.0.1:11434` | Base URL for the local Ollama API (`/api/chat`). |

### Browser UI & Development

| Variable | Default | Description |
| --- | --- | --- |
| `JACK_UI_PORT` | `8775` | Local HTTP/WebSocket port for `python -m jack --ui` and `jack.wake` forwarding. |
| `JACK_BACKEND` | `ws://127.0.0.1:8775` | Used by [ui/vite.config.ts](../ui/vite.config.ts) to proxy `/ws` during `npm run dev`. |

### Internal Runtime Variables

These are managed automatically by Jack and should not normally be set manually:

| Variable | Set By | Purpose |
| --- | --- | --- |
| `JACK_CONFIRM_PORT` | `jack.brain` | Ephemeral `127.0.0.1` TCP port where `jack.hook` requests approval. |
| `JACK_CONFIRM_TOKEN` | `jack.brain` | Per-session random 32-hex-char token authenticating hook approval requests. |
| `JACK_WAKE_REQUEST` | `jack.wake` | Passes an inline spoken command captured with the wake phrase into a freshly launched UI session. |
| `PYTHONPATH` | `jack.brain` | Set to the repository root so `jack.hook` and `jack.launch` resolve from any working directory. |

---

## 2. Project Registry (`projects.yaml`)

[projects.yaml](../projects.yaml) teaches Jack your project folders and spoken aliases. Jack injects it into both:

- The generated system prompt (one compact line per project).
- Whisper's `initial_prompt` (`vocabulary_hint()` in [jack/ears.py](../jack/ears.py)), improving speech recognition for custom project names.

### Schema

```yaml
projects:
  - name: my-app                # Required. Canonical name.
    path: D:/my-app             # Required. Folder path.
    aliases: [my app, app]      # Optional. Spoken variations.
    about: Short description.   # Optional. One-sentence context.
```

Every entry must define both `name` and `path`; otherwise `load_projects()` raises `ValueError`. Restart Jack after editing `projects.yaml` so `.agents/agents/jack.md` and the Whisper hint regenerate.

---

## 3. CLI Reference

### Main Assistant (`python -m jack`)

| Flag | Effect |
| --- | --- |
| `--quiet` | Disable Piper TTS (text output only). |
| `--no-mic` | Disable Whisper microphone input (typed input only). |
| `--ui` | Start the local HTTP/WebSocket UI server instead of the terminal loop. |
| `--port N` | Override `JACK_UI_PORT` for this run. |
| `--open` | With `--ui`: open Jack in a Chrome/Edge app window (`--app=... --window-size=1280,800`, falling back to the default browser). If Jack is already listening on the port, opens its window and exits `0`. |
| `--listen` | With `--ui`: greet and immediately process `JACK_WAKE_REQUEST` or listen for one spoken utterance after boot. |

### Wake-Word Daemon (`python -m jack.wake`)

| Command | Effect |
| --- | --- |
| `python -m jack.wake` | Starts the background listener (protected by a single-instance TCP lock on `127.0.0.1:8774`). Logs to `data/wake.log`. |
| `python -m jack.wake --install` | Creates `Jack wake word.lnk` in `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` (targeting `pythonw.exe`) and launches it immediately. |
| `python -m jack.wake --uninstall` | Removes `Jack wake word.lnk` from the Startup folder. |

### Detached App Launcher (`python -m jack.launch`)

```powershell
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch <target> [args...]
```

Launches executables, `App Paths` names (`chrome`), `PATH` tools (`calc`, `notepad`), URI schemes (`ms-settings:`), URLs, or file paths outside the caller's Windows Job Object. All arguments after `<target>` are passed verbatim (including flags such as `--new-window`). `--_exec` is an internal flag used by the detached worker process.

### Windows Launcher Script ([Jack.cmd](../Jack.cmd))

Double-click or invoke `Jack.cmd [extra-args]` to run `uv run python -m jack --ui --open %*`. Standard error is redirected to `%TEMP%\jack-error.log`; if Jack exits with an error, Notepad opens the log automatically.

### UI Build Scripts ([ui/package.json](../ui/package.json))

Run inside `ui/`:

| Command | Effect |
| --- | --- |
| `npm run dev` | Starts Vite dev server on `http://localhost:5174` with `/ws` proxied to `JACK_BACKEND` (default `ws://127.0.0.1:8775`). |
| `npm run build` | Type-checks (`tsc -b`) and builds production assets into `ui/dist/`. |
| `npm run preview` | Previews the built bundle locally. |

---

## 4. Local Speech Models

| Purpose | Directory | Default | Notes |
| --- | --- | --- | --- |
| Text-to-speech | `models/piper/` | `en_US-lessac-medium.onnx` (+ `.onnx.json`) | Download via `uv run python -m piper_tts.download_voices --download-dir models/piper en_US-lessac-medium`. |
| Dictation STT | `models/whisper/` | `base` | Loaded with `local_files_only=True`, `device="cpu"`, `compute_type="int8"`, `cpu_threads=4`. |
| Wake-word STT | `models/whisper/` | `tiny.en` | Loaded with `local_files_only=True`, `device="cpu"`, `compute_type="int8"`, `cpu_threads=2`. |

# Setup Guide

This guide walks through installing, configuring, and verifying **Jarvis Jack** on a fresh **Windows 11** machine, from prerequisites through optional voice models, the browser UI, Ollama fallback, and hands-free wake-word startup.

For a short overview, see the [Quick Start](../README.md#quick-start). For every environment variable and CLI flag, see the [Configuration & CLI Reference](configuration.md).

---

## 1. System Requirements

| Requirement | Minimum / Notes |
| --- | --- |
| **OS** | Windows 11 (64-bit). App launching (`jack.launch`), `Jack.cmd`, Startup shortcuts, and `winsound` chimes target Windows. |
| **Python** | Python `3.12+` (managed automatically by `uv`). |
| **Package Manager** | [`uv`](https://docs.astral.sh/uv/) |
| **Antigravity CLI** | `agy.exe` installed and signed in (`agy login`). No Gemini API key is required. |
| **Disk & RAM** | Enough disk space for `.venv`, `ui/node_modules`, local speech models (`models/piper/`, `models/whisper/`), and optional Ollama weights. |
| **Audio (optional)** | Working microphone and speakers/headphones for voice input, wake word, and TTS output. |
| **Node.js & npm (optional)** | Required only if you want to build or develop the browser UI (`--ui` / `Jack.cmd`). |
| **Chrome or Edge (optional)** | Used by `--open` / `Jack.cmd` for the standalone `--app=` window; falls back to the default browser otherwise. |
| **Ollama (optional)** | Local chat fallback when Antigravity quota or rate limits are hit. |
| **`cua-driver` (optional)** | Lazy MCP desktop automation for native Windows apps/dialogs. |

---

## 2. Verify Prerequisites

Open **PowerShell** and verify each required tool:

```powershell
# 1. Check uv
uv --version

# 2. Check Antigravity CLI and verify login/models
agy --version
agy models

# 3. Check optional Node.js / npm (for the UI)
node --version
npm --version
```

If `agy` is not signed in yet:

```powershell
agy login
```

If `agy` is installed outside `PATH` or `~/.gemini/bin/agy.exe`, note its full path—you will set `JACK_AGY_EXE` in `.env` during [Step 4](#4-configure-env).

---

## 3. Clone & Install Python Dependencies

```powershell
git clone https://github.com/charan-lingam/jarvis_jack.git
cd jarvis_jack
uv sync
```

This creates `.venv/` using Python 3.12+ and installs all locked dependencies from `uv.lock` (`faster-whisper`, `piper-tts`, `python-dotenv`, `pyyaml`, `sounddevice`, `websockets`, and `pytest` dev tools).

---

## 4. Configure `.env`

Create your local configuration file from the template (`.env` is gitignored):

```powershell
Copy-Item .env.example .env
```

Choose the starter profile that matches your setup and uncomment/edit the corresponding lines in `.env`:

### Profile A — Minimal Text-Only (Fastest First Run)

No microphone, speakers, or local speech model downloads required:

```env
JACK_MODEL=gemini-4-hydrogen-low
JACK_WORKDIR=D:/
JACK_VOICE=off
JACK_STT_MODEL=off
JACK_FALLBACK=off
```

### Profile B — Full Voice + UI (Default Recommended Setup)

```env
JACK_MODEL=gemini-4-hydrogen-low
JACK_WORKDIR=D:/
JACK_VOICE=en_US-lessac-medium
JACK_VOICE_SPEED=1.15
JACK_VOICE_EXPRESSION=0.8
JACK_ACK=on
JACK_STT_MODEL=base
JACK_STT_LANGUAGE=en
JACK_STT_END_SILENCE=0.6
JACK_WAKE_STT_MODEL=tiny.en
JACK_UI_PORT=8775
```

### Profile C — Full Voice + UI + Local Ollama Quota Fallback

Add these to Profile B after installing Ollama (see [Step 8](#8-optional-set-up-ollama-quota-fallback)):

```env
JACK_FALLBACK=ollama
JACK_OLLAMA_MODEL=llama3.2:3b
JACK_OLLAMA_URL=http://127.0.0.1:11434
```

> **Custom `agy.exe` path or workspace:** Set `JACK_AGY_EXE` if `agy` is not on `PATH` or `~/.gemini/bin/agy.exe`. Adjust `JACK_WORKDIR` if your projects live on a different drive (for example, `C:/Projects`).

---

## 5. Download Local Speech Models (Optional)

Skip this step if you set `JACK_VOICE=off` and `JACK_STT_MODEL=off`.

Jack runs all speech recognition and synthesis locally on CPU (`local_files_only=True` for Whisper), so models must be downloaded once into `models/`.

### 5.1 Piper TTS Voice (`models/piper/`)

```powershell
New-Item -ItemType Directory -Force -Path models\piper | Out-Null
uv run python -m piper_tts.download_voices --download-dir models/piper en_US-lessac-medium
```

Confirm both files exist:

```powershell
Get-ChildItem models\piper\en_US-lessac-medium*
# Expected: en_US-lessac-medium.onnx and en_US-lessac-medium.onnx.json
```

### 5.2 faster-whisper STT Models (`models/whisper/`)

Download `base` (dictation in `jack.cli` / `jack.server`) and `tiny.en` (wake-word listener in `jack.wake`):

```powershell
New-Item -ItemType Directory -Force -Path models\whisper | Out-Null
uv run python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8', download_root='models/whisper'); WhisperModel('tiny.en', device='cpu', compute_type='int8', download_root='models/whisper'); print('Whisper models ready.')"
```

If you only use dictation (no wake word), you can omit the `tiny.en` call.

---

## 6. Build the Browser / Desktop UI (Optional)

Required for `python -m jack --ui` and `Jack.cmd`:

```powershell
cd ui
npm install
npm run build
cd ..
```

Verify that `ui\dist\index.html` exists:

```powershell
Test-Path ui\dist\index.html
```

---

## 7. Customize Your Project Registry (`projects.yaml`)

Open [projects.yaml](../projects.yaml) and list the local folders you want Jack to recognize by name or spoken alias:

```yaml
projects:
  - name: my-project
    path: D:/my-project
    aliases: [my project, main app]
    about: One-sentence description of what this project does.
```

Jack embeds these entries into:
- The generated agent prompt (`.agents/agents/jack.md`) for accurate path lookup.
- Whisper's `initial_prompt` so custom project names transcribe reliably.

Restart Jack after editing `projects.yaml`.

---

## 8. Optional: Set Up Ollama Quota Fallback

When Antigravity reports a quota or rate limit, Jack can fall back to a local CPU Ollama model for chat-only answers until quota resets.

1. Install [Ollama](https://ollama.com/) and ensure its service is running on `http://127.0.0.1:11434`.
2. Pull the fallback model (default `llama3.2:3b`):
   ```powershell
   ollama pull llama3.2:3b
   ```
3. Verify the local API responds:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:11434/api/tags | Select-Object -ExpandProperty models | Select-Object name
   ```
4. Ensure `JACK_FALLBACK=ollama` and `JACK_OLLAMA_MODEL=llama3.2:3b` are set (or left at defaults) in `.env`.

---

## 9. Optional: Enable `cua-driver` Desktop Control

Jack automatically detects `cua-driver.exe` at:

```text
%USERPROFILE%\AppData\Local\Programs\Cua\cua-driver\bin\cua-driver.exe
```

If installed elsewhere, set `JACK_CUA_DRIVER` in `.env` to the full executable path. When present, `jack.brain` writes its entry into `.agents/mcp_config.json` automatically on startup. Leave it unset if you don't need desktop UI automation.

---

## 10. Optional: Select a Specific Microphone

By default, Jack uses your Windows default input device. To pin a specific microphone (matched as a case-insensitive substring against MME input device names):

```powershell
uv run python -c "import sounddevice as sd; h = sd.query_hostapis(); [print(i, d['name']) for i, d in enumerate(sd.query_devices()) if d['max_input_channels'] > 0 and h[d['hostapi']]['name'] == 'MME']"
```

Set `JACK_MIC` in `.env` to a unique substring from the printed name (for example, `JACK_MIC=Blue Yeti`).

---

## 11. First-Run Verification Checklist

Run these checks in order to verify your installation end to end:

### 11.1 Automated Test Suite

```powershell
uv run pytest
```

Expected: all tests pass with no hardware or network access required.

### 11.2 Text-Only Smoke Test

```powershell
uv run python -m jack --quiet --no-mic
```

1. Confirm Jack prints its startup banner with your model name (e.g., `gemini-4-hydrogen-low`).
2. Type `hey` and confirm you receive a concise reply with token stats.
3. Type `open calculator` and confirm **Calculator** opens visibly and remains open.
4. Type `exit` to quit cleanly.

### 11.3 Voice Test (If Models Were Downloaded)

```powershell
uv run python -m jack
```

Press `Enter` on an empty prompt, speak *"What time is it?"*, pause briefly, and confirm:
- Jack transcribes your utterance (`you said> ...`).
- You hear the acknowledgment (if `JACK_ACK=on`) and the streamed Piper reply.

### 11.4 Detached App Launcher Check

```powershell
uv run python -m jack.launch calc
```

Expected: prints `Opened calc.` and exits `0`, and Calculator stays open.

### 11.5 Browser / Desktop App UI Check

```powershell
uv run python -m jack --ui --open
```

Or double-click [Jack.cmd](../Jack.cmd). Confirm:
- Jack prints `Jack UI on http://127.0.0.1:8775` and `Jack is ready.`
- A dedicated app window (or browser tab) opens and connects to `/ws`.
- Sending a prompt streams the response and records it in the History panel (`data/chats/`).

---

## 12. Optional: Enable Wake Word at Windows Sign-In

Once `tiny.en` is downloaded and the UI works:

```powershell
uv run python -m jack.wake --install
```

This creates `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Jack wake word.lnk` (using `pythonw.exe`, no console window) and starts the listener immediately.

Verify it is running and listening:

```powershell
Get-Content data\wake.log -Tail 20
```

Say *"Hey Jack"* to chime and listen, or *"Hey Jack, open Chrome"* to launch/send a request directly. To inspect everything `tiny.en` hears while tuning, temporarily set `JACK_WAKE_DEBUG=1` in `.env` and restart the listener.

---

## 13. Updating Jack

```powershell
git pull
uv sync

# If ui/ files changed:
cd ui
npm install
npm run build
cd ..
```

Restart any running Jack window and wake-word process so they regenerate `.agents/agents/jack.md` and pick up updated code.

---

## 14. Uninstalling

1. Remove the wake-word Windows Startup shortcut (if installed):
   ```powershell
   uv run python -m jack.wake --uninstall
   ```
2. Stop any running `python`/`pythonw` Jack or `jack.wake` processes and close the Jack app window.
3. Delete the repository folder (`jarvis_jack/`).
4. Optional: delete `%TEMP%\jack-error.log`.

---

## Next Steps

- Daily usage & troubleshooting → [User Guide](user-guide.md)
- All environment variables & CLI flags → [Configuration & CLI Reference](configuration.md)
- How token savings & fallback work → [Architecture Guide](architecture.md)
- Permission rules & fail-closed hook → [Security & Permissions Model](security.md)

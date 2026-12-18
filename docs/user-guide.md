# User Guide

This guide covers daily operation of Jarvis Jack across terminal, browser UI, app window, and hands-free wake-word modes, plus troubleshooting for common Windows issues.

---

## 1. Choosing a Mode

| Mode | Command | Best For |
| --- | --- | --- |
| **Terminal (Voice + Text)** | `uv run python -m jack` | Fast CLI use with spoken replies and push-to-talk via `Enter`. |
| **Terminal (Text Only)** | `uv run python -m jack --quiet --no-mic` | Silent work, environments without audio hardware or local speech models. |
| **Browser UI** | `uv run python -m jack --ui` | Visual history, clickable approval cards, live token counter, and animated Jack core at `http://127.0.0.1:8775`. |
| **Desktop App Window** | Double-click `Jack.cmd` (or `--ui --open`) | Dedicated Chrome/Edge `--app=` window (`1280×800`) without browser tabs. |
| **Hands-Free Wake Word** | `uv run python -m jack.wake --install` | Always-on *"Hey Jack..."* activation from anywhere on Windows. |

---

## 2. Voice Interaction

- **Push-to-talk (Terminal):** Press `Enter` on an empty prompt to start listening. Speak naturally and pause briefly (`JACK_STT_END_SILENCE`, default `0.6s`) to finish. Type `exit` or `quit` (or press `Ctrl+C`) to close.
- **Microphone button (UI):** Click the mic control to capture a single utterance.
- **Acknowledgments:** When `JACK_ACK=on`, Jack plays a short local line (*"On it."*, *"Got it."*, etc.) as soon as you finish speaking so you know the request was captured before `agy` responds.
- **Barge-in / Interruption:** Sending a new request, pressing `Enter`, resetting, or switching chats immediately stops current TTS playback.
- **Speech cleanup:** URLs are spoken as `"a link"`, and markdown markers/bullets are stripped before Piper synthesizes each sentence.
- **Multilingual input:** Jack's prompt instructs it to understand English and Latin-script Telugu words while replying concisely in English.

---

## 3. Hands-Free Wake Word

Start the listener manually or install it for Windows sign-in:

```powershell
uv run python -m jack.wake              # Run in foreground
uv run python -m jack.wake --install    # Add Startup shortcut + start in background
uv run python -m jack.wake --uninstall  # Remove Startup shortcut
```

### How Wake Phrases Work

- Recognizes `jack` (and variants like `jacky`, `jackie`, `jacko`, `jacku`) with common conversational fillers stripped (`hey`, `hi`, `hello`, `arey`, `ey`, `oi`, `ok`, `bro`, `buddy`, `please`, `ra`, `re`, `ga`, etc.).
- **Wake with request** (*"Hey Jack, open Chrome"*): If Jack's UI is running, sends the request directly over WebSocket. If Jack is closed, launches `Jack.cmd --listen` with `JACK_WAKE_REQUEST` set.
- **Wake only** (*"Hey Jack"*): Plays a short 880 Hz chime (`winsound.Beep`) and triggers listening immediately.
- **Single-instance & logging:** Protected by a lock on `127.0.0.1:8774`; events are written to `data/wake.log`. Set `JACK_WAKE_DEBUG=1` in `.env` to inspect what `tiny.en` hears.
- **Mic hot-plugging:** If your preferred `JACK_MIC` is disconnected at startup, `jack.wake` uses the Windows default mic and rechecks every 60 seconds.

---

## 4. Browser UI & Conversation History

- **Chat History:** Conversations are automatically saved in `data/chats/` as you interact. Open the history panel to browse, resume, or delete past sessions.
- **Session Resume:** Reopening a saved chat restarts `agy` with `--conversation <session_id>`, preserving context from that thread.
- **Token Tracking:** The UI accumulates `total_tokens` across turns in the active session and resets on **New chat** (`reset`).
- **Approvals:** When a tool call requires confirmation (e.g., deleting files, `git push`, reading `.env`, opening messaging/banking apps), a confirmation card appears with **Allow** / **Deny** controls.

---

## 5. Opening Windows Apps

Jack launches applications through [jack/launch.py](../jack/launch.py) instead of PowerShell `Start-Process`. You can also invoke it directly:

```powershell
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch chrome
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch chrome --new-window
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch calc
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch ms-settings:
& "D:/jarvis_jack/.venv/Scripts/python.exe" -m jack.launch "D:/jarvis_jack/README.md"
```

Supported targets include `App Paths` names (`chrome`, `msedge`), `PATH` executables (`notepad`, `calc`, `wt`), URI schemes (`ms-settings:`, `calculator:`), URLs, `.lnk` shortcuts, files, folders, and optional CLI flags.

---

## 6. Quota Fallback (Ollama)

When Antigravity reports a rate limit or exhausted quota:

1. Jack notifies you (and speaks the reset time if available).
2. If `JACK_FALLBACK=ollama` and Ollama is reachable on `JACK_OLLAMA_URL`, Jack switches to the configured local model (`llama3.2:3b` by default) for chat-only answers.
3. Local fallback **cannot** run tools, edit files, or open apps; it tells you what to run yourself.
4. Once the parsed reset time passes (or after 30 minutes if no timestamp was given), Jack automatically returns to Antigravity on your next message.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Antigravity CLI (agy) not found` | `agy.exe` is not on `PATH` or `~/.gemini/bin/agy.exe`. | Install Antigravity CLI, sign in with `agy login`, or set `JACK_AGY_EXE` in `.env`. |
| Apps don't open when Jack runs `Start-Process` | Running an older `.agents/agents/jack.md` prompt; `run_command` kills child processes on exit. | Restart Jack so it regenerates `.agents/agents/jack.md` with the `python -m jack.launch` instruction. |
| `UI not built. Run: cd ui && npm run build` | `ui/dist/` is missing. | Run `cd ui; npm install; npm run build`. |
| `Port 8775 is already in use` | Another Jack instance (or app) is bound to `8775`. | Close the existing instance, pass `--open` to bring up its window, or set `JACK_UI_PORT` in `.env`. |
| `Voice '...' not downloaded` | Missing Piper `.onnx` file in `models/piper/`. | Download the voice using `piper_tts.download_voices` (see [configuration.md](configuration.md)) or set `JACK_VOICE=off`. |
| `Speech input off: could not load Whisper` | Missing Whisper model in `models/whisper/`. | Ensure `base` (and `tiny.en` for wake word) is present in `models/whisper/`, or set `JACK_STT_MODEL=off`. |
| Wrong microphone selected | System default mic is used or `JACK_MIC` didn't match an MME device name. | Set `JACK_MIC` to a unique substring of your MME input device name. |
| `Local Ollama model failed... Is Ollama running?` | Quota fallback activated but Ollama isn't running or model isn't pulled. | Start Ollama and pull `JACK_OLLAMA_MODEL` (e.g., `ollama pull llama3.2:3b`), or set `JACK_FALLBACK=off`. |
| Wake word doesn't trigger | Listener not running, already locked, or low recognition confidence. | Check `data/wake.log`, enable `JACK_WAKE_DEBUG=1`, and confirm `models/whisper/` contains `tiny.en`. |
| `Jack.cmd` closes immediately | Startup error before UI opened. | Check `%TEMP%\jack-error.log` (automatically opened on non-zero exit). |

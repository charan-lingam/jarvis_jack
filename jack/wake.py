"""Wake word: say "jack" (hey jack, arey jack...) and Jack wakes."""

import argparse
import asyncio
import contextlib
import json
import logging
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time

import numpy as np
from dotenv import load_dotenv

from .config import ROOT, WHISPER_DIR
from .ears import FRAME, Endpointer, SileroVad, SoundDeviceMic, Status
from .launch import STARTUP_DIR, add_startup_shortcut, open_app_window

DEFAULT_PORT = 8775
LOCK_PORT = 8774
LAUNCH_GRACE_S = 90
MIC_RECHECK_S = 60
REQUEST_ENV = "JACK_WAKE_REQUEST"
LOG = ROOT / "data" / "wake.log"
STARTUP_LINK = STARTUP_DIR / "Jack wake word.lnk"
HINT = "Hey Jack. Jack."

log = logging.getLogger("jack.wake")

_WAKE = re.compile(r"\bjack(?:y|ie|o|u+)?\b", re.IGNORECASE)
_FILLER = {
    "hey", "hi", "hello", "arey", "are", "aree", "ey", "oi", "oye", "yo", "ok", "okay",
    "ra", "re", "ga", "bro", "buddy", "please", "you", "there", "ah", "oh", "uh", "um", "so",
}


def parse_wake(text: str) -> str | None:
    if not _WAKE.search(text):
        return None
    rest = _WAKE.sub(" ", text, count=1)
    words = re.findall(r"[\w']+|[^\w\s]", rest)
    edges = lambda w: not re.match(r"\w", w) or w.lower() in _FILLER  # noqa: E731
    while words and edges(words[0]):
        words.pop(0)
    while words and edges(words[-1]):
        words.pop()
    request = re.sub(r"\s+([^\w\s])", r"\1", " ".join(words)).strip(" ,.!?")
    return request if len(re.findall(r"\w+", request)) >= 2 else ""


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


async def _send_wake(port: int, request: str) -> None:
    from websockets.asyncio.client import connect

    async with connect(f"ws://127.0.0.1:{port}/ws", origin=f"http://127.0.0.1:{port}", open_timeout=3) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "wake", "text": request}))


def start_jack(request: str, listen: bool = True) -> None:
    env = {**os.environ, REQUEST_ENV: request}
    subprocess.Popen(
        f'cmd /c start "Jack" /min "{ROOT / "Jack.cmd"}"' + (" --listen" if listen else ""),
        cwd=ROOT,
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def beep() -> None:
    import winsound

    winsound.Beep(880, 120)


class Waker:
    def __init__(self, port: int):
        self.port = port
        self._launched_at = -LAUNCH_GRACE_S

    def wake(self, request: str) -> None:
        if port_open(self.port):
            if not request:
                beep()
            try:
                asyncio.run(_send_wake(self.port, request))
            except Exception as e:
                log.warning("Could not reach Jack on port %d: %s", self.port, e)
            return
        if time.monotonic() - self._launched_at < LAUNCH_GRACE_S:
            return
        self._launched_at = time.monotonic()
        start_jack(request)

    def open_ui(self) -> None:
        if port_open(self.port):
            open_app_window(f"http://127.0.0.1:{self.port}")
            return
        if time.monotonic() - self._launched_at < LAUNCH_GRACE_S:
            return
        self._launched_at = time.monotonic()
        start_jack("", listen=False)


def _transcribe(model, audio: np.ndarray) -> str:
    segments, _info = model.transcribe(
        audio,
        language="en",
        beam_size=1,
        initial_prompt=HINT,
        condition_on_previous_text=False,
        vad_filter=False,
    )
    return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()


def listen_loop(model, mic: SoundDeviceMic, waker: Waker, stop: threading.Event, debug: bool = False) -> None:
    import sounddevice as sd

    vad = SileroVad()
    ep = Endpointer(no_speech_timeout_s=float("inf"), max_s=8.0, end_silence_s=0.45)
    chunks: list[np.ndarray] = []
    q: queue.Queue[np.ndarray] = queue.Queue(maxsize=100)

    def reset():
        vad.reset()
        ep.__post_init__()
        chunks.clear()

    def callback(indata, frames, time_info, status):
        with contextlib.suppress(queue.Full):
            q.put_nowait(indata[:, 0].copy())

    while not stop.is_set():
        device = mic.device()
        with_default = device is None
        checked_at = time.monotonic()
        try:
            with sd.InputStream(
                device=device, samplerate=16000, channels=1, dtype="float32", blocksize=FRAME, callback=callback
            ):
                reset()
                while not stop.is_set():
                    if with_default and mic.name and time.monotonic() - checked_at >= MIC_RECHECK_S:
                        checked_at = time.monotonic()
                        if mic.device() is not None:
                            break
                    try:
                        frame = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    chunks.append(frame)
                    if ep.status is Status.WAITING and len(chunks) > 20:
                        del chunks[:-20]
                    status = ep.feed(vad(frame))
                    if status is Status.DONE:
                        start, end = ep.span()
                        audio = np.concatenate(chunks)[start:end]
                        reset()
                        text = _transcribe(model, audio)
                        if debug and text:
                            log.info("heard: %s", text)
                        req = parse_wake(text)
                        if req is not None:
                            log.info("wake: %r -> %r", text, req)
                            waker.wake(req)
        except Exception as e:
            log.warning("Mic loop error (%s), retrying in 3s", e)
            stop.wait(3)


def _acquire_lock(port: int) -> socket.socket | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def _setup_logging(verbose: bool) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(LOG, encoding="utf-8")]
    if verbose:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=handlers)


def install() -> int:
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        pythonw = Path(sys.executable)
    STARTUP_LINK.parent.mkdir(parents=True, exist_ok=True)
    add_startup_shortcut(STARTUP_LINK, pythonw, "jack.wake", ROOT, "Jack wake word listener")
    subprocess.Popen([str(pythonw), "-m", "jack.wake"], cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"Installed {STARTUP_LINK} and started Jack wake listener.")
    return 0


def uninstall() -> int:
    if STARTUP_LINK.exists():
        STARTUP_LINK.unlink()
        print(f"Removed {STARTUP_LINK}.")
    else:
        print("Jack wake listener was not installed in Startup.")
    return 0


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(prog="jack.wake")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if args.install:
        return install()
    if args.uninstall:
        return uninstall()

    lock = _acquire_lock(LOCK_PORT)
    if lock is None:
        return 0
    _setup_logging(verbose=bool(sys.stdout and sys.stdout.isatty()))

    from faster_whisper import WhisperModel

    stt = os.environ.get("JACK_WAKE_STT_MODEL", "tiny.en").strip() or "tiny.en"
    port = int(os.environ.get("JACK_UI_PORT", DEFAULT_PORT))
    mic = SoundDeviceMic(os.environ.get("JACK_MIC", "").strip() or None)
    debug = os.environ.get("JACK_WAKE_DEBUG", "0").strip() in {"1", "true", "on"}
    model = WhisperModel(stt, device="cpu", compute_type="int8", cpu_threads=2, download_root=str(WHISPER_DIR), local_files_only=True)
    stop = threading.Event()
    try:
        listen_loop(model, mic, Waker(port), stop, debug=debug)
    except KeyboardInterrupt:
        stop.set()
    finally:
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

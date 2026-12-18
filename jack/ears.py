"""Speech input: record one utterance from the mic, then transcribe locally on CPU."""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

import numpy as np

from .projects import Project

SAMPLE_RATE = 16000
FRAME = 512
FRAME_SECONDS = FRAME / SAMPLE_RATE

log = logging.getLogger("jack.ears")


class Status(Enum):
    WAITING = "waiting"
    SPEAKING = "speaking"
    DONE = "done"
    NOTHING = "nothing"


@dataclass
class Endpointer:
    start_threshold: float = 0.5
    end_threshold: float = 0.35
    min_speech_s: float = 0.15
    end_silence_s: float = 0.6
    no_speech_timeout_s: float = 6.0
    max_s: float = 30.0
    pad_s: float = 0.3

    def __post_init__(self):
        self.frames = 0
        self.status = Status.WAITING
        self._run = 0
        self._first = None
        self._last = None

    def _n(self, seconds: float) -> int:
        return max(1, round(seconds / FRAME_SECONDS))

    def feed(self, prob: float) -> Status:
        if self.status in (Status.DONE, Status.NOTHING):
            return self.status
        i = self.frames
        self.frames += 1

        if self.status is Status.WAITING:
            self._run = self._run + 1 if prob >= self.start_threshold else 0
            if self._run >= self._n(self.min_speech_s):
                self.status = Status.SPEAKING
                self._first = i - self._run + 1
                self._last = i
            elif self.frames >= self._n(self.no_speech_timeout_s):
                self.status = Status.NOTHING
            return self.status

        if prob >= self.end_threshold:
            self._last = i
        if i - self._last >= self._n(self.end_silence_s) or self.frames >= self._n(self.max_s):
            self.status = Status.DONE
        return self.status

    def span(self) -> tuple[int, int]:
        pad = round(self.pad_s / FRAME_SECONDS)
        start = max(0, self._first - pad) * FRAME
        end = min(self.frames, self._last + 1 + pad) * FRAME
        return start, end


class Vad(Protocol):
    def reset(self) -> None: ...
    def __call__(self, frame: np.ndarray) -> float: ...


class SileroVad:
    CONTEXT = 64

    def __init__(self):
        from faster_whisper.vad import get_vad_model

        self._session = get_vad_model().session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self.CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self._context, frame.reshape(1, -1).astype(np.float32, copy=False)], axis=1)
        out, self._h, self._c = self._session.run(None, {"input": x, "h": self._h, "c": self._c})
        self._context = x[:, -self.CONTEXT :]
        return float(out[0])


class Mic(Protocol):
    def frames(self, stop: threading.Event): ...


def pick_mic(name: str | None, devices, hostapis) -> int | None:
    if not name:
        return None
    want = name.lower()
    for i, d in enumerate(devices):
        if d["max_input_channels"] > 0 and want in d["name"].lower() and hostapis[d["hostapi"]]["name"] == "MME":
            return i
    return None


class SoundDeviceMic:
    def __init__(self, name: str | None = None):
        self.name = name
        self._warned = False

    def device(self) -> int | None:
        import sounddevice as sd

        return pick_mic(self.name, sd.query_devices(), sd.query_hostapis())

    def missing(self) -> bool:
        return bool(self.name) and self.device() is None

    def frames(self, stop: threading.Event):
        import sounddevice as sd

        device = self.device()
        if self.name and device is None and not self._warned:
            log.warning("Mic %r not found, using Windows' default input", self.name)
            self._warned = True
        elif device is not None:
            self._warned = False
        with sd.InputStream(
            device=device, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME
        ) as stream:
            while not stop.is_set():
                data, _overflowed = stream.read(FRAME)
                yield data[:, 0].copy()


def record_utterance(
    mic: Mic, vad: Vad, stop: threading.Event, endpointer: Endpointer | None = None
) -> np.ndarray | None:
    ep = endpointer or Endpointer()
    vad.reset()
    chunks = []
    with contextlib.closing(mic.frames(stop)) as stream:
        for frame in stream:
            chunks.append(frame)
            status = ep.feed(vad(frame))
            if status is Status.NOTHING:
                return None
            if status is Status.DONE:
                break
    if ep.status not in (Status.SPEAKING, Status.DONE):
        return None
    start, end = ep.span()
    return np.concatenate(chunks)[start:end]


class Transcriber(Protocol):
    def transcribe(self, audio: np.ndarray) -> str: ...


class WhisperTranscriber:
    def __init__(self, model: str, download_root: Path, language: str | None, hint: str = "", cpu_threads: int = 4):
        from faster_whisper import WhisperModel

        self._model = WhisperModel(
            model,
            device="cpu",
            compute_type="int8",
            cpu_threads=cpu_threads,
            download_root=str(download_root),
            local_files_only=True,
        )
        self._language = language
        self._hint = hint
        self.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32))

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _info = self._model.transcribe(
            audio,
            language=self._language,
            beam_size=1,
            initial_prompt=self._hint or None,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()


def vocabulary_hint(projects: list[Project]) -> str:
    terms = []
    for p in projects:
        spoken = [a for a in p.aliases if a.lower() != p.name.lower()]
        terms.append(f"{p.name} ({', '.join(spoken)})" if spoken else p.name)
    return "Jack. Projects: " + ", ".join(terms) + "." if terms else "Jack."


class Ears:
    def __init__(
        self, transcriber: Transcriber, vad: Vad | None = None, mic: Mic | None = None, end_silence_s: float | None = None
    ):
        self._transcriber = transcriber
        self._end_silence_s = end_silence_s
        self._vad = vad or SileroVad()
        self._mic = mic or SoundDeviceMic()

    async def hear(self, on_heard: Callable[[], None] | None = None) -> str:
        stop = threading.Event()
        try:
            ep = Endpointer() if self._end_silence_s is None else Endpointer(end_silence_s=self._end_silence_s)
            audio = await asyncio.to_thread(record_utterance, self._mic, self._vad, stop, ep)
        finally:
            stop.set()
        if audio is None:
            return ""
        if on_heard:
            on_heard()
        return await asyncio.to_thread(self._transcriber.transcribe, audio)

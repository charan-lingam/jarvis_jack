"""Spoken replies: local Piper TTS on the CPU, one sentence at a time."""

import asyncio
import logging
import random
import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

log = logging.getLogger("jack.voice")

ACK_LINES = ("On it.", "Got it.", "Right away.", "Checking.", "Sure.")

_URL = re.compile(r"https?://\S+")
_MARKDOWN = re.compile(r"[*_`#>|]+")
_BULLET = re.compile(r"^\s*(?:[-•]|\d+[.)])\s+", re.MULTILINE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
_BOUNDARY = re.compile(_SENTENCE_END.pattern + r"|\n+")


def clean_for_speech(text: str) -> str:
    text = _URL.sub("a link", text)
    text = _BULLET.sub("", text)
    text = _MARKDOWN.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text) if s.strip()]


def split_finished(text: str) -> tuple[str, str]:
    last = None
    for last in _BOUNDARY.finditer(text):
        pass
    if last is None:
        return "", text
    return text[: last.start()], text[last.end() :]


class Engine(Protocol):
    def synthesize(self, text: str) -> tuple[np.ndarray, int]: ...


class Player(Protocol):
    def play(self, samples: np.ndarray, sample_rate: int) -> None: ...
    def stop(self) -> None: ...


class SoundDevicePlayer:
    BLOCK_SECONDS = 0.1

    def __init__(self):
        self._stream = None
        self._rate = None
        self._stopped = threading.Event()

    def prepare(self, sample_rate: int) -> None:
        import sounddevice as sd

        if self._stream is None or self._rate != sample_rate:
            self.close()
            self._stream = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="int16")
            self._stream.start()
            self._rate = sample_rate

    def play(self, samples: np.ndarray, sample_rate: int) -> None:
        self._stopped.clear()
        self.prepare(sample_rate)
        block = int(sample_rate * self.BLOCK_SECONDS)
        for i in range(0, len(samples), block):
            if self._stopped.is_set():
                return
            self._stream.write(samples[i : i + block])

    def stop(self) -> None:
        self._stopped.set()

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None


class PiperEngine:
    def __init__(self, model: Path, speed: float = 1.0, expression: float | None = None):
        from piper_tts import PiperVoice, SynthesisConfig

        self._voice = PiperVoice.load(model)
        self._config = SynthesisConfig(length_scale=1 / speed, noise_scale=expression)
        self.sample_rate = self._voice.config.sample_rate
        self.synthesize("Ready.")

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        chunks = list(self._voice.synthesize(text, self._config))
        if not chunks:
            return np.zeros(0, dtype=np.int16), self._voice.config.sample_rate
        audio = np.concatenate([c.audio_int16_array for c in chunks])
        return audio, chunks[0].sample_rate


class Speaker:
    def __init__(self, engine: Engine, player: Player | None = None, acks: Sequence[str] = ()):
        self._engine = engine
        self._ack_lines = tuple(acks)
        self._acks: list[tuple[np.ndarray, int]] = []
        self._last_ack: int | None = None
        self._player = player or SoundDevicePlayer()
        self._generation = 0
        self._sentences: asyncio.Queue[tuple[int, str]] = asyncio.Queue()
        self._audio: asyncio.Queue[tuple[int, np.ndarray, int]] = asyncio.Queue(maxsize=2)
        self._pending = 0
        self._idle = asyncio.Event()
        self._idle.set()
        self._tasks: list[asyncio.Task] = []

    async def __aenter__(self) -> "Speaker":
        rate = getattr(self._engine, "sample_rate", None)
        if rate and hasattr(self._player, "prepare"):
            await asyncio.to_thread(self._player.prepare, rate)
        if self._ack_lines:
            self._acks = await asyncio.to_thread(lambda: [self._engine.synthesize(a) for a in self._ack_lines])
        self._tasks = [asyncio.create_task(self._synth_loop()), asyncio.create_task(self._play_loop())]
        return self

    async def __aexit__(self, *exc) -> None:
        self.stop()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if hasattr(self._player, "close"):
            self._player.close()

    def say(self, text: str) -> None:
        for sentence in split_sentences(clean_for_speech(text)):
            self._pending += 1
            self._idle.clear()
            self._sentences.put_nowait((self._generation, sentence))

    def ack(self) -> None:
        if not self._acks:
            return
        choices = [i for i in range(len(self._acks)) if i != self._last_ack] or [0]
        i = random.choice(choices)
        samples, rate = self._acks[i]
        try:
            self._audio.put_nowait((self._generation, samples, rate))
        except asyncio.QueueFull:
            return
        self._last_ack = i
        self._pending += 1
        self._idle.clear()

    def stop(self) -> None:
        self._generation += 1
        for q in (self._sentences, self._audio):
            while not q.empty():
                q.get_nowait()
        self._pending = 0
        self._idle.set()
        self._player.stop()

    async def wait_until_done(self) -> None:
        await self._idle.wait()

    def _finish_one(self, generation: int) -> None:
        if generation == self._generation:
            self._pending = max(0, self._pending - 1)
            if self._pending == 0:
                self._idle.set()

    async def _synth_loop(self) -> None:
        while True:
            generation, sentence = await self._sentences.get()
            if generation != self._generation:
                continue
            try:
                samples, rate = await asyncio.to_thread(self._engine.synthesize, sentence)
            except Exception:
                log.exception("Couldn't synthesize %r", sentence)
                self._finish_one(generation)
                continue
            if generation == self._generation:
                await self._audio.put((generation, samples, rate))

    async def _play_loop(self) -> None:
        while True:
            generation, samples, rate = await self._audio.get()
            try:
                if generation == self._generation and len(samples):
                    await asyncio.to_thread(self._player.play, samples, rate)
            except Exception:
                log.exception("Couldn't play audio")
            self._finish_one(generation)


class StreamedReply:
    def __init__(self, speaker: "Speaker | None"):
        self._speaker = speaker
        self._pending = ""
        self._streamed = False

    def feed(self, piece: str) -> None:
        if self._speaker is None:
            return
        self._streamed = True
        done, self._pending = split_finished(self._pending + piece)
        if done.strip():
            self._speaker.say(done.strip())

    def finish(self, text: str) -> None:
        if self._speaker is None:
            return
        rest = (self._pending if self._streamed else text).strip()
        if rest:
            self._speaker.say(rest)
        self._pending, self._streamed = "", False

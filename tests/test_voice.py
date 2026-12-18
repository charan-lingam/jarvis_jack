import asyncio
import numpy as np
import pytest

from jack.voice import Speaker, clean_for_speech, split_finished


def test_clean_for_speech_strips_markdown_and_urls():
    assert clean_for_speech("Check **this** at https://example.com/a/b") == "Check this at a link"


def test_split_finished_keeps_incomplete_sentence():
    done, rest = split_finished("First done. Second still")
    assert done == "First done."
    assert rest == "Second still"


class _FakeEngine:
    sample_rate = 16000

    def synthesize(self, text: str):
        return np.ones(160, dtype=np.int16), 16000


class _FakePlayer:
    def __init__(self):
        self.played = 0
        self.stopped = False

    def prepare(self, rate: int) -> None:
        pass

    def play(self, samples, rate) -> None:
        self.played += len(samples)

    def stop(self) -> None:
        self.stopped = True

    def close(self) -> None:
        pass


@pytest.mark.asyncio
async def test_speaker_speaks_and_waits():
    player = _FakePlayer()
    async with Speaker(_FakeEngine(), player=player, acks=("On it.",)) as spk:
        spk.ack()
        spk.say("Hello world. Second sentence.")
        await asyncio.wait_for(spk.wait_until_done(), 2)
    assert player.played >= 320

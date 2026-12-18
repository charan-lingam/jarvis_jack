from jack.ears import Endpointer, Status, pick_mic, vocabulary_hint
from jack.projects import Project


def test_endpointer_detects_speech_and_silence():
    ep = Endpointer(min_speech_s=0.06, end_silence_s=0.09, no_speech_timeout_s=1.0)
    assert ep.feed(0.1) is Status.WAITING
    assert ep.feed(0.9) is Status.WAITING
    assert ep.feed(0.9) is Status.SPEAKING
    for _ in range(4):
        st = ep.feed(0.05)
    assert st is Status.DONE
    start, end = ep.span()
    assert end > start


def test_pick_mic_prefers_mme():
    devices = [
        {"name": "Headset", "max_input_channels": 1, "hostapi": 0},
        {"name": "Headset", "max_input_channels": 1, "hostapi": 1},
    ]
    hostapis = [{"name": "WASAPI"}, {"name": "MME"}]
    assert pick_mic("headset", devices, hostapis) == 1


def test_vocabulary_hint_mentions_jack():
    hint = vocabulary_hint([Project("AI_OS", "D:/AI_OS", "Brain", ["ai os"])])
    assert hint.startswith("Jack.")
    assert "AI_OS (ai os)" in hint

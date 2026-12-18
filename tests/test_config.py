import pytest

from jack.config import DEFAULT_MODEL, ConfigError, load_settings


def test_defaults_pick_low_token_model(monkeypatch, tmp_path):
    fake_agy = tmp_path / "agy.exe"
    fake_agy.write_text("", encoding="utf-8")
    monkeypatch.setenv("JACK_AGY_EXE", str(fake_agy))
    monkeypatch.setenv("JACK_VOICE", "off")
    monkeypatch.setenv("JACK_STT_MODEL", "off")
    monkeypatch.delenv("JACK_MODEL", raising=False)
    s = load_settings()
    assert s.model == DEFAULT_MODEL == "gemini-4-hydrogen-low"
    assert s.agy_exe == fake_agy


def test_invalid_effort_raises(monkeypatch, tmp_path):
    fake_agy = tmp_path / "agy.exe"
    fake_agy.write_text("", encoding="utf-8")
    monkeypatch.setenv("JACK_AGY_EXE", str(fake_agy))
    monkeypatch.setenv("JACK_EFFORT", "ultra")
    with pytest.raises(ConfigError):
        load_settings()

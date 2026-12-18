"""Settings from .env and the environment."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
WHISPER_DIR = ROOT / "models" / "whisper"

CUA_DRIVER_EXE = Path.home() / "AppData/Local/Programs/Cua/cua-driver/bin/cua-driver.exe"
AGY_DEFAULT_EXE = Path.home() / ".gemini/bin/agy.exe"

EFFORTS = {"low", "medium", "high", "xhigh", "max"}
DEFAULT_MODEL = "gemini-4-hydrogen-low"


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    agy_exe: Path
    model: str | None
    effort: str | None
    workdir: Path
    projects_file: Path
    cua_driver_exe: Path | None
    voice_model: Path | None
    stt_model: str | None = None
    stt_language: str | None = "en"
    stt_end_silence: float = 0.6
    mic: str | None = None
    voice_speed: float = 1.15
    voice_expression: float = 0.8
    ack: bool = True
    ollama_model: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    cursor_theme: str | None = None


def find_agy() -> Path | None:
    """Locate the Antigravity CLI binary."""
    for candidate in (
        os.environ.get("JACK_AGY_EXE"),
        shutil.which("agy"),
        str(AGY_DEFAULT_EXE) if AGY_DEFAULT_EXE.exists() else None,
        os.environ.get("ANTIGRAVITY_AGENTAPI_EXE"),
    ):
        if candidate:
            p = Path(candidate)
            if p.exists():
                return p
    return None


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")

    agy = find_agy()
    if not agy or not agy.exists():
        raise ConfigError("Antigravity CLI (agy) not found. Install it or set JACK_AGY_EXE in .env.")

    effort = os.environ.get("JACK_EFFORT", "").strip() or None
    if effort is not None and effort not in EFFORTS:
        raise ConfigError(f"JACK_EFFORT must be one of {sorted(EFFORTS)}, not {effort!r}")

    cua_env = os.environ.get("JACK_CUA_DRIVER", "").strip()
    cua_path = Path(cua_env) if cua_env else CUA_DRIVER_EXE
    cua = cua_path if cua_path.exists() else None
    if cua_env and cua is None:
        raise ConfigError(f"cua-driver not found at {cua_path}. Fix JACK_CUA_DRIVER in .env.")

    voice_model = None
    voice = os.environ.get("JACK_VOICE", "en_US-lessac-medium").strip()
    if voice.lower() not in {"", "off", "none"}:
        voice_model = ROOT / "models" / "piper" / f"{voice}.onnx"
        if not voice_model.exists():
            raise ConfigError(
                f"Voice {voice!r} not downloaded. Run: uv run python -m piper_tts.download_voices "
                f"--download-dir models/piper {voice}   (or set JACK_VOICE=off)"
            )

    try:
        voice_speed = float(os.environ.get("JACK_VOICE_SPEED", "1.15"))
        voice_expression = float(os.environ.get("JACK_VOICE_EXPRESSION", "0.8"))
    except ValueError as e:
        raise ConfigError(f"JACK_VOICE_SPEED and JACK_VOICE_EXPRESSION must be numbers ({e})") from None
    if voice_speed <= 0:
        raise ConfigError("JACK_VOICE_SPEED must be above 0")

    ack = os.environ.get("JACK_ACK", "on").strip().lower() not in {"off", "0", "false", "no"}

    stt_model = os.environ.get("JACK_STT_MODEL", "base").strip()
    if stt_model.lower() in {"", "off", "none"}:
        stt_model = None
    try:
        stt_end_silence = float(os.environ.get("JACK_STT_END_SILENCE", "0.6"))
    except ValueError:
        raise ConfigError("JACK_STT_END_SILENCE must be a number of seconds") from None
    if not 0.2 <= stt_end_silence <= 3:
        raise ConfigError("JACK_STT_END_SILENCE must be between 0.2 and 3 seconds")
    stt_language = os.environ.get("JACK_STT_LANGUAGE", "en").strip().lower()
    if stt_language in {"", "auto"}:
        stt_language = None

    fallback = os.environ.get("JACK_FALLBACK", "ollama").strip().lower()
    if fallback not in {"ollama", "on", "off", "none", ""}:
        raise ConfigError(f"JACK_FALLBACK must be ollama or off, not {fallback!r}")
    ollama_model = os.environ.get("JACK_OLLAMA_MODEL", "llama3.2:3b").strip()
    if ollama_model.lower() in {"", "off", "none"} or fallback in {"off", "none"}:
        ollama_model = None
    ollama_url = os.environ.get("JACK_OLLAMA_URL", "http://127.0.0.1:11434").strip() or "http://127.0.0.1:11434"

    cursor_theme = os.environ.get("JACK_CURSOR_THEME", "off").strip()
    if cursor_theme.lower() in {"", "off", "none", "default"}:
        cursor_theme = None

    model = os.environ.get("JACK_MODEL", DEFAULT_MODEL).strip() or None

    return Settings(
        agy_exe=agy,
        model=model,
        effort=effort,
        workdir=Path(os.environ.get("JACK_WORKDIR", "D:/")),
        projects_file=ROOT / "projects.yaml",
        cua_driver_exe=cua,
        voice_model=voice_model,
        voice_speed=voice_speed,
        voice_expression=voice_expression,
        ack=ack,
        stt_model=stt_model,
        stt_language=stt_language,
        stt_end_silence=stt_end_silence,
        mic=os.environ.get("JACK_MIC", "").strip() or None,
        ollama_model=ollama_model,
        ollama_url=ollama_url,
        cursor_theme=cursor_theme,
    )

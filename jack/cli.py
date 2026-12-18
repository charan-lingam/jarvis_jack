"""Talk or type a request; Jack acts via Antigravity, prints, tracks tokens, and speaks."""

import argparse
import asyncio
import contextlib
import sys
from datetime import datetime

from .brain import Brain, BrainDied, Done, LimitHit, Partial, Text, ToolCall
from .config import WHISPER_DIR, ConfigError, load_settings
from .limits import LimitTracker, TokenUsage
from .local import handover
from .voice import StreamedReply

DIM, RESET = "\033[2m", "\033[0m"


async def confirm_in_terminal(action: str) -> bool:
    answer = await asyncio.to_thread(input, f"\n  Jack wants to {action}\n  Allow? [y/N] ")
    return answer.strip().lower() in {"y", "yes"}


async def open_speaker(settings, quiet: bool):
    if quiet or settings.voice_model is None:
        return None
    from .voice import ACK_LINES, PiperEngine, Speaker

    print(f"{DIM}Loading voice {settings.voice_model.stem}...{RESET}")
    engine = await asyncio.to_thread(
        PiperEngine, settings.voice_model, settings.voice_speed, settings.voice_expression
    )
    return await Speaker(engine, acks=ACK_LINES if settings.ack else ()).__aenter__()


async def open_ears(settings, no_mic: bool):
    if no_mic or settings.stt_model is None:
        return None
    from .ears import Ears, SoundDeviceMic, WhisperTranscriber, vocabulary_hint
    from .projects import load_projects

    print(f"{DIM}Loading speech-to-text ({settings.stt_model})...{RESET}")
    hint = vocabulary_hint(load_projects(settings.projects_file))
    try:
        transcriber = await asyncio.to_thread(
            WhisperTranscriber, settings.stt_model, WHISPER_DIR, settings.stt_language, hint
        )
        return Ears(transcriber, mic=SoundDeviceMic(settings.mic), end_silence_s=settings.stt_end_silence)
    except Exception as e:
        print(
            f"Speech input off: could not load Whisper {settings.stt_model!r} ({e}).",
            file=sys.stderr,
        )
        return None


async def listen(ears, speaker=None) -> str:
    print(f"{DIM}  listening...{RESET}", flush=True)
    try:
        text = await ears.hear(on_heard=speaker.ack if speaker else None)
    except Exception as e:
        print(f"  mic error: {e}", file=sys.stderr)
        return ""
    print(f"you said> {text}" if text else f"{DIM}  (heard nothing){RESET}")
    return text


def say(speaker, text: str) -> None:
    print(f"jack> {text}")
    if speaker:
        speaker.say(text)


async def run_turn(brain, text: str, speaker, totals: TokenUsage | None = None) -> tuple[LimitHit | None, bool, TokenUsage]:
    hit, acted = None, False
    turn_usage = TokenUsage()
    reply = StreamedReply(speaker)
    async for event in brain.ask(text):
        if isinstance(event, LimitHit):
            hit = event
        elif isinstance(event, Partial):
            reply.feed(event.text)
        elif isinstance(event, Text):
            print(f"jack> {event.text}")
            reply.finish(event.text)
        elif isinstance(event, ToolCall):
            acted = True
            name = event.name.removeprefix("mcp__cua-driver__").removeprefix("mcp_cua-driver_").removeprefix("cua-driver:")
            print(f"{DIM}  [{name}]{RESET}")
        elif isinstance(event, Done):
            turn_usage = event.usage
            tok_note = f" · {turn_usage.compact()}" if turn_usage.total_tokens else ""
            print(f"{DIM}  {event.seconds:.1f}s{tok_note}{RESET}")
            if event.error and not hit:
                print(f"  error: {event.error}", file=sys.stderr)
    return hit, acted, turn_usage


async def open_fallback(settings, stack: contextlib.AsyncExitStack):
    if not settings.ollama_model:
        return None
    from .local import OllamaBrain

    return await stack.enter_async_context(OllamaBrain(settings.ollama_model, settings.ollama_url))


async def main(quiet: bool, no_mic: bool) -> int:
    try:
        settings = load_settings()
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    speaker = await open_speaker(settings, quiet)
    ears = await open_ears(settings, no_mic)
    voice = speaker and settings.voice_model.stem or "text only"
    mic = ears and settings.stt_model or "off"
    model = settings.model or "default model"
    fallback_name = f"Ollama {settings.ollama_model}" if settings.ollama_model else "off"
    print(
        f"Jack ({model}, voice: {voice}, mic: {mic}, fallback: {fallback_name}). "
        "Ctrl+C or 'exit' to quit."
    )
    if ears:
        print("Press Enter to talk, or type a request.")

    tracker = LimitTracker()
    session_usage = TokenUsage()
    try:
        async with contextlib.AsyncExitStack() as stack:
            agy = await stack.enter_async_context(Brain(settings, confirm_in_terminal))
            fallback = await open_fallback(settings, stack)
            while True:
                try:
                    text = (await asyncio.to_thread(input, "\nyou> ")).strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if speaker:
                    speaker.stop()
                if not text and ears:
                    text = await listen(ears, speaker)
                if text.lower().strip(" .!?") in {"exit", "quit"}:
                    break
                if not text:
                    continue

                now = datetime.now()
                if tracker.check_reset(now):
                    print(f"{DIM}  Antigravity quota has reset: back on Antigravity.{RESET}")
                if tracker.limited(now) and fallback:
                    try:
                        _, _, usage = await run_turn(fallback, text, speaker)
                        session_usage = session_usage + usage
                    except BrainDied as e:
                        print(f"\n{e}", file=sys.stderr)
                    continue

                try:
                    hit, acted, usage = await run_turn(agy, text, speaker)
                    session_usage = session_usage + usage
                except BrainDied as e:
                    print(f"\n{e}", file=sys.stderr)
                    return 1
                if not hit:
                    continue

                tracker.hit(hit.limit, now)
                when = hit.limit.resets_text()
                until = f" until {when}" if when else ""
                print(f"{DIM}  {hit.limit.message}{RESET}")
                if not fallback:
                    say(speaker, f"Antigravity quota is used up{until}. Ask me again then.")
                    continue
                say(speaker, f"Antigravity quota spent{until}. {fallback.name}'s taking this one.")
                try:
                    _, _, fb_usage = await run_turn(fallback, handover(text, acted), speaker)
                    session_usage = session_usage + fb_usage
                except BrainDied as e:
                    print(f"\n{e}", file=sys.stderr)
    finally:
        if session_usage.total_tokens:
            print(f"{DIM}Session total: {session_usage.compact()}{RESET}")
        if speaker:
            with contextlib.suppress(Exception):
                await speaker.__aexit__(None, None, None)
    return 0


def run() -> None:
    parser = argparse.ArgumentParser(prog="jack")
    parser.add_argument("--quiet", action="store_true", help="text replies only, no voice")
    parser.add_argument("--no-mic", action="store_true", help="type requests only, no speech input")
    parser.add_argument("--ui", action="store_true", help="serve the browser UI instead of the terminal loop")
    parser.add_argument("--port", type=int, default=None, help="UI port (default 8775, or JACK_UI_PORT)")
    parser.add_argument("--open", action="store_true", help="with --ui: open Jack in its own window")
    parser.add_argument("--listen", action="store_true", help="with --ui: listen for one request once loaded")
    args = parser.parse_args()
    if args.ui:
        from . import server

        try:
            sys.exit(asyncio.run(server.main(args.quiet, args.no_mic, args.port, args.open, args.listen)))
        except KeyboardInterrupt:
            sys.exit(0)
    sys.exit(asyncio.run(main(args.quiet, args.no_mic)))

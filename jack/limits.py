"""Token usage tracking and Antigravity quota/rate-limit detection."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

_LIMIT_TEXT = re.compile(
    r"usage limit|rate limit|quota|resource_exhausted|too many requests|429|5-hour limit|weekly limit",
    re.IGNORECASE,
)
_ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?")
_RESETS = re.compile(r"resets\s+(?:at\s+)?(.+?)\s*(?:\(|$)", re.IGNORECASE)

RETRY_AFTER = timedelta(minutes=30)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cache_read_tokens: int = 0
    total_tokens: int = 0

    @classmethod
    def from_dict(cls, data: dict | None) -> "TokenUsage":
        if not isinstance(data, dict):
            return cls()
        return cls(
            input_tokens=int(data.get("input_tokens") or 0),
            output_tokens=int(data.get("output_tokens") or 0),
            thinking_tokens=int(data.get("thinking_tokens") or 0),
            cache_read_tokens=int(data.get("cache_read_tokens") or 0),
            total_tokens=int(data.get("total_tokens") or 0),
        )

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            thinking_tokens=self.thinking_tokens + other.thinking_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )

    def compact(self) -> str:
        """Short label like '1.5k tok (cache 1.1k)'."""
        def fmt(n: int) -> str:
            return f"{n / 1000:.1f}k" if n >= 1000 else str(n)

        base = f"{fmt(self.total_tokens)} tok"
        if self.cache_read_tokens > 0:
            return f"{base} ({fmt(self.cache_read_tokens)} cached)"
        return base


@dataclass(frozen=True)
class UsageLimit:
    message: str
    resets_at: datetime | None

    def resets_text(self) -> str:
        if self.resets_at:
            return self.resets_at.strftime("%I:%M %p").lstrip("0").replace(":00", "").lower().replace(" ", "")
        m = _RESETS.search(self.message)
        return m.group(1).strip() if m else ""

    def retry_at(self, now: datetime) -> datetime:
        return self.resets_at if self.resets_at and self.resets_at > now else now + RETRY_AFTER


def _parse_iso(text: str) -> datetime | None:
    m = _ISO_TIME.search(text)
    if not m:
        return None
    raw = m.group(0)
    try:
        if raw.endswith("Z"):
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone()
            return dt.replace(tzinfo=None)
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def usage_limit(event: dict) -> UsageLimit | None:
    """Return UsageLimit if an Antigravity stream-json event reports quota/rate exhaustion."""
    kind = event.get("event")
    if kind == "result":
        res = event.get("result") or {}
        if res.get("status") != "ERROR":
            return None
        text = str(res.get("error") or res.get("response") or "").strip()
    elif kind == "step_update":
        su = event.get("step_update") or {}
        if su.get("state") != "ERROR":
            return None
        text = str(su.get("error") or (su.get("tool_info") or {}).get("error", {}).get("message") or "").strip()
    else:
        return None

    if not text or not _LIMIT_TEXT.search(text):
        return None
    return UsageLimit(message=text, resets_at=_parse_iso(text))


class LimitTracker:
    """Tracks whether Antigravity is temporarily rate-limited so we can fall back to Ollama."""

    def __init__(self):
        self.limit: UsageLimit | None = None
        self._until: datetime | None = None

    def hit(self, limit: UsageLimit, now: datetime) -> None:
        self.limit = limit
        self._until = limit.retry_at(now)

    def limited(self, now: datetime) -> bool:
        return self._until is not None and now < self._until

    def check_reset(self, now: datetime) -> bool:
        if self._until is not None and now >= self._until:
            self._until = None
            self.limit = None
            return True
        return False

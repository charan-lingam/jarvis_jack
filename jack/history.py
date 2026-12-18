"""Chat history: saved conversations in data/chats/ so Jack can list, reopen, and resume."""

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ROOT

CHATS_DIR = ROOT / "data" / "chats"
RECORDED = {"user", "text", "tool", "error", "done"}
TITLE_LEN = 60
_ID = re.compile(r"^[0-9a-f]{32}$")


@dataclass
class Chat:
    id: str
    started: str
    updated: str
    title: str = ""
    session: str | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        turns = sum(1 for m in self.messages if m.get("type") == "user")
        return {"id": self.id, "title": self.title, "started": self.started, "updated": self.updated, "turns": turns}


def _now() -> str:
    return datetime.now().isoformat()


def make_title(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= TITLE_LEN else one_line[: TITLE_LEN - 1].rstrip() + "…"


class History:
    def __init__(self, root: Path = CHATS_DIR):
        self.root = root

    def _path(self, chat_id: str) -> Path | None:
        return self.root / f"{chat_id}.json" if _ID.match(chat_id) else None

    def new(self, session: str | None = None) -> Chat:
        now = _now()
        return Chat(id=uuid.uuid4().hex, started=now, updated=now, session=session)

    def record(self, chat: Chat, msg: dict[str, Any]) -> None:
        if msg.get("type") not in RECORDED:
            return
        if msg["type"] == "done" and not msg.get("error") and not msg.get("usage"):
            return
        if msg["type"] == "user" and not chat.title:
            chat.title = make_title(msg.get("text", ""))
        chat.messages.append(msg)
        chat.updated = _now()
        self.save(chat)

    def save(self, chat: Chat) -> None:
        if not chat.messages:
            return
        path = self._path(chat.id)
        if path is None:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(chat), ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.02)

    def load(self, chat_id: str) -> Chat | None:
        path = self._path(chat_id)
        if path is None or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return Chat(**{k: data[k] for k in Chat.__dataclass_fields__ if k in data})
        except (ValueError, TypeError, KeyError):
            return None

    def list(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        chats = (self.load(p.stem) for p in self.root.glob("*.json"))
        return sorted((c.summary() for c in chats if c), key=lambda s: s["updated"], reverse=True)

    def delete(self, chat_id: str) -> bool:
        path = self._path(chat_id)
        if path is None or not path.is_file():
            return False
        path.unlink()
        return True

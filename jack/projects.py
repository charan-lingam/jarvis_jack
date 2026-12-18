"""Project registry: which folders Jack knows and what they are for."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Project:
    name: str
    path: str
    about: str = ""
    aliases: list[str] = field(default_factory=list)


def load_projects(file: Path) -> list[Project]:
    if not file.exists():
        return []
    data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    projects = []
    for entry in data.get("projects", []):
        if not entry.get("name") or not entry.get("path"):
            raise ValueError(f"{file}: every project needs a name and a path, got {entry!r}")
        projects.append(
            Project(
                name=entry["name"],
                path=entry["path"],
                about=entry.get("about", ""),
                aliases=list(entry.get("aliases") or []),
            )
        )
    return projects


def render_registry(projects: list[Project]) -> str:
    """Compact one-line-per-project list for the system prompt."""
    lines = []
    for p in projects:
        aka = f" ({', '.join(p.aliases)})" if p.aliases else ""
        lines.append(f"- {p.name}{aka}: {p.path} — {p.about}")
    return "\n".join(lines)

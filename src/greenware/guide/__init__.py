"""Packaged agent guide, live discovery catalog, and Agent Skills (plain Markdown, LF-only)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SkillInfo:
    name: str
    description: str
    files: tuple[str, ...]
    sha256: str


def _skills_root():
    return files("greenware.guide").joinpath("skills")


def _parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, _, val = line.partition(":")
            out[key.strip()] = val.strip().strip('"').strip("'")
    return out


def skill_names() -> list[str]:
    """Sorted names of all packaged Agent Skills."""
    root = _skills_root()
    if not root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in root.iterdir()
        if entry.is_dir() and entry.joinpath("SKILL.md").is_file()
    )


def skill_files(name: str) -> dict[str, str]:
    """All UTF-8 text files inside one packaged skill, keyed by relative POSIX path."""
    root = _skills_root().joinpath(name)
    if not root.is_dir() or not root.joinpath("SKILL.md").is_file():
        raise KeyError(f"unknown skill {name!r}")
    out: dict[str, str] = {}

    def walk(node: Any, prefix: str) -> None:
        for entry in sorted(node.iterdir(), key=lambda p: p.name):
            rel = f"{prefix}/{entry.name}" if prefix else entry.name
            if entry.is_dir():
                walk(entry, rel)
            elif entry.is_file():
                out[rel] = entry.read_text(encoding="utf-8")

    walk(root, "")
    return out


SPECIALISTS = frozenset({"greenware-rig-animate", "greenware-retopologize", "greenware-humanoid"})


def list_skills(*, collection: bool = False, specialists: bool = False) -> list[SkillInfo]:
    """Three starter skills by default. Add production skills or request the full collection."""
    infos: list[SkillInfo] = []
    for name in skill_names():
        if not (collection or specialists) and name in SPECIALISTS:
            continue
        if not collection and name == "greenware-remix-asset":
            continue
        members = skill_files(name)
        meta = _parse_frontmatter(members["SKILL.md"])
        h = hashlib.sha256()
        for rel, content in sorted(members.items()):
            h.update(rel.encode("utf-8") + b"\0" + content.encode("utf-8") + b"\0")
        infos.append(
            SkillInfo(
                name=name,
                description=meta.get("description", ""),
                files=tuple(sorted(members)),
                sha256=h.hexdigest(),
            )
        )
    return infos


def read_skill(name: str, relative: str = "SKILL.md") -> str:
    """Read one file from a packaged skill."""
    members = skill_files(name)
    rel = Path(relative).as_posix()
    if rel not in members:
        raise KeyError(f"skill {name!r} has no file {relative!r}")
    return members[rel]

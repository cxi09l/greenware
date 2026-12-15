"""Paths in results: relative to the working directory when inside it, always with forward slashes."""
from __future__ import annotations

import os
from pathlib import Path


def shown(p: Path) -> str:
    p = Path(p).resolve()
    try:
        return p.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def resolve(p: str | os.PathLike) -> Path:
    return Path(p).expanduser().resolve()

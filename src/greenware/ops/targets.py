"""A workspace's targets: the engines and tools its assets are for (M1-59). They are written in
`.greenware/workspace.json`, and they say which engines `matrix` runs when none is named, and which target tools the
MCP server offers. External readers are opt-in."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from greenware.errors import GreenwareError

TARGETS = ("three", "blender", "unreal", "unity", "godot", "roblox")  # local programs discovery can check
DECLARED_TARGETS = (*TARGETS, "sbox")  # ModelDoc sources are exported without running an editor.
DEFAULT: tuple[str, ...] = ()
CHANGE = "greenware targets --use <target> [<target> ...]"


@dataclass(frozen=True)
class Declared:
    names: tuple[str, ...]
    chosen: bool  # the owner chose them; otherwise they are the default
    root: Path | None  # the workspace, if there is one

    @property
    def matrix_engines(self) -> tuple[str, ...]:
        """Default readers in matrix order. Studio is opt-in and s&box uses ModelDoc."""
        from greenware.matrix.engines import ENGINES

        return tuple(e for e in ENGINES if e in self.names)


def checked(names) -> tuple[str, ...]:
    """The targets a caller named, in a fixed order, once each."""
    wrong = [n for n in names if n not in DECLARED_TARGETS]
    if wrong or not names:
        said = f"no target called {wrong[0]!r}" if wrong else "targets was given no target"
        raise GreenwareError("BAD_ARGUMENT", said, f"name one or more of {', '.join(DECLARED_TARGETS)}")
    return tuple(t for t in DECLARED_TARGETS if t in names)


def declared(folder: Path | None = None) -> Declared:
    """The targets of the workspace a folder is in. A file that cannot be read counts as no choice made: the
    targets decide what is offered, and never whether an operation works."""
    from greenware.ops.revisions import workspace_of

    root = workspace_of((folder or Path.cwd()).resolve() / "_")
    if root is not None:
        try:
            names = json.loads((root / ".greenware" / "workspace.json").read_text(encoding="utf-8")).get("targets")
            known = [n for n in names if n in DECLARED_TARGETS] if isinstance(names, list) else []
            if known:
                return Declared(checked(known), True, root)
        except (OSError, ValueError, AttributeError, TypeError, GreenwareError):
            pass
    return Declared(DEFAULT, False, root)


def write(root: Path, names: tuple[str, ...]) -> None:
    """Change the targets an existing workspace declares, and nothing else in its file."""
    import os

    path = root / ".greenware" / "workspace.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    pending = path.with_name(f"workspace.{os.getpid()}.json")
    pending.write_text(json.dumps({**record, "targets": list(names)}, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(pending, path)


def engines(folder: Path | None = None) -> tuple[str, ...]:
    """The declared targets checked by a default matrix run."""
    return declared(folder).matrix_engines


def note(found: Declared) -> str:
    if not found.names:
        return f"none (external readers are optional). Choose with {CHANGE}"
    return (f"{', '.join(found.names)}" + ("" if found.chosen else " (the default)") + f"; to change them: {CHANGE}")


class TargetsResult(BaseModel):
    workspace: str
    targets: list[str]
    chosen: bool

    def text(self) -> str:
        return (f"{'workspace':<10} {self.workspace}/\n{'targets':<10} "
                f"{note(Declared(tuple(self.targets), self.chosen, None))}")


def targets(use: list[str] | None = None) -> TargetsResult:
    """Show this workspace's targets, or change them. A running MCP server lists the new targets' tools the next time
    it is asked.

    Args:
        use: what the assets are for from now on: three, blender, unreal, unity, godot, roblox, sbox.
    """
    from greenware.ops.paths import shown

    found = declared()
    if found.root is None:
        raise GreenwareError("NO_WORKSPACE", "targets belong to a workspace, and this folder is in none",
                             "run it in a workspace, or make one with greenware init")
    if use is not None:
        names = checked(use)
        try:
            write(found.root, names)
        except (OSError, ValueError, TypeError):
            raise GreenwareError("WORKSPACE_WRITE_FAILED", "could not change the workspace's targets",
                                 "check that .greenware/workspace.json can be read and written, then retry") from None
        found = declared()
    return TargetsResult(workspace=shown(found.root), targets=list(found.names), chosen=found.chosen)

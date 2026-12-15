"""Revisions: every build keeps its program, its parameters and its local inputs under its source id, in
.greenware/revisions/. Nothing is lost, and two edits can branch from one base (spec: The agent toolchain).

A revision is a folder named by its source id:
    revision.json   {"schema": "revision-1", "source", "entry", "params", "inputs": {name: digest}, "text"}
                    and for a scene "assets": [each asset's source id], its assets' programs being among the inputs
    <entry>         the program's normalized text
    inputs/<name>   each local input's bytes, as the bundle carries them
It is written whole into a temporary folder and renamed into place, so a reader never meets half of one, and
two builds of the same source share it. Reading one checks that its contents still give its source id.

Revisions belong to a workspace (made by `init`). A program built anywhere else keeps none, so a build never
leaves files beside a program in someone's repository, and `edit` there is refused (a proposal).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from greenware.bundle.storage import retry_sharing
from greenware.errors import GreenwareError

SCHEMA = "revision-1"
MARKER = Path(".greenware") / "workspace.json"


def workspace_of(program: Path) -> Path | None:
    """The workspace a program belongs to: the nearest folder holding .greenware/workspace.json, from the
    program's own folder up; None outside any. (The user's home has a .greenware/ of its own, for engine
    projects; it is not a workspace.)"""
    folder = program.resolve().parent
    for f in (folder, *folder.parents):
        if (f / MARKER).is_file():
            return f
    return None


def revisions_dir(program: Path) -> Path | None:
    workspace = workspace_of(program)
    return None if workspace is None else workspace / ".greenware" / "revisions"


@dataclass(frozen=True)
class Revision:
    source: str
    entry: str
    text: str
    params: dict
    inputs: dict[str, bytes]
    folder: Path
    assets: list[str] | None = None


def _text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _input_digests(inputs: dict[str, bytes], entry: str) -> dict[str, str]:
    """The digests the source id covers: every local input but the script lock, as the recipe takes them."""
    from greenware.run.recipe import _source_digest

    lock, scene = entry + ".lock", entry.endswith(".scene.gw.py")
    return {n: _source_digest(n, b, scene=scene) for n, b in sorted(inputs.items()) if n != lock}


def store(program: Path, text: str, recipe: dict, inputs: dict[str, bytes], *, history: bytes | None = None) -> Path | None:
    """Keep this build's revision in its workspace, if it is not kept already. Returns its folder, or None
    outside a workspace, where nothing is kept."""
    source = recipe["source"]
    root = revisions_dir(program)
    if root is None:
        return None
    final = root / source
    temp = root / f".{source[:16]}-{uuid.uuid4().hex[:12]}.tmp"
    try:
        if (final / "revision.json").is_file():
            if history is not None and not (final / "history.json").exists():
                # Older workspaces kept just the program. Add the first verified
                # history by an atomic link, without replacing a concurrent one.
                temp.mkdir()
                (temp / "history.json").write_bytes(history)
                try:
                    os.link(temp / "history.json", final / "history.json")
                except FileExistsError:
                    pass
            # Record reuse on the directory; the stored program, inputs and metadata are immutable.
            retry_sharing(os.utime, final, None)
            return final
        root.mkdir(parents=True, exist_ok=True)
        temp.mkdir()
        entry = program.name
        (temp / entry).write_bytes(text.encode("utf-8"))
        if history is not None:
            (temp / "history.json").write_bytes(history)
        for name, data in inputs.items():
            dest = temp / "inputs" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        meta = {"schema": SCHEMA, "source": source, "entry": entry, "params": recipe["params"],
                "inputs": _input_digests(inputs, entry), "text": _text_digest(text)}
        if "assets" in recipe:
            meta["assets"] = [asset["recipe"]["source"] for asset in recipe["assets"]]
        (temp / "revision.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8",
                                            newline="\n")
        try:
            retry_sharing(os.rename, temp, final)
        except OSError:
            if not (final / "revision.json").is_file():  # not another build's identical revision: a real failure
                raise
    except OSError as e:
        raise GreenwareError("REVISION_NOT_KEPT", f"could not keep revision {source[:8]}.. in "
                             f".greenware/revisions: {e.strerror or e}",
                             "check the workspace's .greenware folder can be written, and build again") from None
    finally:
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)
    return final


def load(program: Path, source: str) -> Revision:
    """The revision a source id names, checked against its id."""
    from greenware.bundle.ids import scene_source_id, source_id

    if not (len(source) == 64 and all(c in "0123456789abcdef" for c in source)):
        raise GreenwareError("BAD_ARGUMENT", "a source id is 64 lowercase hexadecimal digits",
                             "give the full source id a build or edit reported")
    root = revisions_dir(program)
    if root is None:
        raise GreenwareError("NO_WORKSPACE", f"{program.name} is not in a Greenware workspace, so no revision of it "
                             "is kept to edit from",
                             "make a workspace with init, keep the program in it, and build it there")
    folder = root / source
    try:
        meta = json.loads((folder / "revision.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise GreenwareError("NO_REVISION", f"no revision {source[:8]}.. is kept for this workspace",
                             "build the program, and edit from the source id its report gives") from None
    damaged = GreenwareError("REVISION_DAMAGED", f"revision {source[:8]}.. no longer gives its source id",
                             "build the program again, and edit from the new source id")
    try:
        entry, params = meta["entry"], meta["params"]
        text = (folder / entry).read_bytes().decode("utf-8")
        inputs = {}
        base = folder / "inputs"
        if base.is_dir():
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    inputs[f.relative_to(base).as_posix()] = f.read_bytes()
        digests = _input_digests(inputs, entry)
        own = (scene_source_id(text, params, digests, meta["assets"]) if "assets" in meta
               else source_id(text, params, digests))
        same = meta.get("schema") == SCHEMA and own == source
    except (KeyError, TypeError, OSError, UnicodeDecodeError):
        raise damaged from None
    if not same:
        raise damaged
    return Revision(source, entry, text, params, inputs, folder, meta.get("assets"))


def current_inputs(program: Path, names) -> dict[str, bytes | None]:
    """The named local inputs as they are now beside the program; None for one that is gone."""
    out = {}
    for name in names:
        path = program.parent / name
        out[name] = path.read_bytes() if path.is_file() else None
    return out


def matches(program: Path, rev: Revision, text: str) -> bool:
    """Whether the program, with its local inputs, is still as the revision kept it."""
    if rev.entry != program.name or rev.text != text:
        return False
    return _inputs_still(program, _input_digests(rev.inputs, rev.entry))


def _inputs_still(program: Path, kept: dict[str, str]) -> bool:
    """Whether each local input the source id covers is still beside the program, unchanged."""
    now = current_inputs(program, kept)
    return all(b is not None for b in now.values()) and _input_digests(now, program.name) == kept


def settings_for(program: Path, text: str, *, source: str | None = None) -> tuple[str, dict] | None:
    """Keep a revision's id and effective values together. An explicit bundle pins
    its own revision. A working copy selects the most recently built matching one.
    """
    from greenware.bundle.ids import scene_source_id, source_id
    from greenware.bundle.storage import relative_file
    from greenware.record.received import INDEX_BYTES, bounded

    root = revisions_dir(program)
    if root is None or not root.is_dir():
        return None
    digest = _text_digest(text)
    found = []
    for meta_path in root.glob("*/revision.json"):
        folder = meta_path.parent
        if folder.name.startswith(".") or (source is not None and folder.name != source):
            continue
        try:
            meta = json.loads(bounded(relative_file(root, f"{folder.name}/revision.json"), INDEX_BYTES))
            built_at = folder.stat().st_mtime_ns
            if (meta["schema"] != SCHEMA or meta["entry"] != program.name or meta["text"] != digest
                    or meta["source"] != folder.name or not isinstance(meta["params"], dict)):
                continue
            values, inputs = meta["params"], meta["inputs"]
            if not isinstance(inputs, dict):
                continue
            computed = (scene_source_id(text, values, inputs, meta["assets"]) if "assets" in meta
                        else source_id(text, values, inputs))
            if computed != folder.name:
                continue
            for member in inputs:
                relative_file(program.parent, member)
            if _inputs_still(program, inputs):
                found.append((built_at, computed, values))
        except (OSError, KeyError, TypeError, ValueError, RecursionError, GreenwareError):
            continue
    return max(found, key=lambda row: row[:2])[1:] if found else None

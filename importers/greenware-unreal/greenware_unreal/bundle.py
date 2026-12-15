"""Check the exact asset inputs before touching an Unreal project. Standard library only."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from .greenware_failed import check_values, refuse_failed
from .greenware_glb import Glb, read_glb
from .greenware_scene import _local


@dataclass
class AssetInput:
    sidecar: dict
    levels: list[Glb]
    # Interchange takes a file. Keep the original bytes only for a skin that needs no socket edits.
    skin_source: bytes | None = None


def _bad(reason):
    return ValueError(f"BAD_BUNDLE: {reason}. Rebuild the asset or copy the complete bundle again.")


def _record(path, kind):
    try:
        raw = _local(path).read_bytes()
        record = json.loads(raw)
        if not isinstance(record, dict):
            raise ValueError
    except (OSError, ValueError) as exc:
        raise _bad(f"missing or invalid {kind} {path.name}") from exc
    return record, hashlib.sha256(raw).hexdigest()


def read_asset(folder: Path, loaded: list | None = None) -> AssetInput:
    paths = list(folder.glob("*.gw.json"))
    if len(paths) != 1:
        raise _bad("expected one asset sidecar (*.gw.json)")
    path = paths[0]
    side, side_hash = _record(path, "sidecar")
    refuse_failed(side)
    check_values(side)
    name = side.get("asset")
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name)
            or path.name != f"{name}.gw.json" or side.get("greenware") != "sidecar-1"):
        raise _bad("invalid sidecar name, asset or format")
    if not isinstance(side.get("levels"), list) or not side["levels"]:
        raise _bad("the bundle has no mesh levels")
    inventory = f"{name}.files.json"
    if side.get("files") != inventory:
        raise _bad(f"expected the sidecar to name the file inventory {inventory}")
    manifest, _ = _record(folder / inventory, "file inventory")
    files = manifest.get("files")
    if manifest.get("greenware") != "files-1" or manifest.get("asset") != name or not isinstance(files, dict):
        raise _bad(f"invalid file inventory {inventory} for {name}")
    if files.get(path.name) != side_hash:
        raise _bad(f"{path.name} differs from the file inventory")

    asset = AssetInput(side, [])
    receipts = []
    for i, level in enumerate(side["levels"]):
        file = f"{name}.{i}.glb" if i else f"{name}.glb"
        if not isinstance(level, dict) or level.get("file") != file:
            raise _bad(f"expected {file} at level {i}")
        try:
            raw = _local(folder / file).read_bytes()
            glb = read_glb(raw)  # Give a damaged chunk's specific diagnosis before a digest mismatch.
        except FileNotFoundError:
            raise  # The saved-map recovery path distinguishes a missing level.
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            raise _bad(f"cannot read {file}: {exc}") from exc
        digest = hashlib.sha256(raw).hexdigest()
        if files.get(file) != digest:
            raise _bad(f"{file} differs from the file inventory")
        try:
            link = glb.json["asset"]["extras"]["greenware"]
        except (KeyError, TypeError):
            link = None
        if not isinstance(link, dict) or link.get("sidecar") != path.name or link.get("sha256") != side_hash:
            raise _bad(f"{file} does not link to this sidecar {path.name}")
        if i == 0 and side.get("skeleton") and not side.get("attachments"):
            asset.skin_source = raw
        asset.levels.append(glb)
        receipts.append({"file": file, "sha256": digest, "bytes": len(raw)})
    if loaded is not None:
        loaded.extend(receipts)
    return asset

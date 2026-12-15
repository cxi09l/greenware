"""For tests whose stand-in engines copy a kept receipt: what a real importer now reports from inside the engine,
the SHA-256 and byte length of each GLB file it loaded (ops/matrix.py checks them against the bundle's own)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path


def loaded(bundle: str | Path) -> list[dict]:
    """Each level's GLB in the bundle as an importer reports it: file, sha256, bytes."""
    bundle = Path(bundle)
    (sidecar,) = bundle.glob("*.gw.json")
    rows = []
    for level in json.loads(sidecar.read_bytes())["levels"]:
        data = (bundle / level["file"]).read_bytes()
        rows.append({"file": level["file"], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return rows


def launcher(folder: Path, script: Path) -> Path:
    """A file an engine setting can name, which runs `script` with this Python and the engine's own arguments:
    a .cmd file on Windows, an executable sh script elsewhere (Linux cannot run a .cmd file)."""
    if os.name == "nt":
        exe = folder / "stand_in_blender.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = folder / "stand_in_blender.sh"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return exe


def comparison(engine: str, bundle: str | Path, out: Path) -> dict:
    """Supply a known-good comparison for tests of other fields, never as native evidence.

    During the fake engine call matrix already pins the generation. Read that snapshot without
    acquiring the same lock a second time. The real comparator checks all three PNGs as usual.
    """
    from PIL import Image

    from greenware.bundle.read import _read_locked
    from greenware.matrix.names import expected_names
    from greenware.matrix.sheet import draw_reference

    held = _read_locked(Path(bundle).resolve(), None, False)
    names = {kind: [{"name": name, "parent": parent} for name, parent in pairs.items()]
             for kind, pairs in expected_names(held, engine).items()}
    views = {}
    for name, (pixels, _) in draw_reference(held).items():
        views[name] = f"sheet-{name}.png"
        Image.fromarray(pixels.astype("uint8")).save(out / views[name])
    return {"names": names, "sheet_views": views}


def blender_control(folder: Path, bundle: str | Path, monkeypatch) -> None:
    """A single read-only set of views for the child processes testing concurrent delivery."""
    from greenware.bundle.storage import bundle_session

    files = folder / "control"
    files.mkdir()
    receipt = json.loads(Path(os.environ["STAND_IN_KEPT"]).read_bytes())
    with bundle_session(Path(bundle)) as held:
        receipt.update(comparison("blender", held, files))
    path = files / "receipt.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")
    monkeypatch.setenv("STAND_IN_KEPT", str(path))


def vouch(receipt: Path, bundle: str | Path) -> None:
    """Add what the engine would vouch for to a copied receipt: the GLB files it loaded from `bundle` (and, for
    three.js, its plain viewer's load of level 0)."""
    data = json.loads(receipt.read_text(encoding="utf-8"))
    data.update(comparison(data["engine"], bundle, receipt.parent))
    data["loaded"] = loaded(bundle)
    if isinstance(data.get("plain"), dict):
        data["plain"]["loaded"] = data["loaded"][:1]
    receipt.write_text(json.dumps(data, indent=2), encoding="utf-8")


def native_paths(cmd: list[str], env: dict | None = None) -> tuple[Path, Path]:
    """The bundle and the output folder a native command was given (Blender's last two arguments, Unity's
    -greenwareBundle and -greenwareOut, Unreal's GREENWARE_UNREAL_ARGS)."""
    if "-greenwareOut" in cmd:
        return Path(cmd[cmd.index("-greenwareBundle") + 1]), Path(cmd[cmd.index("-greenwareOut") + 1])
    if env and "GREENWARE_UNREAL_ARGS" in env:
        args = json.loads(env["GREENWARE_UNREAL_ARGS"])
        return Path(args["bundle"]), Path(args["out"])
    return Path(cmd[-2]), Path(cmd[-1])

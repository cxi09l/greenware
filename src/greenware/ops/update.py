"""Update a native placement and verify it by reopening the saved scene."""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from pydantic import BaseModel

from greenware.errors import GreenwareError
from greenware.ops.paths import shown
from greenware.ops.table import operation


class UpdateResult(BaseModel):
    engine: str
    scene: str
    placement: str
    asset: str
    fingerprint: str
    changes: dict
    log: str
    reopened: bool

    def text(self):
        lines = [f"Updated {self.placement} in {self.scene}", f"Reopened in {self.engine}"]
        if rig := self.changes.get("rig"):
            if not self.reopened:
                lines = [f"Previewed {self.placement}. The saved scene is unchanged.",
                         f"Before  {rig['before']}", f"After  {rig['after']}",
                         "Stop here to cancel. Only after the artist approves these pictures, run update "
                         f"again with a new --out, omit --preview and give --approval {rig['approval']}"]
            verb = "Transferred" if self.reopened else "Proposed a transfer for"
            lines += [f"Kept {rig['exact']} vertices directly. {verb} {rig['affected']} vertices.",
                      f"{rig['unmatched_original']} original vertices have no direct match.",
                      f"Weight report  {rig['report']}"]
        if package := self.changes.get("shared_asset"):
            lines.append(f"Shared asset updated in the project copy  {package}")
        for name, delta in self.changes.get("attachments", {}).items():
            lines.append(f"  {name} moved {tuple(round(v, 6) for v in delta)} m in its parent frame")
        for name, action in self.changes.get("colliders", {}).items():
            lines.append(f"  collider {name} {action}")
        return "\n".join([*lines, f"log  {self.log}"])


def _phase(runner, command, request, scratch, phase):
    path = scratch / f"{phase}.request.json"
    receipt = scratch / f"{phase}.result.json"
    path.write_text(json.dumps({**request, "phase": phase, "receipt": str(receipt)}), encoding="utf-8")
    log = shown(runner.out / "log.txt")
    try:
        status = runner.run(command, phase, env={"GREENWARE_UPDATE_REQUEST": str(path)})
    except GreenwareError as exc:
        if exc.code != "ENGINE_TIMEOUT":
            raise
        raise GreenwareError(exc.code, exc.message, f"inspect the editor log at {log}") from exc
    output = runner.logs[-1]
    failed_log = any(token in output for token in ("Traceback (most recent call last):", "LogPython: Error:"))
    try:
        answer = json.loads(receipt.read_bytes())
    except (OSError, ValueError):
        answer = {}
    required = {"fingerprint", "pid", "placement", "root", "root_transform", "native_state", "changes"}
    if status or failed_log or not isinstance(answer, dict) or "error" in answer or not required <= answer.keys():
        why = answer.get("error") if isinstance(answer, dict) else ""
        if failed_log and not why:
            why = "the editor logged a Python error"
        raise GreenwareError("UPDATE_FAILED", f"{runner.engine} {phase} failed: {why or 'no successful engine receipt'}",
                             f"read {log} and correct the scene, placement or revision before retrying")
    return answer


@operation("update", targets=("blender", "unreal"))
def update(bundle: str, scene: str, engine: str, out: str,
           placement: str | None = None, map_path: str | None = None, original: str | None = None,
           preview: bool = False, approval: str | None = None) -> UpdateResult:
    """Apply a revised bundle to a placed asset and reopen the revised scene in a fresh native editor.

    Args:
        bundle: the revised Greenware author bundle folder. A runtime export lacks the records needed here.
        scene: source .blend file, or the .uproject containing the saved Unreal map.
        engine: blender or unreal.
        out: new folder for the revised scene or project copy. Keep it outside the source Unreal project.
        placement: exact Blender collection name or Unreal actor label. May be omitted for one matching placement.
        map_path: Unreal map package such as /Game/Maps/Workshop.
        original: original full author bundle or .gw.json for a skinned or legacy Blender placement.
                  For Unreal, the original bundle or its .gw.json can supply earlier contract names.
        preview: for a saved Blender rig, show proposed weights and posed pictures without saving a scene.
        approval: token from the artist-approved preview for this exact rig revision. Omit preview and use a new out.
    """
    from greenware.bundle.read import open_bundle
    from greenware.bundle.storage import path_lock
    from greenware.matrix.engines import engine_path, importers_root
    from greenware.matrix.placed import editor_arguments
    from greenware.matrix.run import Runner

    if engine not in {"blender", "unreal"}:
        raise GreenwareError("UNKNOWN_ENGINE", f"cannot update a placed scene in {engine}", "choose blender or unreal")
    if preview and approval is not None:
        raise GreenwareError("BAD_ARGUMENT", "preview and approval are separate steps",
                             "preview first, then give approval alone after the artist checks the pictures")
    if (preview or approval is not None) and (engine != "blender" or not original):
        raise GreenwareError("BAD_ARGUMENT", "weight previews and approval need Blender and the installed bundle",
                             "use engine blender and give original, or omit both preview and approval")
    source, destination = Path(scene).resolve(), Path(out).resolve()
    expected = ".blend" if engine == "blender" else ".uproject"
    if source.suffix.lower() != expected or not source.is_file():
        raise GreenwareError("BAD_SCENE", f"{scene} is not an existing {expected} file",
                             f"give the saved {expected} file containing the placement")
    if engine == "blender" and map_path is not None:
        raise GreenwareError("BAD_ARGUMENT", "map_path applies to Unreal",
                             "omit map_path when updating a Blender scene")
    if engine == "unreal" and (not map_path or not map_path.startswith("/Game/")
                               or any(s in (".", "..", "") for s in map_path[1:].split("/"))):
        raise GreenwareError("BAD_SCENE", "the Unreal map needs its /Game/ package name",
                             "give map_path such as /Game/Maps/Workshop")
    if engine == "unreal" and destination.is_relative_to(source.parent):
        raise GreenwareError("BAD_SCENE", "the output folder is inside the Unreal project",
                             "choose a sibling folder for the revised project copy")
    if destination.exists() or destination.is_symlink():
        raise GreenwareError("OUTPUT_EXISTS", f"{out} already exists", "give a new folder for the revised scene")
    exe, adapters = engine_path(engine), importers_root()
    destination.parent.mkdir(parents=True, exist_ok=True)
    log_dir = destination.parent / ".greenware-update-logs" / uuid4().hex
    log_dir.mkdir(parents=True)
    runner = Runner(engine, log_dir)
    with path_lock(destination, "scene-update"), ExitStack() as inputs:
        original_path = Path(original).resolve() if original else None
        if original_path is not None and (engine == "unreal" or original_path.is_dir() or (
                original_path.name.endswith(".gw.json") and original_path.with_name(
                    original_path.name[:-8] + ".files.json").is_file())):
            snapshot = Path(inputs.enter_context(TemporaryDirectory(prefix="gw-original-bundle-")))
            _snapshot_original(original_path, snapshot, blender=engine == "blender")
            original_path = next(snapshot.glob("*.gw.json")) if engine == "blender" else snapshot
        verified = inputs.enter_context(open_bundle(Path(bundle).resolve()))
        if (preview or approval is not None) and verified.skin is None:
            raise GreenwareError("BAD_ARGUMENT", "this bundle has no skinned mesh",
                                 "omit preview and approval for a static placement")
        with TemporaryDirectory(prefix=".greenware-update-", dir=destination.parent, ignore_cleanup_errors=True) as tmp:
            scratch = Path(tmp)
            # Keep the published folder and its staging folder at the same depth. Blender's remapped
            # relative references then resolve to the same files after the final rename.
            prepared = scratch
            if engine == "blender":
                saved = prepared / source.name
            else:
                project = prepared / "project"
                shutil.copytree(source.parent, project, ignore=_unreal_transient)
                saved = project / source.name
            worker = adapters / f"greenware-{engine}" / "update_placed.py"
            command = [str(exe), *editor_arguments(engine, saved, worker)]
            request = {"scene": str(source if engine == "blender" else saved), "output_scene": str(saved),
                       "asset": verified.asset, "fingerprint": verified.sidecar["fingerprint"],
                       "bundle": str(Path(bundle).resolve()), "placement": placement, "map_path": map_path,
                       "original": str(original_path) if original_path is not None else None}
            if engine == "blender" and verified.skin is not None:
                if not original_path:
                    raise GreenwareError("BAD_ARGUMENT", "a skinned asset needs its original installed bundle",
                                         "give original to preserve the artist's painted weights")
                request.update(preview=preview, approval=approval, source_hash=_digest(source),
                               generation=verified.generation)
            applied = _phase(runner, command, request, log_dir, "update")
            if not preview:
                reopened = _phase(runner, command, {**request, "scene": str(saved), "placement": applied["placement"]},
                                  log_dir, "reopen")
                if (applied["pid"] == reopened["pid"] or applied["root"] != reopened["root"]
                        or applied["native_state"] != reopened["native_state"]
                        or applied["root_transform"] != reopened["root_transform"]
                        or not (applied["fingerprint"] == reopened["fingerprint"] == verified.sidecar["fingerprint"])):
                    raise GreenwareError("UPDATE_FAILED", "the native placement differed after reopening",
                                         f"read {shown(log_dir / 'log.txt')} and inspect the revision")
            if "source_hash" in request:
                rig = applied["changes"].get("rig", {})
                required = {"report": "transfer.json"}
                if preview:
                    required.update(before="before.png", after="after.png")
                if (_digest(source) != request["source_hash"] or (preview and saved.exists())
                        or applied["fingerprint"] != request["fingerprint"]
                        or not rig.get("approval") or (approval is not None and rig["approval"] != approval)
                        or not all((prepared / name).is_file() for name in required.values())):
                    raise GreenwareError("UPDATE_FAILED", "the source or transfer evidence changed during update",
                                         "run a new preview with the current scene and revision")
                rig.update({k: shown(destination / name) for k, name in required.items()})
            relative = saved.relative_to(prepared)
            if destination.exists():
                raise GreenwareError("OUTPUT_EXISTS", f"{out} was created during the update", "choose a new folder")
            os.rename(prepared, destination)
    return UpdateResult(engine=engine, scene=shown(source if preview else destination / relative),
                        placement=applied["placement"], asset=request["asset"], fingerprint=applied["fingerprint"],
                        changes=applied["changes"], log=shown(log_dir / "log.txt"), reopened=not preview)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _snapshot_original(path: Path, snapshot: Path, *, blender=False) -> None:
    """Keep an inventory-verified original's geometry stable while the native editor checks it."""
    from greenware.bundle.read import open_bundle
    from greenware.bundle.storage import relative_file

    with open_bundle(path.parent if path.name.endswith(".gw.json") else path, older=True) as original:
        sidecar = f"{original.asset}.gw.json"
        if path.name.endswith(".gw.json") and path.name != sidecar:
            raise GreenwareError("BAD_ARGUMENT", f"{path.name} is not the original sidecar {sidecar}",
                                 "give the original bundle folder or its .gw.json")
        names = [sidecar, *(level["file"] for level in original.sidecar["levels"])]
        if blender and "files" in original.sidecar:
            names += [original.sidecar["files"], f"{original.asset}.parts.json"]
        for file in names:
            target = relative_file(snapshot, file)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(relative_file(original.path, file), target)


def _unreal_transient(directory, names):
    skipped = {".git", ".vs"}
    if any(name.endswith((".uproject", ".uplugin")) for name in names):
        skipped.update({"Saved", "Intermediate", "DerivedDataCache"})
    return skipped.intersection(names)

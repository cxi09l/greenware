"""Read the exact scene generation before creating editor objects. Standard library only."""
from __future__ import annotations

import hashlib
import json
import re
import stat

from .greenware_failed import check_values, refuse_failed
from .greenware_glb import read_glb


def _local(path):
    if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Expected a local scene file at {path.name}")
    return path


def _asset_sides(folder, rows, levels, loaded):
    seen = {}
    out = []
    for row in rows:
        name = row["asset"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name):
            raise ValueError("Invalid scene asset name")
        n = seen[name.casefold()] = seen.get(name.casefold(), 0) + 1
        wanted = "assets/" + name + (f".{n}" if n > 1 else "")
        if row["bundle"] != wanted:
            raise ValueError(f"Expected the scene's asset at {wanted}")
        _local(folder / "assets")
        asset_folder = _local(folder / wanted)
        path = _local(asset_folder / f"{name}.gw.json")
        raw = path.read_bytes()
        side = json.loads(raw)
        refuse_failed(side)
        check_values(side)
        digest = hashlib.sha256(raw).hexdigest()
        inventory = f"{name}.files.json"
        if (side.get("greenware") != "sidecar-1" or side["asset"] != name or side["fingerprint"] != row["fingerprint"]
                or side.get("files") != inventory or not side["levels"]):
            raise ValueError(f"The asset at {wanted} changed. Rebuild the scene.")
        manifest = json.loads(_local(path.parent / inventory).read_bytes())
        if (manifest.get("asset") != name or manifest.get("greenware") != "files-1"
                or manifest["files"].get(path.name) != digest):
            raise ValueError(f"Files at {wanted} differ from the inventory. Rebuild the scene.")
        glbs = []
        for i, lv in enumerate(side["levels"] if levels else side["levels"][:1]):
            file = f"{name}.{i}.glb" if i else f"{name}.glb"
            if lv["file"] != file:
                raise ValueError(f"Expected {file} at {wanted}. Rebuild the scene.")
            data = _local(path.parent / file).read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if manifest["files"].get(file) != sha:
                raise ValueError(f"Files at {wanted} differ from the inventory. Rebuild the scene.")
            glb = read_glb(data)
            pointer = glb.json["asset"].get("extras", {}).get("greenware", {})
            if pointer.get("sidecar") != path.name or pointer.get("sha256") != digest:
                raise ValueError(f"The GLB at {wanted} names a different sidecar. Rebuild the scene.")
            if levels:
                glbs.append(glb)
                if loaded is not None:
                    loaded.append({"file": f"{wanted}/{file}", "bytes": len(data), "sha256": sha})
        out.append((side, glbs) if levels else side)
    return out


def read_scene(folder, loaded=None, *, levels=False):
    (side_file,) = folder.glob("*.gw.json")
    raw = _local(side_file).read_bytes()
    side = json.loads(raw)
    refuse_failed(side)
    name = side["scene"]
    if (side.get("greenware") != "scene-sidecar-1" or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name)
            or side_file.name != f"{name}.scene.gw.json" or side["glb"] != f"{name}.scene.glb"
            or side["files"] != f"{name}.scene.files.json"):
        raise ValueError("Invalid scene sidecar or file names")
    files = json.loads(_local(folder / side["files"]).read_bytes())
    blob = _local(folder / side["glb"]).read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    side_hash = hashlib.sha256(raw).hexdigest()
    if (files["greenware"] != "scene-files-1" or files["scene"] != name or files["files"][side_file.name] != side_hash
            or files["files"][side["glb"]] != digest):
        raise ValueError("Scene files differ from the inventory. Rebuild the scene.")
    glb = read_glb(blob)
    pointer = glb.json["asset"]["extras"]["greenware"]
    scene = glb.json["scenes"][glb.json["scene"]]
    if pointer != {"sidecar": side_file.name, "sha256": side_hash} or scene["name"] != name:
        raise ValueError("The GLB belongs to a different scene or revision")
    keys = set()
    for place in side["placements"]:
        if "key" in place:
            key = place["key"]
            if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", key)
                    or key.casefold() in keys):
                raise ValueError("Invalid or duplicate scene placement key")
            keys.add(key.casefold())
    if loaded is not None:
        loaded.append({"file": side["glb"], "bytes": len(blob), "sha256": digest})
    return raw, side, glb, _asset_sides(folder, side["assets"], levels, loaded)

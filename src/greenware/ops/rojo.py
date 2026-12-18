"""Deterministic server ModuleScript for rigid props in unpublished local Play."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from greenware.errors import GreenwareError

_TAG = b"-- Greenware Local Play v1 "


def module(plan):
    from greenware.ops.roblox import _literal
    from greenware.ops.roblox_asset import core, source

    if plan.get("bones") or plan.get("base_maps"):
        raise GreenwareError("ROBLOX_UNSUPPORTED", "local Rojo supports rigid props without base maps",
                             "use editable for skinning or base maps, or use flat materials and vertex paint")
    data = json.dumps(plan, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    digest = hashlib.sha256(data.encode("ascii")).hexdigest()
    shared, sep, _ = core().partition("function GW.restore(model)")
    if not sep:
        raise RuntimeError("Studio importer no longer provides the local constructor")
    script = (shared + "\nlocal payload = " + _literal(data) + '\nlocal expected = "' + digest + '"\n'
              + source("rojo_loader.luau"))
    return script.encode("utf-8")


def _write(folder, script):
    from greenware.bundle.storage import relative_file

    path = relative_file(folder, "roblox/rojo.luau")
    content = _TAG + hashlib.sha256(script).hexdigest().encode("ascii") + b"\n" + script
    if len(content) > 195_000:
        raise GreenwareError(
            "ROBLOX_UNSUPPORTED",
            f"rigid prop exceeds the prototype's single-module size limit ({len(content):,} bytes, limit 195,000)",
            "split the prop, simplify or drop far-level geometry, or use the editable Studio import",
        )
    try:
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            last = path.read_bytes()
            if last == content:
                return path
            header, newline, body = last.partition(b"\n")
            if not newline or header != _TAG + hashlib.sha256(body).hexdigest().encode("ascii"):
                raise GreenwareError("BUNDLE_FILE_CONFLICT", "the local Rojo module was edited",
                                     "save your changes elsewhere and move the file before trying again")
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            staged = Path(temp)/"pending.tmp"
            staged.write_bytes(content)
            os.replace(staged, path)
    except OSError as exc:
        raise GreenwareError("BUNDLE_WRITE_FAILED", "could not write the Rojo module",
                             "check access to the bundle's roblox folder and retry") from exc
    return path


def prepare(bundle):
    from greenware.bundle.read import open_bundle
    from greenware.ops.paths import shown
    from greenware.ops.roblox import RobloxPreview
    from greenware.ops.roblox_asset import asset_plan

    with open_bundle(bundle, runtime=True) as stored:
        plan = asset_plan(stored)
        levels = plan["levels"]
        if any(p["values"] for row in levels for p in row["primitives"]):
            plan["skipped"].append("named vertex values in local Play")
        for field in json.loads(plan["gameplay_json"]):
            plan["skipped"].append(f"gameplay metadata in local Play: {field}")
        path = _write(stored.path, module(plan))
        return RobloxPreview(asset=stored.asset, bundle_generation=stored.generation, level=0, script=shown(path),
                             mesh_parts=sum(row["mesh_parts"] for row in levels), levels=len(levels),
                             triangles=sum(len(p["indices"])//3 for row in levels for p in row["primitives"]),
                             skipped=plan["skipped"], rojo_sha256=hashlib.sha256(path.read_bytes()).hexdigest())

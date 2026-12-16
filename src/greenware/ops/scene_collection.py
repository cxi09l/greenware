"""Collections keep a scene and all the revisions it actually placed together."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from greenware.bundle import history as ledger, runtime
from greenware.bundle.scene import asset_paths, generation, glb_name, inventory_name, record_name, sidecar_name
from greenware.bundle.storage import bad_bundle, relative_file
from greenware.bundle.write import _json_bytes
from greenware.errors import GreenwareError


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory_history(folder: Path, header: dict, *, budget=None):
    """Older scenes have no ledger. Earlier inputs live outside today's table of build inputs."""
    if "history" not in header:
        if "previous" in header:
            raise ValueError
        return None
    data = header["history"]
    rows = ledger.decode(_json_bytes(data), source=data["entries"][-1]["source"])
    if rows[-1]["asset"] != header["scene"]:
        raise ValueError
    if "previous" in header:
        prior = header["previous"]
        if (set(prior) != {"history_sources", "files"} or not isinstance(prior["files"], dict)
                or set(prior["files"]).intersection(header["files"])
                or ledger.history_files(folder, prior, rows, scene=True, budget=budget) != set(prior["files"])):
            raise ValueError
    return rows


def previous_rows(folder: Path, scene: str, source: str) -> list[dict]:
    """Trust no path from an earlier build. A damaged output may still be rebuilt from its workspace."""
    try:
        index = json.loads(relative_file(folder, inventory_name(scene)).read_bytes())
        if index.get("greenware") != "scene-files-1" or index["scene"] != scene:
            return []
        name = sidecar_name(scene)
        raw = relative_file(folder, name).read_bytes()
        if _digest(raw) != index["files"][name]:
            return []
        side = json.loads(raw)
        if side["scene"] != scene or side["source"] != source or "runtime" in index:
            return []
        rows = inventory_history(folder, index) or [ledger.root({**side, "asset": scene})]
        ledger.check_parents(side, rows)
        if rows[-1]["source"] == source and rows[-1]["fingerprint"] == side["fingerprint"]:
            return rows
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, GreenwareError, RecursionError):
        pass
    return []


def _portable_children(folder: Path, name: str):
    """A variant can move from seat.2 to seat. The bundle number never identifies its ancestry."""
    from greenware.bundle.storage import bundle_session
    from greenware.ops.scene_ops import _open

    if not (folder / inventory_name(name)).is_file():
        return {}
    with bundle_session(folder) as held:
        original = _open(held, name)
        return {(child.asset, child.sidecar["source"]): child.history for child in original.assets}


def _refresh_base(program, folder, files, side, run):
    """Continue only a verified local delivery of this exact layout and parameters."""
    from greenware.bundle.ids import canonical_json
    from greenware.bundle.scene import program_name
    from greenware.bundle.storage import bundle_session
    from greenware.ops.revisions import revisions_dir
    from greenware.ops.scene_ops import _read, _source

    name = side["scene"]
    root = revisions_dir(program)
    if (ledger._PARENT.get() is not None or run.received or run.origin or root is None
            or not (folder / inventory_name(name)).is_file() or program.parent == folder):
        return None
    try:
        with bundle_session(folder) as held:
            old = _read(held, name)
            if old.changed or not old.history or ledger.parents(old.history):
                return None
            last = old.history[-1]
            if last["source"] == side["source"]:
                return None
            entry = program_name(name)
            record = json.loads(old.held[record_name(name)])
            if (old.held[entry] != files[entry] or canonical_json(record["params"]) != canonical_json(run.recipe["params"])
                    or _source(old, record) != last["source"]
                    or previous_rows(held, name, last["source"]) != old.history):
                return None
            # The destination selects the branch. The immutable local record for a
            # source can have been created by a study before the delivery converged.
            local = relative_file(root, last["source"] + "/history.json")
            rows = ledger.decode(local.read_bytes(), source=last["source"])
            if relative_file(local.parent, program.name).read_bytes() != files[entry]:
                return None
            if rows != old.history:
                for row in old.history:
                    key = row["source"]
                    raw = relative_file(root, key + "/history.json").read_bytes()
                    ledger.decode(raw, source=key, side=row)
            return last["source"], old.generation
    except (OSError, GreenwareError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None  # ordinary builds can still repair a damaged delivery


def prepare(program, folder, files, side, run, drawn):
    """Keep the scene's original geometry and program record independent of credit and revision dates."""
    from greenware.ops.revisions import revisions_dir

    name = side["scene"]
    key = inventory_name(name)
    from contextlib import nullcontext
    refresh = _refresh_base(program, folder, files, side, run)
    with ledger.editing(program, refresh[0]) if refresh else nullcontext():
        raw = ledger.for_program(program, {**side, "asset": name}, folder, origin=run.origin)
    ledger.check_parents(side, json.loads(raw)["entries"])
    index = json.loads(files[key])
    index["history"] = json.loads(raw)
    locks = sorted(set(run.files) - run.covered.keys())
    if locks:
        index["script_locks"] = locks
    files[key] = _json_bytes(index)
    carried = _portable_children(program.parent, name)
    for made, one in zip(drawn, run.assets):
        bundle = made.bundle
        child = bundle["sidecar"]
        asset, source = child["asset"], child["source"]
        # A fetched copy can carry the exact chain outside the original workspace.
        previous = carried.get((asset, source))
        if not previous and run.origin:
            previous = run.origin["placed"].get(source)
        if not previous:
            previous = ledger._local(one.ran.path.parent, asset, source)
        base = revisions_dir(one.ran.path)
        if not previous and base is not None:
            kept = relative_file(base, source + "/history.json")
            if kept.is_file():
                previous = ledger.decode(kept.read_bytes(), source=source)
        if not previous and child.get("remixed_from"):
            from greenware.run.remix import origin

            base = origin(one.ran.text, one.inputs)["rows"]
            previous = [*base, ledger.root(child, parent=base[-1]["source"], when=ledger.today(), note="Remix")]
        if previous and previous[-1]["asset"] == asset:
            latest = {**previous[-1], "fingerprint": child["fingerprint"]}
            latest.pop("merge", None)
            if len(previous) > 1 or latest["authors"] or latest["licence"] != "NOASSERTION":
                ledger.attach(bundle, ledger.encode([*previous[:-1], latest]))
    return raw, generation(files[key], [d.bundle["generation"] for d in drawn]), refresh


@dataclass
class SceneDelivery:
    path: Path
    asset: str
    generation: str
    history: list[dict]
    sidecar: dict
    opened: object


def delivery(opened) -> SceneDelivery:
    from greenware.ops.scene_ops import _source

    found, side = opened.found, opened.side
    name = found.scene
    if found.changed or side.get("files") != inventory_name(name) or side.get("glb") != glb_name(name):
        raise bad_bundle("the scene's files differ from their inventory")
    if "runtime" not in side:
        try:
            if _source(found, json.loads(found.held[record_name(name)])) != side["source"]:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            raise bad_bundle("the recorded scene source does not match its inputs") from None
        output_id = _digest(found.held[glb_name(name)])
    else:
        output_id = side["output_id"]
    summary = {**side, "asset": name, "output_id": output_id}
    rows = found.history or [ledger.root(summary)]
    summary.update(authors=rows[-1]["authors"], licence=rows[-1]["licence"])
    return SceneDelivery(found.path, name, opened.generation, rows, summary, opened)


def copy_scene(found, dest, *, omit=(), history=None):
    from greenware.ops.library import _copy_files, _copy_members

    root = found.opened.found
    earlier = json.loads(root.header).get("previous", {}).get("files", {})
    members = {**root.listed, **earlier, inventory_name(root.scene): root.generation}
    _copy_files(root.path, dest, members, omit)
    for asset, path in zip(found.opened.assets, asset_paths(dest, found.opened.side["assets"])):
        if history is None:  # save and fetch must be exact
            _copy_members(asset, path)
        else:
            from greenware.ops.export import _full

            _full(asset, path, asset.history, history=history, credit=False)


def full(found, stage, rows, *, history, credit):
    from greenware.ops.export import _earlier

    index = json.loads(found.opened.found.header)
    omit = {} if history else index.pop("previous", {}).get("files", {})
    copy_scene(found, stage, omit=omit, history=history)
    if not history and not credit and not omit:
        return []
    index["history"] = json.loads(ledger.encode(rows))
    sources = []
    if history and len(rows) > 1:
        sources = _earlier(found, stage, rows, index.setdefault("previous", {"files": {}}))
    relative_file(stage, inventory_name(found.asset)).write_bytes(_json_bytes(index))
    return sources


def runtime_record(found, side):
    """Validate the placement data and lineage without inventing an author program on disk."""
    from greenware.record.scene import SceneRecord

    name = found.scene
    if (side["files"] != inventory_name(name) or side["glb"] != glb_name(name)
            or "program" in side or "record" in side or not ledger._DIGEST.fullmatch(side["output_id"])
            or any({"program", "params", "families"}.intersection(row) for row in side["assets"])):
        raise ValueError
    found.history = runtime.verified({**side, "asset": name}, found.listed,
                                     {sidecar_name(name), glb_name(name)}, allowed=True)
    return SceneRecord.model_validate({
        "greenware": "scene-1", "scene": name, "frame": side["frame"], "source": side["source"],
        "params": {}, "shared": {}, "environment": side.get("environment"), "targets": side.get("targets"),
        "assets": [dict(asset=r["asset"], source=r["source"], program="", params={}) for r in side["assets"]],
        "placements": [{k: v for k, v in p.items() if k in ("key", "asset", "at", "turn")} for p in side["placements"]],
    })


def game_copy(found, dest: Path, rows, *, compress=None, sizes=None):
    from greenware.bundle.read import parse_glb

    opened = found.opened
    name = found.asset
    side = {k: v for k, v in opened.side.items() if k in (
        "greenware", "scene", "fingerprint", "source", "frame", "glb", "files",
        "placements", "targets", "totals", "environment", "remixed_from")}
    side.update(runtime="runtime-1", authors=rows[-1]["authors"], licence=rows[-1]["licence"],
                lineage=runtime.lineage(rows), assets=[], output_id=found.sidecar["output_id"])
    originals = opened.side["assets"]
    if compress:
        side["compression"] = compress
    for row, child, path in zip(originals, opened.assets, asset_paths(dest, originals)):
        path.mkdir(parents=True)
        history = child.history or [ledger.root(child.sidecar)]
        runtime.write(child, path, history, compress=compress, sizes=sizes)
        public = {k: row[k] for k in ("asset", "source", "fingerprint", "bundle", "parts", "placed",
                                      "draw_calls", "triangles")}
        side["assets"].append({**public, "lineage": runtime.lineage(history)})
    raw = _json_bytes(side)
    relative_file(dest, sidecar_name(name)).write_bytes(raw)
    doc, binary = parse_glb(opened.found.held[glb_name(name)])
    roles = [mat.get("extras", {}).get("greenware_role") for mat in doc.get("materials", [])]
    runtime._only_render_extras(doc)
    for role, mat in zip(roles, doc.get("materials", [])):
        if role is not None:
            mat["extras"] = {"greenware_role": role}
    doc["asset"]["extras"] = {"greenware": {"sidecar": sidecar_name(name), "sha256": _digest(raw)}}
    glb = runtime.game_glb(doc, binary, compress, sizes)
    relative_file(dest, glb_name(name)).write_bytes(glb)
    checks = {sidecar_name(name): _digest(raw), glb_name(name): _digest(glb)}
    relative_file(dest, inventory_name(name)).write_bytes(_json_bytes(
        {"greenware": "scene-files-1", "runtime": "runtime-1", "scene": name, "files": checks}))

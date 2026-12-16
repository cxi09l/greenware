"""`picture`, `measure` and `check` on a scene's folder, out/<scene>/ (MS-03). No operation is added: each of the three
sends a scene's folder here, and an asset's bundle goes the way it always went.

What is read is checked first: the scene's own files against its files list (<scene>.scene.files.json), and each
asset's bundle under assets/ as an asset's bundle is read, its fingerprint the one the scene's sidecar records.

- `picture` draws the scene from each asset's full-detail mesh, placed by the transform of its placement's node in
  the scene's GLB, as the GLB shares that mesh. A skinned placement is drawn at rest: glTF moves its mesh (the
  placement's `mesh_node`) by its bones alone, which at rest stand where the placing node puts them. Each placement
  is a group named as its node is (`house.1`), so a view can aim at one. The scene's GLB holds full detail only, so a
  picture of a scene draws level 0. An asset's far levels are drawn from its own bundle.
- `measure` gives the totals, each asset's row, each placement's place and box, and the scene's box, from the
  sidecar and each asset's mesh at rest.
- `check` rebuilds the scene from its folder's own program, in a scratch folder, and compares the scene's
  fingerprint, its GLB and each asset's bundle. It runs the program only when this user built that scene (its source
  id) or the caller gives trust=True, as `check` of an asset does; it makes nothing trusted."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

PICTURE_TRIANGLES: int | None = None  # optional limit for hosts that impose a drawing budget
ASSETS_CHARS = 5000  # of a summary's JSON, for its asset rows; the rest are counted
PLACEMENTS_CHARS = 20_000  # of a summary's JSON, for its placement rows; the rest are counted
CHANGED_CHARS = 2400  # of check's JSON, for the names of changed files
CHECK_ASSETS_CHARS = 12_000  # of check's JSON, for its asset rows


def scene_of(folder: Path) -> str | None:
    """A scene's record or runtime sidecar is there and no asset's sidecar."""
    if not folder.is_dir():
        return None
    if any(not p.name.endswith(".scene.gw.json") for p in folder.glob("*.gw.json")):
        return None
    names = sorted(p.name.removesuffix(".scene.json") for p in folder.glob("*.scene.json"))
    if names:
        return names[0]
    return next((p.name.removesuffix(".scene.gw.json") for p in sorted(folder.glob("*.scene.gw.json"))), None)


def _again(folder: Path, scene: str) -> str:
    from greenware.ops.paths import shown

    return (f"save any local edits in {shown(folder)}, then build the scene again from its program, "
            f"{scene}.scene.gw.py, using the original source folder and another out folder such as out='recovered'")


def _extra_glbs(folder: Path, listed: dict) -> list[str]:
    """Flag stale geometry alongside the public GLBs. Leave an author's notes and pictures alone."""
    return sorted(p.name for p in folder.iterdir() if p.suffix.lower() == ".glb" and p.name not in listed)


@dataclass
class _Folder:
    path: Path
    scene: str
    listed: dict[str, str]  # each file the files list names, with its digest
    held: dict[str, bytes | None]  # each of those as it is now: None when it is missing
    changed: list[str]  # those that differ from the list
    generation: str  # the digest of the files list
    header: bytes
    history: list[dict] | None


def _read(folder: Path, scene: str, *, runtime: bool = False, inputs=None, inputs_only=False) -> _Folder:
    """The scene's own files, each against the files list. Caller holds the folder's lock."""
    from greenware.bundle.scene import glb_name, inventory_name, products, sidecar_name
    from greenware.ops.scene_collection import inventory_history
    from greenware.bundle.storage import relative_file
    from greenware.errors import GreenwareError

    name = inventory_name(scene)
    try:
        member = relative_file(folder, name)
        raw = inputs.read(member, index=True) if inputs else member.read_bytes()
        doc = json.loads(raw)
        listed = doc["files"]
        if inputs:
            inputs.check_count(listed)
        if "runtime" in doc:
            if (doc["runtime"] != "runtime-1" or set(listed) != {glb_name(scene), sidecar_name(scene)}
                    or set(doc) != {"greenware", "scene", "files", "runtime"}):
                raise ValueError
            required = set()
        else:
            required = set(products(scene)) - {name}
        if (doc.get("greenware") != "scene-files-1" or doc.get("scene") != scene or not isinstance(listed, dict)
                or name in listed or required - listed.keys()
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in listed.items())):
            raise ValueError
        history = inventory_history(folder, doc, budget=inputs)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, GreenwareError, RecursionError):
        raise GreenwareError("BAD_BUNDLE", f"the scene's files list, {name}, is missing or malformed",
                             _again(folder, scene)) from None
    if "runtime" in doc and not runtime:
        raise GreenwareError("RUNTIME_ONLY", "This game copy has no scene program or author record.",
                             "Use the original full scene folder here, or import the game copy with matrix.")
    held, changed = {}, []
    for file in listed:
        if inputs_only and file in (sidecar_name(scene), glb_name(scene)):
            continue
        try:
            member = relative_file(folder, file)
            data = (inputs.read(member) if member.is_file() else None) if inputs else member.read_bytes()
        except (OSError, GreenwareError) as exc:
            if isinstance(exc, GreenwareError) and exc.code == "BAD_RECORD":
                raise
            data = None
        held[file] = data
        if data is None or hashlib.sha256(data).hexdigest() != listed[file]:
            changed.append(file)
    if not inputs_only:
        changed.extend(_extra_glbs(folder, listed))
    return _Folder(folder, scene, listed, held, changed, hashlib.sha256(raw).hexdigest(), raw, history)


def _whole(found: _Folder, names: list[str]) -> None:
    """Refuse when one of these files differs from the files list: what is read must be what was built."""
    from greenware.errors import GreenwareError

    for name in names:
        if name in found.changed or name not in found.listed:
            raise GreenwareError("BAD_BUNDLE", f"{name} differs from the scene's files list",
                                 _again(found.path, found.scene))


@dataclass
class _Scene:
    """A scene's folder read and checked: its sidecar, its GLB, and each asset's bundle."""

    found: _Folder
    side: dict
    doc: dict  # the scene GLB's JSON
    assets: list  # bundle.read.Bundle of each asset, in the sidecar's order

    @property
    def generation(self):
        from greenware.bundle.scene import generation

        return generation(self.found.header, [a.generation for a in self.assets])


def _open(folder: Path, scene: str, *, runtime: bool = False, recover: bool = True) -> _Scene:
    from collections import Counter

    from greenware.bundle.read import expand_buffers, parse_glb, read_bundle, uses_meshopt
    from greenware.bundle.scene import asset_paths, glb_name, record_name, scene_fingerprint, sidecar_name
    from greenware.errors import GreenwareError
    from greenware.record.scene import SceneRecord

    found = _read(folder, scene, runtime=runtime)
    game = record_name(scene) not in found.listed
    _whole(found, [sidecar_name(scene), glb_name(scene)] + ([] if game else [record_name(scene)]))
    try:
        side = json.loads(found.held[sidecar_name(scene)])
        doc, _ = expand_buffers(*parse_glb(found.held[glb_name(scene)]), compressed=uses_meshopt(side))
        if side.get("greenware") != "scene-sidecar-1" or side.get("scene") != scene:
            raise ValueError
        pointer = doc["asset"]["extras"]["greenware"]
        if pointer != {"sidecar": sidecar_name(scene), "sha256": found.listed[sidecar_name(scene)]}:
            raise ValueError
        if game:
            from greenware.ops.scene_collection import runtime_record

            record = runtime_record(found, side)
        else:
            if "runtime" in side or side["fingerprint"] != scene_fingerprint(side):
                raise ValueError
            from greenware.bundle.history import check_parents
            check_parents(side, found.history or [])
            record = SceneRecord.model_validate_json(found.held[record_name(scene)])
        world = record.environment.model_dump(mode="json", exclude_none=True) if record.environment else None
        if side.get("environment") != world:
            raise ValueError
        if (record.scene != scene or record.source != side["source"]
                or len(record.assets) != len(side["assets"]) or len(record.placements) != len(side["placements"])):
            raise ValueError
        paths = asset_paths(folder, side["assets"])
        for place, p in zip(record.placements, side["placements"]):
            if (p["asset"] != place.asset or p["turn"] != list(place.turn) or p["at"] != list(place.at)
                    or p.get("key") != place.key
                    or type(p["node"]) is not int or not 0 <= p["node"] < len(doc["nodes"])):
                raise ValueError
            if place.key and doc["nodes"][p["node"]].get("name") != place.key:
                raise ValueError
    except GreenwareError as e:
        if e.code == "MISSING_PACKAGE":
            raise
        raise GreenwareError("BAD_BUNDLE", e.message, _again(folder, scene)) from None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise GreenwareError("BAD_BUNDLE", "the scene's sidecar or GLB is malformed", _again(folder, scene)) from None
    assets = []
    counts = Counter(p.asset for p in record.placements)
    totals = {"triangles": 0, "triangles_stored": 0, "draw_calls": 0}
    for i, (row, asset, path) in enumerate(zip(side["assets"], record.assets, paths)):
        bundle = read_bundle(path, runtime=game, recover=recover)
        if (row["asset"] != asset.asset or bundle.asset != asset.asset or row.get("source") != asset.source
                or bundle.sidecar.get("source") != asset.source
                or (game and (bundle.sidecar.get("runtime") != "runtime-1"
                              or bundle.sidecar.get("compression") != side.get("compression")
                              or row.get("lineage") != bundle.sidecar["lineage"]))
                or (not game and (row.get("program") != asset.program or row.get("params") != asset.params))
                or bundle.sidecar.get("fingerprint") != row.get("fingerprint")):
            raise GreenwareError("BAD_BUNDLE", f"{row['bundle']} is not the bundle the scene was built with",
                                 _again(folder, scene))
        prims = bundle.levels[0][1]
        triangles = sum(len(prim.indices) for prim in prims)
        if (row.get("placed") != counts[i] or row.get("triangles") != triangles
                or row.get("draw_calls") != len(prims) or row.get("parts") != len(bundle.sidecar["parts"])):
            raise GreenwareError("BAD_BUNDLE", f"the counts for {row['bundle']} differ from the scene's assets",
                                 _again(folder, scene))
        totals["triangles"] += triangles * counts[i]
        totals["triangles_stored"] += triangles
        totals["draw_calls"] += len(prims) * counts[i]
        assets.append(bundle)
    if side.get("totals") != totals:
        raise GreenwareError("BAD_BUNDLE", "the scene's totals differ from its placements", _again(folder, scene))
    # Check the history tip after the paths and counts so the refusal can name the broken field.
    if not game and found.history and any(found.history[-1].get(k) != side[k] for k in ("source", "fingerprint")):
        raise GreenwareError("BAD_BUNDLE", "the scene's history does not match this revision", _again(folder, scene))
    return _Scene(found, side, doc, assets)


def _held(folder: Path, scene: str) -> _Scene:
    from greenware.bundle.storage import bundle_session

    with bundle_session(folder) as held:
        return _open(held, scene)


# Where things are ---------------------------------------------------------------------------------------------------

def _boxes(opened: _Scene) -> list[tuple]:
    """Each placement's box in the scene's frame (metres, Z up), from its asset's mesh at rest turned and moved as the
    sidecar has it. A turn met before is not worked again."""
    import numpy as np

    from greenware.bundle.frame import from_gltf
    from greenware.draw.mesh import rotation

    points = [np.unique(from_gltf(np.concatenate([pos for _, pos, _ in b.at_rest(0)])), axis=0) for b in opened.assets]
    turned: dict[tuple, tuple] = {}
    out = []
    for p in opened.side["placements"]:
        key = (p["asset"], tuple(p["turn"]))
        if key not in turned:
            moved = points[p["asset"]] @ rotation(p["turn"]).T
            turned[key] = (moved.min(axis=0), moved.max(axis=0))
        low, high = turned[key]
        at = np.asarray(p["at"], dtype=float)
        out.append((low + at, high + at))
    return out


def _names(opened: _Scene) -> list[str]:
    return [opened.doc["nodes"][p["node"]].get("name", f"placement.{i}") for i, p in enumerate(opened.side["placements"])]


def _r(v) -> list[float]:
    return [round(float(x), 6) + 0.0 for x in v]


# measure --------------------------------------------------------------------------------------------------------------

class SceneMeasureResult(BaseModel):
    size: dict | None = Field(default=None, exclude_if=lambda v: v is None,
                              description="the full measure only, which has no size limit, as an asset's: `characters`, "
                                          "the length of this JSON answer, and `rows`, its assets, placements and "
                                          "targets")
    scene: str
    source: str
    fingerprint: str
    bundle_generation: str = Field(description="the digest of the scene's files list")
    totals: dict = Field(description="draw_calls and triangles drawn, every placement's at full detail, and "
                                     "triangles_stored, each distinct asset's once. A draw is one material of one "
                                     "copy's full-detail mesh")
    bounds: dict = Field(description="the scene's box in its frame (metres, Z up, front -Y): min, max and size")
    environment: dict | None = Field(default=None, exclude_if=lambda v: v is None,
                                     description="opt-in world settings, linear RGB, metres and Z up")
    targets: list[dict] = Field(default_factory=list, exclude_if=lambda v: not v,
                                description="each scene target against the totals, as the build checks it")
    assets: list[dict] = Field(description="each distinct asset: its bundle, how many times it is placed, one copy's "
                                           "draws and triangles (stored once; the scene draws them `placed` times), and "
                                           "the box of one copy in its own frame")
    assets_not_shown: int = Field(default=0, exclude_if=lambda v: not v)
    placements: list[dict] = Field(description="each placement in order: its node's name and number in the scene's "
                                               "GLB (and `mesh_node` for a skinned asset), its asset, at and turn as "
                                               "the program gave them, and its box (min, max) in the scene's frame")
    placements_not_shown: int = Field(default=0, exclude_if=lambda v: not v)
    rest: str = Field(default="", exclude_if=lambda v: not v,
                      description="only when the summary left rows out: how to read them all")

    def text(self) -> str:
        from greenware.ops.scene import placement_cost

        b = self.bounds
        lines = [f"{self.scene}   fingerprint {self.fingerprint[:4]}..   {len(self.assets) + self.assets_not_shown} "
                 f"assets   {len(self.placements) + self.placements_not_shown:,} placements",
                 f"totals   {self.totals['draw_calls']:,} draws   {self.totals['triangles']:,} triangles drawn   "
                 f"{self.totals['triangles_stored']:,} stored",
                 f"bounds   min {b['min']}   max {b['max']}   size {b['size']} m"]
        if self.environment:
            lines.append(f"world    {self.environment}")
        lines += [f"target   {t['message']}: {'met' if t['passed'] else 'missed, a warning'}" for t in self.targets]
        lines += [f"asset    {a['asset']}   {placement_cost(a['placed'], a['draw_calls'], a['triangles'])}   "
                  f"{a['bundle']}/"
                  for a in self.assets]
        if self.assets_not_shown:
            lines.append(f"         and {self.assets_not_shown} more assets")
        lines += [f"placed   {p['name']}   at {p['at']}   turn {p['turn']}   min {p['min']}   max {p['max']}"
                  for p in self.placements]
        if self.placements_not_shown:
            lines.append(f"         and {self.placements_not_shown:,} more placements")
        if self.rest:
            lines.append(self.rest)
        return "\n".join(lines)


def measure_scene(folder: Path, scene: str, gap, level: int, detail: str) -> SceneMeasureResult:
    import numpy as np

    from greenware.errors import GreenwareError
    from greenware.measure.report import cut_by_size
    from greenware.ops.paths import shown
    from greenware.ops.scene import asset_row, scene_targets

    if gap is not None:
        raise GreenwareError("BAD_ARGUMENT", "gap measures between two parts of one asset, and this is a scene",
                             f"measure the gap in that asset's own bundle, {shown(folder)}/assets/<asset>, or leave gap "
                             "out to measure the scene")
    if level != 0:
        raise GreenwareError("BAD_ARGUMENT", f"a scene's GLB holds full detail only, and level {level} was asked for",
                             f"leave level out for the scene, or measure an asset's far levels in its own bundle, "
                             f"{shown(folder)}/assets/<asset>")
    if detail not in ("summary", "full"):
        raise GreenwareError("BAD_ARGUMENT", f"unknown detail {detail!r}", "choose summary or full")
    opened = _held(folder, scene)
    side = opened.side
    boxes = _boxes(opened)
    names = _names(opened)
    low = np.min([b[0] for b in boxes], axis=0)
    high = np.max([b[1] for b in boxes], axis=0)
    assets = []
    for row, bundle in zip(side["assets"], opened.assets):
        lo, hi = bundle.bounds(0)
        assets.append({**asset_row(row), "min": _r(lo), "max": _r(hi)})
    placements = [{"name": name, "node": p["node"], **({"mesh_node": p["mesh_node"]} if "mesh_node" in p else {}),
                   **({"slots": p["slots"]} if "slots" in p else {}),
                   "asset": side["assets"][p["asset"]]["asset"], "at": p["at"], "turn": p["turn"],
                   "min": _r(lo), "max": _r(hi)}
                  for name, p, (lo, hi) in zip(names, side["placements"], boxes)]
    result = SceneMeasureResult(
        scene=scene, source=side["source"], fingerprint=side["fingerprint"],
        bundle_generation=opened.generation, totals=side["totals"],
        bounds={"min": _r(low), "max": _r(high), "size": _r(high - low)}, targets=scene_targets(side),
        assets=assets, placements=placements, environment=side.get("environment"))
    if detail == "full":
        result.size = {"characters": 0, "rows": len(assets) + len(placements) + len(result.targets)}
        while (chars := len(result.model_dump_json())) != result.size["characters"]:
            result.size["characters"] = chars
        return result
    result.assets, result.assets_not_shown = cut_by_size(assets, ASSETS_CHARS)
    result.placements, result.placements_not_shown = cut_by_size(placements, PLACEMENTS_CHARS)
    if result.assets_not_shown or result.placements_not_shown:
        result.rest = 'the summary left rows out: measure(bundle, detail="full") lists every one'
    return result


# picture ----------------------------------------------------------------------------------------------------------------

def picture_source(folder: Path, scene: str, *, opened: _Scene | None = None):
    """What `picture` draws a scene from: a bundle.read.Bundle of one level in which every placement's copy of its
    asset's full-detail mesh stands where the scene's GLB places it, each placement counted as one part; where each
    placement is (view.asks.Places); each placement's part, by its name; and the scene's files list."""
    import numpy as np

    from greenware.bundle.read import Bundle, ReadPrimitive, _quat_matrix, node_rest
    from greenware.errors import GreenwareError
    from greenware.ops.paths import shown
    from greenware.view.asks import Places

    if opened is None:
        opened = _held(folder, scene)
    side = opened.side
    drawn = side["totals"]["triangles"]
    if PICTURE_TRIANGLES is not None and drawn > PICTURE_TRIANGLES:
        raise GreenwareError(
            "SCENE_TOO_LARGE", f"the scene draws {drawn:,} triangles at full detail, and a picture of a scene draws at "
            f"most {PICTURE_TRIANGLES:,}",
            f"picture one of its assets on its own, {shown(folder)}/assets/<asset>, or build a scene that places fewer "
            "copies to picture it whole")
    names = _names(opened)
    boxes = _boxes(opened)
    materials, prims = [], []
    rested = [b.at_rest(0) for b in opened.assets]
    rest = [node_rest(b.levels[0][0]) if any(p.node for p, _, _ in rows) else {None: np.eye(4)}
            for b, rows in zip(opened.assets, rested)]
    for a, bundle in enumerate(opened.assets):
        for m in bundle.levels[0][0]["materials"]:
            materials.append({**m, "name": f"{a}:{m['name']}"})
    for i, p in enumerate(side["placements"]):
        node = opened.doc["nodes"][p["node"]]
        turn = _quat_matrix(node.get("rotation", [0, 0, 0, 1]))
        at = np.asarray(node.get("translation", [0, 0, 0]), dtype=float)
        for prim, pos, normals in rested[p["asset"]]:
            mark = np.zeros((len(pos), 2), dtype=np.float32)
            mark[:, 0] = i
            tangent = None
            if prim.tangents is not None:
                tangent = prim.tangents.copy()
                rotation = turn @ rest[p["asset"]][prim.node][:3, :3]
                tangent[:, :3] = tangent[:, :3] @ rotation.T
            prims.append(ReadPrimitive(f"{p['asset']}:{prim.material}", pos @ turn.T + at, normals @ turn.T,
                                       prim.uv0, {1: mark}, prim.indices, None, None, None, prim.base_image,
                                       prim.mr_image, prim.colors, normal_image=prim.normal_image,
                                       occlusion_image=prim.occlusion_image, tangents=tangent))
    sidecar = {"asset": scene, "triangles": drawn, "remixed_from": side.get("remixed_from", []),
               "parts": [{"id": i, "group": name} for i, name in enumerate(names)],
               "values": {"part": {"set": 1, "channel": "x"}}}
    stored = Bundle(folder, sidecar, [({"materials": materials, "nodes": [{}]}, prims)], opened.generation)
    low = np.min([b[0] for b in boxes], axis=0)
    high = np.max([b[1] for b in boxes], axis=0)
    places = Places(groups={name: box for name, box in zip(names, boxes)}, points={}, bounds=(low, high))
    members = {name: [i] for i, name in enumerate(names)}
    return stored, places, members, opened.found.listed


def picture_refusal(folder: Path, *, kind, level, overlays, views, reviews) -> str | None:
    """What a picture of a scene cannot do, refused before anything is read; returns the kind to draw."""
    from greenware.errors import GreenwareError
    from greenware.ops.paths import shown
    from greenware.view.asks import ATTACHMENT_KEYS

    asset = f"{shown(folder)}/assets/<asset>"
    if kind in reviews:
        raise GreenwareError("BAD_ARGUMENT", f"the {kind} review sheet is drawn of one asset, and this is a scene",
                             "give kind='orbit' or kind='sides', or views of your own, to picture the scene; or "
                             f"picture one asset's bundle, {asset}, for its review sheet")
    if level not in (None, 0):
        raise GreenwareError("BAD_ARGUMENT", f"a scene's GLB holds full detail only, and level {level} was asked for",
                             f"leave level out, or give level 0; to see an asset's far levels, picture its own bundle, "
                             f"{asset}")
    if overlays is not None or any(isinstance(v, dict) and set(ATTACHMENT_KEYS) & set(v) for v in views or []):
        raise GreenwareError("BAD_ARGUMENT", "overlays and attachment labels are drawn of one asset, and this is a "
                             "scene", f"leave them out to picture the scene, or picture one asset's bundle, {asset}, "
                             "with them")
    return kind


# check ------------------------------------------------------------------------------------------------------------------

class SceneCheckAsset(BaseModel):
    asset: str
    bundle: str
    ok: bool
    recorded: str = Field(description="the fingerprint its own sidecar records")
    files: str = Field(description="the fingerprint of its files as they are now")
    rebuilt: str = Field(description="the fingerprint of a fresh build")
    fault: str = Field(default="", exclude_if=lambda v: not v, description="why its bundle could not be read")


class SceneCheckResult(BaseModel):
    scene: str
    ok: bool = Field(description="the scene's files, its recorded fingerprint and a fresh build agree, and so does "
                                 "each asset's bundle and the kit's declared conventions")
    bundle: str
    program: str = Field(description="the program rebuilt: the folder's own copy")
    recorded: str = Field(description="the fingerprint the scene's sidecar records")
    files: str = Field(description="the fingerprint of the scene's sidecar as it is now")
    rebuilt: str = Field(description="the fingerprint of a fresh build")
    source_recorded: str
    source_rebuilt: str
    glb_recorded: str = Field(description="the SHA-256 of the scene's GLB in its files list")
    glb_files: str = Field(description="the SHA-256 of the scene's GLB as it is now")
    glb_rebuilt: str = Field(description="the SHA-256 of a fresh build's GLB")
    integrity: str = Field(description="match, or changed when a file differs from its files list")
    changed_files: list[str] = Field(description="the scene's own files and its assets' that differ from their files "
                                                 "lists, by their path from the scene's folder")
    changed_files_not_shown: int = Field(default=0, exclude_if=lambda v: not v)
    assets: list[SceneCheckAsset]
    assets_not_shown: int = Field(default=0, exclude_if=lambda v: not v)
    coherence: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    coherence_not_shown: int = Field(default=0, exclude_if=lambda v: not v)

    def text(self) -> str:
        fp = lambda x: (x[:4] + "..") if x else "none"  # noqa: E731
        lines = [f"{self.scene:<11} check {'passed' if self.ok else 'failed'}",
                 f"{'fingerprint':<11} recorded {fp(self.recorded)}   files {fp(self.files)}   rebuilt {fp(self.rebuilt)}",
                 f"{'source':<11} recorded {fp(self.source_recorded)}   rebuilt {fp(self.source_rebuilt)}",
                 f"{'glb':<11} recorded {fp(self.glb_recorded)}   files {fp(self.glb_files)}   rebuilt {fp(self.glb_rebuilt)}",
                 f"{'integrity':<11} {self.integrity}" + ("   " + ", ".join(self.changed_files) if self.changed_files else "")]
        if self.changed_files_not_shown:
            lines.append(f"{'':<11} and {self.changed_files_not_shown} more files")
        lines += [f"kit         {issue}" for issue in self.coherence]
        if self.coherence_not_shown:
            lines.append(f"kit         and {self.coherence_not_shown} more differences")
        for a in self.assets:
            lines.append(f"{'asset':<11} {a.asset}   {'agrees' if a.ok else 'differs'}   recorded {fp(a.recorded)}   "
                         f"files {fp(a.files)}   rebuilt {fp(a.rebuilt)}   {a.bundle}/" + (f"   {a.fault}" if a.fault else ""))
        if self.assets_not_shown:
            lines.append(f"{'':<11} and {self.assets_not_shown} more assets")
        lines.append(f"{'bundle':<11} {self.bundle}/")
        return "\n".join(lines)


def script_locks(found: _Folder, record: dict) -> set[str]:
    """Copy all script locks, but leave them outside the scene's source id."""
    program = f"{found.scene}.scene.gw.py"
    locks = {program + ".lock"} | {a["program"] + ".lock" for a in record["assets"]}
    # Two programs can yield one placed source. The record names the first but
    # their adjacent script locks are both outside the scene recipe's source id.
    recorded = json.loads(found.header).get("script_locks", [])
    if not isinstance(recorded, list) or any(
        not isinstance(n, str) or not n.endswith(".gw.py.lock") or n not in found.listed
        or n.removesuffix(".lock") not in found.listed for n in recorded
    ):
        raise ValueError
    locks.update(recorded)
    return locks


def _source(found: _Folder, record: dict) -> str:
    """The scene's source id worked from its folder: its program, every file it reads, its parameters and its
    assets' source ids. Nothing is run."""
    from greenware.bundle.ids import normalise_text, scene_source_id
    from greenware.bundle.scene import products
    from greenware.run.recipe import _source_digest

    program = f"{found.scene}.scene.gw.py"
    locks = script_locks(found, record)
    covered = {name: _source_digest(name, found.held[name], scene=True) for name in found.listed
               if name not in products(found.scene) and name not in locks}
    text = normalise_text(found.held[program].decode("utf-8"))
    return scene_source_id(text, record["params"], covered, [a["source"] for a in record["assets"]])


def _asset_files(folder: Path, bundle: str, asset: str):
    """An asset's bundle as its files are now, as `check` of an asset reads it: its recorded fingerprint, its files'
    fingerprint and its GLBs that changed. A bundle that cannot be read says why."""
    from greenware.bundle.ids import fingerprint
    from greenware.bundle.read import doc_nodes, inspect_changed_geometry
    from greenware.bundle.storage import file_inventory, relative_file
    from greenware.errors import GreenwareError
    from greenware.record.received import Inputs

    try:
        path = relative_file(folder, bundle)
        with inspect_changed_geometry(path, inputs=Inputs()) as (found, changed):
            side = found.sidecar
            nodes = doc_nodes(found.levels[0][0]) if found.levels else []
            files = fingerprint([prims for _, prims in found.levels], side, nodes=nodes, skin=found.skin)
            extra = _extra_glbs(path, {row["file"] for row in side["levels"]})
            if extra:  # an input file can itself be a GLB
                listed, _ = file_inventory(path, side["files"], asset, inputs=Inputs())
                extra = [name for name in extra if name not in listed]
            return side["fingerprint"], files, [f"{bundle}/{name}" for name in (*changed, *extra)], ""
    except GreenwareError as e:
        # An unreadable asset is a failed file check too. Name the damaged input when possible.
        moved = []
        try:
            path = relative_file(folder, bundle)
            listed, _ = file_inventory(path, f"{asset}.files.json", asset, inputs=Inputs())
            for name, digest in listed.items():
                member = relative_file(path, name)
                if not member.is_file():
                    moved.append(f"{bundle}/{name}")
                else:
                    with member.open("rb") as stream:
                        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                            moved.append(f"{bundle}/{name}")
        except (OSError, GreenwareError):
            pass
        return "", "", moved or [bundle], e.message


def verified_programs(held: Path, scene: str, snapshot: Path | None, *, inputs_only=False, trusted=False):
    """Verify the scene and optionally stage its programs for a check or trust decision."""
    from greenware.bundle.scene import products, program_name, record_name
    from greenware.bundle.storage import relative_file
    from greenware.errors import GreenwareError
    from greenware.record.received import Inputs

    program = program_name(scene)
    found = _read(held, scene, inputs=None if trusted else Inputs(), inputs_only=inputs_only)
    # What runs is the folder's own program and the files it reads, each as the files list has it, and the
    # record gives its parameters: any of them changed, and the scene cannot be rebuilt as it was built.
    inputs = [name for name in found.listed if name not in products(scene) or name in (program, record_name(scene))]
    _whole(found, inputs)
    try:
        record = json.loads(found.held[record_name(scene)])
        source = _source(found, record)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise GreenwareError("BAD_BUNDLE", "the scene's record is malformed", _again(held, scene)) from None
    if source != record.get("source"):
        raise GreenwareError("BAD_BUNDLE", "the scene's recorded source id is not the one its files give",
                             _again(held, scene))
    if found.history and found.history[-1]["source"] != source:
        raise GreenwareError("BAD_BUNDLE", "the history belongs to a different scene revision", _again(held, scene))
    if snapshot is None:
        return found, record, program
    for name in found.listed:
        if name in inputs and name != record_name(scene):
            target = relative_file(snapshot, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(found.held[name])
    return found, record, program


def check_scene(folder: Path, scene: str, trust: bool) -> SceneCheckResult:
    from greenware.bundle.scene import glb_name, sidecar_name
    from greenware.bundle.scene import scene_fingerprint
    from greenware.bundle.storage import bundle_session
    from greenware.errors import GreenwareError
    from greenware.measure.coherence import issues
    from greenware.measure.report import cut_by_size
    from greenware.ops.build import run_checked
    from greenware.ops.check import _check_directory
    from greenware.ops.paths import resolve, shown
    from greenware.ops.scene import _draw, run_scene, scene_files
    from greenware.ops.trust import require_source

    with bundle_session(folder) as held, _check_directory() as tmp:
        snapshot = Path(tmp).resolve()
        found, record, program = verified_programs(held, scene, snapshot, trusted=trust)
        execution = require_source(record["source"], held / program, trust, snapshot)
        # A verified scene covers every placed program. They inherit the same execution boundary.
        ran = run_checked(str(snapshot / program), record["params"], None, trust=True, what="check",
                          execution=execution)
        run = run_scene(ran, trust=True, what="check")
        drawn = _draw(run, run.record.shared, resolve("out"))
        differences, omitted = cut_by_size(issues(run, drawn), 4200)
        files, rebuilt = scene_files(ran, run, drawn)
        try:
            side = json.loads(found.held[sidecar_name(scene)] or b"")
            recorded, now = side["fingerprint"], scene_fingerprint(side)
        except (ValueError, KeyError, TypeError, AttributeError):
            recorded, now = "", ""
        glb = found.held[glb_name(scene)]
        changed = list(found.changed)
        if recorded:
            from greenware.bundle.history import check_parents
            check_parents(side, found.history or [])
        if found.history and found.history[-1]["fingerprint"] != recorded:
            from greenware.bundle.scene import inventory_name

            changed.append(inventory_name(scene))
        rows = []
        for d in drawn:
            asset = d.bundle["sidecar"]["asset"]
            mine, theirs, moved, fault = _asset_files(held, d.folder, asset)
            new = d.bundle["sidecar"]["fingerprint"]
            changed += moved
            rows.append(SceneCheckAsset(asset=asset, bundle=d.folder, recorded=mine, files=theirs, rebuilt=new,
                                        fault=fault, ok=not fault and not moved and mine == theirs == new))
    glb_rebuilt = hashlib.sha256(files[glb_name(scene)]).hexdigest()
    glb_now = hashlib.sha256(glb).hexdigest() if glb is not None else ""
    ok = (not changed and not differences and not omitted and recorded == now == rebuilt["fingerprint"] and glb_now == glb_rebuilt
          == found.listed.get(glb_name(scene)) and all(r.ok for r in rows))
    shown_changed, more = cut_by_size(changed, CHANGED_CHARS)
    shown_rows, left = cut_by_size([r.model_dump() for r in rows], CHECK_ASSETS_CHARS)
    return SceneCheckResult(
        scene=scene, ok=ok, bundle=shown(folder), program=shown(folder / program), recorded=recorded, files=now,
        rebuilt=rebuilt["fingerprint"], source_recorded=record["source"], source_rebuilt=run.record.source,
        glb_recorded=found.listed.get(glb_name(scene), ""), glb_files=glb_now, glb_rebuilt=glb_rebuilt,
        integrity="changed" if changed else "match", changed_files=shown_changed, changed_files_not_shown=more,
        assets=[SceneCheckAsset(**r) for r in shown_rows], assets_not_shown=left,
        coherence=differences, coherence_not_shown=omitted)

"""M2-08: the names an engine ends up with, asked from inside it, against the sidecar's.

Each receipt's `names` lists, as the engine names them after import (a proposal):
- `nodes`: the asset's own node and each moving part's node, each with the node it hangs from;
- `slots`: each material slot, over every level;
- `attachments`: each attachment point, with the node (or bone) it rides in;
- `colliders`: each collision shape, with the node or bone it rides on, or the asset's own node;
- `not_reported`: a kind the engine has no such thing for, with the reason.

The comparison names each difference plainly: missing, extra, renamed (one missing and one extra in the same
place), wrong parent, or a name the engine holds more than once. A kind an engine does not report is "not
reported" in the answer, never an equal.
"""
from __future__ import annotations

from collections import Counter

from greenware.bundle.read import Bundle

KINDS = ("nodes", "slots", "attachments", "colliders")
LABEL = {"nodes": "node", "slots": "material slot", "attachments": "attachment point", "colliders": "collider"}

# What each engine reads for each kind, and where it has no such thing, why. One place: the catalogue's matrix entry
# and the receipts' `not_reported` say the same (tests/test_matrix_names.py holds the two to one table).
NATIVE = {
    "blender": {
        "nodes": "each object's own name and its parent object's",
        "slots": "the name of the material in each slot (Blender's slots have no names of their own; Greenware's own "
                 "material is named for its role, with _TwoSided where both faces draw)",
        "attachments": "each attachment point's empty, and the object or bone it is parented to",
        "colliders": "each collision object's own name, which greenware-blender makes <asset>_collision_<group> (Blender's "
                     "object names are shared by the whole file; a collider's own name is kept only as data on the "
                     "object), and the object or bone it is parented to",
    },
    "godot": {
        "nodes": "each node's own name and its parent node's",
        "slots": "each mesh surface's own name, which Godot's glTF import takes from the surface's material, so it "
                 "stays the slot's name when the project's own material is bound there",
        "attachments": "each attachment point's Marker3D, and the node or bone it rides in",
        "colliders": "each CollisionShape3D's own name, and the node or bone it rides on",
    },
    "three": {
        "nodes": "each Object3D's own name and its parent's",
        "slots": "the name of each mesh's material. three.js keeps no slot apart from its material: where the "
                 "project's own material is bound, the slot's name is the one greenware-three recorded on the mesh "
                 "at import (userData.greenwareSlot), not one three.js holds",
        "attachments": "each attachment point's Object3D, and the object or bone it rides in",
        "colliders": "each collision Object3D's own name, and the object or bone it rides on",
    },
    "unity": {
        "nodes": "each GameObject's own name and its parent's",
        "slots": "the name of each renderer's material. Unity's slots are the renderer's unnamed material list: "
                 "where the project's own material is bound, the slot's name is the one greenware-unity recorded at "
                 "import (its GreenwareMaterials component), not one Unity holds",
        "attachments": "each attachment point's Transform, and the Transform it rides in",
        "colliders": "each collider's GameObject name, and the Transform or bone it rides on",
    },
    "unreal": {
        "nodes": "the static or skeletal mesh's own name, and each moving part's component and the component it is "
                 "attached to",
        "slots": "each material slot's own name on the mesh, for the slots some section of some far level draws "
                 "with. A slot the importer kept from an earlier revision (it keeps slot indices across revisions), "
                 "which nothing draws now, is listed apart as unused_slots and shown as a note, not a mismatch",
        "attachments": "each socket's name, and the mesh or bone it is on",
        "colliders": "each collision shape's own name in the mesh's body, or its component's tag, and the component or "
                     "bone it rides on",
    },
}


def expected_names(bundle: Bundle, engine: str) -> dict[str, dict[str, str | None]]:
    """What the sidecar says each kind holds: {name: the name it hangs from}. Material slots have no parent."""
    side = bundle.sidecar
    asset = bundle.asset
    nodes: dict[str, str | None] = {asset: None}
    for j in side.get("joints", []):
        nodes[j["node"]] = j["parent"]
    used = sorted({p.material for _, prims in bundle.levels for p in prims})
    if engine == "blender":  # Blender's slot is known by its material, named for the role (compare.slot_role_names)
        from greenware.matrix.compare import slot_role_names

        roles = slot_role_names(bundle)
        slots = {roles.get(m, m): None for m in used}
    else:
        slots = {m: None for m in used}
    attachments = {a["node"]: a["parent"] for a in side.get("attachments", [])}
    shapes = side.get("gameplay", {}).get("collision", [])
    if engine == "blender":  # Blender's object is named for the asset and the group; a collider's name is kept as data
        colliders = {f"{asset}_collision_{c['group']}": (c.get("node") or c.get("bone") or asset) for c in shapes}
    else:
        colliders = {(c.get("name") or c["group"]): (c.get("node") or c.get("bone") or asset) for c in shapes}
    return {"nodes": nodes, "slots": slots, "attachments": attachments, "colliders": colliders}


def _rows(got, kind: str) -> list[tuple[str, str | None]] | None:
    """An engine's list of one kind as (name, parent) pairs, or None if it is not such a list."""
    if not isinstance(got, list):
        return None
    out = []
    for row in got:
        if kind == "slots" and isinstance(row, str):
            out.append((row, None))
        elif isinstance(row, dict) and isinstance(row.get("name"), str):
            parent = row.get("parent")
            out.append((row["name"], parent if isinstance(parent, str) else None))
        else:
            return None
    return out


def _differences(engine: str, kind: str, want: dict, got: list[tuple[str, str | None]]) -> list[str]:
    label = LABEL[kind]
    out: list[str] = []
    counts = Counter(name for name, _ in got)
    for name, n in sorted(counts.items()):
        if n > 1:
            out.append(f"names: {label} {name!r} is there {n} times in {engine}, the sidecar has it once")
    have = {name: parent for name, parent in got}
    missing = sorted(set(want) - set(have))
    extra = sorted(set(have) - set(want))
    # One missing and one extra in the same place: the engine renamed it.
    for name in list(missing):
        same = [e for e in extra if kind == "slots" or have[e] == want[name]]
        if len(same) == 1 and len([m for m in missing if kind == "slots" or want[m] == have[same[0]]]) == 1:
            out.append(f"names: {label} {name!r} is called {same[0]!r} in {engine} (renamed)")
            missing.remove(name)
            extra.remove(same[0])
    out += [f"names: {label} {name!r} is missing from {engine}" for name in missing]
    out += [f"names: {label} {name!r} in {engine} is not in the sidecar" for name in extra]
    if kind != "slots":
        for name in sorted(set(want) & set(have)):
            if have[name] != want[name]:
                out.append(f"names: {label} {name!r} hangs from {have[name]!r} in {engine}, the sidecar says "
                           f"{want[name]!r}")
    return out


def compare_names(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """(mismatches, checks). A receipt with no names list at all (an importer from before M2-08, or a test's stand-in
    engine) is reported as not reported in the checks and the answer's text, never as equal."""
    names = receipt.get("names")
    if names is None:
        if "sheet_views" in receipt:  # an importer of M2-08 or later says so; it must send its names too
            return [f"names: {engine}'s importer takes part in the names and picture checks (its receipt carries sheet_views) and sent "
                    "no names"], {}
        return [], {"not_reported": {k: "the receipt has no names list (an importer older than the names check)"
                                     for k in KINDS}}
    if not isinstance(names, dict):
        return [f"names: {names!r} is not a table of names by kind"], {}
    want = expected_names(bundle, engine)
    reasons = names.get("not_reported") or {}
    if not isinstance(reasons, dict):
        return [f"names: not_reported {reasons!r} is not a table of kind and reason"], {}
    out: list[str] = []
    checks: dict = {"checked": {}, "not_reported": {}}
    for kind in KINDS:
        if kind in reasons:
            checks["not_reported"][kind] = str(reasons[kind])
            if kind in names:
                out.append(f"names: {engine} gives {LABEL[kind]}s and says it has none ({reasons[kind]})")
            continue
        if kind not in names:
            out.append(f"names: {LABEL[kind]}s missing from the receipt")
            continue
        got = _rows(names[kind], kind)
        if got is None:
            out.append(f"names: {LABEL[kind]}s {names[kind]!r} is not a list of names")
            continue
        out += _differences(engine, kind, want[kind], got)
        checks["checked"][kind] = len(want[kind])
    if not checks["not_reported"]:
        del checks["not_reported"]
    # Slots an engine keeps from an earlier revision of the asset that nothing draws now (Unreal keeps slot indices
    # across revisions, f46086e0): a note in the answer, not a mismatch.
    unused = names.get("unused_slots") or []
    if not isinstance(unused, list) or not all(isinstance(n, str) for n in unused):
        out.append(f"names: unused_slots {unused!r} is not a list of slot names")
    elif unused:
        checks["unused_slots"] = sorted(set(unused))
    return out, checks

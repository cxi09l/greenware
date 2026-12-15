"""Name comparison shared by the authoring check and the placed-scene importers."""
from __future__ import annotations

from hashlib import sha256
from json import dumps


LABELS = {
    "group": "group",
    "attachment": "attachment point",
    "joint": "joint",
    "material_role": "material role",
    "collider": "collider",
    "damage": "damage state",
}
UNREAL_TAG = "GreenwareNameContract"


def _signature(value) -> str:
    return sha256(dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _members(parts, field):
    """What each name's parts are like, whatever their numbers: the part one is on counts by that part's group."""
    groups = {part["id"]: part.get("group") for part in parts}
    by_name = {}
    for part in sorted(parts, key=lambda row: row["id"]):
        if field in part:
            observed = {key: value for key, value in part.items() if key not in {field, "slot", "id"}}
            if "on" in part:
                on = groups.get(part["on"])
                observed["on"] = "" if field == "group" and on == part["group"] else on
            by_name.setdefault(part[field], []).append(observed)
    return {name: _signature(members) for name, members in by_name.items()}


def _named(rows, key, ignored):
    return {row[key]: _signature({k: v for k, v in row.items() if k not in ignored}) for row in rows}


def name_contract(sidecar: dict) -> dict:
    """Logical sidecar names and evidence usable for a best-effort rename comparison."""
    parts = sidecar.get("parts", [])
    roles = {row.get("role", key) for key, row in sidecar.get("materials", {}).items()}
    by_material = _members(parts, "material")
    collision = sidecar.get("gameplay", {}).get("collision", [])
    damage = sidecar.get("gameplay", {}).get("damage", [])
    return {
        **({"damage": _named(damage, "name", {"name", "node", "parts", "triangles"})} if damage else {}),
        "group": _members(parts, "group"),
        # A part's number and key say which part it is, not what the name is like.
        "attachment": _named(sidecar.get("attachments", []), "name", {"name", "node", "role", "part", "key"}),
        "joint": _named(sidecar.get("joints", []), "node", {"node", "part", "key"}),
        "material_role": {role: by_material.get(role) for role in roles},
        "collider": _named(({**row, "name": (row.get("name") or row["group"])} for row in collision),
                           "name", {"name", "group"}),
    }


def same_names(one: dict, other: dict) -> bool:
    """Whether two contracts hold the same names. What is told of a name has changed between versions."""
    return all(one.get(kind, {}).keys() == other.get(kind, {}).keys() for kind in LABELS)


def _by_signature(names, table):
    indexed = {}
    for name in sorted(names):
        if table[name] is not None:
            indexed.setdefault(table[name], []).append(name)
    return indexed


def compare_names(before: dict, after: dict) -> list[dict]:
    """Match otherwise-identical unmatched signatures only when a pair is unique."""
    changes = []
    for kind in LABELS:
        old, new = before.get(kind, {}), after.get(kind, {})
        removed, added = old.keys() - new.keys(), new.keys() - old.keys()
        candidates = _by_signature(added, new)
        previous = _by_signature(removed, old)
        inferred = set()
        for name in sorted(removed):
            signature = old[name]
            choices = candidates.get(signature, [])
            if len(choices) == 1 and len(previous[signature]) == 1:
                changes.append({"kind": kind, "change": "renamed", "name": name, "new_name": choices[0],
                                "breaking": True, "inferred": True})
                inferred.add(choices[0])
            else:
                row = {"kind": kind, "change": "removed", "name": name, "breaking": True}
                if choices:
                    row["possible_renames"] = choices
                changes.append(row)
        changes.extend({"kind": kind, "change": "added", "name": name, "breaking": False}
                       for name in sorted(added - inferred))
    return changes


def describe_name_change(row: dict) -> str:
    label = LABELS[row["kind"]]
    name = row["name"]
    if row["change"] == "renamed":
        return f"{label} {name!r} may have been renamed to {row['new_name']!r} (can break a placed copy)"
    if row["change"] == "added":
        return f"{label} {name!r} added"
    choices = row.get("possible_renames", [])
    hint = " (possible new names " + ", ".join(repr(choice) for choice in choices) + ")" if choices else ""
    return f"{label} {name!r} removed (can break a placed copy){hint}"


def name_change_note(changes: list[dict]) -> str:
    return "\nThe asset's names changed.\n" + "\n".join(map(describe_name_change, changes)) if changes else ""

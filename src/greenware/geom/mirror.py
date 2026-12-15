"""Bilateral mirroring of bones and skin influences (M1-52, a proposal).

A bone whose name ends in `_L` or `_R` (or `_l`, `_r`) is sided; its counterpart has the same name with the
other letter, in the same case. Any other bone is a centre bone and is its own counterpart. A counterpart that
is missing, or a pairing that could go two ways, is refused, never guessed.

Left and right are across the asset's X plane, so bones mirror across X only: across Y or Z a bone keeps its side.
A bone is mirrored through its `at` and `toward`, so Greenware's own bone rule rebuilds the mirrored frame. Every
mirrored bone's frame is the original's reflected, with its own X turned back: the mirrored frame is M F S, where M
reflects the asset's X and S the bone's own X, so it stays right-handed and its own Z still runs head to tail. A part
on a mirrored bone is the original's mirrored across its bone's own X: `mirror_mesh(..., axis='x')` in the bone's
frame, and its `at` with x negated.
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np

from greenware.errors import Fault

_SIDES = {"_L": "_R", "_R": "_L", "_l": "_r", "_r": "_l"}
_PLANES = {"x": 0}
_ROLE_SIDES = {"left_": "right_", "right_": "left_"}


def _counterpart(name: str) -> str:
    """The other side's name for a sided bone (`arm_L` -> `arm_R`); a centre bone's own name."""
    if len(name) > 2 and name[-2:] in _SIDES:
        return name[:-2] + _SIDES[name[-2:]]
    return name


def _side(name: str) -> str | None:
    end = name[-2:] if len(name) > 2 else ""
    return None if end not in _SIDES else ("left" if end in ("_L", "_l") else "right")


_SIDE_WORDS = {"L", "R", "l", "r", "Left", "Right", "left", "right"}


def _side_elsewhere(name: str) -> str | None:
    """For a name without an _L or _R ending that still names a side (`arm_L_twist`, `L_arm`, `LeftArm`, `arm-L`),
    the name it should have, with the side at the end; None for a plain centre name."""
    if _side(name):
        return None
    words = re.split(r"[_-]", name)
    for i, w in enumerate(words):
        if w in _SIDE_WORDS and len(words) > 1:
            rest = "_".join(words[:i] + words[i + 1:])
            return f"{rest}_{w[0].upper() if w[0] in 'LR' or len(w) > 1 else w}"
    m = re.match(r"^(Left|Right|left|right)([A-Z0-9].*)$", name)
    return f"{m.group(2)}_{m.group(1)[0].upper()}" if m else None


def _rename_next(name: str, suggested: str | None = None) -> str:
    return (f"rename it with its side at the end, as {suggested or name + '_L'} (or _R), so it pairs; "
            f"geom.mirror_bones then makes its other side")


def _pair_one(names: list[str], folded: dict[str, list[int]], i: int) -> int:
    """The place in `names` of the counterpart of names[i]; refuses one that is absent or could go two ways."""
    n = names[i]
    if len(folded[n.casefold()]) > 1:
        same = " and ".join(names[j] for j in folded[n.casefold()])
        raise Fault(f"bone {n} is named more than once ({same}), so its influences could pair two ways",
                    "give each bone one name, differing from every other by more than case")
    suggested = _side_elsewhere(n)
    if suggested:
        raise Fault(f"bone {n} names a side but not at the end of its name, so its influences cannot pair",
                    _rename_next(n, suggested))
    want = _counterpart(n)
    found = folded.get(want.casefold(), [])
    if want == n:
        return i
    if [names[j] for j in found] == [want]:
        return found[0]
    if found:
        other = " or ".join(names[j] for j in found)
        raise Fault(f"bone {n} could pair with {other}: its counterpart should be {want}, in the same case",
                    f"rename so {n} has exactly one counterpart, {want}")
    raise Fault(f"bone {n} has no counterpart: {want} is not among the bones",
                f"add {want}, mirrored from {n} with geom.mirror_bones, or rename {n} without its _L or _R "
                f"ending if it is a centre bone")


def _mirror_influences(bones: Any, joints: Any, weights: Any, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Each vertex's influences moved to the paired bones, each with its own weight: `joints` (n, k) are places in
    `bones`, `weights` (n, k) their weights. The weights are copied unchanged, so their sums stay what they were.
    Only a bone some vertex leans on (a weight other than 0) must pair; an empty slot's bone pairs if it can."""
    names = [str(b) for b in bones]
    j = np.asarray(joints)
    w = np.asarray(weights)
    if j.ndim != 2 or len(j) != n or not np.issubdtype(j.dtype, np.integer):
        raise ValueError(f"mirror_mesh joints must be whole numbers with shape ({n}, k), one row per position")
    if w.shape != j.shape or not np.issubdtype(w.dtype, np.number) or not np.all(np.isfinite(w)):
        raise ValueError(f"mirror_mesh weights must be finite numbers with the joints' shape {j.shape}")
    if j.size and (int(j.min()) < 0 or int(j.max()) >= len(names)):
        raise ValueError(f"mirror_mesh joints must be places in bones, 0..{len(names) - 1}")
    folded: dict[str, list[int]] = {}
    for i, b in enumerate(names):
        folded.setdefault(b.casefold(), []).append(i)
    leaned = {int(x) for x in np.unique(j[w != 0])}
    table = np.arange(len(names), dtype=np.int64)
    for u in sorted({int(x) for x in np.unique(j)}):
        try:
            table[u] = _pair_one(names, folded, u)
        except Fault:
            if u in leaned:
                raise
    out_w = w.copy() if np.issubdtype(w.dtype, np.floating) else w.astype(np.float64)
    return table[j.astype(np.int64)].astype(j.dtype), out_w


def _vec3(name: str, what: str, value: Any) -> tuple[float, float, float] | None:
    if value is None:
        return None
    v = np.asarray(getattr(value, "tolist", lambda: value)(), dtype=np.float64)
    if v.shape != (3,) or not np.all(np.isfinite(v)):
        raise ValueError(f"bone {name}'s {what} must be three finite numbers (x, y, z)")
    return (float(v[0]), float(v[1]), float(v[2]))


def _spec(b: Any) -> dict:
    if not isinstance(b, dict) or not isinstance(b.get("name"), str):
        raise ValueError("geom.mirror_bones takes a list of bones, each a dict with name and on (the parent's name, "
                         "None for the root) and, as asset.bone takes them, at, toward, length and role")
    unknown = set(b) - {"name", "on", "at", "toward", "length", "role"}
    if unknown:
        raise ValueError(f"bone {b['name']}: unknown keys {sorted(unknown)}; a bone has name, on, at, toward, "
                         f"length and role")
    on = b.get("on")
    on = getattr(on, "name", on)  # a BoneRef stands for its name
    return {"name": b["name"], "on": on, "at": _vec3(b["name"], "at", b.get("at")),
            "toward": _vec3(b["name"], "toward", b.get("toward")), "length": float(b.get("length", 0.0) or 0.0),
            "role": b.get("role")}


def _flip(v: tuple | None, s: np.ndarray) -> tuple[float, float, float] | None:
    """v with the components s turns back negated, exactly (no arithmetic beyond the sign); -0.0 becomes 0.0."""
    if v is None:
        return None
    return tuple((-c if s[i] < 0 else c) + 0.0 for i, c in enumerate(v))  # type: ignore[return-value]


def _diagonal(r: np.ndarray) -> np.ndarray | None:
    """The signs of r if it is a diagonal of +1 and -1 to within rounding, else None."""
    d = np.sign(np.diag(r))
    return d if np.allclose(r, np.diag(d), atol=1e-9) else None


def mirror_bones(bones: Any, *, axis: str = "x") -> list[dict]:
    """The other side of a skeleton: for each bone ending in _L or _R whose counterpart is not in `bones`, that
    counterpart, mirrored across the asset's X plane, its role's left and right swapped. Returns them in
    order (a parent before its children), as dicts of asset.bone's arguments with `on` a bone's name. `bones` is the
    skeleton so far, the root first, each bone a dict with name, on (the parent's name, None for the root) and,
    as asset.bone takes them, at, toward, length and role. Centre bones stay themselves: one that a mirrored bone
    hangs from must lie on the plane, running along it."""
    from greenware.author.bones import ROLES, local_frame

    if axis not in _PLANES:
        raise Fault(f"geom.mirror_bones mirrors across the asset's X plane, not {axis!r}: _L and _R pair left and "
                    f"right, and across Y or Z a bone keeps its side", "use axis='x'")
    k = _PLANES[axis]
    m = np.eye(3)
    m[k, k] = -1.0
    specs = [_spec(b) for b in bones]
    by_name: dict[str, dict] = {}
    folded: dict[str, str] = {}
    frames: dict[str, np.ndarray] = {}
    for s in specs:
        n = s["name"]
        if n.casefold() in folded:
            raise Fault(f"bone {n} is given twice (as {folded[n.casefold()]} too)",
                        "give each bone once, its name differing from every other by more than case")
        if s["on"] is not None and s["on"] not in by_name:
            raise Fault(f"bone {n} hangs from {s['on']}, which is not before it in the list",
                        "list the whole skeleton so far, the root first and each parent before its children")
        if s["on"] is None and by_name:
            raise Fault(f"bone {n} has no on=, but {specs[0]['name']} is already the root",
                        "give it on=, the name of its parent bone")
        parent = by_name.get(s["on"])
        local = np.asarray(local_frame(s["at"], s["toward"], parent["length"] if parent else 0.0), np.float64)
        frames[n] = frames[s["on"]] @ local if parent else local
        by_name[n], folded[n.casefold()] = s, n

    def check_role(s: dict) -> str | None:
        side, role = _side(s["name"]), s["role"]
        if role is None:
            return None
        for here, there in _ROLE_SIDES.items():
            if role.startswith(here):
                if not side or side != here[:-1]:
                    raise Fault(f"bone {s['name']} could pair two ways: its name says {side}, its role {role} says "
                                f"{here[:-1]}", f"make its name's _L or _R ending and its role's side agree")
                mirrored = there + role[len(here):]
                return mirrored if mirrored in ROLES else role
        raise Fault(f"bone {s['name']} is sided but its role {role} has no other side",
                    "give the sided bone a left_ or right_ role, or none")

    turn: dict[str, np.ndarray] = {}  # each paired bone's own axis turned back (S), by the original's name
    made: dict[str, dict] = {}
    out: list[dict] = []

    def own_turn(name: str) -> np.ndarray:
        """S for the bone `name`, whose mirror is its counterpart (itself for a centre bone)."""
        if name in turn:
            return turn[name]
        other = _counterpart(name)
        if other == name:
            f = frames[name]
            s = _diagonal(f[:3, :3].T @ m @ f[:3, :3])
            if s is None or s[2] < 0 or abs(float(f[k, 3])) > 1e-9:
                elsewhere = _side_elsewhere(name)
                raise Fault(f"centre bone {name} is not on the mirror plane, running along it, so it would have no "
                            f"mirror", _rename_next(name, elsewhere) if elsewhere else
                            f"place {name} on the plane ({axis} = 0), its own Z square to {axis.upper()}, or "
                            f"{_rename_next(name)}")
        else:
            a, b = frames[name], frames[other]
            s = _diagonal(a[:3, :3].T @ m @ b[:3, :3])
            if s is None or s[2] < 0 or not np.allclose(m @ a[:3, 3], b[:3, 3], atol=1e-9):
                raise Fault(f"bone {other} is not the mirror of {name}, so bones mirrored onto it would not match",
                            f"mirror {name} with geom.mirror_bones instead of placing {other} by hand")
        turn[name] = s
        return s

    for s in specs:
        name = s["name"]
        other = _counterpart(name)
        if other == name:  # a centre bone: it must be one, and stay itself
            if s["role"] and s["role"].startswith(tuple(_ROLE_SIDES)):
                raise Fault(f"bone {name} has the role {s['role']} but no _L or _R ending, so it would not be "
                            f"mirrored", _rename_next(name, _side_elsewhere(name)))
            if s["on"] is not None and _side(s["on"]):
                raise Fault(f"bone {name} hangs from {s['on']}, a sided bone, but has no _L or _R ending, so it "
                            f"would not be mirrored", _rename_next(name, _side_elsewhere(name) or name + s["on"][-2:]))
            own_turn(name)
            continue
        if other.casefold() in folded:
            if folded[other.casefold()] != other:
                raise Fault(f"bone {name} could pair with {folded[other.casefold()]}: its counterpart should be "
                            f"{other}, in the same case", f"rename so {name} has exactly one counterpart, {other}")
            continue  # both sides are already there
        role = check_role(s)
        if s["on"] is None:
            raise Fault(f"bone {name} is the root and sided; its mirror would be a second root",
                        "start the skeleton from a centre bone, such as hips, on the plane")
        parent = s["on"]
        sp = own_turn(parent)
        new_parent = made[parent]["name"] if parent in made else _counterpart(parent)
        spec = {"name": other, "on": new_parent, "at": _flip(s["at"], sp), "toward": _flip(s["toward"], sp),
                "length": s["length"], "role": role}
        made[name] = spec
        frames[other] = frames[new_parent] @ np.asarray(
            local_frame(spec["at"], spec["toward"], by_name[new_parent]["length"]), np.float64)
        by_name[other], folded[other.casefold()] = spec, other
        own_turn(name)  # checks the rebuilt frame is the mirror, as the rule promises
        out.append(spec)
    return out

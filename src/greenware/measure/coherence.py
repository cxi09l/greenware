"""Check a rebuilt kit separately from checking that its files are intact."""
from __future__ import annotations

import hashlib
import json

from greenware.bundle.ids import canonical_json

_MISSING = object()


def _short(value):
    if value is _MISSING:
        return "missing"
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    if len(text) <= 120:
        return text
    digest = hashlib.sha256(text.encode()).hexdigest()[:10]
    return f"{text[:92]}... ({digest})"


def _first(key, left, right):
    """Pinpoint the first differing slot or field, even if two palettes have the same long prefix."""
    if left is _MISSING or right is _MISSING:
        return key, left, right
    if isinstance(left, list) and isinstance(right, list):
        from itertools import zip_longest

        for i, (a, b) in enumerate(zip_longest(left, right, fillvalue=_MISSING)):
            difference = _first(f"{key}[{i}]", a, b)
            if difference:
                return difference
        return None
    if isinstance(left, dict) and isinstance(right, dict):
        for k in sorted(left.keys() | right.keys()):
            difference = _first(f"{key}.{k}", left.get(k, _MISSING), right.get(k, _MISSING))
            if difference:
                return difference
        return None
    if canonical_json(left) != canonical_json(right):
        return key, left, right
    return None


def _names(value):
    return (isinstance(value, list) and all(isinstance(s, str) for s in value)
            and len(set(value)) == len(value))


def _origin(rule, bounds):
    """Distance between the declared pivot and the full-detail rest bounds, in author metres."""
    low, high = bounds["min"], bounds["max"]
    if rule == "ground":
        return {"bottom Z": low[2]}
    if rule in ("centre", "center"):
        return {f"centre {axis}": (a + b) * .5 for axis, a, b in zip("XYZ", low, high)}
    if rule == "corner":
        return {f"minimum {axis}": value for axis, value in zip("XYZ", low)}
    return {}


def issues(run, drawn):
    """Scene-wide conventions come from shared values or, failing those, the first participating asset.
    Socket names are an interface of variants of the same asset. Unrelated props can have different sockets.
    """
    from greenware.ops.scene import as_values

    seen = {}
    faults = []

    def compare(key, label, owner, value, fix):
        value = as_values(value)
        expected, first = seen.setdefault(key, (value, owner))
        difference = _first(label, expected, value)
        if difference:
            field, a, b = difference
            faults.append(f"{owner} has {field[:144]} = {_short(b)}. {first} has {_short(a)}. {fix}")

    def settings(owner, params):
        for key in ("module", "module_size", "palette", "pivot_rule", "attachment_names"):
            if key not in params:
                continue
            value = params[key]
            if key == "attachment_names":
                if not _names(value):
                    faults.append(f"{owner} has attachment_names = {_short(value)}. Give a list of distinct names.")
                    continue
                value = sorted(value)
            match = "module" if key == "module_size" else key
            compare(match, key, owner, value, "Use the same value in scene.shared() and remove conflicting overrides.")

    settings("scene.shared()", run.record.shared)
    for row, one, d in zip(run.record.assets, run.assets, drawn, strict=True):
        owner = d.folder
        settings(owner, row.params)
        palette = d.bundle["sidecar"].get("palette")
        if palette:
            compare("slots", "palette", owner, palette, "Use the same slots in asset.palette() across the kit.")
        rule = row.params.get("pivot_rule")
        for coordinate, actual in _origin(rule, d.bounds).items():
            if abs(actual) > 1.e-5:
                faults.append(f"{owner} has pivot_rule = {_short(rule)} but its {coordinate} is {actual:.6g} m. "
                              "Move the parts in the asset so this coordinate is zero.")
        real = sorted(a.name for a in one.record.attachments or ())
        wanted = row.params.get("attachment_names")
        if _names(wanted) and sorted(wanted) != real:
            missing = sorted(set(wanted) - set(real))
            extra = sorted(set(real) - set(wanted))
            faults.append(f"{owner} attachment names differ. Missing {_short(missing)}, extra {_short(extra)}. "
                          "Align attach() names with attachment_names, including case.")
        compare(("attachments", row.asset), "attachment names", owner, real,
                "Keep attach() names stable across variants of the same asset.")
    return faults

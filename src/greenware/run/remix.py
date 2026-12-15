"""A portable program keeps its reviewed parent as a declared, content-addressed input."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import re

from greenware.errors import GreenwareError

TAG = "# greenware-remix "
CALL = "from greenware.run.remix import variant as _greenware_variant"


def variant(build, declared, name, selected):
    """Keep the old function intact, including dynamic names and aliased constructors."""
    from greenware.declare import Declared

    defaults = dict(declared or {})
    for key, value in selected.items():
        if key in defaults:
            before = defaults[key]
            if isinstance(before, Declared):
                fault = before.fault(value)
                if fault:
                    raise ValueError(f"{key} {fault}. Update the selected value in the remix.")
                defaults[key] = replace(before, default=value)
            else:
                defaults[key] = value

    def make(p):
        made = build(p)
        made.name = name
        return made

    return defaults, make


def _missing():
    return GreenwareError("BAD_REMIX", "The reviewed parent of this remix is missing or changed.",
                          "Restore the program and its matching remix file, or start again from the saved revision.")


def member(text):
    """Only the last fork's file is needed. It carries every earlier credit."""
    if TAG not in text and CALL not in text:
        return None
    ids = [line[len(TAG):] for line in text.splitlines() if line.startswith(TAG)]
    if not ids or not all(re.fullmatch("[a-f0-9]{64}", key) for key in ids) or text.splitlines().count(CALL) != len(ids):
        raise _missing()
    return f"remix-{ids[-1]}.json"


def origin(text, inputs):
    """Verify the sealed parent chain without executing any of its programs."""
    from greenware.bundle import history

    filename = member(text)
    if filename is None:
        return None
    raw = inputs.get(filename)
    if raw is None or filename != f"remix-{hashlib.sha256(raw).hexdigest()}.json":
        raise _missing()
    try:
        data = json.loads(raw)
        if (set(data) != {"greenware", "name", "rows", "placed"} or data["greenware"] != "remix-1"
                or not history._NAME.fullmatch(data["name"]) or not isinstance(data["placed"], dict)):
            raise ValueError
        history._check(data["rows"])
        if data["name"].casefold() == data["rows"][-1]["asset"].casefold():
            raise ValueError
        for source, rows in data["placed"].items():
            history._check(rows)
            if source != rows[-1]["source"]:
                raise ValueError
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise _missing() from None
    return data


def parents(origin, name):
    from greenware.bundle import history

    if name != origin["name"]:
        raise GreenwareError("BAD_REMIX", f"This remix was created as {origin['name']!r} and returned {name!r}.",
                             "Restore its name, or remix the saved revision under the new name.")
    return history.parents([*origin["rows"], {"asset": name}])

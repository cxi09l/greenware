"""Bounded result projections. Keep normal operation validation and the original receipts."""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

MAX_BYTES = 4096


class Brief(BaseModel):
    mode: str
    facts: dict[str, Any]
    counts: dict[str, int]
    samples: dict[str, list[Any]]
    omitted: dict[str, int]
    next: str

    def text(self) -> str:
        return self.model_dump_json()


def _small(data: dict, *fields: str) -> dict:
    return {k: data[k] for k in fields if k in data and data[k] is not None}


def _sample(mode, facts, counts, rows, step) -> Brief:
    # Counts include upstream omissions. Only whole rows are returned. Never split an ID.
    result = Brief(mode=mode, facts={}, counts=counts, samples={}, omitted={}, next=step)
    result.omitted = {k: counts[k] for k in rows if counts[k]}
    # Reserve space for an omitted fact count even when the last fact is oversized.
    result.omitted["facts"] = len(facts)
    def fits():
        # The CLI emits ASCII escapes, including surrogate pairs. Reserve a CRLF too.
        return len(result.model_dump_json(ensure_ascii=True)) + 2 <= MAX_BYTES

    for key, value in facts.items():
        result.facts[key] = value
        if not fits():
            del result.facts[key]
    if len(facts) == len(result.facts):
        del result.omitted["facts"]
    else:
        result.omitted["facts"] = len(facts) - len(result.facts)
    for key, entries in rows.items():
        if not entries:
            continue
        kept = []
        for entry in entries[:8]:
            # Treat unbounded free text or nested tables as one omitted item.
            if len(json.dumps(entry, ensure_ascii=False).encode("utf8")) > 1024:
                continue
            kept.append(entry)
            result.samples[key] = kept
            if not fits():
                kept.pop()
        if not kept:
            result.samples.pop(key, None)
        if counts[key] > len(kept):
            result.omitted[key] = counts[key] - len(kept)
        else:
            result.omitted.pop(key, None)
    return result


def discovery(result) -> Brief:
    facts = {}
    if result.capabilities:
        c = result.capabilities
        facts = _small(c, "greenware", "python", "frame", "engines", "operations", "workspace")
    elif result.overview:
        facts = _small(result.overview, "frame", "techniques", "examples")
    rows = {"unknown": result.unknown, "omitted_ids": result.omitted_ids,
            "notes": result.notes, "advice": [result.next] if result.next else [],
            "entries": [_small(e, "id", "name", "summary", "signature") for e in result.entries],
            "matches": [_small(m, "id", "summary") for m in result.matches]}
    return _sample(result.mode, facts, {k: len(v) for k, v in rows.items()}, rows,
                   "Omit brief for full entries. Use discover --ids with one ID for its contract.")


def measurements(data: dict) -> Brief:
    facts = {"units": "m", **_small(data, "asset", "scene", "bundle_generation", "totals", "bounds", "gap")}
    targets = sorted(data.get("targets", []), key=lambda x: x.get("passed", True))
    rows = {"targets": targets,
            "levels": [_small(lv, "level", "triangles", "draw_calls", "bounds_m") for lv in data.get("levels", [])]}
    for key in ("self_crossing", "shows_through", "inside_not_checked", "warnings", "gaps", "assets",
                "placements", "groups", "attachments", "glow", "uvs", "texel_density"):
        if key in data or data.get(key + "_not_shown"):
            rows[key] = data.get(key, [])
    if data.get("contacts"):
        graph = data["contacts"]
        facts["contacts"] = _small(graph, "level", "parts", "component_count", "tolerance_m")
        rows["components"] = graph["components"]
    if "scene" in data:
        rows["assets"] = [_small(a, "asset", "source", "placed", "triangles", "draw_calls")
                          for a in rows.get("assets", [])]
        rows["placements"] = [_small(p, "name", "node", "mesh_node", "asset", "at")
                              for p in rows.get("placements", [])]
    if "self_crossing" in rows or data.get("not_checked_not_shown"):
        crossings = rows.get("self_crossing", [])
        rows["not_checked"] = [r for r in crossings if r.get("checked") is False]
        rows["self_crossing"] = [r for r in crossings if r.get("checked") is not False]
    counts = {k: len(v) + data.get(k + "_not_shown", 0) for k, v in rows.items()}
    if "components" in rows:
        counts["components"] = data["contacts"]["component_count"]
    counts["failed_targets"] = (sum(t.get("passed") is False for t in targets)
                                + data.get("targets_not_met_not_shown", 0))
    return _sample("measure", facts, counts, rows,
                   "Omit brief and use measure --detail full with the same bundle to see every row.")

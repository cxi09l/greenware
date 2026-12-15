"""Measure vertex reuse on an existing test set. Never rewrite the bundles or time the GPU."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from greenware import _native
from greenware.bundle.read import read_bundle
from greenware.levels.meshopt import _indices, _pack, invoke


def measure(root):
    rows, buffers, jobs = [], [], []
    for folder in sorted(root.iterdir()):
        if not (folder / f"{folder.name}.gw.json").is_file():
            continue
        bundle = read_bundle(folder)
        for level, (_, primitives) in enumerate(bundle.levels):
            for i, primitive in enumerate(primitives):
                faces = np.asarray(primitive.indices, dtype=np.uint32)
                buffers.append((faces, len(primitive.positions)))
                jobs.append({"indices": _pack(faces, "<u4"), "target": faces.size})
                rows.append({"asset": folder.name, "level": level, "primitive": i, "triangles": len(faces)})
    if not jobs:
        raise ValueError(f"no built assets in {root}")
    digest = sha256()
    for row, (faces, n), item in zip(rows, buffers, invoke(jobs), strict=True):
        alternative = _indices(item["order"], n)
        chosen = _native.call("meshopt_order", faces, alternative)
        if not np.array_equal(chosen, _native.REGISTRY["meshopt_order"].python(faces, alternative)):
            raise ValueError(f"twin differs at {row}")
        digest.update(chosen.astype("<u4").tobytes())
        current, proposed = map(int, chosen[:2])
        row.update(original=current, candidate=proposed, selected=min(current, proposed))
    total = {k: sum(r[k] for r in rows) for k in ("triangles", "original", "candidate", "selected")}
    return {"model": "16-entry least recently used vertex cache, cold per primitive",
            "native": _native.capabilities(), "sha256": digest.hexdigest(), "total": total,
            "levels": len({(r["asset"], r["level"]) for r in rows}),
            "profiles": len({r["asset"] for r in rows}), "primitives": len(rows),
            "improved": sum(r["candidate"] < r["original"] for r in rows),
            "retained": sum(r["candidate"] > r["original"] for r in rows), "details": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="folder holding built test assets, such as out/check")
    print(json.dumps(measure(parser.parse_args().folder), indent=2))

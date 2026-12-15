"""Print digests of the skier's and the torso's stored joints and weights, to compare smooth skin weights between
machines.

    .venv/Scripts/python scripts/skin_digest.py      (Windows)
    .venv/bin/python scripts/skin_digest.py          (Linux)

It builds tests/fixtures/skin_skier.gw.py and tests/fixtures/skin_torso.gw.py in memory, in a scratch folder (no
pictures, nothing written in the repository), and prints JSON: for the skier at the top level and for the torso under
"torso", the SHA-256 of the level-0 GLB's JOINTS_0 and WEIGHTS_0 bytes in primitive order, the same for the smooth
cloth alone, the vertex count and the fingerprint; and the versions it ran on. Two machines that print the same
joints_weights_sha256 stored the same weights. Needs libigl, the optional extra 'skin'."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(name: str) -> dict:
    from greenware.ops.build import build_bundle

    with tempfile.TemporaryDirectory(prefix="gw-skin-digest-") as tmp:
        (Path(tmp) / "programs").mkdir()
        shutil.copyfile(ROOT / f"tests/fixtures/{name}.gw.py", Path(tmp) / f"programs/{name}.gw.py")
        here = os.getcwd()
        os.chdir(tmp)
        try:
            _, levels, bundle = build_bundle(f"programs/{name}.gw.py")
        finally:
            os.chdir(here)
    every, cloth = hashlib.sha256(), hashlib.sha256()
    vertices = 0
    for prim in levels[0].primitives:
        joints, weights = prim.mesh.joints, prim.mesh.weights
        every.update(joints.astype("uint8").tobytes() + weights.astype("<f4").tobytes())
        if prim.material == "cloth":
            cloth.update(joints.astype("uint8").tobytes() + weights.astype("<f4").tobytes())
        vertices += len(joints)
    return {
        "joints_weights_sha256": every.hexdigest(),
        "cloth_sha256": cloth.hexdigest(),
        "vertices": vertices,
        "fingerprint": bundle["sidecar"]["fingerprint"],
        "smooth": bundle["sidecar"]["skeleton"]["weights"].get("smooth"),
    }


def main() -> None:
    print(json.dumps({
        **digest("skin_skier"),
        "torso": digest("skin_torso"),
        "libigl": metadata.version("libigl"),
        "numpy": metadata.version("numpy"),
        "python": platform.python_version(),
        "machine": f"{platform.system()} {platform.machine()}",
    }, indent=1))


if __name__ == "__main__":
    sys.exit(main())

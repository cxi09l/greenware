"""Run the asymmetric frame through Roblox Studio in a fresh, unpublished local place."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile

import greenware
from greenware.ops.roblox_studio import run_studio


ROOT = Path(__file__).resolve().parents[2]

# Hand-calculated from tests/programs/frame.gw.py, in Studio axis order, in metres.
# The nose points +Z, the mark is on +X, and the mast stands at negative X and Z.
BOUNDS_M = {
    "stone": ((-0.20, 0.00, -0.15), (0.20, 0.10, 0.15)),
    "roof": ((-0.03, 0.02, 0.15), (0.03, 0.08, 0.27)),
    "leaf": ((0.20, 0.03, -0.07), (0.28, 0.07, -0.03)),
    "metal": ((-0.155, 0.10, -0.105), (-0.125, 0.40, -0.075)),
}


def check_vector(label: str, observed: list, expected_m: tuple) -> None:
    if not isinstance(observed, list) or len(observed) != 3:
        raise ValueError(f"{label} needs three native stud coordinates, got {observed!r}")
    for axis, value, metres in zip("XYZ", observed, expected_m):
        if (type(value) not in (float, int)
                or not math.isclose(value * 0.28, metres, rel_tol=0, abs_tol=0.0001)):
            raise ValueError(f"{label}.{axis} is {value!r} studs, expected {metres / 0.28:.7f}")


def verify(receipt: dict, generation: str, glb_sha256: str) -> None:
    for key, value in {
        "schema": "greenware-roblox-receipt-1", "asset": "frame", "level": 0,
        "bundle_generation": generation, "glb_sha256": glb_sha256, "mesh_parts": 4,
    }.items():
        if receipt.get(key) != value:
            raise ValueError(f"receipt {key} is {receipt.get(key)!r}, expected {value!r}")
    if not isinstance(receipt.get("engine_version"), str) or not receipt["engine_version"].strip():
        raise ValueError("receipt has no Studio version")
    parts = receipt["parts"]
    if len(parts) != 4 or {part["material"] for part in parts} != set(BOUNDS_M):
        raise ValueError("expected one MeshPart each for stone, roof, leaf and metal")
    for part in parts:
        role = part["material"]
        if part["triangles"] != 12:
            raise ValueError(f"{role} reports {part['triangles']} triangles, expected 12")
        lo, hi = BOUNDS_M[role]
        check_vector(f"{role} minimum", part["min_studs"], lo)
        check_vector(f"{role} maximum", part["max_studs"], hi)
    check_vector("model minimum", receipt["min_studs"], (-0.20, 0.00, -0.15))
    check_vector("model maximum", receipt["max_studs"], (0.28, 0.40, 0.27))
    check_vector("model size", receipt["size_studs"], (0.48, 0.40, 0.42))


def run(studio: Path, timeout: float) -> dict:
    with tempfile.TemporaryDirectory(prefix="greenware-roblox-") as temp:
        scratch = Path(temp)
        built = greenware.build(str(ROOT / "tests/programs/frame.gw.py"), out=str(scratch / "out"))
        prepared = greenware.roblox(bundle=built.bundle)
        if prepared.bundle_generation != built.bundle_generation:
            raise ValueError("the prepared script and the fresh build have different generations")
        glb = Path(built.bundle) / built.levels[0].file
        digest = hashlib.sha256(glb.read_bytes()).hexdigest()
        receipt = run_studio(studio, Path(prepared.script), timeout)
        verify(receipt, built.bundle_generation, digest)
        return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", required=True, type=Path, help="installed Studio executable")
    parser.add_argument("--evidence", required=True, type=Path, help="destination for the checked native receipt")
    parser.add_argument("--timeout", type=float, default=120, help="seconds to wait for Studio")
    args = parser.parse_args()
    try:
        receipt = run(args.studio, args.timeout)
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.evidence.parent) as temp:
            pending = Path(temp) / "receipt.json"
            pending.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            pending.replace(args.evidence)
    except greenware.GreenwareError as error:
        parser.exit(1, f"Roblox Studio smoke check failed: {error}\n{error.next}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Roblox Studio smoke check failed: {error}\n")
    print(f"Studio {receipt['engine_version']} verified the four frame MeshParts and all 48 triangles. "
          f"Receipt written to {args.evidence}")


if __name__ == "__main__":
    main()

"""Identical direct-import cases in five engines, outside matrix's own verification."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

from helpers.three_ways import sdk

BAD_CASES = ("missing", "stale", "near", "far", "relinked", "misnamed", "digest")
ROOT = Path(__file__).resolve().parents[2]


def first_cases(workspace: Path) -> Path:
    # Both versions have three levels, the same name and the same triangle counts.
    # No bounds or topology check alone can prove which files the author meant.
    program = workspace / "programs" / "bench.gw.py"
    shutil.copyfile(ROOT / "examples" / "trailstop" / program.name, program)
    first = sdk("build", program="programs/bench.gw.py", out="narrow")
    second = sdk("build", program="programs/bench.gw.py", params={"width": 1.8}, out="wide")
    assert "error" not in first and "error" not in second, (first, second)
    a, b = (workspace / result["bundle"] for result in (first, second))
    base = workspace / "first-cases"
    runtime = sdk("export", bundle=first["bundle"], out="first-cases/runtime", runtime=True)
    assert "error" not in runtime, runtime
    for key in ("good", *BAD_CASES):
        shutil.copytree(a, base / key)
    (base / "missing" / "bench.files.json").unlink()
    with (base / "stale" / "bench.gw.json").open("ab") as stream:
        stream.write(b"\n")
    # Isolate the inventory check. Every GLB's own link still agrees with the sidecar.
    path = base / "digest" / "bench.files.json"
    manifest = json.loads(path.read_bytes())
    manifest["files"]["bench.2.glb"] = sha256((b / "bench.2.glb").read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    for key in ("near", "far", "relinked", "misnamed"):
        name = "bench.glb" if key == "near" else "bench.2.glb"
        if key == "misnamed":
            # Keep the sidecar digest and both chunk lengths. Only the link's name changes.
            raw = (a / name).read_bytes()
            assert raw.count(b"bench.gw.json") == 1
            other = raw.replace(b"bench.gw.json", b"chair.gw.json")
        else:
            other = (b / name).read_bytes()
        assert other != (a / name).read_bytes()
        (base / key / name).write_bytes(other)
        if key in ("relinked", "misnamed"):
            # The file digest agrees, but the GLB still points to a different sidecar.
            path = base / key / "bench.files.json"
            manifest = json.loads(path.read_bytes())
            manifest["files"][name] = sha256(other).hexdigest()
            path.write_text(json.dumps(manifest), encoding="utf-8")
    return base

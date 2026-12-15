"""A consumer owns the bytes. It should be able to verify and revise a multi-level asset without any URL."""
import json
from pathlib import Path
import subprocess

from conftest import ROOT
from helpers.three_ways import sdk


def test_deliver_and_revise_from_approved_bytes_only(workspace):
    bundles = [sdk("build", program="programs/potted.gw.py", params={"leaves": n}, out=f"revision{n}")
               for n in (8, 12)]
    assert all("error" not in b for b in bundles), bundles
    check = subprocess.run(["node", str(ROOT / "tests/engines/three_bytes.mjs"),
                            *(str(Path(b["bundle"]).resolve()) for b in bundles)],
                           capture_output=True, text=True, timeout=90)
    assert check.returncode == 0, check.stderr
    report = json.loads(check.stdout.strip().splitlines()[-1])
    assert report["requests"] == 0 and report["restored"] == 1
    assert report["levels"] == len(bundles[0]["levels"]) == len(report["files"]) - 2

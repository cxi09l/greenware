"""Smoke-test the profiling receipt without making a timing assertion."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PROFILER = ROOT / "scripts/profile_author_loop.py"


def test_load_without_getloadavg(monkeypatch):
    profiler = runpy.run_path(str(PROFILER))
    monkeypatch.delattr(os, "getloadavg", raising=False)
    assert profiler["load"]() is None
    assert profiler["cpu_busy_percent"]((100, 300), (140, 500)) == 80
    assert profiler["cpu_busy_percent"]((100, 300), (100, 300)) is None


def test_author_loop_profile_receipt(tmp_path):
    subprocess.run([
        sys.executable, str(PROFILER),
        "--assets", "box", "--repeat", "1", "--out", str(tmp_path),
        "--commit", "smoke",
    ], cwd=ROOT, check=True, timeout=180)
    receipt = json.loads((tmp_path / "timings.json").read_text(encoding="utf-8"))
    assert receipt["schema"] == 1
    assert receipt["commit"] == "smoke"
    assert receipt["machine"]["python"]
    box = receipt["assets"]["box"]
    assert box["fingerprint"]
    assert set(box["samples"]) == {"build", "measure_summary", "measure_full", "sheet", "picture", "check"}
    assert all(len(rows) == 1 and "wall_s" in rows[0] for rows in box["samples"].values())
    if os.name == "nt":
        sample = box["samples"]["build"][0]
        assert sample["load_before"] is None and sample["load_after"] is None
        assert 0 <= sample["windows_cpu_busy_percent"] <= 100
    spans = box["breakdown"]["build"]["spans"]
    assert {"program and subprocess", "geometry kind box", "geometry level 0", "merge meshes",
            "encode GLB", "publish bundle", "measure report", "draw sheet"} <= set(spans)
    assert "polygon union" in box["breakdown"]["measure_full"]["spans"]
    assert "draw camera views" in box["breakdown"]["picture"]["spans"]

"""M1-09: concurrent matrix runs on the same bundle and distinct bundles stay isolated."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image

import greenware
from conftest import ROOT
from greenware.matrix import run
from helpers.stand_in import vouch

EVIDENCE_UNREAL = ROOT / "tests/fixtures/box_readbacks/unreal"
EVIDENCE_BLENDER = ROOT / "tests/fixtures/box_readbacks/blender"


def _copy_box_readback(engine: str, out: Path, bundle: Path) -> None:
    src = (EVIDENCE_UNREAL if engine == "unreal" else EVIDENCE_BLENDER) / f"box.{engine}"
    shutil.copyfile(Path(f"{src}.receipt.json"), out / "receipt.json")
    vouch(out / "receipt.json", bundle)  # the GLB files a real importer reports it loaded
    shutil.copyfile(Path(f"{src}.png"), out / "picture.png")


def test_unreal_env_isolation_and_project_lock_across_overlapping_bundles(workspace, monkeypatch):
    """Two overlapping Unreal matrix calls on distinct bundles must not mutate os.environ or overlap in unreal-matrix."""
    b1 = greenware.build("programs/box.gw.py", out="out_a")
    b2 = greenware.build("programs/box.gw.py", out="out_b")
    monkeypatch.setattr(run, "engine_path", lambda engine: Path(engine))
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(workspace / "engine-projects"))

    active = 0
    max_active = 0
    seen_args = []
    guard = threading.Lock()

    def fake_unreal(cmd, **kwargs):
        nonlocal active, max_active
        env = kwargs.get("env") or {}
        # Process-global os.environ must NEVER contain GREENWARE_UNREAL_ARGS!
        assert "GREENWARE_UNREAL_ARGS" not in os.environ
        assert "GREENWARE_UNREAL_ARGS" in env
        args = json.loads(env["GREENWARE_UNREAL_ARGS"])
        with guard:
            active += 1
            max_active = max(max_active, active)
            seen_args.append(args)
        try:
            time.sleep(0.15)
            out = Path(args["out"])
            _copy_box_readback("unreal", out, Path(args["bundle"]))
            return subprocess.CompletedProcess(cmd, 0, f"ok {args['out']}", "")
        finally:
            with guard:
                active -= 1

    monkeypatch.setattr(run.subprocess, "run", fake_unreal)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(greenware.matrix, b1.bundle, ["unreal"])
        f2 = pool.submit(greenware.matrix, b2.bundle, ["unreal"])
        r1, r2 = f1.result(), f2.result()

    assert r1.ok and r2.ok
    assert max_active == 1, "shared unreal-matrix project lock failed to serialize Unreal runs"
    assert len({a["out"] for a in seen_args}) == 2
    assert "GREENWARE_UNREAL_ARGS" not in os.environ
    for built, res in ((b1, r1), (b2, r2)):
        rec = json.loads(Path(res.engines[0].receipt).read_text(encoding="utf-8"))
        assert rec["bundle_generation"] == built.bundle_generation


def test_overlapping_matrix_runs_on_same_bundle_preserve_receipts_and_generation(workspace, monkeypatch):
    """Overlapping matrix calls targeting the exact same bundle serialize cleanly without mixed receipts or PNGs."""
    built = greenware.build("programs/box.gw.py")
    monkeypatch.setattr(run, "engine_path", lambda engine: Path(engine))

    def fake_blender(cmd, **kwargs):
        out = Path(cmd[-1])
        time.sleep(0.08)
        _copy_box_readback("blender", out, Path(cmd[-2]))
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    monkeypatch.setattr(run.subprocess, "run", fake_blender)

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = [f.result() for f in [pool.submit(greenware.matrix, built.bundle, ["blender"]) for _ in range(3)]]

    for r in results:
        assert r.ok and r.bundle_generation == built.bundle_generation
        rec = json.loads(Path(r.engines[0].receipt).read_text(encoding="utf-8"))
        assert rec["bundle_generation"] == built.bundle_generation
        with Image.open(r.engines[0].picture, formats=["PNG"]) as img:
            img.load()

"""Qualify saved Blender revision safety with a mirrored affine placement and artist references."""
import json
from pathlib import Path
import subprocess

import pytest

from greenware.matrix.engines import engine_path
from greenware.ops.build import build

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.blender]

PROGRAM = '''from greenware import Asset, box

PARAMS = {"revised": 0}


def build(p):
    asset = Asset("affine_probe")
    deck = asset.part(box(1.0, 0.7, 0.4), group="deck", material="wood")
    socket_at = (.15, -.20, .14) if p.revised else (.10, -.05, .07)
    proxy_at = (.05, -.24, .03) if p.revised else (.01, -.22, .02)
    asset.attach("badge", on=deck, at=socket_at)
    asset.collider(box(.40, .10 if p.revised else .08, .18), name="kept", on=deck, at=proxy_at)
    if not p.revised:
        asset.collider(box(.40, .08, .18), name="retired", on=deck, at=(0, .22, .02))
    return asset
'''


def test_affine_socket_updates_and_referenced_collider_deletion_is_refused(workspace):
    program = workspace / "programs" / "affine_probe.gw.py"
    program.write_text(PROGRAM, encoding="utf-8")
    original = workspace / build(str(program), out="A").bundle / "affine_probe.gw.json"
    revised = workspace / build(str(program), params={"revised": 1}, out="B").bundle / "affine_probe.gw.json"
    worker = ROOT / "tests" / "engines" / "blender_affine_update.py"
    reports = {}
    for phase in ("place", "update", "reopen"):
        receipt = workspace / f"{phase}.json"
        command = [str(engine_path("blender")), "--background", "--factory-startup", "--python-exit-code", "1",
                   "--python", str(worker), "--", str(ROOT / "importers"), str(receipt), phase,
                   str(original), str(revised)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
        assert result.returncode == 0 and receipt.is_file(), result.stdout[-4000:] + result.stderr[-4000:]
        reports[phase] = json.loads(receipt.read_text(encoding="utf-8"))
    assert len({report["pid"] for report in reports.values()}) == 3
    assert reports["reopen"]["artist_references_preserved"] and reports["reopen"]["colliders"] == ["kept"]

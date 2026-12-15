"""MS-11. Observe the settings on a rendered material and the light on the image."""
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_lantern_switches_with_native_light_at_both_levels(workspace, engine):
    lamp = Path(__file__).parents[1] / "fixtures" / "lantern.gw.py"
    shutil.copy(lamp, workspace)
    result = {}
    for tag, strength in [("lit", 2.4), ("off", 0.)]:
        built = sdk("build", program=lamp.name, params={"brightness": strength})
        assert "bundle" in built, built
        matrix = sdk("matrix", bundle=built["bundle"], engines=[engine])
        report, = matrix["engines"]
        root = Path(built["bundle"])
        folder = root / "matrix" / engine
        keep(f"MS-11/{engine}/{tag}", {"matrix.json": matrix, "sheet.png": root / "sheet.png",
                                       **{p.name: p for p in folder.glob("*.png")}})
        assert not report["error"], report
        keep(f"MS-11/{engine}/{tag}", {"receipt.json": Path(report["receipt"])})
        assert matrix["ok"], report["mismatches"]
        emission = report["checks"]["materials"]["glow"]
        assert emission["amber"]["glow_strength"] == pytest.approx(strength, abs=.001)
        assert emission["pilot"]["glow_strength"] == pytest.approx(strength / 2, abs=.001)
        for view in ("sheet-front", "far-1"):
            path = folder / (view + ".png")
            result[tag, view] = np.asarray(Image.open(path).convert("RGB"), dtype=int)
    for view in ("sheet-front", "far-1"):
        brighter = result["lit", view] - result["off", view]
        assert np.sum((brighter[..., 0] > 65) & (brighter[..., 1] > 40)) > 200, (engine, view)


@pytest.mark.blender
def test_blender_keeps_two_revisions_of_a_lamp_after_reopen(workspace):
    import json
    import subprocess
    from greenware.matrix.engines import engine_path

    lamp = Path(__file__).parents[1] / "fixtures" / "lantern.gw.py"
    shutil.copy(lamp, workspace)
    folders = [Path(sdk("build", program=lamp.name, params={"brightness": value}, out=tag)["bundle"]).resolve()
               for value, tag in [(2.4, "lit"), (0., "off")]]
    blend, out = workspace / "both.blend", workspace / "lamp.json"
    for _ in range(2):
        subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                        "--python", str(Path(__file__).with_name("blender_glow.py")), "--",
                        str(Path(__file__).parents[2] / "importers" / "greenware-blender"),
                        *map(str, folders), str(blend), str(out)], check=True, timeout=120)
    values = json.loads(out.read_bytes())
    keep("MS-11/blender", {"reopened.json": values})
    assert values["lit"]["strength"] == pytest.approx(2.4, abs=.001)
    assert values["off"]["strength"] == 0.


@pytest.mark.unreal
def test_unreal_interrupted_update_does_not_change_a_shared_role(workspace):
    import json
    import os
    import subprocess
    from greenware.matrix.engines import engine_path
    from greenware.matrix.run import UPROJECT

    lamp = Path(__file__).parents[1] / "fixtures" / "lantern.gw.py"
    shutil.copy(lamp, workspace)
    folders = {tag: str(Path(sdk("build", program=lamp.name, params={"brightness": val}, out=tag)["bundle"]).resolve())
               for val, tag in [(2.4, "lit"), (0., "off")]}
    project = workspace / "Lamp.uproject"
    (workspace / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf8")
    script = Path(__file__).with_name("unreal_lamp.py")
    rows = []
    for phase in ("place", "apply", "reopen"):
        output = workspace / (phase + ".json")
        args = {**folders, "phase": phase, "out": str(output)}
        log = workspace / (phase + ".log")
        with log.open("w", encoding="utf8") as f:
            process = subprocess.run([str(engine_path("unreal")), str(project), f"-ExecutePythonScript={script}",
                                      "-RenderOffScreen", "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout",
                                      "-FullStdOutLogOutput"], env={**os.environ, "GW_LAMP": json.dumps(args)},
                                     stdout=f, stderr=subprocess.STDOUT, timeout=600)
        assert process.returncode == 0 and output.exists(), log
        row = json.loads(output.read_bytes())
        assert "error" not in row, row.get("error")
        rows.append(row)
    keep("MS-11/unreal", {"reopened.json": rows})
    first, second, again = rows
    assert len({row["pid"] for row in rows}) == 3
    assert first["initial"] == first["_stage_mesh"] == first["_save_mesh"] == second["opened"]
    station, hut = (first["initial"][key] for key in ("station", "hut"))
    assert station["role"] == hut["role"] and hut["strength"] == pytest.approx(2.4)
    assert second["scene"] == again["opened"] and again["scene"]["hut"] == hut
    changed = again["scene"]["station"]
    assert changed["id"] == station["id"] and changed["mesh"] == station["mesh"]
    assert changed["strength"] == 0. and changed["role"] != station["role"]

"""Small spindles and the truck carrying them must change detail at the same distances."""
import json
from pathlib import Path
import shutil

import pytest

from engines.common import keep
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import switch_distances
from helpers.three_ways import sdk


@pytest.mark.engine
@pytest.mark.unreal
def test_unreal_keeps_the_short_trucks_spindles_in_step(workspace):
    program = Path(__file__).resolve().parents[2] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    built = sdk("build", program="programs/pipit.gw.py",
                params={"wheelbase": 1.72, "enamel": "#E8A52B", "fleet": 7})
    bundle = built["bundle"]
    wanted = switch_distances(read_bundle(bundle).sidecar)
    result = sdk("matrix", bundle=bundle, engines=["unreal"])
    report, = result["engines"]
    assert result["ok"], (report["error"], report["mismatches"])
    path = Path(report["receipt"])
    observed = json.loads(path.read_bytes())["switch"]
    assert observed["values"] == pytest.approx(wanted, rel=1e-5)
    assert len(wanted) == 2 and len(observed["components"]) == 8
    for name in ("steer_left", "steer_right"):
        component = observed["components"][name]
        near, far = component["screen_sizes"]
        assert near - far >= .0001
        assert component["sphere_radius_m"] > .0936
    keep("M0-16/vehicle", {f.name: f for f in [path, *path.parent.glob("*.png")]})

"""Use the native vertex streams from the imported, editable meshes, including the last value channel."""
import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from engines.common import through, keep
from greenware.matrix.corners import engine_corners
from test_far_slide import SIGNAL, PROGRAM, expected

pytestmark = pytest.mark.engine
ENGINES = [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("three", "godot", "blender", "unity", "unreal")]


@pytest.mark.parametrize("engine", ENGINES)
def test_the_last_value_survives_import_and_the_edges_meet_at_the_switch(workspace, engine):
    shutil.copyfile(SIGNAL, PROGRAM)
    report = through(engine, PROGRAM, "M1-14")
    path = Path(report["receipt"])
    receipt = json.loads(path.read_bytes())
    keep("M1-14", {f"signal.{engine}.far.png": path.parent / receipt["far_pictures"]["1"]})
    values = json.loads(Path("out/signal/signal.gw.json").read_bytes())["values"]
    assert len(report["checks"]["values_worst"]) == 8
    if engine == "unreal":
        assert len(receipt["objects"]) == 2
        for obj in receipt["objects"]:
            assert obj["lightmap_uvs"] is False
            assert obj["full_precision_uvs"] and obj["uv_channels"] == 5
    streams = [engine_corners(engine, c) for c in (receipt["corners"], receipt["levels"][1]["corners"])]
    residuals = []
    for level, s in enumerate(streams):
        assert set(s.uv) == set(range(5))
        def field(name):
            v = values[name]
            return s.uv[v["set"]][:, "xy".index(v["channel"])]
        motion = np.column_stack([field("slide." + c) for c in "xyz"])
        assert np.isfinite(motion).all()
        if level == 1:
            assert not motion.any()
            continue
        for k in (1, 2, 3):
            mask = field("part") == k
            assert mask.any()
            np.testing.assert_allclose(field("wet")[mask], .82 - .25*(k-1), atol=1e-6)
            delta = expected(k, s.uv[0][mask])
            error = np.linalg.norm(motion[mask] - delta, axis=1).max()
            assert error < 2e-6, (k, error)
            endpoints = s.position[mask] + motion[mask]
            if k == 2:
                f = endpoints.reshape(-1, 3, 3)
                assert abs(np.cross(f[:, 1] - f[:, 0], f[:, 2] - f[:, 0])).max() < 2e-6
            else:
                dist = np.linalg.norm(endpoints[:, None] - streams[1].position[None], axis=2)
                assert dist.min(axis=1).max() < 2e-6
            residuals.append(dict(part=k, worst_m=float(error)))
    keep("M1-14", {f"endpoints.{engine}.json": {"parts": residuals}})

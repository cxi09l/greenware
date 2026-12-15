"""A clay study caught an unsupported tray. Keep the contact and moving envelope checks."""
from pathlib import Path

import numpy as np
import pytest

import greenware
from greenware.bundle.read import read_bundle
from greenware.measure.surface import point_faces, read_surfaces

PROGRAM = Path(__file__).resolve().parents[1] / "examples/pipit/pipit.gw.py"


def wheel_clearances(bundle, level):
    """Bound the whole sweep, including tyre paint. No sampling of individual angles."""
    side = bundle.sidecar
    surfaces, _ = read_surfaces(bundle, level)
    parts = side["parts"]
    joints = {j["node"]: j for j in side["joints"]}
    for name, joint in joints.items():
        if not name.startswith("roll_"):
            continue
        pivot = np.array(joint["pivot"])
        assert joint["axis"] == [1, 0, 0] and joint["limits"] == [-180, 180]
        limit = 0.
        if name.startswith("roll_front_"):
            steer = joints[joint["parent"]]
            assert steer["axis"] == [0, 0, 1] and steer["pivot"] == joint["pivot"]
            assert steer["limits"] == [-28, 28]
            limit = np.deg2rad(28)
        verts = np.concatenate([s.faces.reshape(-1, 3) for i, s in surfaces.items()
                                if parts[i].get("node") == name]) - pivot
        # A sphere bounds the roll in any direction. The swept width is tighter
        # for inboard structures. Maximise |x| cos(angle) + r sin(angle) on [0,limit].
        radius = np.linalg.norm(verts, axis=1).max()
        horizontal = np.abs(verts[:, 0])
        radial = np.linalg.norm(verts[:, 1:], axis=1)
        assert radial.max() == pytest.approx(.297, abs=1e-6)
        theta = np.minimum(np.arctan2(radial, horizontal), limit)
        reach = (horizontal*np.cos(theta) + radial*np.sin(theta)).max()
        for i, s in surfaces.items():
            if "node" in parts[i] or parts[i]["group"] in ("axle", "spindle"):
                continue
            xs = s.faces[:, :, 0]
            lateral = max(pivot[0]-xs.max(), xs.min()-pivot[0]) - reach
            gap = np.sqrt(point_faces(pivot, s.faces).min()) - radius
            yield name, parts[i]["group"], max(gap, lateral)


@pytest.mark.parametrize("wheelbase", [1.72, 1.96, 2.22])
def test_a_revised_truck_keeps_the_frame_connected_and_every_wheel_clear(workspace, wheelbase):
    truck = greenware.build(program="programs/pipit.gw.py", text=PROGRAM.read_text(encoding="utf-8"),
                            params={"wheelbase": wheelbase})
    stored = read_bundle(truck.bundle)
    assert len(stored.levels) == 3
    for i, level in enumerate(truck.measures.levels):
        assert not level.get("flush_faces")
        graph = greenware.measure(truck.bundle, contacts=True, level=i).contacts
        assert graph["component_count"] == 1
        rows = list(wheel_clearances(stored, i))
        assert len({name for name, _, _ in rows}) == 4
        assert min(r[2] for r in rows) > .009, min(rows, key=lambda r: r[2])
    side = stored.sidecar
    assert len(side["joints"]) == 7
    sockets = {a["name"]: a for a in side["attachments"]}
    assert sockets["gate_tip"]["parent"] == "tailgate"
    assert sockets["cargo"]["position"] == pytest.approx([0, .75 + (wheelbase-1.96)/2 + .025, .768])
    assert sockets["rear_left"]["position"] == pytest.approx([-.788, wheelbase-.98, .297])
    shapes = {c["group"]: c for c in side["gameplay"]["collision"]}
    assert shapes["gate"]["node"] == "tailgate"
    assert shapes["wheel_front_left"]["node"] == "steer_left"
    assert shapes["gate"]["center"] == pytest.approx([0, wheelbase-.324, .937])
    assert len(shapes) == 9
    surfaces = side["gameplay"]["surface"]
    assert set(shapes) == set(surfaces)
    assert all(surfaces[key] == "rubber" for key in shapes if key.startswith("wheel_"))
    assert surfaces["gate"] == "metal" and surfaces["tray"] == "wood"
    assert side["gameplay"]["project"]["mail"]["load_area_m"] == [1.327, round(wheelbase-.344, 3)]

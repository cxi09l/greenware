"""M1-34: authoring, stored frames, and the built socket node agree."""
import json
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, box
from greenware.bundle.read import read_bundle
from greenware.matrix.corners import socket_frames
from greenware.measure.report import attachment_frames
from greenware.record.schema import AttachmentRecord, PartsRecord
from helpers.three_ways import three_ways
from test_measure_frames import glb_nodes


PROGRAM = """from greenware import Asset, box, hinge


def build(p):
    a = Asset("oriented")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    base = a.part(box(1, 0.5, 0.1), group="base", material="grey", at=(1, 2, 3), turn=90)
    arm = a.part(box(0.2, 0.5, 0.1), group="arm", material="grey", on=base, at=(0, 1, 0),
                 turn=(90, 0, 0), moves=hinge("z", (0, 90)))
    tip = a.part(box(0.1, 0.1, 0.1), group="tip", material="grey", on=arm, at=(0, 0, 1))
    a.attach("plain", on=tip)
    a.attach("quarter", on=tip, at=(1, 0, 0), turn=90)
    a.attach("tilted", on=tip, at=(1, 0, 0), turn=(90, 0, 90))
    a.attach("aimed", on=tip, at=(1, 0, 0), facing=(2, 0, 0), up=(3, 4, 0))
    a.attach("root", on=base, facing=(2, 0, 0))
    return a
"""


@pytest.mark.parametrize(("options", "message"), [
    ({"turn": 90, "facing": (1, 0, 0)}, "either turn= or facing="),
    ({"turn": 90, "up": (0, 0, 1)}, "up= requires facing="),
    ({"up": (0, 0, 1)}, "up= requires facing="),
    ({"facing": (0, 0, 0)}, "facing= must be a nonzero"),
    ({"facing": (1, 0, 0), "up": (0, 0, 0)}, "up= must be a nonzero"),
    ({"facing": (0, 0, 1)}, "explicit up="),
    ({"facing": (2, 3, 4), "up": (-4, -6, -8)}, "parallel"),
    ({"facing": (1, 0)}, "facing= must be three finite"),
    ({"facing": (10**500, 0, 0)}, "facing= must be three finite"),
    ({"facing": (True, 0, 0)}, "facing= must be three finite"),
    ({"facing": (float("nan"), 0, 0)}, "facing= must be three finite"),
    ({"facing": (1, 0, 0), "up": (0, 0, float("inf"))}, "up= must be three finite"),
    ({"facing": (1, 0, 0), "up": "001"}, "up= must be three finite"),
    ({"turn": True}, "turn= must be three finite"),
    ({"turn": (0, float("inf"), 0)}, "turn= must be three finite"),
])
def test_invalid_orientation_is_refused_by_author_and_record(options, message):
    asset = Asset("shapes")
    part = asset.part(box(1, 1, 1), group="base", material="grey")
    with pytest.raises(ValueError, match=message):
        asset.attach("point", on=part, **options)
    assert "attachments" not in asset.to_record(source="", params={})

    direct = dict(options)
    if type(direct.get("turn")) is int:
        direct["turn"] = 0, 0, direct["turn"]
    with pytest.raises(ValueError, match=message):
        AttachmentRecord(name="point", on=0, **direct)


def test_directions_are_normalized_before_building_the_basis():
    asset = Asset("shapes")
    part = asset.part(box(1, 1, 1), group="base", material="grey")
    asset.attach("point", on=part, facing=np.array([1e-300, 1e-300, 0]), up=(1e300, 1e300, 1e300))
    record = PartsRecord.model_validate(asset.to_record(source="", params={}))
    frame, = attachment_frames(record)
    assert frame["front"] == [0.7071, 0.7071, 0.0]
    assert frame["up"] == [0.0, 0.0, 1.0]


def test_orientation_through_sdk_cli_mcp_record_glb_and_measure(workspace):
    program = "programs/oriented.gw.py"
    (workspace / program).write_text(PROGRAM, encoding="utf-8")
    built = three_ways("build", program=program)
    folder = Path(built["bundle"])
    bundle = read_bundle(folder)
    record = json.loads((folder / "oriented.parts.json").read_bytes())
    assert record["attachments"] == [
        {"name": "plain", "on": 2, "at": [0.0, 0.0, 0.0]},
        {"name": "quarter", "on": 2, "at": [1.0, 0.0, 0.0], "turn": [0.0, 0.0, 90.0]},
        {"name": "tilted", "on": 2, "at": [1.0, 0.0, 0.0], "turn": [90.0, 0.0, 90.0]},
        {"name": "aimed", "on": 2, "at": [1.0, 0.0, 0.0], "facing": [2.0, 0.0, 0.0], "up": [3.0, 4.0, 0.0]},
        {"name": "root", "on": 0, "at": [0.0, 0.0, 0.0], "facing": [2.0, 0.0, 0.0]},
    ]

    # The arm's +X, +Y and +Z point along world +Y, +Z and +X. The tip is one metre along
    # the arm's +Z, and the offset sockets are another metre along the tip's +X.
    expected = {
        "plain": ((1, 2, 3), (0, 0, -1), (1, 0, 0), "arm"),
        "quarter": ((1, 3, 3), (0, 1, 0), (1, 0, 0), "arm"),
        "tilted": ((1, 3, 3), (-1, 0, 0), (0, 1, 0), "arm"),
        "aimed": ((1, 3, 3), (0, 1, 0), (0, 0, 1), "arm"),
        "root": ((1, 2, 3), (0, 1, 0), (0, 0, 1), None),
    }
    measured = three_ways("measure", bundle=built["bundle"], detail="full")
    nodes = glb_nodes(folder)
    side = {row["name"]: row for row in bundle.sidecar["attachments"]}
    assert [row["name"] for row in measured["attachments"]] == list(expected)
    for row in measured["attachments"]:
        name = row["name"]
        position, front, up, under = expected[name]
        assert row["position_m"] == list(position)
        assert row["front"] == list(front)
        assert row["up"] == list(up)
        np.testing.assert_equal(row["right"], np.cross(up, front))
        assert row["gltf"].get("under") == under
        assert side[name]["parent"] == (under or "oriented")
        node = nodes[row["node"]]
        np.testing.assert_allclose(node[:3, 3], row["gltf"]["position_m"], atol=1e-6)
        np.testing.assert_allclose(node[:3, 2], row["gltf"]["front"], atol=1e-6)
        np.testing.assert_allclose(node[:3, 1], row["gltf"]["up"], atol=1e-6)

    # The hinge rotates about the arm's +Z (world +X). The aimed socket's front turns
    # from world +Y to +Z while up turns from +Z to -Y. Its position turns with the arm.
    moved = socket_frames(bundle, "arm", 90)["socket_aimed"]
    np.testing.assert_allclose(moved[:3, 3], (1, 2, 4), atol=1e-6)
    np.testing.assert_allclose(-moved[:3, 1], (0, 0, 1), atol=1e-6)
    np.testing.assert_allclose(moved[:3, 2], (0, -1, 0), atol=1e-6)

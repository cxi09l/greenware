"""M0-01: a box program builds into a bundle, alike through the SDK, the CLI and MCP."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "importers" / "shared"))
from conftest import validate_glbs  # noqa: E402
from greenware_glb import read_glb  # noqa: E402
from helpers.three_ways import mcp, sdk, three_ways  # noqa: E402

BOX = "programs/box.gw.py"


def test_box_builds_alike_three_ways(workspace):
    r = three_ways("build", program=BOX)
    assert r["asset"] == "box"
    assert r["levels"] == [{"level": 0, "file": "box.glb", "triangles": 12, "draw_calls": 1}]
    assert r["bounds"] == {"min": [-0.2, -0.15, 0.0], "max": [0.2, 0.15, 0.2]}
    assert r["materials"] == ["wood"]
    assert r["bundle"] == "out/box"
    assert sorted(r["files"]) == [
        "box.files.json", "box.glb", "box.gw.json", "box.gw.py", "box.parts.json", "box.recipe.json",
    ]


def test_bundle_contents(workspace):
    r = sdk("build", program=BOX)
    out = workspace / r["bundle"]
    record = json.loads((out / "box.parts.json").read_text(encoding="utf-8"))
    assert record["greenware"] == "parts-2" and record["asset"] == "box"
    assert record["parts"][0]["shape"] == {"kind": "box", "params": {"size": [0.4, 0.3, 0.2]}}
    side_bytes = (out / "box.gw.json").read_bytes()
    side = json.loads(side_bytes)
    assert side["greenware"] == "sidecar-1"
    assert side["fingerprint"] == r["fingerprint"] and side["source"] == r["source"]
    assert side["frame"] == {"units": "m", "up": "+z", "front": "-y"}
    assert side["values"]["part"] == {"set": 1, "channel": "x", "range": [0.0, 0.0]}
    assert (out / "box.gw.py").read_text(encoding="utf-8") == (workspace / BOX).read_text(encoding="utf-8")

    glb = read_glb((out / "box.glb").read_bytes())
    pointer = glb.json["asset"]["extras"]["greenware"]
    assert pointer == {"sidecar": "box.gw.json", "sha256": hashlib.sha256(side_bytes).hexdigest()}
    assert all("uri" not in b for b in glb.json["buffers"])


def test_glb_in_gltf_frame(workspace):
    """The program's Z up becomes glTF's Y up; its front (-Y) becomes glTF's +Z."""
    r = sdk("build", program=BOX)
    glb = read_glb((workspace / r["bundle"] / "box.glb").read_bytes())
    acc = glb.json["accessors"][glb.json["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert acc["min"] == pytest.approx([-0.2, 0.0, -0.15]) and acc["max"] == pytest.approx([0.2, 0.2, 0.15])


def test_validator_passes(workspace):
    r = sdk("build", program=BOX)
    (report,) = validate_glbs([workspace / r["bundle"] / "box.glb"])
    assert report["errors"] == 0, report["messages"]
    assert report["warnings"] == 0, report["messages"]


def test_rebuild_is_identical(workspace):
    a = sdk("build", program=BOX)
    first = (workspace / a["bundle"] / "box.glb").read_bytes()
    b = sdk("build", program=BOX)
    # Everything but the build's times, which differ from run to run.
    assert {k: v for k, v in a.items() if k != "timing_s"} == {k: v for k, v in b.items() if k != "timing_s"}
    assert (workspace / b["bundle"] / "box.glb").read_bytes() == first


def test_params_change_source_and_fingerprint(workspace):
    a = sdk("build", program=BOX)
    b = three_ways("build", program=BOX, params={"width": 0.5})
    assert b["bounds"]["max"][0] == 0.25
    assert a["source"] != b["source"] and a["fingerprint"] != b["fingerprint"]


@pytest.mark.parametrize(
    "kw, code",
    [
        ({"program": "programs/missing.gw.py"}, "NO_PROGRAM"),
        ({"program": BOX, "params": {"colour": 1}}, "UNKNOWN_PARAM"),
        ({"program": "programs/broken.gw.py", "text": "def build(p):\n    return 1 / 0\n"}, "PROGRAM_FAILED"),
        ({"program": "programs/other.gw.py", "text": "from greenware import Asset, box\n\ndef build(p):\n"
          "    a = Asset('box')\n    a.part(box(1, 1, 1), group='g', material='m')\n    return a\n"}, "NAME_MISMATCH"),
    ],
)
def test_failures_alike_three_ways(workspace, kw, code):
    r = three_ways("build", **kw)
    assert r["error"]["code"] == code
    assert r["error"]["next"]
    assert str(workspace) not in json.dumps(r), "failures hold no absolute path"


def test_program_as_text_over_mcp(workspace):
    text = (workspace / BOX).read_text(encoding="utf-8")
    r = mcp("build", program="programs/new/box.gw.py", text=text)
    assert r["asset"] == "box" and (workspace / "programs/new/box.gw.py").read_text(encoding="utf-8") == text

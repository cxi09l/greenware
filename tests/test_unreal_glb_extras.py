"""UE 5.9 reads every asset.extras value as text. The bundle link itself must stay structured."""
import hashlib
import json
from pathlib import Path
import struct
import sys
from unittest.mock import MagicMock, patch

import pytest


def _source(extras, socket=False):
    doc = {
        "asset": {"version": "2.0", "extras": extras},
        "buffers": [{"byteLength": 4}],
        "nodes": [{"name": "body", "mesh": 0, "skin": 0, "extras": {"part": {"id": 42}}},
                  {"name": "hinge"}],
        "skins": [{"joints": [1], "skeleton": 1}],
        "meshes": [{"name": "rail"}, {"name": "panel"}],
        "animations": [{"channels": [{"target": {"node": 1, "path": "rotation"}}]}],
    }
    if socket:
        doc["nodes"][1]["children"] = [2]
        doc["nodes"].append({"name": "hook"})
    doc["scenes"] = [{"nodes": [0, 1, len(doc["nodes"])]}]
    doc["nodes"].append({"name": "panel", "mesh": 1, "skin": 0})
    raw = json.dumps(doc, indent=2).encode()
    raw += b" " * (-len(raw) % 4)
    chunks = struct.pack("<I4s", len(raw), b"JSON") + raw + struct.pack("<I4s4s", 4, b"BIN\0", b"data")
    chunks += struct.pack("<I4s4s", 4, b"TEST", b"keep")
    return struct.pack("<4sII", b"glTF", 2, len(chunks) + 12) + chunks


@pytest.mark.parametrize("route", ["whole", "socket", "far_body", "far_slot", "unlinked"])
def test_interchange_link_is_local_to_the_staged_copy(monkeypatch, route):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "importers/greenware-unreal"))
    with patch.dict(sys.modules, {"unreal": MagicMock()}):
        from greenware_unreal import character
        from greenware_unreal.greenware_glb import read_glb

        monkeypatch.setattr(character, "_cached_bytes", lambda path, data: data)
        extras = {"artist": "studio"}
        if route != "unlinked":
            extras["greenware"] = {"sha256": "ab" * 32, "sidecar": "rail.gw.json"}
        path = Path("rail.glb")
        original = _source(extras, route == "socket")
        checked = read_glb(original)
        if route.startswith("far"):
            data = character.level_source(path, checked, None if route == "far_body" else "panel")
        elif route == "socket":
            data = character.interchange_source(path, checked, [{"node": "hook"}], None)
        else:
            data = character.interchange_source(path, checked, [], original)

        assert checked == read_glb(original)
        if route == "unlinked":
            assert data == original
            return
        staged = read_glb(data)
        assert staged.bin == checked.bin
        assert staged.json["asset"]["extras"]["artist"] == "studio"
        assert staged.json["nodes"][0]["extras"] == checked.json["nodes"][0]["extras"]
        text = staged.json["asset"]["extras"]["greenware"]
        assert isinstance(text, str) and json.loads(text) == extras["greenware"]
        if route.startswith("far"):
            assert "animations" not in staged.json
            assert staged.json["meshes"] == [{"name": "rail" if route == "far_body" else "panel"}]
        elif route == "socket":
            assert [n["name"] for n in staged.json["nodes"]] == ["body", "hinge", "panel"]
            assert staged.json["scenes"] == [{"nodes": [0, 1, 2]}]
            assert staged.json["animations"] == checked.json["animations"]
        else:
            assert data.endswith(original[-24:])  # BIN and optional extra chunk.
            staged.json["asset"]["extras"]["greenware"] = json.loads(text)
            assert staged.json == checked.json


RAIL = """
from greenware import Asset, box, drop


def build(p):
    a = Asset("rail")
    post = a.bone("post", length=.5)
    hinge = a.bone("hinge", on=post, length=.3)
    a.part(box(.06, .06, .5), on=post, at=(0, 0, .25), group="mast", material="oak")
    a.part(box(.4, .05, .06), on=hinge, at=(.23, 0, .04), group="arm", material="oak")
    a.part(box(.02, .07, .07), on=hinge, at=(.4, 0, .04), group="band", material="oak")
    a.levels(2, band=drop(from_level=1))
    return a
"""


@pytest.mark.engine
@pytest.mark.unreal
def test_unreal_reads_linked_skin_and_far_level(tmp_path, monkeypatch):
    import greenware
    from greenware.bundle.read import read_bundle
    from greenware.matrix.run import run_engine

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(tmp_path))
    bundle = read_bundle(Path(greenware.build(program="rail.gw.py", text=RAIL).bundle))
    files = [bundle.path / row["file"] for row in bundle.sidecar["levels"]]
    files.extend([bundle.path / "rail.gw.json", bundle.path / "rail.files.json"])
    before = {p: p.read_bytes() for p in files}
    out = tmp_path / "engine"
    receipt, _ = run_engine("unreal", bundle.path, out)
    log = (out / "log.txt").read_text("utf8").splitlines()
    assert any("Interchange start importing source" in line and "rail.glb" in line for line in log)
    errors = [line for line in log if "LogJson: Error:" in line and "'Object'" in line and "'String'" in line]
    assert not errors, errors[:3]
    assert before == {p: p.read_bytes() for p in files}
    assert receipt["loaded"] == [
        {"file": p.name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        for p, data in before.items() if p.suffix == ".glb"
    ]
    assert [level["triangles"] for level in receipt["levels"]] == [36, 24]
    assert [b["name"] for b in receipt["skin"]["bones"]] == ["post", "hinge"]
    assert receipt["skin"]["far"][0]["skeleton"] == receipt["skin"]["skeleton"]

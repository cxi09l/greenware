"""The Windows and Linux suites exercise the same four M0 reference assets."""
import json
from pathlib import Path
import struct

import pytest

from greenware.bundle.read import parse_glb
from helpers.three_ways import sdk


# Exercise an authored value, texture coordinates and positions on both near and far geometry.
CASES = {"mallotus": (1, "dry"), "rifle": (1, "uv0"), "character": (0, "uv0"), "building": (1, "position")}
DELTA = 0.0125


def change_one_value(folder, name):
    """Change a single float in the supplied test copy and retain its original file inventory."""
    level, field = CASES[name]
    glb = folder / (f"{name}.{level}.glb" if level else f"{name}.glb")
    data = bytearray(glb.read_bytes())
    doc, binary = parse_glb(bytes(data))
    side = json.loads((folder / f"{name}.gw.json").read_bytes())
    if field in side["values"]:
        location = side["values"][field]
        attribute, component = f"TEXCOORD_{location['set']}", "xy".index(location["channel"])
    else:
        attribute, component = {"uv0": "TEXCOORD_0", "position": "POSITION"}[field], 0
    primitive = next(p for mesh in doc["meshes"] for p in mesh["primitives"] if attribute in p["attributes"])
    accessor = doc["accessors"][primitive["attributes"][attribute]]
    view = doc["bufferViews"][accessor["bufferView"]]
    assert accessor["componentType"] == 5126
    stride = view.get("byteStride", {"VEC2": 8, "VEC3": 12}[accessor["type"]])
    vertex = 2
    assert accessor["count"] > vertex
    offset = len(data) - len(binary) + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    offset += stride * vertex + 4 * component
    value, = struct.unpack_from("<f", data, offset)
    struct.pack_into("<f", data, offset, value + DELTA)
    glb.write_bytes(data)
    return glb.name, doc["materials"][primitive["material"]]["name"]


def check_match(report, built):
    assert report["ok"] and report["integrity"] == "match"
    assert report["moved"] == report["changed_files"] == report["sidecar"] == report["links"] == []
    assert report["recorded"] == report["files"] == report["rebuilt"] == built["fingerprint"]
    assert report["source_recorded"] == report["source_rebuilt"] == built["source"]
    assert report["output_recorded"] == report["output_files"] == report["output_rebuilt"] == built["output_id"]


def check_difference(report, name, filename, material):
    assert not report["ok"] and report["integrity"] == "changed"
    assert report["recorded"] == report["rebuilt"] != report["files"]
    assert report["changed_files"] == [filename]
    change, = report["moved"]
    assert (change["level"], change["value"]) == CASES[name]
    assert (change["material"], change["first"], change["moved"]) == (material, 2, 1)
    assert change["largest"] == pytest.approx(DELTA, abs=.0001)


@pytest.mark.parametrize("name", CASES)
def test_reference_fingerprint_and_exact_difference(workspace, name):
    built = sdk("build", program=f"programs/{name}.gw.py")
    assert "error" not in built, built
    bundle = built["bundle"]
    check_match(sdk("check", bundle=bundle), built)
    filename, material = change_one_value(Path(bundle), name)
    check_difference(sdk("check", bundle=bundle), name, filename, material)

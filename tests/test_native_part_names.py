"""Check an authored name lookup against the native triangle corners actually carrying its ID."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import compare_corners
from helpers.three_ways import sdk


GROUPS = ("receiver", "barrel", "stock", "grip", "pin", "sight")
TRIANGLES = (12, 44, 12, 12, 44, 16)
MATERIALS = ("metal", "metal", "wood", "wood", "roof", "metal")


def named_native_triangles(receipt):
    lookup = receipt["part_names"]
    assert lookup == {str(i): group for i, group in enumerate(GROUPS)}
    corners = receipt["corners"]
    # This fixture only carries part ID. It occupies TEXCOORD_1.x in each native mesh.
    ids = np.asarray(corners["uv"]["1"])[:, 0].reshape(-1, 3)
    assert np.array_equal(ids, ids.round())
    assert np.all(ids == ids[:, :1]), "a native triangle belongs to exactly one authored part"
    labels = [lookup[str(int(row[0]))] for row in ids]
    result = Counter(zip(labels, corners["material"], strict=True))
    expected = {(group, material): count for group, material, count in zip(GROUPS, MATERIALS, TRIANGLES, strict=True)}
    assert result == expected
    return {group: result[group, material] for group, material in zip(GROUPS, MATERIALS, strict=True)}


def test_changed_native_group_fails_even_when_vertices_and_materials_match(workspace):
    # Replay an actual earlier receipt to isolate a single label error from numeric geometry.
    archive = Path(__file__).resolve().parents[1] / "tests/fixtures/made_asset/made.zip"
    with ZipFile(archive) as inputs:
        native = json.loads(inputs.read("sdk/blender/receipt.json"))
    built = sdk("build", program="programs/made.gw.py")
    bundle = read_bundle(workspace / built["bundle"])
    native["part_names"] = {str(i): name for i, name in enumerate(GROUPS)}
    assert named_native_triangles(native)
    assert compare_corners("blender", native, bundle)[0] == []
    renamed = deepcopy(native)
    renamed["part_names"]["2"] = "changed-group"
    assert "part names: imported ID-to-group lookup differs from the bundle" in compare_corners("blender", renamed, bundle)[0]

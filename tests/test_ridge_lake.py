"""The terrain that supports the grove is the one sent to the game."""
import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from conftest import validate_glbs
from engines.common import keep
from greenware.bundle.frame import TO_GLTF
from greenware.bundle.read import parse_glb, read_bundle
from helpers.three_ways import sdk

SOURCE = Path(__file__).resolve().parents[1] / "examples/ridge_lake"


def build_valley(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    shutil.copytree(SOURCE, "programs", ignore=shutil.ignore_patterns("__pycache__"))
    result = sdk("build", program="programs/ridge_lake.scene.gw.py")
    assert "error" not in result, result
    return result


def test_programs_and_imported_triangles_support_the_same_forested_valley(tmp_path, monkeypatch):
    built = build_valley(tmp_path, monkeypatch)
    folder = Path(built["bundle"])
    assert built["placements"] == 33 and len(built["assets"]) == 4
    side = json.loads((folder / "ridge_lake.scene.gw.json").read_bytes())
    doc, _ = parse_glb((folder / side["glb"]).read_bytes())
    check = sdk("check", bundle=built["bundle"])
    assert check.get("ok"), check
    assert all(not r["errors"] for r in validate_glbs(sorted(folder.resolve().rglob("*.glb"))))
    ground = read_bundle(folder / "assets/ground")
    surface, = [p for p in ground.levels[0][1] if p.material == "grass"]
    # Solve barycentric coordinates on the actual GLB triangles in the program frame.
    triangles = (np.asarray(surface.positions, float) @ TO_GLTF)[np.asarray(surface.indices).reshape(-1, 3)]
    xy = (triangles[:, 1:, :2] - triangles[:, :1, :2]).transpose(0, 2, 1)
    inverse = np.linalg.inv(xy)
    trees = {}
    for row in side["placements"]:
        name = row["key"]
        assert doc["nodes"][row["node"]]["name"] == name
        if name == "valley":
            continue
        x, y, z = row["at"]
        uv = np.einsum("nij,nj->ni", inverse, [x, y] - triangles[:, 0, :2])
        match = (uv >= -1e-7).all(axis=-1) & (uv.sum(axis=-1) <= 1.0000001)
        assert match.any()
        zs = triangles[match, :, 2]
        heights = zs[:, 0] + ((zs[:, 1:] - zs[:, :1]) * uv[match]).sum(axis=-1)
        assert heights == pytest.approx(z, abs=1.e-6)
        if name != "shelter":
            trees[name] = row["at"]
    assert len(trees) == 31
    for asset in side["assets"]:
        local = read_bundle(folder / asset["bundle"])
        if asset["asset"] == "spruce":
            trunk, = [p for p in local.levels[0][1] if p.material == "bark"]
            assert trunk.positions[:, 1].min() < -.1 and trunk.positions[:, 1].max() > 2.5
        if asset["asset"] == "refuge":
            timber, = [p for p in local.levels[0][1] if p.material == "pine"]
            gable = timber.positions[timber.positions[:, 1] > 4.]
            assert min(gable[:, 2]) == pytest.approx(-1.88) and max(gable[:, 2]) == pytest.approx(1.88)
    shots = [
        {"eye": [-5., -11., 3.4], "target": [3.3, 3., 3.3], "up": [0, 0, 1], "fov_deg": 41, "size": [832, 468]},
        {"eye": [17., -24., 20.], "target": [0., 1., 1.2], "up": [0, 0, 1], "ortho_height": 29, "size": [832, 520]},
    ]
    seen = sdk("picture", bundle=built["bundle"], views=shots, name="valley", grid=[2, 1])
    assert "error" not in seen, seen
    keep("terrain/valley", {"built.json": built, "views.json": seen,
                            **{Path(p).name: Path(p) for p in seen["pictures"]}})
    after = sdk("build", program="programs/ridge_lake.scene.gw.py", params={"trees": 19, "paint": "#346672"})
    assert "error" not in after and after["fingerprint"] != built["fingerprint"]
    new = json.loads((folder / "ridge_lake.scene.gw.json").read_bytes())
    assert len(new["placements"]) == 21
    for place in new["placements"][2:]:
        assert trees[place["key"]] == place["at"]

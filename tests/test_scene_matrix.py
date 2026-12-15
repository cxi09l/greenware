"""A placement near the middle of a street can be wrong without moving the scene's outer bounds."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from greenware.matrix.placements import compare_placements, for_matrix
from greenware.ops.scene_ops import _held
from helpers import three_ways as tw
from test_scene_ops import FOLDER, SCENE, good, street  # noqa: F401


@pytest.fixture
def placed(street):
    good(tw.sdk("build", program=SCENE))
    opened = _held(FOLDER, "market_street")
    return for_matrix(opened)


@pytest.mark.parametrize("engine", ["three", "blender"])
def test_a_bad_placement_is_visible_even_when_the_same_mesh_is_used(placed, engine):
    import numpy as np

    from greenware.bundle.frame import TO_GLTF
    from greenware.draw.mesh import place

    rows = []
    side = placed.sidecar["scene"]
    frame = np.eye(4)
    if engine == "three":
        frame[:3, :3] = TO_GLTF
    for i, loc in enumerate(side["placements"]):
        a = loc["asset"]
        row = side["assets"][a]
        world = frame @ place(loc["at"], loc["turn"]) @ frame.T
        count = placed.sidecar["geometry_counts"][engine][a]
        rows.append({"name": f"{row['asset']}.{i}", "node": loc["node"], "world": world.tolist(),
                     "meshes": [a], "geometry": list(range(a * 10, a * 10 + count)),
                     "triangles": row["triangles"], "rigs": []})
    base = {"asset": placed.asset, "placements": rows}
    if engine == "three":
        base["plain"] = {"triangles": 3740}
    bad, checks = compare_placements(engine, base, placed)
    assert not bad, bad
    assert checks["placements"]["count"] == 21 and checks["placements"]["triangles"] == 3740
    for field, value in (("name", rows[0]["name"]), ("node", -1), ("meshes", [0]), ("geometry", [321]),
                         ("world", np.eye(4).tolist()), ("triangles", 42), ("rigs", [11])):
        modified = copy.deepcopy(base)
        modified["placements"][3][field] = value
        errors, _ = compare_placements(engine, modified, placed)
        assert errors and rows[3]["name"] in " ".join(errors), (field, errors)
    assert compare_placements(engine, {**base, "placements": rows[:-1]}, placed)[0]
    assert compare_placements(engine, {**base, "placements": rows + rows[:1]}, placed)[0]
    assert compare_placements(engine, {**base, "asset": "other"}, placed)[0]
    for fault in ("shared", "duplicate", "missing"):
        modified = copy.deepcopy(base)
        for item in modified["placements"]:
            if item["meshes"] == [1]:
                if fault == "shared":
                    item["geometry"][0] = rows[0]["geometry"][0]
                elif fault == "duplicate":
                    item["geometry"].append(item["geometry"][0])
                else:
                    item["geometry"].pop()
        errors, _ = compare_placements(engine, modified, placed)
        assert "geometry" in " ".join(errors), (fault, errors)
    if engine == "three":
        assert compare_placements(engine, {**base, "plain": {"triangles": 0}}, placed)[0]


def test_roles_and_unsupported_targets_get_working_asset_and_scene_steps(placed):
    for args in (dict(engines=["unity", "godot"]), dict(engines=["three"], roles={"iron": "project_iron"})):
        err = tw.every_route("matrix", bundle=str(FOLDER), **args)["error"]
        assert "assets/road" in err["next"] and "three" in str(err) and "blender" in str(err)
    assert not (FOLDER / "matrix").exists()


def test_edited_scene_bytes_never_reach_an_engine(placed):
    f = FOLDER / "market_street.scene.glb"
    f.write_bytes(f.read_bytes() + b"changed")
    err = tw.every_route("matrix", bundle=str(FOLDER), engines=["three", "blender"])["error"]
    assert err["code"] == "BAD_BUNDLE" and f.name in err["message"]
    assert not (FOLDER / "matrix").exists()


def test_scene_matrix_can_override_the_project_roles(placed, monkeypatch):
    import importlib

    op = importlib.import_module("greenware.ops.matrix")
    monkeypatch.setenv("GREENWARE_MATRIX_ROLES", '{"paint": "red"}')
    err = tw.sdk("matrix", bundle=str(FOLDER), engines=["three"])["error"]
    assert "roles={}" in err["next"]
    monkeypatch.setattr(op, "_matrix", lambda b, engines, roles: (b.asset, engines, roles))
    assert op.matrix(str(FOLDER), ["three"], roles={}) == ("market_street", ["three"], {})


def test_moving_mesh_axis_normals_do_not_store_platform_dependent_roundoff():
    from types import SimpleNamespace
    import numpy as np
    from greenware.bundle.write import _in_node
    from greenware.draw.mesh import place

    world = place((0, 0, 0), (0, 0, 25))
    known = np.array([[1., 0., 0.], [1e-9, 1., 0.], [0., 1., 0.]])
    mesh = SimpleNamespace(positions=known, normals=known @ world[:3, :3].T)
    _, normals = _in_node(SimpleNamespace(node="drawer", mesh=mesh), {"drawer": world})
    assert np.all(normals[known == 0] == 0) and not np.signbit(normals[known == 0]).any()
    assert np.allclose(normals, known, rtol=1e-6, atol=1e-15)

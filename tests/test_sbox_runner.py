"""Offline checks of the s&box receipt. These never start the CLI or editor."""
import copy
import io
import json
from types import SimpleNamespace

import pytest

from scripts.sbox.editor import Client, check_project
from scripts.sbox.measure import check_revision, measure


def specimen():
    # glTF in metres (X, Y, Z) -> s&box in inches (Z, X, Y). A non-centred asymmetric face.
    primitive = SimpleNamespace(material="oak", uv0=[(0, .1), (1, .1), (0, .9)], indices=[(0, 1, 2)])
    bundle = SimpleNamespace(
        generation="A", sidecar={},
        at_rest=lambda: [(primitive, [(0, 0, .0254), (.0508, 0, .0254), (0, .0762, .0254)],
                          [(0, 0, 1)] * 3)],
    )
    model = "models/greenware/probe/probe.vmdl"
    material = "models/greenware/probe/oak.vmat"
    plan = {"bundle_generation": "A", "model": model, "materials": {"oak": material}}
    observed = {
        "id": "05b817a6-7f96-41c0-8ab8-7f53570a65fa", "model": model,
        "position": [23, -17, 42], "angles": [5, 37, 9], "scale": [1.25, 1.25, 1.25],
        "material_override": "materials/default.vmat",
        "vertices": [[1, 0, 0, 1, 0, 0, 0, .1], [1, 2, 0, 1, 0, 0, 1, .1],
                     [1, 0, 3, 1, 0, 0, 0, .9]],
        "index_count": 3, "draws": [{"material": material, "indices": [2, 0, 1]}],
    }
    return bundle, plan, observed


def test_sbox_readback_cannot_verify_two_states_as_one_model():
    bundle, plan, native = specimen()
    bundle.sidecar = {"gameplay": {"damage": [{"name": "whole"}, {"name": "broken"}]}}
    with pytest.raises(ValueError, match="damage states"):
        measure(bundle, plan, native)


def test_sbox_measures_native_draws_in_inches():
    result = measure(*specimen())
    assert result["min_inches"] == [1, 0, 0]
    assert result["max_inches"] == [1, 2, 3]
    assert result["area_inches2"] == pytest.approx(3)
    assert result["source_area_inches2"] == pytest.approx(3)
    assert result["triangles"] == 1


@pytest.mark.parametrize("defect", [
    "axis", "uv", "winding", "normal", "index", "count", "material", "generation", "area",
])
def test_sbox_rejects_bad_geometry_even_when_bounds_match(defect):
    bundle, plan, native = specimen()
    draw = native["draws"][0]
    if defect == "axis":
        native["vertices"][1][:3] = [1, -2, 0]
    elif defect == "uv":
        native["vertices"][0][-1] = .9
    elif defect == "winding":
        draw["indices"].reverse()
    elif defect == "normal":
        native["vertices"][1][3] = -1
    elif defect == "index":
        draw["indices"][0] = -1
    elif defect == "count":
        native["index_count"] = 6
    elif defect == "material":
        draw["material"] = "materials/error.vmat"
    elif defect == "generation":
        plan["bundle_generation"] = "X"
    elif defect == "area":
        native["vertices"][1][1] += .0019  # within per-corner tolerance, outside the area tolerance
    with pytest.raises(ValueError):
        measure(bundle, plan, native)


def test_sbox_revision_requires_changed_geometry_and_the_same_placement():
    first = measure(*specimen())
    revised = copy.deepcopy(first)
    revised.update(bundle_generation="B", pid=2)
    first["pid"] = 1
    with pytest.raises(ValueError, match="dimension"):
        check_revision(first, revised)
    revised["max_inches"][1] = 5
    check_revision(first, revised)
    for key, invalid in [("id", "wrong"), ("model", "new.vmdl"), ("material_override", ""),
                         ("position", [0, 0, 0]), ("angles", [0, 0, 0]), ("scale", [1, 1, 1]),
                         ("pid", 1), ("bundle_generation", "A")]:
        with pytest.raises(ValueError):
            check_revision(first, {**revised, key: invalid})


def test_sbox_refuses_another_project_or_game(tmp_path):
    project = tmp_path / "greenware.sbproj"
    correct = {"kind": "editor", "project": str(project), "pid": 3}
    check_project(correct, project)
    for bad in [{"kind": "game"}, {"project": str(tmp_path / "else.sbproj")}, {"project": ""}]:
        with pytest.raises(ValueError):
            check_project({**correct, **bad}, project)


def stub(*messages):
    return Client(io.StringIO(), io.StringIO("".join(json.dumps(m) + "\n" for m in messages)))


def test_sbox_spawn_name_is_an_argument_to_the_tool():
    client = stub({"id": 1, "result": {"structuredContent": {"id": "object"}}})
    client.schemas = {"spawn_model": {"properties": {"name": {}, "model": {}}}}
    assert client.call("spawn_model", name="Greenware proof", model="crate.vmdl") == {"id": "object"}
    assert json.loads(client.input.getvalue())["params"] == {
        "name": "spawn_model", "arguments": {"name": "Greenware proof", "model": "crate.vmdl"},
    }


def test_sbox_rpc_skips_notifications_and_handles_json_text():
    client = stub({"method": "notifications/message"}, {"id": 1, "result": {
        "content": [{"type": "text", "text": '{"tools":[]}'}]}})
    assert client.call("search_tools") == {"tools": []}
    assert json.loads(client.input.getvalue())["params"] == {"name": "search_tools", "arguments": {}}


@pytest.mark.parametrize("message", [
    {"id": None, "error": {"message": "parse failed"}},
    {"id": 1, "result": {"isError": True, "content": [{"type": "text", "text": "compile failed"}]}},
])
def test_sbox_rpc_surfaces_failures_without_retry(message):
    with pytest.raises(RuntimeError, match="failed"):
        stub(message).call("asset_compile")

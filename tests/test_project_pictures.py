"""Matrix pictures keep checking parts that share a group with a project's material."""
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.matrix.compare import compare_bound
from greenware.matrix.sheet import compare_view, view_faults


def strip():
    ids = np.repeat([[0, 1, 2]], 14, axis=0).repeat(12, axis=1)
    original = np.full((*ids.shape, 4), [30, 160, 80, 255], dtype=np.uint8)
    actual = original.copy()
    actual[ids == 0] = [210, 44, 200, 255]
    return actual, original, ids


def test_mixed_group_still_compares_the_other_paint():
    actual, original, ids = strip()
    groups = {0: "seat", 1: "seat", 2: "legs"}

    def read():
        return compare_view(actual, original, ids, groups, project_ids=frozenset({0}))

    assert view_faults("front", "godot", compare_view(actual, original, ids, groups))
    view = read()
    assert not view_faults("front", "godot", view)
    assert view["parts"]["seat"]["project_pixels"] == view["parts"]["seat"]["colour_pixels"] == 132
    assert view["light_gain"] == 1.0
    assert "project" in view["left_out"]["seat"]
    actual[ids == 1] = [210, 44, 200, 255]
    assert any("seat" in bad for bad in view_faults("front", "godot", read()))


def test_overridden_part_still_counts_in_the_outline_cover_and_opacity():
    actual, original, ids = strip()
    groups = {0: "cloth", 1: "bar", 2: "back"}

    def read(**kwargs):
        return compare_view(actual, original, ids, groups, project_ids=frozenset({0}), **kwargs)

    view = read()
    assert view["parts"]["cloth"]["raw_off"] == 180
    assert view["parts"]["cloth"]["off"] is None
    assert view["parts"]["cloth"]["cover"] == 1
    assert not view_faults("front", "godot", view)
    actual[ids == 0, 3] = 0
    faults = view_faults("front", "godot", read())
    assert any("outline" in bad for bad in faults) and any("cloth is not drawn" in bad for bad in faults)
    assert any("see-through part cloth" in bad for bad in view_faults("front", "godot", read(see_through={"cloth": 1.0})))
    actual[..., :3] = 0
    assert any("light gain" in bad for bad in view_faults("front", "godot", read()))


@pytest.mark.parametrize("listed, asked", [({}, {}), ({"cloth": "pink"}, {}), ({"cloth": "wrong"}, {"cloth": "pink"})])
def test_unverified_project_claims_do_not_exclude_a_colour(listed, asked):
    bundle = SimpleNamespace(levels=[({"materials": [{"name": "cloth"}]}, [])])
    receipt = {"role_list": listed, "bound": {"cloth": [{"from": "project", "id": "pink"}]}}
    bad, confirmed = compare_bound(receipt, bundle, "godot", asked)
    assert bad and not confirmed


def test_project_metal_does_not_hide_a_sibling_or_exclude_it_from_lighting():
    from greenware.matrix.sheet import _picture_groups

    actual, original, ids = strip()
    parts = [{"id": i, "group": g, "material": m} for i, (g, m) in
             enumerate([("seat", "iron"), ("seat", "wood"), ("leg", "wood")])]
    materials = [{"name": name, "pbrMetallicRoughness": {"metallicFactor": k}}
                 for name, k in (("iron", 1), ("wood", 0))]
    b = SimpleNamespace(sidecar={"parts": parts}, levels=[({"materials": materials}, [])])
    groups, metal, glass = _picture_groups(b)
    assert groups[0] in metal and groups[1] not in metal and not glass
    actual[ids == 1] = [210, 44, 200, 255]
    view = compare_view(actual, original, ids, groups, metal, glass, project_ids=frozenset({0}))
    assert view["light_gain"] is not None
    assert any("seat [wood]" in bad for bad in view_faults("front", "unity", view))


def test_named_window_slot_checks_opacity_under_project_paint():
    from greenware.matrix.sheet import _picture_groups

    actual, original, ids = strip()
    original[ids == 0, 3] = 178
    parts = [{"id": 0, "group": "window", "slot": "window", "material": "glass"}]
    m = {"name": "window", "alphaMode": "BLEND", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, .7]}}
    b = SimpleNamespace(sidecar={"parts": parts}, levels=[({"materials": [m]}, [])])
    groups, metal, glass = _picture_groups(b)
    assert glass == {"window": .7}
    view = compare_view(actual, original, ids, groups, metal, glass, project_ids=frozenset({0}))
    assert any("see-through part window" in bad for bad in view_faults("front", "godot", view))


@pytest.mark.parametrize("invalid", ["", "  "])
def test_blank_project_ids_never_prove_a_binding(monkeypatch, invalid):
    import json

    from greenware.errors import GreenwareError
    from greenware.matrix.compare import ROLES_ASKED, asked_roles, checked_roles

    roles = {"cloth": invalid}
    monkeypatch.setenv(ROLES_ASKED, json.dumps(roles))
    with pytest.raises(GreenwareError):
        checked_roles(roles)
    with pytest.raises(GreenwareError):
        asked_roles()
    b = SimpleNamespace(levels=[({"materials": [{"name": "cloth"}]}, [])])
    receipt = {"role_list": roles, "bound": {"cloth": [{"from": "project", "id": invalid}]}}
    bad, confirmed = compare_bound(receipt, b, "godot", roles)
    assert bad and not confirmed

"""A wind asset using the eighth scalar, independently checked on a sloping asymmetric strip."""
import math
import shutil
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import Asset
from greenware.bundle.read import read_bundle
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways


SIGNAL = Path(__file__).parent / "fixtures" / "signal.gw.py"
PROGRAM = "programs/signal.gw.py"


def column(values, prim, name):
    field = values[name]
    return prim.uv_sets[field["set"]][:, "xy".index(field["channel"])]


def displacement(values, prim):
    return np.column_stack([column(values, prim, "slide." + axis) for axis in "xyz"])


def expected(part, uv):
    """Independent local profile. Both edges move, even on the skewed, shorter second strip."""
    i = part - 1
    beta = math.radians(-14 + i*9)
    yaw = math.radians(21)
    x = np.array([math.cos(yaw)*math.cos(beta), math.sin(yaw)*math.cos(beta), -math.sin(beta)])
    amount = np.interp(uv[:, 1], [0., .5, 1.], [.6, 1., .5]) * .38 * (uv[:, 0] - .5)
    return amount[:, None] * x * ((0 if i == 1 else math.sqrt(2)) - 1)


def test_vertical_and_horizontal_motion_in_the_last_uv_set_and_no_texture_change(workspace):
    shutil.copyfile(SIGNAL, PROGRAM)
    result = three_ways("build", program=PROGRAM)
    assert "error" not in result, result
    b = read_bundle(result["bundle"])
    assert len(b.levels) == 2
    checks = validate_glbs([b.path / lv["file"] for lv in b.sidecar["levels"]])
    assert all(r["errors"] == 0 and r["warnings"] == 0 for r in checks), checks
    values = b.sidecar["values"]
    assert len(values) == 8 and (values["slide.z"]["set"], values["slide.z"]["channel"]) == (4, "y")
    assert [d["name"] for d in b.sidecar["behaviours"]] == ["wind", "level_slide"]
    before = read_bundle(sdk("build", program=PROGRAM, params={"slide": False}, out="plain")["bundle"])
    seen = set()
    for level, ((_, prims), (_, orig)) in enumerate(zip(b.levels, before.levels, strict=True)):
        for p, q in zip(prims, orig, strict=True):
            np.testing.assert_array_equal(p.positions, q.positions)
            np.testing.assert_array_equal(p.uv0, q.uv0)
            for key, old in before.sidecar["values"].items():
                assert old == values[key]
                np.testing.assert_array_equal(column(values, p, key), column(values, q, key))
            got = displacement(values, p)
            if level or p.material == "base":
                assert not got.any()
                continue
            ids = column(values, p, "part")
            for k in np.unique(ids):
                select = ids == k
                want = expected(int(k), p.uv0[select])
                np.testing.assert_allclose(got[select], want, atol=1e-6)
                assert abs(want).max(axis=0).min() > .002
                seen.add(k)
    assert seen == {1, 2, 3}
    assert sdk("check", bundle=result["bundle"])["ok"]


def test_an_overfull_slider_is_refused_before_replacing_a_good_bundle(workspace):
    shutil.copyfile(SIGNAL, PROGRAM)
    original = sdk("build", program=PROGRAM)
    assert "error" not in original, original
    too_many = three_ways("build", program=PROGRAM, params={"extra": True})
    err = too_many["error"]
    assert err["code"] == "TOO_MANY_VALUES" and "9 named" in err["message"] and "TEXCOORD_4" in err["message"]
    assert "level_slide" in err["next"]
    assert read_bundle(original["bundle"]).sidecar["fingerprint"] == original["fingerprint"]
    assert "error" not in sdk("build", program=PROGRAM, params={"extra": True, "slide": False})


def test_a_slide_needs_levels_and_may_be_declared_once():
    a = Asset("flag")
    from greenware import box
    a.part(box(1, 1, 1), group="base", material="base")
    with pytest.raises(ValueError, match="reference_height"):
        a.behaviour("level_slide", reference_height=1)
    a.behaviour("level_slide")
    with pytest.raises(ValueError, match="already"):
        a.behaviour("level_slide")
    with pytest.raises(ValueError, match="level_slide"):
        PartsRecord.model_validate(a.to_record(source="s", params={}))


@pytest.mark.skipif(find_spec("xatlas") is None, reason="unwrap needs xatlas")
def test_repacked_texture_corners_keep_their_original_edge_motion(workspace):
    src = SIGNAL.read_text(encoding="utf-8")
    Path(PROGRAM).write_text(src.replace("    return a", "    a.unwrap(['flags'], texels_per_metre=96)\n    return a"),
                             encoding="utf-8")
    built = sdk("build", program=PROGRAM)
    assert "error" not in built, built
    packed = read_bundle(built["bundle"])
    Path(PROGRAM).write_text(src, encoding="utf-8")
    plain = read_bundle(sdk("build", program=PROGRAM, out="plain")["bundle"])

    def points(b):
        return {tuple(p): tuple(d) for prim in b.levels[0][1]
                for p, d in zip(prim.positions, displacement(b.sidecar["values"], prim), strict=True)}

    assert points(plain) == points(packed)


def test_the_two_last_channels_reach_different_pixels_even_when_wind_is_on(workspace):
    from greenware.view.device import drawing
    from greenware.view.scene import bounds, level_mesh, wind_roots

    shutil.copyfile(SIGNAL, PROGRAM)
    b = read_bundle(sdk("build", program=PROGRAM)["bundle"])
    batches = level_mesh(b, 0, None, wind_roots(b))
    lo, hi = bounds(batches)
    centre = (lo + hi) / 2
    with drawing("auto") as gpu:
        pictures = []
        for slot in (6, 7):
            values = [prim.uv_sets[4][:, slot-6] for prim, _, _ in b.at_rest(0)]
            def draw(k):
                return np.asarray(gpu.tile([gpu.upload(m) for m in batches], centre, 1.6, (0., .2, 1.),
                                           wind=(0., 1.9, 1., 1.), value=(k, -.06, .06)))
            actual = draw(slot)
            for mesh, channel in zip(batches, values, strict=True):
                # Use a known working first slot as an independent rendering of these data.
                mesh.vertices[:, 16] = channel
                assert np.isfinite(mesh.vertices[:, 22:26]).all()
            np.testing.assert_array_equal(actual, draw(0))
            pictures.append(actual)
        assert np.count_nonzero(pictures[0] != pictures[1]) > 1000


def test_two_touching_boxes_do_not_turn_inside_out_as_they_become_one():
    from greenware import block, box
    from greenware.draw.merge import draw_level
    from greenware.levels.slide import prepare

    a = Asset("wall")
    for x, yaw in ((-.5, 0), (.5, 180)):
        a.part(box(1, 1, 1), group="blocks", material="stone", at=(x, 0, .5), turn=(0, 0, yaw))
    a.levels(count=2, blocks=block(1))
    a.behaviour("level_slide")
    record = PartsRecord.model_validate(a.to_record(source="wall", params={}))
    levels = [draw_level(record, k) for k in range(2)]
    prepare(record, levels)
    mesh = levels[0].primitives[0].mesh
    # All corners already lie on the outside of the block.
    for c in "xyz":
        np.testing.assert_allclose(mesh.values["slide." + c], 0, atol=1e-7)


def test_slide_recovery_does_not_offer_a_six_slot_layout_for_seven_inputs():
    from greenware.bundle.values import layout, SLIDE
    from greenware.errors import GreenwareError

    with pytest.raises(GreenwareError) as exc:
        layout(set("abcdefg").union(SLIDE))
    assert exc.value.code == "TOO_MANY_VALUES" and "leave out" not in exc.value.next


def test_a_slide_with_no_actual_transition_warns_the_author(workspace):
    src = SIGNAL.read_text(encoding="utf-8")
    Path(PROGRAM).write_text(src.replace('flags="thin"', 'flags="keep"'), encoding="utf-8")
    r = sdk("build", program=PROGRAM)
    assert len(r["levels"]) == 1
    assert any("level_slide has no transition" in w for w in r["warnings"])

"""Reference behaviours on the real WebGPU device, the authored asset and the three public interfaces."""
import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from greenware import Asset
from greenware.record.schema import RampBehaviour
from helpers.behaviour import probes, signal, checked, wrong
from helpers.three_ways import sdk, three_ways


def wgsl(rows):
    import wgpu
    from greenware.view import device

    source = Path(device.__file__).with_name("behaviours.wgsl").read_text(encoding="utf-8")
    code = source + """
@group(0) @binding(0) var<storage, read> cases: array<vec4f>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4f>;
@compute @workgroup_size(1)
fn sample_strip(@builtin(global_invocation_id) id: vec3u) {
    let at = id.x * 5u;
    let p = cases[at]; let d = cases[at+1u]; let c = cases[at+2u];
    let travel = gw_offset(p, d, c);
    let colour = gw_colour_ramp(p.z + travel.z, cases[at+3u], cases[at+4u]);
    results[id.x * 2u] = vec4f(travel, 1.);
    results[id.x * 2u + 1u] = vec4f(colour, 1.);
}
"""
    with device.drawing("auto") as gpu:
        d = gpu.device
        pipeline = d.create_compute_pipeline(layout="auto", compute={
            "module": d.create_shader_module(code=code), "entry_point": "sample_strip"})
        source = d.create_buffer_with_data(data=rows, usage=wgpu.BufferUsage.STORAGE)
        result = d.create_buffer(size=len(rows)*32, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
        try:
            encoder = d.create_command_encoder()
            work = encoder.begin_compute_pass()
            work.set_pipeline(pipeline)
            work.set_bind_group(0, gpu.group(pipeline, 0, {0: {"buffer": source}, 1: {"buffer": result}}))
            work.dispatch_workgroups(len(rows))
            work.end()
            d.queue.submit([encoder.finish()])
            raw = np.frombuffer(d.queue.read_buffer(result), dtype=np.float32).reshape(-1, 8)
            return raw[:, [0, 1, 2, 4, 5, 6]].copy()
        finally:
            source.destroy()
            result.destroy()


def test_reference_gpu_positions_and_colours_with_a_deliberately_wrong_beat(workspace):
    b = signal()
    rows, keys = probes(b)
    result = checked(rows, wgsl(wrong(rows)), keys, 2.e-6)
    assert result["wrong_beat_error_m"] > .32 and len(keys) >= 18


def test_the_ramp_multiplies_the_colour_keeps_alpha_and_changes_neither_uv_nor_values(workspace):
    from greenware.view.scene import level_mesh, wind_roots
    from greenware.bundle.read import read_bundle

    src = Path(__file__).parent / "fixtures/signal.gw.py"
    program = "programs/signal.gw.py"
    shutil.copyfile(src, program)
    a = read_bundle(sdk("build", program=program, out="plain")["bundle"])
    r = three_ways("build", program=program, params={"ramp": True})
    b = read_bundle(r["bundle"])
    assert r["fingerprint"] != a.sidecar["fingerprint"]
    assert a.sidecar["values"] == b.sidecar["values"]
    assert [item["name"] for item in b.sidecar["behaviours"]] == ["wind", "level_slide", "colour_ramp"]
    assert (a.path/"sheet.png").read_bytes() != (b.path/"sheet.png").read_bytes()
    assert three_ways("check", bundle=r["bundle"])["ok"]
    for level in range(2):
        left, right = [level_mesh(bundle, level, None, wind_roots(bundle)) for bundle in (a, b)]
        for p, q in zip(left, right, strict=True):
            x, y = p.vertices, q.vertices
            np.testing.assert_array_equal(x[:, :8], y[:, :8])
            np.testing.assert_array_equal(x[:, 11:], y[:, 11:])
            h = np.clip((x[:, 1:2] - .12) / 1.45, 0, 1)
            np.testing.assert_allclose(y[:, 8:11], x[:, 8:11] * ((1-h)*[.04, .2, .9]+h*[1., .78, .075]), atol=2.e-7)


def test_ramp_defaults_use_the_full_asset_for_all_levels_and_record_srgb_in_linear_light(workspace):
    path = Path("programs/tower.gw.py")
    path.write_text("""from greenware import Asset, box, drop
def build(p):
    a = Asset("tower")
    a.part(box(1,1,1), group="ground", material="stone", at=(0,0,1))
    a.part(box(.25,.25,2), group="spire", material="stone", at=(0,0,2.5))
    a.levels(count=2, spire=drop(1))
    a.behaviour("colour_ramp", root="#808080", tip="#ffffff")
    return a
""", encoding="utf-8")
    result = sdk("build", program=str(path))
    folder = Path(result["bundle"])
    item, = json.loads((folder / "tower.gw.json").read_bytes())["behaviours"]
    assert item["root_height"] == .5 and item["reference_height"] == 3.
    assert item["root"] == pytest.approx([.2158605]*3) and item["tip"] == [1.]*3


def test_ramp_refuses_invalid_arguments_on_author_and_record_boundaries():
    for fields in ({"root": "#578088"}, {"root": "#22334466", "tip": "#ffffff"},
                   {"root": [2,0,0], "tip": [1,1,1]}, {"root": [1,1,1], "tip": [1,1,1], "reference_height": 0}):
        with pytest.raises(ValueError):
            Asset("tree").behaviour("colour_ramp", **fields)
    with pytest.raises(ValueError):
        Asset("tree").behaviour("wind", root_height=2)
    for bad in ((1, .2, False), ("1", 1, 0), (1, 1, float("nan")), (1, 1, 2)):
        with pytest.raises(ValueError):
            RampBehaviour(name="colour_ramp", root=(1., 1., 1.), tip=bad)


def test_two_raised_feet_and_their_solid_fruit_share_anchors_with_the_review(workspace):
    from greenware.bundle.read import read_bundle
    from greenware.view.scene import wind_roots

    path = Path("programs/sprigs.gw.py")
    path.write_text("""from greenware import Asset, box, ribbon
def build(p):
    a = Asset("sprigs")
    pot = a.part(box(2, .2, .5, at=(0,0,.25)), group="pot", material="clay")
    for x, z in ((-.5,.5),(.5,.75)):
        stem = a.part(ribbon(.8, .1), at=(x,0,z), turn=(0,5,12), group="stems", material="leaf", on=pot)
        a.part(box(.08,.06,.1), group="fruit", material="fruit", on=stem, at=(0,0,.8))
    a.behaviour("wind", reference_height=1.5)
    return a
""", encoding="utf-8")
    made = sdk("build", program=str(path))
    assert "error" not in made, made
    b = read_bundle(made["bundle"])
    table = b.sidecar["wind_anchors"]
    assert table[0] is None
    assert table[1:] == pytest.approx([.5,.5,.75,.75])
    np.testing.assert_allclose(wind_roots(b), np.array(table, dtype=float), atol=1e-7)
    assert "wind_anchors" not in read_bundle(sdk(
        "build", program=str(_grounded_sprig()))["bundle"]).sidecar


def _grounded_sprig():
    path = Path("programs/grounded.gw.py")
    path.write_text("""from greenware import Asset, ribbon
def build(p):
    a = Asset("grounded")
    a.part(ribbon(.8, .1), group="stems", material="leaf")
    a.behaviour("wind", reference_height=1.)
    return a
""", encoding="utf-8")
    return path


def test_ramp_reaches_the_glb_with_paint_and_alpha_intact(workspace):
    from greenware.bundle.read import read_bundle
    from greenware.view.scene import level_mesh, wind_roots

    path = Path("programs/painted.gw.py")
    path.write_text("""from greenware import Asset, mesh

def build(p):
    a = Asset("painted")
    a.material("banner", base_color="#ffffff")
    cloth = mesh([[0,0,0],[1,0,0],[1,0,1],[0,0,1]], [[0,1,2],[0,2,3]], crease_deg=30,
                 colors=[[.7,.5,.4,.6]]*4, two_sided=True)
    a.part(cloth, group="cloth", material="banner", at=(0,0,.4))
    a.behaviour("colour_ramp", root=(0., .5, 1.), tip=(1.,.25,.5))
    return a
""", encoding="utf-8")
    result = sdk("build", program=str(path))
    assert "error" not in result, result
    bundle = read_bundle(result["bundle"])
    assert bundle.sidecar["behaviours"][0]["vertex_colour"] == "paint_times_tint"
    prim, = bundle.levels[0][1]
    expect = np.where(prim.positions[:,1:2] < 1., [[0.,.25,.4,.6]], [[.7,.125,.2,.6]])
    np.testing.assert_allclose(prim.colors, expect, atol=1.e-7)
    batch, = level_mesh(bundle, 0, None, wind_roots(bundle))
    np.testing.assert_allclose(batch.vertices[:,8:12], expect, atol=1.e-7)
    from greenware.ops.scene_ops import picture_source
    scene = Path("programs/flags.scene.gw.py")
    scene.write_text("""from greenware import Scene

def build(p):
    flags = Scene("flags")
    cloth = flags.asset("painted.gw.py")
    flags.place(cloth, at=(1., 2., 3.), turn=(70.,10.,0.))
    flags.place(cloth, at=(3., 2., 1.), turn=(180.,0.,0.))
    return flags
""", encoding="utf-8")
    result = sdk("build", program=str(scene))
    assert "error" not in result, result
    source, *_ = picture_source(Path(result["bundle"]), "flags")
    first, second = level_mesh(source, 0, None, wind_roots(source))
    assert not np.allclose(first.vertices[:, :3],second.vertices[:, :3])
    for draw in (first,second):
        np.testing.assert_allclose(draw.vertices[:,8:12],expect,atol=1.e-7)

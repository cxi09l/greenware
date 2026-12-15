"""Clay is a temporary material override on the viewed geometry, including every level."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import greenware
from helpers.three_ways import three_ways


def test_clay_leaves_the_source_primitives_intact_and_strips_every_surface_input(tmp_path):
    from greenware.bundle.read import Bundle, ReadPrimitive
    from greenware.view.scene import clay_view, level_mesh

    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32)
    uv = np.zeros((3, 2))
    part = ReadPrimitive("foil", pos, np.tile([0, 0, 1], (3, 1)), uv, {1: uv}, np.array([[0, 1, 2]]),
                         base_image=b"paint", mr_image=b"packed", colors=np.tile([1., 0., 0., .2], (3, 1)))
    data = {"name": "foil", "alphaMode": "BLEND", "doubleSided": True, "emissiveFactor": [1., 0., .1],
            "pbrMetallicRoughness": {"baseColorFactor": [1., 0., 0., .2], "metallicFactor": 1.0}}
    levels = [({"materials": [dict(data, alphaMode=mode)]}, [part]) for mode in ("BLEND", "MASK")]
    side = {"values": {"part": {"set": 1, "channel": "x"}}, "parts": [{"id": 0}],
            "behaviours": [{"name": "colour_ramp"}, {"name": "wind"}]}
    original = Bundle(tmp_path, side, levels, "original")
    preview = clay_view(original)
    assert preview.generation == original.generation
    assert preview.sidecar["behaviours"] == [{"name": "wind"}]
    for i in range(2):
        mesh, = level_mesh(preview, i, None, np.array([np.nan]))
        assert mesh.base_image is mesh.mr_image is None
        assert not mesh.see_through and mesh.emission == (0, 0, 0)
        v = mesh.vertices
        assert np.array_equal(v[:, :3], pos) and np.array_equal(v[:, 3:6], part.normals)
        assert np.array_equal(mesh.indices, part.indices.ravel())
        assert np.all(v[:, 8:11] == v[0, 8]) and 0.25 < v[0, 8] < 0.8
        assert np.all(v[:, 11:13] == [1., 0.]) and np.all(v[:, 13] > .6)
        assert np.all(v[:, 14:16] == [-1., 1.])  # opaque, still double sided
    assert len(original.sidecar["behaviours"]) == 2
    assert levels[0][0]["materials"][0] == data and levels[1][0]["materials"][0]["alphaMode"] == "MASK"
    assert part.base_image == b"paint" and part.mr_image == b"packed" and part.colors[0, 3] == .2


ASSET = """from greenware import Asset, box
PARAMS = {"paint": "#f43020"}
def build(p):
    a = Asset("seat")
    a.material("paint", base_color=p.paint, metallic=.4, roughness=.24)
    a.part(box(.6, .38, .25), at=(0,0,.125), group="seat", material="paint")
    a.part(box(.6, .08, .36), at=(0,.15,.43), group="back", material="paint")
    return a
"""


def pixels(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def test_the_workspace_shows_how_to_start_before_painting(workspace):
    greenware.init(path="studio", harness="codex")
    guide = Path("studio/AGENTS.md").read_text(encoding="utf-8")
    assert 'material="frame"' in guide and "asset.material(" in guide
    assert "greenware picture --bundle out/<asset> --clay" in guide


def test_compare_shape_then_paint_from_the_same_saved_angles_on_all_routes(workspace):
    result = greenware.build(program="programs/seat.gw.py", text=ASSET)
    folder = Path(result.bundle)
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    clay = three_ways("picture", bundle=result.bundle, clay=True, size=96, device="cpu", each=True)
    assert clay["clay"] is True and clay["pictures"] == [str(folder / "pictures/clay.png").replace("\\", "/")]
    assert [v["label"] for v in clay["views"]] == ["Front", "Right", "Front right", "Back", "Top", "Back left"]
    assert clay["bundle_generation"] == result.bundle_generation
    assert all(path.read_bytes() == data for path, data in before.items())
    saved = clay["cameras"]
    frame = folder / "pictures/clay.1.png"
    raw = frame.read_bytes()
    # A shadowed side must still stand out from the studio background.
    side = pixels(folder / "pictures/clay.2.png").astype(float)
    assert side[0, 0].mean() < 90
    assert np.count_nonzero(side.mean(axis=2) > side[0, 0].mean() + 35) > .1 * side.shape[0] * side.shape[1]
    paint = greenware.picture(result.bundle, cameras=saved, each=True, follow=False, device="cpu")
    assert not paint.clay and "clay" not in paint.model_dump()
    assert frame.read_bytes() == raw
    assert np.mean(np.abs(pixels(frame).astype(float) - pixels(folder / "pictures/picture.1.png"))) > 5
    for a, b in zip(clay["views"], paint.views, strict=True):
        assert {k: v for k, v in a.items() if k != "file"} == {k: v for k, v in b.items() if k != "file"}
    alternate = greenware.build(program="programs/seat.gw.py", out="blue", params={"paint": "#20458b"})
    changed = greenware.picture(alternate.bundle, cameras=saved, clay=True, each=True, follow=False, device="cpu")
    assert np.array_equal(pixels(frame), pixels(Path(changed.folder) / "clay.1.png"))
    named = greenware.picture(alternate.bundle, clay=True, name="picture", size=96, device="cpu")
    assert Path(named.pictures[0]).name == "picture.png"
    assert Path(named.cameras).name == "picture.cameras.json"
    assert Path(changed.cameras).is_file()
    assert greenware.check(bundle=result.bundle).ok


def test_an_author_can_start_with_only_role_names_then_finish_the_same_shape(workspace):
    bare = "".join(s for s in ASSET.splitlines(keepends=True) if "a.material(" not in s)
    draft = greenware.build(program="programs/seat.gw.py", text=bare, out="draft")
    before = greenware.picture(draft.bundle, clay=True, size=96, device="cpu")
    final = greenware.build(program="programs/painted/seat.gw.py", text=ASSET)
    after = greenware.picture(final.bundle, clay=True, cameras=before.cameras, follow=False, device="cpu")
    finish = greenware.picture(final.bundle, cameras=before.cameras, follow=False, device="cpu")
    assert np.array_equal(pixels(before.pictures[0]), pixels(after.pictures[0]))
    assert not np.array_equal(pixels(before.pictures[0]), pixels(finish.pictures[0]))


def test_clay_scene_uses_real_placements_and_the_standard_orbit(workspace):
    greenware.build(program="programs/seat.gw.py", text=ASSET)
    scene = greenware.build(program="programs/pair.scene.gw.py", text="""from greenware import Scene
def build(p):
    s = Scene("pair")
    seat = s.asset("seat.gw.py")
    s.place(seat, key="a", at=(-.6,0,0))
    s.place(seat, key="b", at=(.6,0,0), turn=30)
    return s
""")
    shown = greenware.picture(scene.bundle, size=96, clay=True, device="cpu")
    assert shown.clay and shown.triangles == scene.totals.triangles
    assert shown.layout["kind"] == "orbit" and len(shown.views) == 8
    assert json.loads(Path(shown.cameras).read_bytes())["bundle_generation"] == scene.bundle_generation


def test_clay_review_shows_far_levels_without_a_false_colour_sheet(workspace):
    source = Path(__file__).parent / "fixtures/lantern.gw.py"
    result = greenware.build(program="programs/lantern.gw.py", text=source.read_text(encoding="utf-8"))
    sheet = greenware.picture(bundle=result.bundle, kind="sheet", clay=True, device="cpu")
    assert sheet.clay and len(sheet.pictures) == 1
    assert any(t["kind"] == "side" and t.get("level") == 1 for t in sheet.tiles)
    assert all(t["kind"] != "value" for t in sheet.tiles)
    with pytest.raises(greenware.GreenwareError, match="values") as refused:
        greenware.picture(bundle=result.bundle, kind="values", clay=True)
    assert "clay" in refused.value.next

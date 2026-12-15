"""s&box ModelDoc source export. Native compilation and measured readback are separate checks."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from greenware.bundle.read import read_bundle
from greenware.bundle.write import make_bundle, write_bundle
from greenware.ops.build import build_bundle
from helpers.three_ways import every_route, sdk

ROOT = Path("Scratch/Assets")
MODELS = ROOT / "models/greenware"


def _bundle(name="box", **params):
    path = Path("out") / name
    _, _, bundle = build_bundle(f"programs/{name}.gw.py", params)
    write_bundle(bundle, path)
    return path


def _export(bundle, out=ROOT):
    return sdk("importers", sbox=str(bundle), out=str(out))


def _tree(folder=MODELS):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def _manifest(result):
    return json.loads(Path(result["sbox"]["manifest"]).read_bytes())


def test_source_free_copy_and_original_have_identical_game_geometry(workspace):
    from scripts.sbox.editor import reject_revision

    asset = _bundle("frame")
    original = _export(asset)
    assert "error" not in original, original
    before = _tree()
    saved = sdk("export", bundle=str(asset), out="runtime", runtime=True)
    assert "error" not in saved, saved
    game = Path("runtime")
    assert not list(game.glob("*.py"))
    result = _export(game)
    assert result["sbox"]["bundle_generation"] == read_bundle(game, runtime=True).generation
    for name, data in _tree().items():
        if not name.endswith(".json"):
            assert data == before[name]
    assert reject_revision(game, ROOT, workspace)["refused"] == "BAD_BUNDLE"


def test_static_model_three_routes_frame_uv_and_idempotency(workspace):
    asset = _bundle("frame")
    result = every_route("importers", sbox=str(asset), out=ROOT.as_posix())
    assert set(result) == {"sbox"}
    data = _manifest(result)
    assert data["bundle_generation"] == read_bundle(asset).generation == result["sbox"]["bundle_generation"]
    assert data["model"] == "models/greenware/frame/frame.vmdl"
    assert Path(result["sbox"]["model"]) == ROOT / data["model"]
    level, = data["levels"]
    assert level["triangles"] == 48 and level["area_inches2"] > 0
    model = Path(result["sbox"]["model"]).read_text()
    assert "format:modeldoc" in model and '_class = "RenderMeshFile"' in model
    assert f'filename = "{level["mesh"]}"' in model
    assert set(data["materials"]) == {"stone", "leaf", "metal", "roof"}
    for slot, material in data["materials"].items():
        assert f'from = "gw_{slot}.vmat"' in model and f'to = "{material}"' in model
        assert 'shader "standard.vfx"' in (ROOT / material).read_text()
    lines = (ROOT / level["mesh"]).read_text().splitlines()
    assert lines[0] == "mtllib frame.mtl"
    mtl = (ROOT / level["mesh"]).with_suffix(".mtl").read_text().splitlines()
    vertices, normals_obj, uv, triangles = [], [], [], {}
    for line in lines:
        kind, *row = line.split()
        if kind in ("v", "vn", "vt"):
            {"v": vertices, "vn": normals_obj, "vt": uv}[kind].append(list(map(float, row)))
        if kind == "usemtl":
            slot, = row
            assert "newmtl " + slot in mtl
        if kind == "f":
            assert len(row) == 3
            for item in row:
                v, t, n = map(int, item.split("/"))
                assert 0 < v <= len(vertices) and 0 < n <= len(normals_obj) and 0 < t <= len(uv)
                triangles.setdefault(slot, []).append(vertices[v-1] + normals_obj[n-1] + uv[t-1])
    assert sum(map(len, triangles.values())) == 3 * 48
    for part, xyz, normals in read_bundle(asset).at_rest():
        obj = np.asarray(triangles["gw_" + part.material], float)
        # Reproduce the OBJ compiler's actual mapping for the independent frame check.
        rows = obj[:, [2, 0, 1, 5, 3, 4, 6, 7]]
        np.testing.assert_allclose(obj[:, :3], xyz[part.indices.ravel()] / .0254, atol=1e-6)
        expected = np.column_stack((xyz[:, [2, 0, 1]] / 0.0254, normals[:, [2, 0, 1]],
                                    part.uv0[:, 0], 1 - part.uv0[:, 1]))
        np.testing.assert_allclose(np.asarray(rows, float), expected[part.indices.ravel()], atol=1e-6)
        if part.material == "roof":
            assert np.asarray(rows, float)[:, :3].max(axis=0) * 0.0254 == pytest.approx([.27, .03, .08])
    for name, digest in data["files"].items():
        assert hashlib.sha256((MODELS / "frame" / name).read_bytes()).hexdigest() == digest
    before = {p: p.stat().st_mtime_ns for p in ROOT.rglob("*")}
    assert _export(asset) == result
    assert before == {p: p.stat().st_mtime_ns for p in ROOT.rglob("*")}
    assert not (ROOT / "greenware-blender.zip").exists()
    assert set(sdk("importers", out="addons")) == {"blender", "unreal"}


def test_sbox_target_lists_importers_and_explains_matrix(workspace, monkeypatch):
    from greenware.ops.table import load_all
    from greenware.ops.targets import declared, engines

    assert sdk("init", path="ws", targets=["sbox"])["targets"] == ["sbox"]
    path = _bundle().resolve()
    monkeypatch.chdir("ws")
    assert declared().names == ("sbox",) and engines() == ()
    report = sdk("discover", capabilities=True)["capabilities"]["targets"]
    assert report["declared"] == ["sbox"] and "sbox" not in report["runnable"]
    assert {op.name for op in load_all().values() if op.targets and op.offered(declared().names)} == {"importers"}
    for opts in ({}, {"engines": ["sbox"]}):
        err = sdk("matrix", bundle=str(path), **opts)["error"]
        assert "importers --sbox" in err["next"]


def test_embeddings_material_channels_and_user_edits_stay_together(workspace):
    Path("programs/patch.gw.py").write_text("""from greenware import Asset, box
import numpy as np
PARAMS = {"size": 1, "red": 71}
def build(p):
    a = Asset("patch")
    rgba = np.full((8, 8, 4), (p.red, 39, 121, 255), dtype=np.uint8)
    rgba[0, 0, 3] = 43
    mr = np.full((8, 8, 3), (0, 130, 90), dtype=np.uint8)
    a.material("cloth", base_map=rgba, mr_map=mr, metallic=.5, roughness=.5,
               double_sided=True, alpha_mode="MASK", alpha_cutoff=.4)
    a.part(box(p.size, .1, 1), material="cloth", group="canvas")
    return a
""")
    asset = _bundle("patch")
    doc = _manifest(_export(asset))
    material = ROOT / doc["materials"]["cloth"]
    text = material.read_text()
    assert "F_ALPHA_TEST" in text and "F_RENDER_BACKFACES" in text and "F_METALNESS_TEXTURE" in text
    family = [material]
    for key, expected in [("color", (71, 39, 121)), ("rough", 65), ("metal", 45), ("trans", 43)]:
        tex = material.with_name("gw_cloth_" + key + ".png")
        family.append(tex)
        assert tex.name in text
        with Image.open(tex) as image:
            assert image.getpixel((0, 0)) == expected
    material.write_text(text + "\n// Project-owned tint\n")
    before = {f: f.read_bytes() for f in family}
    revised = _export(_bundle("patch", size=2, red=203))
    assert material.name in revised["sbox"]["preserved"]
    assert _manifest(revised)["levels"][0]["max_inches"][1] == pytest.approx(1 / .0254)
    assert _export(asset) == revised and before == {f: f.read_bytes() for f in family}


def test_socket_orientation_and_manual_far_model(workspace):
    result = _export(_bundle("bracket"))
    doc = _manifest(result)
    wall = next(a for a in doc["attachments"] if a["name"] == "wall")
    assert wall["angles"] == pytest.approx([0, 30, 0], abs=1e-5)
    assert wall["origin"] == pytest.approx(np.array([-.01 * np.cos(np.pi / 6), -.005, .2]) / .0254)
    model = (ROOT / doc["model"]).read_text()
    assert model.count('_class = "Attachment"') == 4 and "joints" in result["sbox"]["skipped"]
    from greenware.draw.merge import Level

    source = Path("programs/frame.gw.py")
    record, levels, _ = build_bundle(str(source))
    far = Level(1, levels[0].primitives[:1])
    write_bundle(make_bundle(record, [levels[0], far], source.read_text()), Path("two"))
    doc = _manifest(_export("two"))
    assert [row["triangles"] for row in doc["levels"]] == [48, 12]
    far = doc["levels"][1]
    assert far["model"] != doc["model"] and far["mesh"] in (ROOT / far["model"]).read_text()
    assert "automatic far-level switching" in doc["skipped"]


def test_reject_failed_modified_missing_and_animated_before_any_write(workspace):
    source = Path("programs/box.gw.py")
    record, levels, _ = build_bundle(str(source))
    written = make_bundle(record, levels, source.read_text(), failed=[{"target": "triangles", "message": "12 > 6"}])
    write_bundle(written, Path("failed"))
    assert _export("failed")["error"]["code"] == "FAILED_BUNDLE"
    asset = _bundle()
    (asset / "box.glb").write_bytes(b"stale")
    assert _export(asset)["error"]["code"] == "BAD_BUNDLE"
    (asset / "box.glb").unlink()
    assert _export(asset)["error"]["code"] == "MISSING_LEVEL"
    assert _export(_bundle("character"))["error"]["code"] == "SBOX_UNSUPPORTED"
    assert not ROOT.exists()


def test_damage_states_are_refused_and_native_colliders_are_named_as_missing(workspace):
    source = Path(__file__).parent / "fixtures" / "switch_case.gw.py"
    copied = Path("programs") / source.name
    copied.write_bytes(source.read_bytes())
    result = _export(_bundle("switch_case"))
    assert result["error"]["code"] == "SBOX_UNSUPPORTED" and "damage" in result["error"]["message"]
    assert not ROOT.exists()
    box = Path("programs/box.gw.py")
    box.write_text(box.read_text().replace("    return asset",
                    "    asset.collider(box(.1, .1, .1), name='bodybox')\n    return asset"))
    assert "collision" in _export(_bundle())["sbox"]["skipped"]


def test_the_editor_negative_control_only_changes_its_bad_copy(workspace):
    from scripts.sbox.editor import reject_revision

    original = _bundle()
    _export(original)
    before = _tree()
    result = reject_revision(original, ROOT, workspace)
    assert result["refused"] == "BAD_BUNDLE" and result["unchanged_files"] == len(before)
    assert _tree() == before
    assert (original / "box.glb").read_bytes()[:4] == b"glTF"


def test_keep_compiled_files_and_refuse_overwriting_project_work(workspace):
    asset = _bundle()
    folder = MODELS / "box"
    folder.mkdir(parents=True)
    occupied = folder / "box.vmdl"
    occupied.write_bytes(b"placed in scene")
    for path in (occupied, folder / "BOX.VMDL"):
        if path.name != occupied.name:
            occupied.rename(path)
        assert _export(asset, ROOT.resolve())["error"]["code"] == "IMPORTER_CONFLICT"
        assert _tree() == {"box/" + path.name: b"placed in scene"}
    (folder / "BOX.VMDL").unlink()
    _manifest(_export(asset))
    compiled = folder / "box.vmdl_c"
    compiled.write_bytes(b"compiler-owned")
    obj = folder / "box.obj"
    old_mesh = obj.read_bytes()
    revised = _export(_bundle(width=.8))
    assert _manifest(revised)["levels"][0]["max_inches"][1] == pytest.approx(.4 / .0254)
    assert compiled.read_bytes() == b"compiler-owned" and old_mesh != obj.read_bytes()
    for edited in (occupied, obj, folder / "box.mtl", folder / "greenware.sbox.json"):
        original = edited.read_bytes()
        edited.write_bytes(original + b"local edit")
        before = _tree()
        assert _export(asset)["error"]["code"] == "IMPORTER_CONFLICT"
        assert before == _tree()
        edited.write_bytes(original)


def test_conflict_before_update_if_name_is_linked_or_aliased(workspace):
    asset = _bundle()
    for conflict in (asset, asset / "nested", asset.parent):
        assert _export(asset, conflict)["error"]["code"] == "IMPORTER_CONFLICT"
    ROOT.mkdir(parents=True)
    (ROOT / "Models").mkdir()
    assert _export(asset)["error"]["code"] == "IMPORTER_CONFLICT"
    (ROOT / "Models").rmdir()
    _manifest(_export(asset))
    model = MODELS / "box/box.vmdl"
    os.link(model, "linked.vmdl")
    before = _tree()
    assert _export(asset)["error"]["code"] == "IMPORTER_CONFLICT" and _tree() == before
    if os.name != "nt":
        Path("alias").symlink_to(ROOT, target_is_directory=True)
        assert _export(asset, "alias")["error"]["code"] == "IMPORTER_CONFLICT"
        model.unlink()
        model.symlink_to(workspace / "linked.vmdl")
        assert _export(asset)["error"]["code"] == "IMPORTER_CONFLICT"


def test_publish_rollback_leaves_every_previous_byte(workspace, monkeypatch):
    from greenware.bundle import storage

    _manifest(_export(_bundle()))
    before = _tree()
    asset = _bundle(width=.81)
    move = storage._replace

    def interrupted(source, dest):
        if source.parent.name == "new" and dest.name == "greenware.sbox.json":
            raise OSError("write failed")
        move(source, dest)

    monkeypatch.setattr(storage, "_replace", interrupted)
    assert _export(asset)["error"]["code"] == "IMPORTER_WRITE_FAILED"
    assert _tree() == before and not (MODELS / ".box.greenware-publish").exists()

"""Read fine detail on native materials and on a replacement of the same asset."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

import greenware
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import compare_materials
from greenware.matrix.engines import engine_path
from greenware.matrix.run import run_engine

ROOT = Path(__file__).resolve().parents[1]


PANEL = """
import numpy as np
from greenware import Asset, box

PARAMS = {"scale": .41, "strength": .73}

def build(p):
    a = Asset('panel')
    normal = np.full((4, 8, 3), (80, 140, 245), dtype=np.uint8)
    orm = np.full((8, 4, 3), (75, 110, 21), dtype=np.uint8)
    orm[:, 2:, 0] = 165
    a.material("ceramic", normal_map=normal, normal_scale=p.scale, mr_map=orm,
               occlusion_map=orm, occlusion_strength=p.strength)
    a.material("wood", normal_map=normal, normal_scale=0., occlusion_map=orm, occlusion_strength=0.)
    a.material("chalk", occlusion_map=orm)
    a.material("plain", roughness=.8)
    for i, name in enumerate(("ceramic", "wood", "chalk", "plain")):
        a.part(box(.3, .1, .45), group=name, material=name, at=(.35*i, 0, 0))
    return a
"""


def _panel(name, **params):
    built = greenware.build(program=f"programs/{name}/panel.gw.py", text=PANEL,
                            params=params, out=f"out/{name}")
    return read_bundle(Path(built.bundle))


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "unity")])
def test_live_detail_maps(workspace, engine):
    panel = _panel("first")
    receipt, _ = run_engine(engine, panel.path, workspace / engine)
    values = receipt["materials"]
    assert compare_materials(receipt, panel)[0] == [], values
    for name, scale, strength in (("ceramic", .41, .73), ("wood", 0., 0.), ("chalk", None, 1.)):
        row = values[name]
        if scale is not None:
            assert row["normal_map"] is True and row["normal_map_size"] == [8, 4]
            assert row["normal_scale"] == pytest.approx(scale)
        assert row["occlusion_map"] is True and row["occlusion_map_size"] == [4, 8]
        if engine == "godot":
            assert "occlusion_strength" in row["not_read"]
        else:
            assert row["occlusion_strength"] == pytest.approx(strength)
    assert values["ceramic"]["mr_map_size"] == [4, 8]
    assert "normal_scale" not in values["plain"] and "occlusion_strength" not in values["plain"]


@pytest.fixture
def revisions(workspace):
    return _panel("first").path, _panel("second", scale=.88, strength=.25).path


_GODOT = '''extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")
const PATH = "res://placed.scn"

func _initialize() -> void:
    create_timer(30).timeout.connect(func(): quit(8))
    call_deferred("_run")

func _surface(node: Node3D, name: String) -> Array:
    for mi in Bundle._meshes(node):
        var slots: Array = mi.mesh.get_meta("greenware_slots")
        for i in slots.size():
            if slots[i].slot == name:
                return [mi, i]
    return []

func _pixels(m: BaseMaterial3D) -> Array:
    var tex := m.ao_texture.get_image()
    return [tex.get_pixel(0, 0).r8, tex.get_pixel(3, 0).r8]

func _values(node: Node3D, key: String) -> Dictionary:
    var slot := _surface(node, key)
    var m: BaseMaterial3D = slot[0].get_active_material(slot[1])
    var data := {"red": _pixels(m), "name": m.resource_name, "scale": m.normal_scale}
    if m.roughness_texture != null:
        var orm := m.roughness_texture.get_image().get_pixel(0, 0)
        data.orm = [orm.r8, orm.g8, orm.b8]
    return data

func _run() -> void:
    var args := OS.get_cmdline_user_args()
    var report := {}
    if args[0] == "save":
        # Independent control for the engine's own glTF reader.
        var state := GLTFState.new()
        var doc := GLTFDocument.new()
        var raw := FileAccess.get_file_as_bytes(args[1].path_join("panel.glb"))
        if doc.append_from_buffer(raw, args[1], state) != OK:
            quit(2)
            return
        for material in state.get_materials():
            if material.resource_name == "ceramic":
                report.native = _pixels(material)
        var placed := Bundle.import_bundle(args[1])
        root.add_child(placed)
        for key in ["ceramic", "wood", "chalk"]:
            report[key] = _values(placed, key)
        var surface := _surface(placed, "wood")
        var paint: StandardMaterial3D = surface[0].get_active_material(surface[1]).duplicate()
        paint.resource_name = "local"
        paint.normal_scale = .19
        surface[0].set_surface_override_material(surface[1], paint)
        var packed := PackedScene.new()
        if packed.pack(placed) != OK or ResourceSaver.save(packed, PATH) != OK:
            quit(3)
            return
    else:
        var previous: Node3D = load(PATH).instantiate()
        root.add_child(previous)
        var next := Bundle.import_bundle(args[2], previous)
        report.before = _values(previous, "ceramic")
        report.after = _values(next, "ceramic")
        report.paint = _values(next, "wood")
        next.free()
    print("RESULT ", JSON.stringify(report))
    quit()
'''


@pytest.mark.engine
@pytest.mark.godot
def test_godot_detail_survives_save_and_revision(workspace, revisions):
    project = workspace / "consumer"
    shutil.copytree(ROOT / "importers/greenware-godot", project)
    (project / "read.gd").write_text(_GODOT, encoding="utf-8")
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Panel"\n')

    def read(phase):
        result = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project),
                                 "--script", "res://read.gd", "--", phase, *map(str, revisions)],
                                capture_output=True, text=True, timeout=90)
        assert result.returncode == 0 and "SCRIPT ERROR" not in result.stderr, result.stderr
        return json.loads(next(line[7:] for line in result.stdout.splitlines() if line.startswith("RESULT ")))

    saved = read("save")
    revised = read("reopen")
    assert saved["native"] == [75, 165], saved
    assert saved["ceramic"]["red"] == pytest.approx([124, 189], abs=1), saved
    assert saved["wood"]["red"] == [255, 255]
    assert saved["chalk"]["red"] == [75, 165]
    assert revised["before"] == saved["ceramic"]
    assert revised["after"]["red"] == pytest.approx([210, 233], abs=1)
    assert revised["after"]["orm"] == saved["ceramic"]["orm"] == [75, 110, 21]
    assert revised["after"]["scale"] == pytest.approx(.88)
    assert revised["paint"]["name"] == "local" and revised["paint"]["scale"] == pytest.approx(.19)


@pytest.mark.engine
@pytest.mark.three
def test_three_updates_detail_and_keeps_project_paint(workspace, revisions):
    from greenware.matrix.three import _playwright, serve

    site = workspace / "consumer"
    site.mkdir()
    (site / "check.html").write_text("""<script type="importmap">
    {"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}
    </script>""")
    server, port = serve({"/reader/": ROOT / "importers/greenware-three", "/three/": ROOT / "node_modules/three",
                          "/app/": site, "/first/": revisions[0], "/second/": revisions[1]})
    try:
        with _playwright()() as pw:
            browser = pw.chromium.launch(executable_path=str(engine_path("three")), headless=True)
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/app/check.html")
            data = page.evaluate("""async () => {
                const {loadBundle} = await import("/reader/index.js");
                const load = (path, previous) => loadBundle(new URL(path, location.href), "panel.gw.json", {previous});
                const find = (root, key) => {
                    let mesh;
                    root.traverse(o => {if (o.userData.greenwareSlot?.slot === key) mesh = o;});
                    return mesh;
                };
                const first = await load("/first/");
                const chosen = find(first, "wood");
                const paint = chosen.material.clone();
                paint.normalScale.set(.21, .21);
                chosen.material = paint;
                const second = await load("/second/", first);
                const values = root => {
                    const mesh = find(root, "ceramic"), m = mesh.material;
                    return [m.normalScale.x, m.normalScale.y, m.aoMapIntensity, m.normalMap.image.width,
                        m.aoMap.image.height, mesh.geometry.attributes.tangent.itemSize];
                };
                return {before: values(first), after: values(second), kept: find(second, "wood").material === paint};
            }""")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert data["before"] == pytest.approx([.41, .41, .73, 8, 8, 4])
    assert data["after"] == pytest.approx([.88, .88, .25, 8, 8, 4])
    assert data["kept"]


_UNITY = """using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Greenware;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class LiveDetail
{
    static GreenwareMaterials.Slot Slot(GameObject model, string name) =>
        model.GetComponent<GreenwareMaterials>().slots.Single(s => s.slot == name);

    static Material Drawn(GameObject model, string name)
    {
        var slot = Slot(model, name);
        return slot.renderer.sharedMaterials[slot.index];
    }

    static GameObject Reopen(string path)
    {
        if (!EditorSceneManager.SaveScene(UnityEngine.SceneManagement.SceneManager.GetActiveScene(), path))
            throw new IOException("Could not save the test scene");
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        return EditorSceneManager.OpenScene(path).GetRootGameObjects().Single();
    }

    static Dictionary<string, object> Read(GameObject model)
    {
        var m = Drawn(model, "ceramic");
        var n = m.GetTexture("normalTexture");
        var a = m.GetTexture("occlusionTexture");
        var paint = Drawn(model, "wood");
        return new Dictionary<string, object> {
            ["scale"] = (double)m.GetFloat("normalTexture_scale"),
            ["strength"] = (double)m.GetFloat("occlusionTexture_strength"),
            ["normal"] = m.IsKeywordEnabled("_NORMALMAP") && n != null && n.width == 8 && n.height == 4,
            ["ao"] = m.IsKeywordEnabled("_OCCLUSION") && a != null && a.width == 4 && a.height == 8,
            ["paint"] = AssetDatabase.GetAssetPath(paint),
            ["edited"] = (double)paint.GetFloat("normalTexture_scale")
        };
    }

    public static async void Run()
    {
        var args = Environment.GetCommandLineArgs();
        var i = Array.IndexOf(args, "-panels") + 1;
        var id = AssetDatabase.CreateFolder("Assets", "LiveDetail" + Guid.NewGuid().ToString("N"));
        var folder = AssetDatabase.GUIDToAssetPath(id);
        var exit = 1;
        try
        {
            if (string.IsNullOrEmpty(folder)) throw new IOException("Missing scratch folder");
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var placed = await GreenwareBundle.Import(args[i]);
            var slot = Slot(placed, "wood");
            var materials = slot.renderer.sharedMaterials;
            var paint = new Material(materials[slot.index].shader);
            paint.SetFloat("normalTexture_scale", .19f);
            AssetDatabase.CreateAsset(paint, folder + "/Local.mat");
            materials[slot.index] = paint;
            slot.renderer.sharedMaterials = materials;
            var path = folder + "/Placed.unity";
            placed = Reopen(path);
            var next = await GreenwareBundle.Import(args[i+1], previous: placed);
            var report = new Dictionary<string, object> { ["old"] = Read(placed), ["new"] = Read(next) };
            UnityEngine.Object.DestroyImmediate(placed);
            report["reopened"] = Read(Reopen(path));
            File.WriteAllText(args[i+2], GreenwareJson.Write(report));
            exit = 0;
        }
        catch (Exception e) { Debug.LogException(e); }
        finally
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            if (!string.IsNullOrEmpty(folder)) AssetDatabase.DeleteAsset(folder);
            EditorApplication.Exit(exit);
        }
    }
}
"""


@pytest.mark.engine
@pytest.mark.unity
def test_unity_detail_survives_save_and_revision(workspace, revisions):
    from greenware.bundle.storage import path_lock
    from greenware.matrix.run import Runner, _unity_project, projects_dir

    exe = engine_path("unity")
    log, out = workspace / "unity.log", workspace / "bindings.json"
    with path_lock(projects_dir() / "unity-matrix", "engine-project"):
        project = _unity_project(Runner("unity", workspace), exe, ROOT / "importers")
        script = project / "Assets" / "Editor" / "LiveDetail.cs"
        script.parent.mkdir(parents=True, exist_ok=True)
        meta = script.with_suffix(".cs.meta")
        assert not script.exists() and not meta.exists()
        script.write_text(_UNITY, encoding="utf-8")
        try:
            result = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                                     "LiveDetail.Run", "-panels", *map(str, revisions), str(out), "-logFile", str(log)],
                                    timeout=1800)
            assert result.returncode == 0 and out.is_file(), log.read_text(encoding="utf-8", errors="replace")[-3000:]
        finally:
            script.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)
    data = json.loads(out.read_bytes())
    assert data["old"]["paint"].endswith("/Local.mat")
    for key, scale, strength in (("old", .41, .73), ("new", .88, .25), ("reopened", .88, .25)):
        item = data[key]
        assert item["scale"] == pytest.approx(scale) and item["strength"] == pytest.approx(strength)
        assert item["normal"] and item["ao"], item
        assert item["paint"] == data["old"]["paint"] and item["edited"] == pytest.approx(.19)

"""Execute the shipping behaviour helpers on a known sloping strip using native shaders."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw

from engines.common import keep
from helpers.behaviour import signal, probes, wrong, checked
from greenware.matrix.engines import engine_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IMPORTERS = ROOT / "importers"
pytestmark = pytest.mark.engine


def _chart(path, engine, rows, keys, report):
    """Draw only positions and colours measured by the shader, with a fixed scale in all panels."""
    data = np.asarray(report["vectors"])
    scale = 2
    w, h = 330, 268
    image = Image.new("RGB", (5*w*scale, h*scale), "#141e29")
    draw = ImageDraw.Draw(image)
    for n in range(5):
        i = n*len(keys)
        u = (n*w + w*.5)*scale
        draw.text(((n*w+10)*scale,10*scale), f"{engine}   {rows[i,10]:.2f} turns   slide {rows[i,11]:.2f}",
                  fill="#dce6ed", font_size=14*scale)
        def point(p):
            return u+(p[0]+p[1]*.22)*105*scale, (h-29-p[2]*109)*scale
        draw.line((point((-1.35,0,0)), point((1.35,0,0))), fill="#628195", width=2*scale)
        for part in (1, 2, 3):
            ids = [j+i for j, (p, _, _) in enumerate(keys) if p == part]
            points = rows[ids, :3] + data[ids, :3]
            # Use the native linear tint as false colour. Show both edges of the rest strip in grey.
            for a, b in ((rows[ids, :3], "#566671"), (points, None)):
                for start in range(0, len(a)-2, 2):
                    corners = [start+j for j in (0, 1, 3, 2)]
                    shape = [point(a[j]) for j in corners]
                    if b:
                        draw.line(shape+[shape[0]], fill=b, width=scale)
                    else:
                        rgb = data[[ids[j] for j in corners], 3:].mean(axis=0)
                        colour = tuple(np.rint(255*np.clip(rgb,0,1)**(1/2.2)).astype(int))
                        draw.polygon(shape, fill=colour)
            for p in points:
                x, y = point(p)
                draw.ellipse((x-3,y-3,x+3,y+3), fill="#ffffff")
    image.resize((5*w,h), Image.Resampling.LANCZOS).save(path)


def _finish(engine, folder, rows, keys, got, tolerance, **metadata):
    report = checked(rows, got, keys, tolerance)
    report.update(metadata)
    chart = folder / "strip.png"
    _chart(chart, engine, rows, keys, report)
    keep("M1-16", {f"{engine}.json":report, f"{engine}.strip.png":chart})


def _revision():
    """Change vertex count, height, anchors and tint without changing the role names."""
    from helpers.three_ways import sdk
    path = Path("programs/signal.gw.py")
    source = path.read_text(encoding="utf-8")
    path.write_text(source.replace("range(3)", "range(4)").replace("i-1), .12", "i-1), .39")
                    .replace("height=1.9", "height=2.4").replace("1., .78, .075", ".17, .6, .98"), encoding="utf-8")
    result = sdk("build", program=str(path), params={"ramp":True}, out="revised")
    assert "error" not in result, result
    return Path(result["bundle"]).resolve()


@pytest.mark.three
def test_three_node_material(workspace):
    from playwright.sync_api import sync_playwright
    from greenware.matrix.three import serve

    b = signal()
    rows, keys = probes(b)
    server, port = serve({"/bundle/": b.path.resolve(), "/revised/": _revision(), "/test/": HERE,
                          "/gw/": IMPORTERS / "greenware-three",
                          "/lib/": ROOT / "node_modules/three"})
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=str(engine_path("three")),
                                         headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1",
                                         args=["--enable-gpu", "--use-angle=default", "--enable-unsafe-webgpu"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "404" not in m.text else None)
            page.goto(f"http://127.0.0.1:{port}/test/behaviour_three.html")
            assert page.evaluate("typeof window.sample === 'function'"), errors
            result = page.evaluate("rows => window.sample(rows)", wrong(rows).tolist())
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    (workspace / "revision.png").write_bytes(base64.b64decode(result["revised"]))
    keep("M1-16", {"three-revision.png": workspace / "revision.png"})
    assert len(result["images"]) == 3
    for n, raw in enumerate(result["images"]):
        path = workspace / f"three-{n}.png"
        path.write_bytes(base64.b64decode(raw))
        with Image.open(path) as im:
            assert np.std(np.asarray(im.convert("RGB"))[:,:,0]) > 10
        keep("M1-16", {path.name:path})
    assert len(set(result["images"])) == 3
    _finish("three", workspace, rows, keys, result["got"], 3.e-5, backend=result["backend"])


def _native_images(folder, engine):
    frames = []
    for i in range(3):
        path = folder / f"{engine}-{i}.png"
        with Image.open(path) as im:
            rgb = np.asarray(im.convert("RGB"), dtype=np.int16)
        assert np.std(rgb[:,:,0]) > 10
        if frames:
            assert rgb.shape == frames[0].shape
            assert np.count_nonzero(np.abs(rgb-frames[-1])>10) > 500
        frames.append(rgb)
        keep("M1-16", {path.name:path})


@pytest.mark.godot
def test_godot_include(workspace):
    b = signal()
    rows, keys = probes(b)
    project = shutil.copytree(IMPORTERS / "greenware-godot", workspace / "godot")
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="signal"\n')
    shutil.copyfile(HERE / "behaviour_godot.gd", project / "behaviour_godot.gd")
    data, out = workspace / "fields.bin", workspace / "output.bin"
    wrong(rows).astype("<f4").tofile(data)
    p = subprocess.run([str(engine_path("godot")), "--path", str(project), "--position", "-4000,-4000",
                        "--audio-driver", "Dummy", "--resolution", "540x384", "--script",
                        "res://behaviour_godot.gd", "--", str(b.path.resolve()),
                        str(data), str(out), str(workspace), str(_revision())], capture_output=True, timeout=100, encoding="utf-8",
                       errors="replace")
    log = p.stdout + p.stderr
    assert p.returncode == 0 and out.is_file() and "ERROR:" not in log, log
    got = np.fromfile(out, dtype="<f4").reshape(-1,8)[:,[0,1,2,4,5,6]]
    _finish("godot", workspace, rows, keys, got, 3.e-5)
    _native_images(workspace, "godot")


@pytest.mark.blender
def test_cycles_node_group(workspace):
    b = signal()
    rows, keys = probes(b)
    wrong(rows).astype("<f4").tofile(workspace / "fields.bin")
    proc = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "-t", "2",
                           "--python-exit-code", "1", "--python", str(HERE / "behaviour_blender.py"), "--",
                           str(ROOT), str(b.path.resolve()), str(workspace)], capture_output=True,
                          timeout=180, encoding="utf-8", errors="replace")
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-3000:]
    got = json.loads((workspace / "samples.json").read_bytes())
    _finish("blender", workspace, rows, keys, got, 3.e-5, backend="Cycles")


def _graph_project(exe, workspace):
    """Use only the Shader Graph and transitive modules shipped in this editor.
    The game and the shared GLB test project are both outside this project.
    """
    from greenware.matrix.run import projects_dir
    data = exe.parent / "Data" / "Resources" / "PackageManager"
    if not data.is_dir():
        data = exe.parent.parent / "Resources" / "PackageManager"
    builtin = data / "BuiltInPackages"
    packages = {}
    for name in ("shadergraph", "render-pipelines.core", "ugui", "test-framework", "ext.nunit"):
        key = "com.unity." + name
        packages[key] = json.loads((builtin / key / "package.json").read_bytes())["version"]
    for name in ("searcher", "collections", "mathematics", "burst", "nuget.mono-cecil", "test-framework.performance"):
        key = "com.unity." + name
        archive, = (data / "Editor").glob(key + "-[0-9]*.tgz")
        packages[key] = "file:" + archive.resolve().as_posix()
    project = projects_dir() / "unity-greenware-strip"
    marker = project / ".greenware-strip"
    if not marker.exists():
        project.mkdir(exist_ok=False, parents=True)
        marker.write_bytes(b"local shader test")
    assert marker.read_bytes() == b"local shader test"
    for name in ["Assets/Editor", "Packages", "ProjectSettings"]:
        (project / name).mkdir(exist_ok=True, parents=True)
    (project / "Packages/manifest.json").write_text(json.dumps({"dependencies": packages}), encoding="utf-8")
    shutil.copytree(IMPORTERS / "greenware-unity/Runtime/Shaders", project / "Assets/Shaders", dirs_exist_ok=True)
    shutil.copyfile(HERE / "GreenwareStrip.cs", project / "Assets/Editor/GreenwareStrip.cs")
    return project


@pytest.mark.unity
def test_unity_subgraphs(workspace):
    b = signal()
    rows, keys = probes(b)
    wrong(rows).astype("<f4").tofile(workspace / "fields.bin")
    exe = engine_path("unity")
    project = _graph_project(exe, workspace)
    log = workspace / "unity.log"
    p = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project),
                        "-executeMethod", "GreenwareStrip.Run", "-greenwareStrip", str(workspace),
                        "-logFile", str(log)], timeout=1000)
    out = workspace / "samples.bin"
    assert p.returncode == 0 and out.exists(), log.read_text(encoding="utf-8", errors="replace")[-4500:]
    native = np.fromfile(out, dtype="<f4").reshape(-1,8)
    assert np.all(native[:,[3,7]] == 1)
    # glTFast loads (-x,z,-y). Check all three signs and magnitudes against the author.
    got = native[:,[0,2,1,4,5,6]].copy()
    got[:,:2] *= -1
    _finish("unity", workspace, rows, keys, got, 3.e-5, backend=(workspace / "unity.txt").read_text())


@pytest.mark.unreal
def test_unreal_material_functions(workspace):
    import tempfile
    from greenware.matrix.run import UPROJECT

    rows, keys = probes(signal())
    runs = ROOT / "out" / "strip-projects"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="u-", dir=runs))
    (run / "Content").mkdir()
    project = run / "ShaderCheck.uproject"
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    (run / "fields.json").write_text(json.dumps(wrong(rows).tolist()), encoding="utf-8")
    with (run / "editor.log").open("w", encoding="utf-8") as stream:
        p = subprocess.run([str(engine_path("unreal")), str(project),
                            f"-ExecutePythonScript={HERE / 'behaviour_unreal.py'}", "-RenderOffScreen",
                            "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"],
                           stdout=stream, stderr=subprocess.STDOUT, timeout=1500,
                           env={**os.environ, "GREENWARE_STRIP": str(run)})
    if (run / "error.txt").exists():
        pytest.fail((run / "error.txt").read_text(encoding="utf-8"))
    assert p.returncode == 0 and (run / "result.json").exists(), run
    report = json.loads((run / "result.json").read_bytes())
    got = np.array(report["samples"])
    got[:,:3] = (got[:,:3] - .5) * [2., -2., 2.]
    _finish("unreal", workspace, rows, keys, got, 3.e-5, backend=report["engine"])


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark,e))
                                    for e in ("three", "godot", "blender", "unity", "unreal")])
def test_the_ordinary_import_has_the_ramp_exactly_once(workspace, engine):
    from engines.common import through

    path = Path("programs/fade.gw.py")
    path.write_text("""from greenware import Asset, box

def build(p):
    a = Asset("fade")
    a.material("porcelain", base_color="#ffffff")
    a.part(box(.81,.53,1.2), group="column", material="porcelain", at=(0,0,.6))
    a.behaviour("colour_ramp", root="#26344c", tip="#008786")
    return a
""", encoding="utf-8")
    report = through(engine, str(path), "M1-16/plain")
    assert report["checks"]["triangles"]["color_corners"] == 36
    receipt = json.loads(Path(report["receipt"]).read_bytes())
    assert receipt["sheet_views"] and report["checks"]["unmatched"] == 0

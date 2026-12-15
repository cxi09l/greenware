"""M2-01: the skier, its legs weighted smoothly and its boots rigid on the feet, bent in every engine.

Each engine imports the skier (tests/fixtures/skin_skier.gw.py) as its own skeleton and skinned mesh; the matrix checks
every vertex at every sample of the test clip within 0.5 mm of Greenware's own pose. Then, from the engine's numbers
alone: at the top and bottom of the knee's and the ankle's ranges and in the pose that turns every bone, every boot
vertex is where the foot's own transform takes it (the rigid bone match, 0.5 mm), and the knee's skin at 110 degrees
of bend stays at least a quarter of its rest distance from the bones. Blender also gives back each vertex's
influences as its vertex groups (each sums to one; each boot vertex has one, its foot, at 1) and draws the skier at
rest and with the left knee bent."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from engines.common import ROOT, keep, through
from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from greenware.matrix.engines import FRAMES
from test_smooth_skin import BONES, SKIER, SKIER_SOURCE, _all, _bone_moves, _sample

pytestmark = [pytest.mark.engine, pytest.mark.skipif(
    __import__("importlib").util.find_spec("igl") is None,
    reason="smooth skin weights need the optional extra 'skin' (libigl)")]

ENGINES = ("blender", "three", "godot", "unity", "unreal")
COMBINED = 4.0 * len(BONES) + 1.0
MOMENTS = (_sample("shin_L"), _sample("shin_L", False), _sample("foot_L"), _sample("foot_L", False), COMBINED)


def _boot_places(b) -> tuple[np.ndarray, np.ndarray]:
    """The left boot's vertices at rest (program frame), only where no other part has a vertex."""
    _, rest, _, _, material = _all(b)
    boot = (material == "boots") & (rest[:, 0] > 0)
    other = rest[material != "boots"]
    alone = np.array([np.abs(other - p).max(axis=1).min() > 1e-4 for p in rest[boot]])
    return rest[boot][alone], rest


def _closeness(b, rest, at, t) -> float:
    """The least, over the left leg's skin within 12 cm of the knee, of its distance to the posed thigh and shin over
    its distance at rest (as tests/test_smooth_skin.py measures it on Greenware's own pose)."""
    side = {e["name"]: e for e in b.sidecar["skeleton"]["bones"]}

    def segs(p, moved):
        out = []
        for name in ("thigh_L", "shin_L"):
            h = np.asarray(side[name]["head"])
            e = h + np.asarray(side[name]["axes"][2]) * side[name]["length"]
            if moved:
                h, e = _bone_moves(b, t, name, h[None])[0], _bone_moves(b, t, name, e[None])[0]
            d = (e - h) / side[name]["length"]
            along = np.clip((p - h) @ d, 0.0, side[name]["length"])
            out.append(np.linalg.norm(p - h - along[:, None] * d, axis=1))
        return np.minimum(*out)

    knee = np.asarray(side["shin_L"]["head"])
    near = (rest[:, 0] > 0.02) & (rest[:, 2] < 0.86) & (np.linalg.norm(rest - knee, axis=1) < 0.12)
    near &= segs(rest, False) > 0.02  # the leg's skin, not the boot or a cap's middle
    return float((segs(at[near], True) / segs(rest[near], False)).min())


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_the_skier_bends_alike_with_its_boots_rigid_in(workspace, engine):
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    report = through(engine, SKIER, "M2-01")
    s = report["checks"]["skin"]
    assert s["skinned_by"] in ("engine", "receipt"), s
    assert s["places_covered"] == s["places"] and s["vertices"] >= s["places"], s
    assert len(s["pose_worst_mm"]) == 2 * len(BONES) + 1 and max(s["pose_worst_mm"].values()) <= 0.5, s
    assert s["bone_rest_worst_mm"] <= 0.1 and s["bone_pose_worst_mm"] <= 0.5, s

    built = Path(report["receipt"]).parent
    b = read_bundle(workspace / "out" / "skin_skier")
    skin = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))["skin"]
    frame = FRAMES[engine]
    rest = frame.to_program(np.asarray(skin["rest"]["position"], np.float64))
    poses = {round(float(p["at"]), 6): frame.to_program(np.asarray(p["position"], np.float64)) for p in skin["poses"]}
    boot, _ = _boot_places(b)
    d = np.abs(rest[:, None, :] - boot[None, :, :]).max(axis=2)
    mine = d.min(axis=1) < 1e-4
    assert mine.sum() >= len(boot), (int(mine.sum()), len(boot))
    worst = 0.0
    for t in MOMENTS:
        worst = max(worst, float(np.abs(poses[t][mine] - _bone_moves(b, t, "foot_L", rest[mine])).max()))
    assert worst < 5e-4, f"a boot vertex is {worst * 1000:.3f} mm from where the foot alone takes it"
    least = _closeness(b, rest, poses[_sample("shin_L")], _sample("shin_L"))
    assert least >= 0.25, least
    keep("M2-01", {f"skin_skier.{engine}.checks.json": {"rigid_worst_mm": round(worst * 1000, 4),
                                                  "knee_least_share": round(least, 4), "receipt_dir": built.name}})


@pytest.mark.blender
def test_blender_holds_the_influences_and_draws_the_skier_at_rest_and_bent(workspace):
    """Blender's own vertex groups: each vertex's weights sum to one (to Blender's float), at most four; each boot
    vertex has one group, its foot, at 1. Its pictures at rest and with the left knee at the top of its range, and its
    posed vertices there within 0.5 mm of Greenware's pose."""
    from greenware.bundle.pose import posed
    from greenware.matrix.engines import engine_path
    from helpers.three_ways import sdk

    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    out = workspace / "skin"
    t = _sample("shin_L")
    cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
           str(Path(__file__).with_name("blender_skin_pose.py")), "--", str(ROOT / "importers/greenware-blender"),
           str(workspace / built["bundle"]), str(out), str(t), str(_sample("foot_L"))]
    proc = subprocess.run(cmd, capture_output=True, timeout=600)
    assert proc.returncode == 0, (proc.stdout[-4000:], proc.stderr[-2000:])
    got = json.loads((out / "skin.json").read_text(encoding="utf-8"))
    frame = FRAMES["blender"]
    rest = frame.to_program(np.asarray(got["rest"], np.float64))
    sums = np.array([sum(g.values()) for g in got["influences"]])
    assert np.abs(sums - 1.0).max() < 1e-5 and max(len(g) for g in got["influences"]) <= 4
    assert sum(len(g) >= 2 for g in got["influences"]) > 100  # the smooth legs blend
    b = read_bundle(workspace / built["bundle"])
    boot, _ = _boot_places(b)
    d = np.abs(rest[:, None, :] - boot[None, :, :]).max(axis=2)
    mine = np.flatnonzero(d.min(axis=1) < 1e-4)
    assert len(mine) >= len(boot)
    assert all(got["influences"][i] == {"foot_L": 1.0} for i in mine), [got["influences"][i] for i in mine[:4]]
    prims = b.levels[0][1]
    want_rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    want = np.concatenate([from_gltf(posed(p, b.skin, t)) for p in prims])
    d = np.abs(rest[:, None, :] - want_rest[None, :, :]).max(axis=2)
    match = d.argmin(axis=1)
    assert d[np.arange(len(rest)), match].max() < 1e-4
    bent = frame.to_program(np.asarray(got["posed"][0]["position"], np.float64))
    assert np.abs(bent - want[match]).max() < 5e-4
    assert np.abs(bent - rest).max() > 0.2  # the foot swings a third of a metre: visible in the picture
    for name in ("rest.png", f"bent-{t:g}.png", f"bent-{_sample('foot_L'):g}.png"):
        assert (out / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
    keep("M2-01", {"skin_skier.blender.rest.png": out / "rest.png",
                   "skin_skier.blender.knee-bent.png": out / f"bent-{t:g}.png",
                   "skin_skier.blender.ankle-bent.png": out / f"bent-{_sample('foot_L'):g}.png"})


@pytest.mark.three
def test_three_holds_the_influences_and_draws_the_skier_at_rest_and_bent(workspace):
    """three.js's own skinIndex and skinWeight: each vertex's weights sum to one, at most four; each boot vertex has one
    influence, its foot, at 1. Its pictures at rest and with the left knee, then the left ankle, at the top of their
    ranges (Blender's moments), and its posed vertices there within 0.5 mm of Greenware's pose."""
    import base64

    from greenware.bundle.pose import posed
    from greenware.matrix.engines import engine_path
    from greenware.matrix.three import _load, _playwright, serve
    from helpers.three_ways import sdk

    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    bundle = workspace / built["bundle"]
    knee, ankle = _sample("shin_L"), _sample("foot_L")
    server, port = serve({"/repo/importers/": ROOT / "importers", "/repo/node_modules/": ROOT / "node_modules",
                          "/bundle/": bundle, "/test/": Path(__file__).parent})
    try:
        with _playwright()() as p:
            browser = p.chromium.launch(executable_path=str(engine_path("three")), headless=True,
                                        args=["--use-angle=default", "--enable-gpu"])
            page = browser.new_page(viewport={"width": 512, "height": 512})
            got = _load(page, f"http://127.0.0.1:{port}/test/three_skin_pose.html?bundle=/bundle/"
                              f"&sidecar=skin_skier.gw.json&at={knee:g},{ankle:g}", timeout_ms=120000)
            browser.close()
    finally:
        server.shutdown()
    frame = FRAMES["three"]
    rest = frame.to_program(np.asarray(got["rest"], np.float64))
    sums = np.array([sum(g.values()) for g in got["influences"]])
    assert np.abs(sums - 1.0).max() < 1e-5 and max(len(g) for g in got["influences"]) <= 4
    assert sum(len(g) >= 2 for g in got["influences"]) > 100  # the smooth legs blend
    b = read_bundle(bundle)
    boot, _ = _boot_places(b)
    d = np.abs(rest[:, None, :] - boot[None, :, :]).max(axis=2)
    mine = np.flatnonzero(d.min(axis=1) < 1e-4)
    assert len(mine) >= len(boot)
    assert all(got["influences"][i] == {"foot_L": 1.0} for i in mine), [got["influences"][i] for i in mine[:4]]
    prims = b.levels[0][1]
    want_rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    d = np.abs(rest[:, None, :] - want_rest[None, :, :]).max(axis=2)
    match = d.argmin(axis=1)
    assert d[np.arange(len(rest)), match].max() < 1e-4
    for pose in got["posed"]:
        want = np.concatenate([from_gltf(posed(p, b.skin, pose["at"])) for p in prims])
        at = frame.to_program(np.asarray(pose["position"], np.float64))
        assert np.abs(at - want[match]).max() < 5e-4, pose["at"]
    out = workspace / "three-skin"
    out.mkdir()
    names = {"rest": "skin_skier.three.rest.png", f"{knee:g}": "skin_skier.three.knee-bent.png",
             f"{ankle:g}": "skin_skier.three.ankle-bent.png"}
    for key, name in names.items():
        (out / name).write_bytes(base64.b64decode(got["pictures"][key].split(",", 1)[1]))
        assert (out / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
    keep("M2-01", {name: out / name for name in names.values()})


@pytest.mark.three
def test_three_draws_the_torso_with_one_thigh_raised(workspace):
    """The connected torso (tests/fixtures/skin_torso.gw.py) in three.js, at rest and with the left thigh at the top
    of its range: its posed vertices within 0.5 mm of Greenware's pose, and the pictures kept."""
    import base64

    from greenware.bundle.pose import posed
    from greenware.matrix.engines import engine_path
    from greenware.matrix.three import _load, _playwright, serve
    from helpers.three_ways import sdk
    from test_smooth_skin import TORSO_BONES, TORSO_SOURCE

    Path("programs/skin_torso.gw.py").write_text(TORSO_SOURCE, encoding="utf-8")
    built = sdk("build", program="programs/skin_torso.gw.py")
    assert "error" not in built, built
    bundle = workspace / built["bundle"]
    thigh = 4.0 * TORSO_BONES.index("thigh_L") + 1.0
    server, port = serve({"/repo/importers/": ROOT / "importers", "/repo/node_modules/": ROOT / "node_modules",
                          "/bundle/": bundle, "/test/": Path(__file__).parent})
    try:
        with _playwright()() as p:
            browser = p.chromium.launch(executable_path=str(engine_path("three")), headless=True,
                                        args=["--use-angle=default", "--enable-gpu"])
            page = browser.new_page(viewport={"width": 512, "height": 512})
            got = _load(page, f"http://127.0.0.1:{port}/test/three_skin_pose.html?bundle=/bundle/"
                              f"&sidecar=skin_torso.gw.json&at={thigh:g}", timeout_ms=120000)
            browser.close()
    finally:
        server.shutdown()
    frame = FRAMES["three"]
    rest = frame.to_program(np.asarray(got["rest"], np.float64))
    b = read_bundle(bundle)
    prims = b.levels[0][1]
    want_rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    from scipy.spatial import cKDTree

    gap, match = cKDTree(want_rest).query(rest)
    assert gap.max() < 1e-4
    want = np.concatenate([from_gltf(posed(p, b.skin, thigh)) for p in prims])
    at = frame.to_program(np.asarray(got["posed"][0]["position"], np.float64))
    assert np.abs(at - want[match]).max() < 5e-4
    out = workspace / "three-torso"
    out.mkdir()
    names = {"rest": "skin_torso.three.rest.png", f"{thigh:g}": "skin_torso.three.thigh-raised.png"}
    for key, name in names.items():
        (out / name).write_bytes(base64.b64decode(got["pictures"][key].split(",", 1)[1]))
        assert (out / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
    keep("M2-01", {name: out / name for name in names.values()})


@pytest.mark.blender
def test_blender_draws_the_torso_with_one_thigh_raised(workspace):
    """The connected torso in Blender, at rest and with the left thigh at the top of its range: Blender's own vertex
    groups sum to one, at most four, the hip blends three bones or more; its posed vertices within 0.5 mm of
    Greenware's pose, and the pictures kept."""
    from scipy.spatial import cKDTree

    from greenware.bundle.pose import posed
    from greenware.matrix.engines import engine_path
    from helpers.three_ways import sdk
    from test_smooth_skin import TORSO_BONES, TORSO_SOURCE

    Path("programs/skin_torso.gw.py").write_text(TORSO_SOURCE, encoding="utf-8")
    built = sdk("build", program="programs/skin_torso.gw.py")
    assert "error" not in built, built
    out = workspace / "torso"
    thigh = 4.0 * TORSO_BONES.index("thigh_L") + 1.0
    cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
           str(Path(__file__).with_name("blender_skin_pose.py")), "--", str(ROOT / "importers/greenware-blender"),
           str(workspace / built["bundle"]), str(out), str(thigh)]
    proc = subprocess.run(cmd, capture_output=True, timeout=600)
    assert proc.returncode == 0, (proc.stdout[-4000:], proc.stderr[-2000:])
    got = json.loads((out / "skin.json").read_text(encoding="utf-8"))
    frame = FRAMES["blender"]
    rest = frame.to_program(np.asarray(got["rest"], np.float64))
    sums = np.array([sum(g.values()) for g in got["influences"]])
    assert np.abs(sums - 1.0).max() < 1e-5 and max(len(g) for g in got["influences"]) <= 4
    assert max(len(g) for g in got["influences"]) >= 3  # the hip blends the hips, the spine and the thighs
    b = read_bundle(workspace / built["bundle"])
    prims = b.levels[0][1]
    want_rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    gap, match = cKDTree(want_rest).query(rest)
    assert gap.max() < 1e-4
    want = np.concatenate([from_gltf(posed(p, b.skin, thigh)) for p in prims])
    at = frame.to_program(np.asarray(got["posed"][0]["position"], np.float64))
    assert np.abs(at - want[match]).max() < 5e-4
    for name in ("rest.png", f"bent-{thigh:g}.png"):
        assert (out / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
    keep("M2-01", {"skin_torso.blender.rest.png": out / "rest.png",
                   "skin_torso.blender.thigh-raised.png": out / f"bent-{thigh:g}.png"})

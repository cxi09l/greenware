"""M1-04: authored PBR materials, embedded PNG textures, and alpha MASK/BLEND across engines."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from engines.picture_checks import map_honoured
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine

PAINTED_CRATE = '''"""Textured crate exercising base_map, mr_map, solid tint, metallic brass, and alpha MASK/BLEND."""
import numpy as np
from greenware import Asset, box, cylinder, ribbon

PARAMS = {"size": 0.5}


def _checker_rgba(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    quad = ((x >= n // 2) ^ (y >= n // 2))
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[quad] = [215, 25, 25, 255]    # red quadrants
    img[~quad] = [25, 85, 225, 255]   # blue quadrants
    return img


def _mr_map(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[..., 1] = np.where(x < n // 2, 45, 235)   # G = roughness
    img[..., 2] = np.where(y < n // 2, 220, 20)   # B = metallic
    img[..., 3] = 255
    return img


def _mask_frame(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    border = (x >= 10) & (x < n - 10) & (y >= 10) & (y < n - 10)
    hole = (x >= 22) & (x < n - 22) & (y >= 22) & (y < n - 22)
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[border & ~hole] = [245, 210, 35, 255]
    return img


def build(p):
    a = Asset("painted_crate")
    s = p.size
    a.material("crate", base_color=(1.0, 1.0, 1.0), base_map=_checker_rgba(), mr_map=_mr_map(), roughness=1.0, metallic=1.0)
    a.material("lid", base_color=(0.12, 0.58, 0.32), roughness=0.72, metallic=0.0)
    a.material("brass", base_color=(0.95, 0.78, 0.25), metallic=0.95, roughness=0.18)
    a.material("emblem", base_color=(1.0, 1.0, 1.0), base_map=_mask_frame(), alpha_mode="MASK", alpha_cutoff=0.5,
               double_sided=True)
    a.material("glass", base_color=(0.25, 0.75, 0.95, 0.4), roughness=0.12, metallic=0.0, alpha_mode="BLEND")
    body = a.part(box(s, s, s * 0.8), group="body", material="crate")
    a.part(box(s * 1.06, s * 1.06, s * 0.09), group="lid", material="lid", on=body, at=(0, 0, 0.0))
    a.part(cylinder(0.03, s * 0.36, sides=16), group="handle", material="brass", on=body,
           at=(-s * 0.18, -s * 0.54, -s * 0.12), turn=(0, 90, 0))
    a.part(ribbon(s * 0.36, s * 0.36), group="emblem", material="emblem", on=body,
           at=(0, -s * 0.515, -s * 0.62))
    a.part(box(s * 0.04, s * 0.22, s * 0.22), group="pane", material="glass", on=body,
           at=(s * 0.52, 0, -s * 0.52))
    return a
'''


# --- M1-04 receipts: the material settings each engine holds ------------------------------------------------
# Each importer reads its own material objects after import and writes them in the receipt's `materials`; the
# matrix compares them with the bundle. Here the crate's are also asserted outright, field by field, so a
# compare that went quiet would still fail. The glass pane (BLEND) is in no picture: only this shows it.

CRATE_SETTINGS = {
    "crate": {"metallic": 1.0, "roughness": 1.0, "alpha_mode": "OPAQUE", "base_map": True, "mr_map": True,
              "base_color": [1.0, 1.0, 1.0, 1.0]},
    "lid": {"metallic": 0.0, "roughness": 0.72, "alpha_mode": "OPAQUE", "base_map": False, "mr_map": False,
            "base_color": [0.12, 0.58, 0.32, 1.0]},
    "brass": {"metallic": 0.95, "roughness": 0.18, "alpha_mode": "OPAQUE", "base_map": False, "mr_map": False,
              "base_color": [0.95, 0.78, 0.25, 1.0]},
    # The emblem sets no metal or roughness, so it keeps the default look's (0 and 0.7).
    "emblem": {"metallic": 0.0, "roughness": 0.7, "alpha_mode": "MASK", "alpha_cutoff": 0.5, "base_map": True,
               "mr_map": False, "base_color": [1.0, 1.0, 1.0, 1.0]},
    "glass": {"metallic": 0.0, "roughness": 0.12, "alpha_mode": "BLEND", "base_map": False, "mr_map": False,
              "base_color": [0.25, 0.75, 0.95, 0.4]},
}
PICTURE_SIZES = {"crate": {"base_map_size": [64, 64], "mr_map_size": [64, 64]}, "emblem": {"base_map_size": [64, 64]}}
# Fields an engine cannot report, by engine and material: none so far.
NOT_READ: dict = {}


def assert_crate_settings_in_receipt(engine: str, native: dict) -> None:
    import json

    receipt = json.loads(Path(native["receipt"]).read_text(encoding="utf-8"))
    got = receipt.get("materials")
    assert isinstance(got, dict), (engine, "no materials in the receipt")
    for name, want in CRATE_SETTINGS.items():
        e = got.get(name)
        assert isinstance(e, dict), (engine, name, got)
        skipped = NOT_READ.get(engine, {}).get(name, set())
        assert set(e.get("not_read", {})) == set(skipped), (engine, name, e)
        for field, value in want.items():
            if field in skipped:
                continue
            assert field in e, (engine, name, field, e)
            if isinstance(value, (bool, str)):
                assert e[field] == value, (engine, name, field, e[field], value)
            elif isinstance(value, list):
                assert len(e[field]) == 4 and e[field] == pytest.approx(value, abs=1e-3), (engine, name, e[field])
            else:
                assert e[field] == pytest.approx(value, abs=1e-3), (engine, name, field, e[field], value)
        for field, size in PICTURE_SIZES.get(name, {}).items():
            if field in e:  # sizes are optional; where given they must be right
                assert e[field] == size, (engine, name, field, e[field])
            if engine == "godot":
                assert e[field.replace("_size", "_mipmaps")] == 6  # down to 1 x 1 from 64 x 64
    assert native["checks"]["materials"]["checked"] == sorted(CRATE_SETTINGS), native["checks"]


# The same crate with four settings changed; its receipt is compared with the true crate's bundle. Each change is
# made in the program, so the engine really holds the wrong setting, and nothing else differs.
MUTATIONS = [
    ('a.material("lid", base_color=(0.12, 0.58, 0.32), roughness=0.72, metallic=0.0)',
     'a.material("lid", base_color=(0.12, 0.58, 0.32), roughness=0.72, metallic=0.5)'),
    ('alpha_mode="MASK", alpha_cutoff=0.5', 'alpha_mode="MASK", alpha_cutoff=0.3'),
    ('base_map=_checker_rgba(), mr_map=_mr_map(), roughness=1.0', 'base_map=_checker_rgba(), roughness=1.0'),
    ('base_color=(0.25, 0.75, 0.95, 0.4), roughness=0.12, metallic=0.0, alpha_mode="BLEND"',
     'base_color=(0.25, 0.75, 0.95), roughness=0.12, metallic=0.0'),
]
MUTATED_MISMATCHES = [
    "material crate: mr_map not bound, expected bound",
    "material emblem: alpha_cutoff 0.3, expected 0.5",
    "material glass: alpha_mode 'OPAQUE', expected 'BLEND'",
    "material glass: base_color [0.25, 0.75, 0.95, 1.0], expected [0.25, 0.75, 0.95, 0.4]",
    "material lid: metallic 0.5, expected 0",
]


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_a_wrong_material_setting_in_the_engine_is_a_named_mismatch(workspace, engine):
    from greenware.bundle.read import read_bundle
    from greenware.matrix.compare import compare
    from greenware.matrix.run import run_engine
    from greenware.ops.build import build

    wrong = PAINTED_CRATE
    for old, new in MUTATIONS:
        assert wrong.count(old) == 1, old
        wrong = wrong.replace(old, new)
    for folder, text in (("true", PAINTED_CRATE), ("wrong", wrong)):
        (workspace / folder).mkdir()
        (workspace / folder / "painted_crate.gw.py").write_text(text, encoding="utf-8")
    truth = read_bundle(Path(build("true/painted_crate.gw.py", out="true/out").bundle))
    changed = read_bundle(Path(build("wrong/painted_crate.gw.py", out="wrong/out").bundle))
    receipt, _ = run_engine(engine, changed.path, workspace / "wrong" / "matrix" / engine)
    assert compare(engine, receipt, changed)[0] == []  # the engine holds what the changed bundle says
    mismatches, checks = compare(engine, receipt, truth)
    assert sorted(mismatches) == MUTATED_MISMATCHES, (engine, mismatches)
    assert "not_read" not in checks["materials"], checks


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_authored_textures_and_alpha_render_with_color_in_engine(workspace, engine):
    program = workspace / "programs" / "painted_crate.gw.py"
    program.write_text(PAINTED_CRATE, encoding="utf-8")
    built = sdk("build", program="programs/painted_crate.gw.py")
    assert not built.get("warnings"), built
    report = sdk("matrix", bundle=built["bundle"], engines=[engine])
    assert report["ok"], report["engines"]
    (native,) = report["engines"]
    assert not native["mismatches"], native
    assert_crate_settings_in_receipt(engine, native)  # M1-04 receipts: see the block below
    picture = Path(native["picture"])
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

    # Verify the rendered picture actually displays the embedded red/blue checkerboard texture,
    # green solid lid, and yellow alpha-masked emblem rather than a flat gray/black fallback.
    rgb = np.asarray(Image.open(picture).convert("RGB"), dtype=np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    red_px = int(((r - g > 35) & (r - b > 35) & (r > 70)).sum())
    blue_px = int(((b - r > 35) & (b - g > 20) & (b > 70)).sum())
    green_px = int(((g - r > 30) & (g - b > 15) & (g > 70)).sum())
    yellow_px = int(((r - b > 55) & (g - b > 40) & (r > 100) & (g > 85)).sum())
    assert red_px >= 200 and blue_px >= 200, (engine, red_px, blue_px, green_px, yellow_px)
    assert green_px >= 200 and yellow_px >= 80, (engine, red_px, blue_px, green_px, yellow_px)
    assert (honoured := map_honoured(picture))["ok"], (engine, honoured)

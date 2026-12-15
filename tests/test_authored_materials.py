"""M1-04: authored PBR materials, embedded PNG textures, identity checks, and gray-fallback warnings."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from conftest import validate_glbs
from greenware import Asset, box
from greenware.bundle.read import parse_glb, read_bundle
from greenware.record.schema import PartsRecord
from helpers.three_ways import _strip, cli, mcp, sdk, three_ways


def _same_on_cli_and_mcp(op: str, sdk_answer: dict, **kw) -> None:
    """The CLI and MCP give the SDK's answer to the same request (timing left out)."""
    want = _strip(sdk_answer)
    by_cli, by_mcp = _strip(cli(op, **kw)), _strip(mcp(op, **kw))
    assert by_cli == want, f"SDK and CLI differ for {op}:\nSDK {want}\nCLI {by_cli}"
    assert by_mcp == want, f"SDK and MCP differ for {op}:\nSDK {want}\nMCP {by_mcp}"


def _checker_png(c1=(220, 40, 30, 255), c2=(30, 110, 220, 255), size=16) -> bytes:
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    for y in range(size):
        for x in range(size):
            arr[y, x] = c1 if ((x // 4 + y // 4) % 2 == 0) else c2
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def test_material_api_validation_and_parts_version():
    # Every record is parts-2, with materials or without.
    plain = Asset("plain")
    plain.part(box(0.2, 0.2, 0.2), group="body", material="wood")
    raw_plain = plain.to_record(source="0" * 64, params={})
    assert raw_plain["greenware"] == "parts-2"
    assert "materials" not in raw_plain and "binary" not in raw_plain

    # Authored materials need no binary file when untextured.
    a = Asset("painted")
    name = a.material("enamel", base_color="#C0392B", metallic=0.1, roughness=0.35, double_sided=True)
    assert name == "enamel"
    a.material("trim", base_color=(0.8, 0.7, 0.2), metallic=0.9, roughness=0.2)
    a.material("decal", base_color="#FFFFFF80", alpha_mode="MASK", alpha_cutoff=0.4)
    a.material("glass", base_color=(0.8, 0.9, 1.0, 0.3), alpha_mode="BLEND")
    a.part(box(0.2, 0.2, 0.2), group="body", material="enamel")
    raw = a.to_record(source="0" * 64, params={})
    assert raw["greenware"] == "parts-2"
    assert "binary" not in raw
    parsed = PartsRecord.model_validate(raw)
    assert parsed.materials is not None and set(parsed.materials) == {"enamel", "trim", "decal", "glass"}
    # sRGB #C0392B converts to linear (0xC0/255 = 0.75294 -> ~0.5271 linear).
    r, g, b, alpha = parsed.materials["enamel"].base_color
    assert 0.50 < r < 0.55 and 0.03 < g < 0.05 and 0.02 < b < 0.03 and alpha == 1.0
    assert parsed.materials["decal"].base_color[3] == pytest.approx(128 / 255.0, abs=1e-6)

    # Reject duplicate and malformed arguments cleanly.
    with pytest.raises(ValueError, match="already defined"):
        a.material("enamel", roughness=0.5)
    for bad in (
        {"base_color": "#ZZZZZZ"},
        {"base_color": (1.2, 0.0, 0.0)},
        {"base_color": (0.1, 0.2)},
        {"metallic": -0.1},
        {"metallic": True},
        {"roughness": 1.5},
        {"double_sided": "yes"},
        {"alpha_mode": "TRANSPARENT"},
        {"alpha_cutoff": 0.5},
        {"alpha_mode": "BLEND", "alpha_cutoff": 0.5},
        {"alpha_mode": "MASK", "alpha_cutoff": 2.0},
        {"base_map": b"not-a-png"},
        {"base_map": np.zeros((4, 4, 2), dtype=np.uint8)},
        {"base_map": np.full((4, 4, 3), 1.5, dtype=np.float32)},
    ):
        with pytest.raises(ValueError):
            a.material("bad_mat", **bad)
    # Failed texture calls must not leak bytes into BinaryStore.
    assert a.binary_bytes() == b""


def test_embedded_textures_inputs_dedup_validator_and_three_ways(workspace):
    prog = workspace / "programs" / "painted_crate.gw.py"
    prog.write_text(
        "import io\n"
        "import numpy as np\n"
        "from PIL import Image\n"
        "from greenware import Asset, box, cylinder\n\n"
        "PARAMS = {'red': 220, 'rough': 0.35}\n\n"
        "def build(p):\n"
        "    a = Asset('painted_crate')\n"
        "    # NumPy uint8 base map (checkerboard), shared across two materials to test dedup\n"
        "    tex = np.zeros((16, 16, 4), dtype=np.uint8)\n"
        "    tex[:, :] = (30, 110, 220, 255)\n"
        "    tex[:8, :8] = (int(p.red), 40, 30, 255)\n"
        "    tex[8:, 8:] = (int(p.red), 40, 30, 255)\n"
        "    # PIL Image metallic-roughness map (glTF: G=roughness, B=metallic)\n"
        "    mr = Image.new('RGB', (8, 8), (0, 128, 200))\n"
        "    # Raw PNG bytes for a masked emblem\n"
        "    badge_arr = np.zeros((16, 16, 4), dtype=np.uint8)\n"
        "    badge_arr[3:13, 3:13] = (240, 210, 40, 255)\n"
        "    buf = io.BytesIO()\n"
        "    Image.fromarray(badge_arr, 'RGBA').save(buf, format='PNG')\n"
        "    badge_png = buf.getvalue()\n"
        "    a.material('panel', base_map=tex, mr_map=mr)\n"
        "    a.material('panel_copy', base_map=tex, roughness=p.rough, metallic=0.0)\n"
        "    a.material('emblem', base_map=badge_png, alpha_mode='MASK', alpha_cutoff=0.5, double_sided=True)\n"
        "    a.material('brass', base_color='#D4AF37', metallic=0.95, roughness=0.25)\n"
        "    base = a.part(box(0.5, 0.5, 0.4, at=(0, 0, 0.2)), group='crate', material='panel')\n"
        "    a.part(box(0.52, 0.52, 0.04, at=(0, 0, 0.42)), group='lid', material='panel_copy')\n"
        "    a.part(box(0.16, 0.01, 0.16, at=(0, -0.255, 0.2)), group='badge', material='emblem')\n"
        "    a.part(cylinder(0.025, 0.12, axis='+x', at=(-0.06, -0.27, 0.32)), group='handle', material='brass')\n"
        "    return a\n",
        encoding="utf-8",
    )

    built = three_ways("build", program="programs/painted_crate.gw.py")
    assert "error" not in built, built
    assert built["warnings"] == [], built["warnings"]
    bundle_dir = workspace / built["bundle"]
    glb_path = bundle_dir / "painted_crate.glb"

    # Khronos glTF validator must report 0 errors and 0 warnings.
    (report,) = validate_glbs([glb_path])
    assert report["errors"] == 0 and report["warnings"] == 0, report

    # Verify GLB structure, texture deduplication, default factors, and readback.
    doc, _ = parse_glb(glb_path.read_bytes())
    assert len(doc["images"]) == 3  # tex (deduped across panel & panel_copy), mr, badge_png
    assert len(doc["textures"]) == 3
    assert len(doc["samplers"]) == 1
    mats = {m["name"]: m for m in doc["materials"]}
    # panel has base_map + mr_map and no explicit factors -> factors default to 1.0.
    assert mats["panel"]["pbrMetallicRoughness"]["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]
    assert mats["panel"]["pbrMetallicRoughness"]["metallicFactor"] == 1.0
    assert mats["panel"]["pbrMetallicRoughness"]["roughnessFactor"] == 1.0
    assert "baseColorTexture" in mats["panel"]["pbrMetallicRoughness"]
    assert "metallicRoughnessTexture" in mats["panel"]["pbrMetallicRoughness"]
    # panel and panel_copy share the exact same deduplicated baseColorTexture index.
    assert (mats["panel"]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
            == mats["panel_copy"]["pbrMetallicRoughness"]["baseColorTexture"]["index"])
    assert mats["panel_copy"]["pbrMetallicRoughness"]["roughnessFactor"] == pytest.approx(0.35)
    assert mats["emblem"]["alphaMode"] == "MASK"
    assert mats["emblem"]["alphaCutoff"] == pytest.approx(0.5)
    assert mats["emblem"]["doubleSided"] is True
    assert mats["brass"]["pbrMetallicRoughness"]["metallicFactor"] == pytest.approx(0.95)

    # Readback extracts embedded PNGs cleanly and check() passes.
    b = read_bundle(bundle_dir)
    by_mat = {p.material: p for p in b.levels[0][1]}
    assert by_mat["panel"].base_image is not None and by_mat["panel"].mr_image is not None
    assert by_mat["panel"].base_image == by_mat["panel_copy"].base_image
    assert b.sidecar["materials"]["panel"]["base_map_sha256"] == hashlib.sha256(by_mat["panel"].base_image).hexdigest()
    chk = three_ways("check", bundle=built["bundle"])
    assert chk["ok"] and chk["materials"] == []

    # 1. Single-property edit changes output_id & fingerprint, reports MaterialChange, 0 moved geometry.
    edited_rough = sdk("check", bundle=built["bundle"], params={"rough": 0.85})
    assert not edited_rough["ok"]
    assert edited_rough["moved"] == []
    assert edited_rough["output_files"] != edited_rough["output_rebuilt"]
    assert [m["material"] for m in edited_rough["materials"]] == ["panel_copy"]
    _same_on_cli_and_mcp("check", edited_rough, bundle=built["bundle"], params={"rough": 0.85})

    # 2. Single-pixel texture edit changes output_id & fingerprint, reports MaterialChange on both materials using it.
    edited_pixel = sdk("check", bundle=built["bundle"], params={"red": 221})
    assert not edited_pixel["ok"]
    assert edited_pixel["moved"] == []
    assert edited_pixel["output_files"] != edited_pixel["output_rebuilt"]
    assert sorted(m["material"] for m in edited_pixel["materials"]) == ["panel", "panel_copy"]
    _same_on_cli_and_mcp("check", edited_pixel, bundle=built["bundle"], params={"red": 221})

    # 3. Visual sanity: sheet.png renders saturated non-gray colors from the painted/textured crate.
    with Image.open(bundle_dir / "sheet.png") as img:
        arr = np.asarray(img.convert("RGB"), dtype=np.int16)
    chroma = np.max(arr, axis=2) - np.min(arr, axis=2)
    assert int((chroma > 40).sum()) > 5000


def test_glb_embedded_texture_tamper_detected_by_check(workspace):
    prog = workspace / "programs" / "tex_tamper.gw.py"
    prog.write_text(
        "import numpy as np\n"
        "from greenware import Asset, box\n"
        "def build(p):\n"
        "    a = Asset('tex_tamper')\n"
        "    img = np.full((8, 8, 4), [200, 50, 50, 255], dtype=np.uint8)\n"
        "    a.material('paint', base_map=img)\n"
        "    a.part(box(0.3, 0.3, 0.3, at=(0, 0, 0.15)), group='body', material='paint')\n"
        "    return a\n",
        encoding="utf-8",
    )
    built = sdk("build", program="programs/tex_tamper.gw.py")
    bundle_dir = workspace / built["bundle"]
    glb_path = bundle_dir / "tex_tamper.glb"
    raw = bytearray(glb_path.read_bytes())
    doc, binary = parse_glb(bytes(raw))
    bv = doc["bufferViews"][doc["images"][0]["bufferView"]]
    # Flip a byte inside the PNG chunk (keeping GLB header & sidecar hash intact; PNG bytes differ).
    bin_start = len(raw) - len(binary)
    target = bin_start + bv["byteOffset"] + bv["byteLength"] - 1
    raw[target] ^= 0xFF
    glb_path.write_bytes(raw)

    chk = sdk("check", bundle=built["bundle"])
    assert not chk["ok"]
    assert chk["integrity"] == "changed"
    assert chk["output_files"] != chk["output_recorded"]
    assert [m["material"] for m in chk["materials"]] == ["paint"]
    _same_on_cli_and_mcp("check", chk, bundle=built["bundle"])


def test_undeclared_unknown_material_warns_and_declaring_clears_warning(workspace):
    prog = workspace / "programs" / "custom_mat.gw.py"
    prog.write_text(
        "from greenware import Asset, box\n"
        "def build(p):\n"
        "    a = Asset('custom_mat')\n"
        "    a.part(box(0.2, 0.2, 0.2), group='body', material='leather')\n"
        "    return a\n",
        encoding="utf-8",
    )
    warned = sdk("build", program="programs/custom_mat.gw.py")
    assert len(warned["warnings"]) == 1
    assert "leather" in warned["warnings"][0] and "asset.material('leather'" in warned["warnings"][0]
    _same_on_cli_and_mcp("build", warned, program="programs/custom_mat.gw.py")

    prog.write_text(
        "from greenware import Asset, box\n"
        "def build(p):\n"
        "    a = Asset('custom_mat')\n"
        "    a.material('leather', base_color='#4A2E1B', roughness=0.75)\n"
        "    a.part(box(0.2, 0.2, 0.2), group='body', material='leather')\n"
        "    return a\n",
        encoding="utf-8",
    )
    clean = sdk("build", program="programs/custom_mat.gw.py")
    assert clean["warnings"] == []
    assert clean["output_id"] != warned["output_id"]
    _same_on_cli_and_mcp("build", clean, program="programs/custom_mat.gw.py")

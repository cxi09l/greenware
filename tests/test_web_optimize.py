"""A separate web GLB must preserve the rig and prove its material quality."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from greenware.bundle import meshopt
from greenware.bundle.read import accessor, parse_glb
from greenware.errors import GreenwareError
from greenware.optimize import optimize
from greenware.optimize.images import transcode
from helpers.three_ways import sdk
from test_authored_clips import PROGRAM, TWICE
from test_compressed_export import model
from test_save import tree


def png(pixels):
    file = BytesIO()
    Image.fromarray(pixels).save(file, "PNG")
    return file.getvalue()


def test_quantized_normals_keep_directions_and_gloss_keeps_endpoints():
    rng = np.random.default_rng(321)
    data = rng.integers(0, 256, size=(160, 160, 3), dtype=np.uint8)
    data[..., 2] = 255
    data[:2, :, :2] = 128
    for role in ("normal", "orm"):
        result, metrics = transcode(png(data), {role}, "balanced")
        pixels = np.asarray(Image.open(BytesIO(result)))
        assert pixels.shape == data.shape
        assert (pixels[..., 2] == 255).all()
        assert (pixels[:2, :, :2] == 128).all()
        assert metrics["max_delta"] <= 3
        if role == "normal":
            assert metrics["max_degrees"] <= 2.5
            assert metrics["p99_degrees"] <= 1.65
        assert metrics["mip_bytes"] == sum((160 >> i)**2*4 for i in range(8))


@pytest.mark.parametrize("profile", ["exact", "balanced"])
def test_alpha_is_exact_and_linear_maps_never_use_lossy_colour(profile):
    pixels = np.random.default_rng(21).integers(0, 255, (96, 135, 4), dtype="u1")
    data = png(pixels)
    for roles in ({"base"}, {"base", "normal"}, {"orm"}, set()):
        result, quality = transcode(data, roles, profile)
        check = np.asarray(Image.open(BytesIO(result)))
        assert np.array_equal(pixels[..., 3], check[..., 3])
        if profile == "exact" or not roles or len(roles)>1:
            assert np.array_equal(pixels, check)
        if "orm" in roles or "normal" in roles:
            assert quality["max_delta"] <= 3
        assert len(result) <= len(data)


def test_cannot_smuggle_author_sources_or_replace_the_input(workspace):
    source = Path(model("tile"))
    before = tree(source)
    with pytest.raises(GreenwareError, match="overlap"):
        optimize(bundle=source, out=source/"web")
    with pytest.raises(GreenwareError, match="already exists"):
        optimize(bundle=source, out="programs")
    for option in ({"profile": "turbo"}, {"level": True}, {"level": -1}, {"level": 4},
                   {"omit_test": "false"}, {"meshopt": 1}, {"max_bytes": False}):
        with pytest.raises(GreenwareError):
            optimize(bundle=source, out="bad", **option)
        assert not Path("bad").exists()
    with pytest.raises(GreenwareError, match="bytes") as exc:
        optimize(bundle=source, out="bad", max_bytes=10)
    assert "bytes" in exc.value.next
    assert not Path("bad").exists() and tree(source) == before
    report = optimize(bundle=source, out="web")
    assert sorted(p.name for p in Path("web").iterdir()) == ["report.json", "tile.glb"]
    payload = Path("web/tile.glb").read_bytes()
    assert report["output_bytes"] == len(payload) < report["input_bytes"]
    assert report["sha256"] == sha256(payload).hexdigest()
    assert report == json.loads(Path("web/report.json").read_text())
    doc, _ = parse_glb(payload)
    assert "extras" not in doc["asset"] and b"tile.gw." not in payload
    assert "EXT_texture_webp" in doc["extensionsRequired"]
    assert "source" not in doc["textures"][0]
    assert doc["textures"][0]["extensions"]["EXT_texture_webp"]["source"] == 0
    assert tree(source) == before
    (source/"tile.glb").write_bytes(payload)
    with pytest.raises(GreenwareError):
        optimize(bundle=source, out="corrupt")
    assert not Path("corrupt").exists()


def test_clips_and_each_weight_survive_a_meshopt_round_trip(workspace):
    Path("programs/signal.gw.py").write_text(PROGRAM)
    source = Path(sdk("build", program="programs/signal.gw.py")["bundle"])
    original = tree(source)
    before, a = parse_glb((source/"signal.glb").read_bytes())
    for level in (0, 1):
        dest = Path("web"+str(level))
        proof = optimize(bundle=source, out=dest, level=level, omit_test=True)
        assert proof["animations"] == ["signal_up", "settle"]
        assert proof["joints"] == 2
        assert proof["draws"] == 2
        doc, b = parse_glb((dest/"signal.glb").read_bytes())
        assert [c["name"] for c in doc["animations"]] == proof["animations"]
        if level:
            continue
        if meshopt.EXT in doc.get("extensionsRequired", []):
            doc, b = meshopt.unpack(doc, b)
        assert doc["meshes"] == before["meshes"] and doc["skins"] == before["skins"]
        for mesh in doc["meshes"]:
            for part in mesh["primitives"]:
                for i in [*part["attributes"].values(), part["indices"]]:
                    assert accessor(before, a, i).tobytes() == accessor(doc, b, i).tobytes()
        for i, clip in enumerate(doc["animations"]):
            original_clip = before["animations"][i+1]
            assert clip["channels"] == original_clip["channels"]
            for p, q in zip(clip["samplers"], original_clip["samplers"], strict=True):
                for key in ("input", "output"):
                    assert np.array_equal(accessor(doc, b, p[key]), accessor(before, a, q[key]))
    assert tree(source) == original


def test_count_scene_placements_and_keep_independent_skins(workspace):
    Path("programs/signal.gw.py").write_text(PROGRAM)
    Path("programs/semaphore.scene.gw.py").write_text(TWICE)
    source = Path(sdk("build", program="programs/semaphore.scene.gw.py")["bundle"])
    original = tree(source)
    proof = optimize(bundle=source, out="web", meshopt=False, profile="exact")
    doc, _ = parse_glb(Path("web/semaphore.glb").read_bytes())
    assert len(doc["skins"]) == 2
    assert proof["draws"] == 4
    assert proof["triangles"] == sum(doc["accessors"][p["indices"]]["count"]//3
                                     for node in doc["nodes"] if "mesh" in node
                                     for p in doc["meshes"][node["mesh"]]["primitives"])
    assert "extensionsRequired" not in doc
    assert tree(source) == original


def test_compact_preserves_positions_uv_signs_and_bounds_shading(workspace):
    from greenware.optimize.__main__ import main

    source = model("uv_shelter")
    status = main(["--bundle", source, "--out", "packed", "--profile", "compact", "--no-meshopt", "--json"])
    assert status == 0
    proof = json.loads(Path("packed/report.json").read_bytes())
    assert proof["shading"]["max_vector_degrees"] <= .004
    assert proof["shading"]["max_linear_colour_delta"] <= 1/131070.
    a, x = parse_glb(Path(source, "uv_shelter.glb").read_bytes())
    b, y = parse_glb(Path("packed/uv_shelter.glb").read_bytes())
    for mesh in a["meshes"]:
        for p in mesh["primitives"]:
            for name, i in dict(p["attributes"], indices=p["indices"]).items():
                left, right = accessor(a, x, i), accessor(b, y, i)
                if name == "COLOR_0" and b["accessors"][i]["componentType"] == 5123:
                    assert b["accessors"][i]["normalized"]
                    np.testing.assert_allclose(right/65535., left, atol=1/131070.)
                elif name in {"NORMAL", "TANGENT"}:
                    np.testing.assert_allclose(right, left, atol=1/32768.)
                    if name == "TANGENT":
                        np.testing.assert_array_equal(right[:, 3], left[:, 3])
                else:
                    np.testing.assert_array_equal(right, left)
    assert main(["--bundle", source, "--out", "packed", "--json"]) == 1


def test_shared_base_and_orm_pixels_take_the_stricter_rule():
    from greenware.optimize.glb import _maps, _use_webp

    rgb = np.full((100, 100, 3), (110, 170, 130), dtype="u1")
    data = png(rgb)
    doc = {"bufferViews": [{"byteOffset": i*len(data), "byteLength": len(data)} for i in range(2)],
           "images": [{"bufferView": i, "mimeType": "image/png"} for i in range(2)],
           "textures": [{"source": i, "sampler": i} for i in range(2)],
           "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}},
                         {"occlusionTexture": {"index": 1}}]}
    buffers, facts = _maps(doc, data*2, "balanced")
    _use_webp(doc)
    assert len(doc["images"]) == 1 and facts["duplicates_removed"] == 1
    assert facts["images"][0]["roles"] == ["base", "orm"]
    assert [t["sampler"] for t in doc["textures"]] == [0, 1]
    assert set(buffers) == {0}
    np.testing.assert_array_equal(np.asarray(Image.open(BytesIO(buffers[0]))), rgb)


def test_normal_error_at_every_material_strength_including_shared_images():
    from greenware.optimize.glb import _maps

    tile = np.random.default_rng(27).integers(124, 133, (128, 128, 3), dtype="u1")
    tile[..., 2] = 255
    data = png(tile)
    doc = {"bufferViews": [{"byteOffset": i*len(data), "byteLength": len(data)} for i in range(2)],
           "images": [{"bufferView": i, "mimeType": "image/png"} for i in range(2)],
           "textures": [{"source": i} for i in range(2)],
           "materials": [{"normalTexture": {"index": 0, "scale": 2.}},
                         {"normalTexture": {"index": 1, "scale": 8.}}]}
    buffers, facts = _maps(doc, data*2, "balanced")
    assert facts["images"][0]["normal_scales"] == [1., 2., 8.]
    output = np.asarray(Image.open(BytesIO(buffers[0])))
    for value in (1., 2., 8.):
        a, b = [(z.astype(float)-127.5)*[value, value, 1] for z in (tile, output)]
        error = np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a*b).sum(axis=-1)))
        assert error.max() <= facts["images"][0]["max_degrees"] <= 2.5
        assert np.percentile(error, 99) <= 1.65


@pytest.mark.parametrize("profile", ["exact", "balanced"])
def test_keyed_alpha_and_low_bits_survive_when_pillow_exposes_plain_rgb(profile):
    from struct import pack
    from zlib import compress, crc32

    def chunk(tag, data):
        return pack(">I", len(data)) + tag + data + pack(">I", crc32(tag+data))

    # Colour-keyed RGB has no fourth plane until decoded to RGBA.
    stripe = np.full((128, 128, 3), (30, 90, 220), dtype="u1")
    stripe[64:] = (40, 155, 21)
    buf = BytesIO()
    Image.fromarray(stripe).save(buf, "PNG", transparency=(30, 90, 220))
    colour = buf.getvalue()
    # Generate a real truecolour 16-bit PNG. The high byte alone looks flat.
    row = np.arange(3*64, dtype=">u2").tobytes()
    header = pack(">IIBBBBB", 64, 32, 16, 2, 0, 0, 0)
    deep = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", compress((b"\0" + row)*32)) + chunk(b"IEND", b""))
    for raw in (colour, deep):
        output, audit = transcode(raw, {"base"}, profile)
        assert raw == output and audit["codec"] == "png"

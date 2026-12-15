"""The GPU review uses the stored geometry and materials through each public interface."""

import base64
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from greenware.bundle.read import read_bundle
from helpers.three_ways import LAST_IMAGES, every_route, sdk


def check_pictures(result, expected=("sheet.png", "values.png")):
    assert len(result["pictures"]) == len(LAST_IMAGES) == len(expected)
    assert result["device"]["name"] and result["device"]["backend"]
    for name, path, content in zip(expected, result["pictures"], LAST_IMAGES):
        assert Path(path).name == name and content.mime_type == "image/png"
        assert Path(path).read_bytes() == base64.b64decode(content.data)
        with Image.open(path) as image:
            assert image.width >= 256 and image.height >= 256
            assert len(image.convert("RGB").getcolors(image.width * image.height)) > 25


def test_build_draws_and_inventories_three_pictures(workspace):
    result = every_route("build", program="programs/potted.gw.py")
    check_pictures(result)
    folder = Path(result["bundle"])
    inventory = json.loads((folder / "potted.files.json").read_bytes())["files"]
    for path in map(Path, result["pictures"]):
        assert inventory[path.name] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result["measures"]["bundle_generation"] == read_bundle(folder).generation


def test_custom_sheets_select_actual_views_and_keep_published_generation(workspace):
    result = sdk("build", program="programs/potted.gw.py")
    bundle = result["bundle"]
    default = sdk("sheet", bundle=bundle)
    assert {row["side"] for row in default["tiles"] if row["kind"] == "side"} == {
        "front",
        "back",
        "left",
        "right",
        "top",
        "bottom",
    }
    assert [row["level"] for row in default["tiles"] if row["kind"] == "distance"] == list(
        range(1, len(result["levels"]))
    )
    assert any(row.get("figure_m") == 1.75 for row in default["tiles"])
    r = every_route(
        "sheet",
        bundle=bundle,
        sides=["back"],
        distances=[3.0, 40.0],
        parts=["leaf"],
        values=["part"],
        device="gpu",
    )
    check_pictures(r)
    assert r["device"]["type"] != "CPU"
    assert [row["side"] for row in r["tiles"] if row["kind"] == "side"] == ["back"]
    assert [row["metres"] for row in r["tiles"] if row["kind"] == "distance"] == [3.0, 40.0]
    assert [row["value"] for row in r["tiles"] if row["kind"] == "value"] == ["part"]
    assert result["bundle_generation"] == read_bundle(bundle).generation
    assert set(result["pictures"]).isdisjoint(r["pictures"])


@pytest.mark.parametrize(
    "query",
    [
        {"sides": ["sideways"]},
        {"parts": ["missing"]},
        {"distances": [0]},
        {"values": ["absent"]},
        {"device": "imaginary"},
    ],
)
def test_bad_view_refused(workspace, query):
    bundle = sdk("build", program="programs/box.gw.py")["bundle"]
    assert sdk("sheet", bundle=bundle, **query)["error"]["code"] == "BAD_ARGUMENT"


def test_material_mask_sidedness_light_and_wind_reach_the_pixels():
    from io import BytesIO

    import numpy as np

    from greenware.view.device import DRAW_LOCK, renderer
    from greenware.view.scene import batch, floor_mesh

    y, z = 0.6, 0.0
    points = [(-0.5, y - 0.5, z), (0.5, y - 0.5, z), (0.5, y + 0.5, z), (-0.5, y + 0.5, z)]
    mesh = batch(points, [(0, 0, 1)] * 4, [0, 1, 2, 0, 2, 3], colour=(0.5, 0.31, 0.15, 1), auxiliary=False)
    mesh.vertices[:, 6:8] = [(0, 0), (1, 0), (1, 1), (0, 1)]
    centre = np.array([0.0, y, 0.0])
    with DRAW_LOCK:
        gpu = renderer("auto")

        def tile(side=(0, 0, 1), **kwargs):
            return np.array(gpu.tile([gpu.upload(mesh)], centre, 0.8, side, **kwargs)).astype(int)

        blank = tile((0, 0, -1))
        assert (blank == blank[0, 0]).all()
        matte = tile()
        assert np.all(matte[128, 128] != blank[128, 128])
        mesh.vertices[:, 15] = 1.0
        assert np.any(tile((0, 0, -1))[128, 128] != blank[0, 0])
        mesh.vertices[:, 12] = 1.0
        metal = tile()
        mesh.vertices[:, 13] = 0.04
        glossy = tile()
        assert np.abs(matte - metal).sum() > 50000 and np.abs(metal - glossy).sum() > 50000
        # A real embedded alpha texture crosses the interior, independent of its triangle edges.
        pixels = np.full((4, 4, 4), 255, dtype="u1")
        pixels[:, :2, 3] = 0
        image = BytesIO()
        Image.fromarray(pixels).save(image, "PNG")
        mesh.base_image = image.getvalue()
        mesh.vertices[:, 14] = 0.5
        masked = tile()
        assert np.array_equal(masked[128, 85], blank[0, 0])
        assert np.array_equal(masked[128, 171], glossy[128, 171])
        mesh.base_image = None
        mesh.vertices[:, 16] = [0, 1, 1, 0]
        false = tile(value=(0.0, 0.0, 1.0))
        assert false[128, 62, 2] > false[128, 62, 0] and false[128, 194, 0] > false[128, 194, 2]
        gpu_mesh = gpu.upload(mesh)
        floor = gpu.upload(floor_mesh(centre, 1.0, 0.0))
        direction = (1, 0.7, 0.9)

        def lit(shadows):
            return np.array(gpu.tile([gpu_mesh, floor], centre, 1.2, direction, shadows=shadows)).astype(int)

        assert (lit(False).mean(axis=2) - lit(True).mean(axis=2) > 12).sum() > 150
        rigid = tile(wind=(0, 1, np.pi / 2, 1))
        assert np.array_equal(rigid, tile())
        root_y = points[0][1]
        support = batch(
            [(-0.2, root_y - 0.12, z), (0.2, root_y - 0.12, z),
             (0.2, root_y, z), (-0.2, root_y, z)],
            [(0, 0, 1)] * 4, [0, 1, 2, 0, 2, 3], colour=(0.2, 0.3, 0.4, 1),
        )
        mesh.vertices[:, 23] = 1.0
        mesh.vertices[:, 25] = root_y
        models = [gpu.upload(support), gpu.upload(mesh)]

        def silhouette(time):
            frame = np.asarray(gpu.tile(models, centre, 0.8, (0, 0, 1), wind=(0, 1, time, 1)))
            return np.any(frame != blank[0, 0], axis=2)

        rest, bent = silhouette(0.0), silhouette(np.pi / 2)
        # The fixed support meets the panel at row 208. Row 49 is just inside its free end.
        assert rest[209:225].any(axis=1).all()
        assert np.array_equal(rest[209:225], bent[209:225])
        for picture in (rest, bent):
            assert picture[207:210, 128].all()

        def movement(row):
            return abs(np.flatnonzero(bent[row]).mean() - np.flatnonzero(rest[row]).mean())

        assert movement(207) <= 0.5
        assert movement(49) > 10


def test_hardware_request_refuses_an_only_cpu_host(monkeypatch):
    from types import SimpleNamespace
    from greenware import GreenwareError
    from greenware.view import device

    monkeypatch.setattr(device, "_renderers", {})
    cpu = SimpleNamespace(info={"adapter_type": "CPU"})
    monkeypatch.setattr(device.wgpu.gpu, "enumerate_adapters_sync", lambda: [cpu])
    with pytest.raises(GreenwareError, match="DEVICE_UNAVAILABLE"):
        device.renderer("gpu")


def test_failed_render_leaves_program_bundle_and_revision_intact(workspace, monkeypatch):
    from greenware import GreenwareError, build, edit, init
    from greenware.view import sheets

    init(".")
    path = Path("programs/box.gw.py")
    before = path.read_bytes()
    built = build(str(path))

    def fail(*args, **kwargs):
        raise GreenwareError("DEVICE_UNAVAILABLE", "injected device loss", "retry")

    monkeypatch.setattr(sheets, "draw", fail)
    with pytest.raises(GreenwareError, match="DEVICE_UNAVAILABLE"):
        edit(str(path), built.source, [{"old": '"width": 0.4', "new": '"width": 0.6'}])
    assert path.read_bytes() == before and read_bundle(built.bundle).generation == built.bundle_generation
    assert all(Path(p).read_bytes() == b for p, b in zip(built.pictures, built._image_bytes))


def test_unowned_picture_at_build_destination_survives(workspace):
    from greenware import GreenwareError, build

    root = Path("out/box")
    root.mkdir(parents=True)
    image = root / "sheet.png"
    Image.new("RGB", (2, 2), "red").save(image)
    old = image.read_bytes()
    with pytest.raises(GreenwareError, match="BUNDLE_FILE_CONFLICT"):
        build("programs/box.gw.py")
    assert image.read_bytes() == old


def test_embedded_material_images_reach_gpu_and_shadow_pass(workspace):
    from io import BytesIO
    import struct

    import numpy as np

    from greenware.bundle.read import Bundle, decode_level, parse_glb
    from greenware.ops.build import build_bundle
    from greenware.view.device import DRAW_LOCK, renderer
    from greenware.view.scene import bounds, floor_mesh, level_mesh, wind_roots

    _, _, built = build_bundle("programs/box.gw.py")
    doc, binary = parse_glb(built["files"]["box.glb"])

    def embedded_image(colour):
        encoded = BytesIO()
        Image.new("RGBA", (2, 2), colour).save(encoded, "PNG")
        raw = encoded.getvalue()
        return raw, raw + bytes((-len(raw)) % 4)

    def textured(alpha):
        base, base_padded = embedded_image((255, 180, 60, alpha))
        mr, mr_padded = embedded_image((255, 70, 140, 255))
        body = binary + base_padded + mr_padded
        views = doc["bufferViews"].copy()
        offsets = (len(binary), len(binary) + len(base_padded))
        page = dict(
            doc,
            buffers=[{"byteLength": len(body)}],
            bufferViews=views,
            images=[],
            textures=[{"source": 0}, {"source": 1}],
        )
        for offset, png in zip(offsets, (base, mr)):
            page["images"].append({"mimeType": "image/png", "bufferView": len(views)})
            views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(png)})
        page["materials"] = [
            {
                "name": "wood",
                "alphaMode": "MASK",
                "alphaCutoff": 0.5,
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                },
            }
        ]
        raw = json.dumps(page).encode()
        raw += b" " * (-len(raw) % 4)
        glb = (
            struct.pack("<III", 0x46546C67, 2, 28 + len(raw) + len(body))
            + struct.pack("<II", len(raw), 0x4E4F534A)
            + raw
            + struct.pack("<II", len(body), 0x004E4942)
            + body
        )
        scene = Bundle(Path("."), built["sidecar"], [decode_level(glb)], "control")
        (mesh,) = level_mesh(scene, 0, None, wind_roots(scene))
        assert mesh.base_image == base and mesh.mr_image == mr
        return mesh

    with DRAW_LOCK:
        gpu = renderer("auto")
        visible, absent = textured(255), textured(0)
        lo, hi = bounds([visible])
        mid = (lo + hi) / 2
        floor = gpu.upload(floor_mesh(mid, 0.4, -0.002))

        def draw(objects):
            return np.asarray(gpu.tile(objects, mid, 0.38, (1.0, 0.74, 1.0)))

        empty = draw([floor])
        assert np.array_equal(draw([gpu.upload(absent), floor]), empty)
        assert np.any(draw([gpu.upload(visible), floor]) != empty, axis=2).sum() > 5000


def test_all_six_packed_values_reach_the_right_false_colour_tiles(workspace):
    from io import BytesIO

    import numpy as np
    from greenware import build, sheet

    src = (workspace / "programs" / "tagged.gw.py").read_text(encoding="utf-8")
    src = src.replace('Asset("tagged")', 'Asset("tagged_wind")').replace(
        "    return asset", '    asset.behaviour("wind")\n    return asset'
    )
    (workspace / "programs" / "tagged_wind.gw.py").write_text(src, encoding="utf-8")
    made = build("programs/tagged_wind.gw.py")
    viewed = sheet(made.bundle)
    assert made._image_bytes == viewed._image_bytes
    colours = [row for row in viewed.tiles if row["kind"] == "value"]
    assert {row["value"] for row in colours} == {"phase", "kind", "part", "dry", "gloss", "mass"}
    with Image.open(BytesIO(viewed._image_bytes[1])) as image:
        tiles = []
        for i, _ in enumerate(colours):
            x, y = 6 + (i % 3) * 262, 34 + (i // 3) * 288
            tiles.append(np.array(image.crop((x, y, x + 256, y + 256))))
    unique = {hashlib.sha256(tile.tobytes()).digest() for tile in tiles}
    assert len(unique) >= 5


def test_root_on_rigid_support_and_child_contact_through_full_wind_cycle():
    """Read the exact feature's GPU silhouette at two joints, through all four phases."""
    import numpy as np
    from greenware.view.device import DRAW_LOCK, renderer
    from greenware.view.scene import batch

    def strip(bottom, top, width, grows, value):
        stations = np.linspace(bottom, top, 17)
        pos = [(x, y, 0.0) for y in stations for x in (-width / 2, width / 2)]
        tris = [(i, i + 1, i + 3, i, i + 3, i + 2) for i in range(0, len(pos) - 2, 2)]
        m = batch(pos, [(0, 0, 1)] * len(pos), tris, colour=(1.0, 1.0, 1.0, 1.0), auxiliary=False)
        m.vertices[:, 16] = value
        m.vertices[:, 22:24] = (0.125, grows)
        m.vertices[:, 25] = 0.3
        return m

    with DRAW_LOCK:
        gpu = renderer("auto")
        meshes = [
            gpu.upload(m)
            for m in (
                strip(0, 0.3, 0.3, False, 0.0),
                strip(0.3, 0.8, 0.08, True, 0.5),
                strip(0.8, 1.2, 0.08, True, 1.0),
            )
        ]
        centre = np.array([0.0, 0.6, 0.0])

        def draw(t):
            pic = np.asarray(gpu.tile(meshes, centre, 0.75, (0, 0, 1), value=(0, 0, 1), wind=(0, 1.2, t, 1.0)))
            return np.any(pic != pic[0, 0], axis=2)

        # The orthographic camera spans 1.5 m. Use real occupancy; gloss can change over fixed geometry.
        def row(y):
            return int((0.5 - (y - centre[1]) / 1.5) * 256)

        def centre_x(mask, y):
            return np.flatnonzero(mask[row(y)]).mean()

        rest = draw(-np.pi / 4)
        tips = []
        for t in np.arange(4) * np.pi / 2:
            occupied = draw(t)
            assert np.array_equal(occupied[row(0.27) : row(0.03)], rest[row(0.27) : row(0.03)])
            assert abs(centre_x(occupied, 0.305) - centre_x(rest, 0.305)) <= 0.5
            assert abs(centre_x(occupied, 0.79) - centre_x(occupied, 0.81)) <= 1.0
            assert occupied[row(1.18) : row(0.03)].any(axis=1).all()
            tips.append(centre_x(occupied, 1.17))
        assert max(tips) - min(tips) > 10


def test_wind_only_by_numeric_part_returns_one_strip_through_each_interface(workspace):
    bundle = sdk("build", program="programs/potted.gw.py")["bundle"]
    result = every_route("sheet", bundle=bundle, parts=[1], wind=True)
    assert len(result["pictures"]) == len(LAST_IMAGES) == 1
    assert Path(result["pictures"][0]).name == "wind.png"
    assert base64.b64decode(LAST_IMAGES[0].data) == Path(result["pictures"][0]).read_bytes()
    assert [tile["turns"] for tile in result["tiles"]] == [0.0, 0.25, 0.5, 0.75]


def test_default_device_asks_for_a_single_preferred_adapter(monkeypatch):
    from types import SimpleNamespace
    from greenware.view import device

    preferred = SimpleNamespace(info={"adapter_type": "DiscreteGPU"})
    calls = []

    def request(**kwargs):
        calls.append(kwargs)
        return preferred

    monkeypatch.setattr(device, "_renderers", {})
    monkeypatch.setattr(device.wgpu.gpu, "request_adapter_sync", request)
    monkeypatch.setattr(
        device.wgpu.gpu, "enumerate_adapters_sync", lambda: pytest.fail("opened unrelated backends")
    )
    monkeypatch.setattr(device, "Renderer", lambda adapter: SimpleNamespace(info=adapter.info))
    device.renderer("auto")
    device.renderer("auto")
    assert calls == [{"power_preference": "high-performance", "force_fallback_adapter": False}]


def test_close_side_fits_visible_extent_of_a_tall_asset(workspace):
    import numpy as np
    from greenware import build, sheet

    path = Path("programs/tower.gw.py")
    path.write_text(
        "from greenware import Asset, box\n"
        "def build(p):\n"
        "    a=Asset('tower')\n    a.part(box(.6,.6,1000),group='mast',material='wood')\n"
        "    return a\n",
        encoding="utf-8",
    )
    result = sheet(build(str(path)).bundle, sides=["top"])
    with Image.open(result.pictures[0]) as image:
        tile = np.array(image.crop((6, 34, 262, 290)))
    # The warm wood cap occupies most of an inspection tile even with a kilometre of depth.
    assert (tile[:, :, 0].astype(float) > tile[:, :, 2] + 12.0).sum() > 30000
    assert 0.6 <= result.tiles[0]["width_m"] <= 0.8


def test_hanging_blade_moves_below_its_attachment(workspace):
    import numpy as np
    from greenware.bundle.read import Bundle, decode_level
    from greenware.ops.build import build_bundle
    from greenware.view.device import DRAW_LOCK, renderer
    from greenware.view.scene import level_mesh, wind_roots

    path = Path("programs/hanging.gw.py")
    path.write_text(
        "from greenware import Asset, box, ribbon\n"
        "def build(p):\n"
        "    a = Asset('hanging')\n"
        "    rail = a.part(box(.4,.1,.1), at=(0,0,1.05), group='rail', material='wood')\n"
        "    a.part(ribbon(1,.12), on=rail, at=(0,0,-.05), turn=(180,0,0), group='blade', material='leaf')\n"
        "    a.behaviour('wind')\n"
        "    return a\n",
        encoding="utf-8",
    )
    _, _, built = build_bundle(str(path))
    bundle = Bundle(path.parent, built["sidecar"], [decode_level(built["files"]["hanging.glb"])], "control")
    roots = wind_roots(bundle)
    # The blade's foot meets the underside of the rail one metre above its tip.
    assert np.isnan(roots[0]) and roots[1] == pytest.approx(1.0)
    with DRAW_LOCK:
        gpu = renderer("auto")
        (blade,) = level_mesh(bundle, 0, [1], roots)
        models = [gpu.upload(blade)]
        centre = np.array([0.0, 0.5, 0.0])
        ends = []
        for quarter in range(4):
            picture = np.asarray(gpu.tile(models, centre, 0.65, (0, 0, 1), value=(0, 0, 1),
                                          wind=(0, 1, quarter * np.pi / 2, 1)))
            occupied = np.any(picture != picture[0, 0], axis=2)
            # Row 31 is just below the attachment. Row 212 is near the free tip.
            ends.append([np.flatnonzero(occupied[row]).mean() for row in (31, 212)])
        root_motion, tip_motion = np.ptp(ends, axis=0)
        assert root_motion <= 0.5 and tip_motion > 12

"""Compare delivered GLBs with Greenware's trilinear sampler, using the drawing queue."""
from pathlib import Path
from tempfile import mkdtemp

import numpy as np
from PIL import Image, ImageDraw

from greenware.bundle.read import read_bundle
from greenware.bundle.write import write_bundle
from greenware.ops.build import build_bundle
from greenware.view.pictures import draw_views

PROGRAM = """
import numpy as np
from greenware import Asset, mesh
from greenware.geom import StripPatch, pack_strips

PARAMS = {"packed": False, "relief": True}


def build(p):
    asset = Asset("panels")
    # Two adjacent two-metre squares. Quarter-period columns force internal cuts.
    u = np.arange(17) / 4
    points = np.array([(x, z) for x in u for z in (0., 4.)])
    uv = points * (1, -1) + (-1.125, .375)
    indices = [[i, i+2, i+3] for i in range(0, 32, 2)] + [[i, i+3, i+1] for i in range(0, 32, 2)]
    normals = np.tile((0., -1., 0.), (len(uv), 1))
    patches, colours, relief = {}, {}, {}
    y, x = np.indices((64, 64))
    for name, start, colour, axis in (("copper", -2.125, [224, 110, 62], x),
                                      ("jade", .125, [48, 186, 168], y)):
        xyz = np.column_stack((points[:, 0]/2 + start, np.zeros(len(uv)), points[:, 1]/2))
        patches[name] = StripPatch(name, uv, indices, xyz, normals)
        stripe = ((x//16 + y//16) % 2)[..., None]
        colours[name] = (colour * (1. - .36*stripe)).astype("uint8")
        slope = .72 * np.sin((axis + .5) * (2*np.pi / 64))
        flat = np.zeros_like(slope)
        tilt = (slope, flat) if name == "copper" else (flat, slope)
        n = np.stack((*tilt, np.sqrt(1.-slope*slope)), axis=-1)
        relief[name] = np.rint((n+1.)*127.5).astype("uint8")

    def material(key, base, normal):
        asset.material(key, base_map=base, normal_map=normal if p.relief else None,
                       base_color="#ffffff", metallic=0., roughness=.55)

    if p.packed:
        plan = pack_strips(patches, {key: (64, 64) for key in patches}, padding=16, alignment=32)
        if plan.safe_mip < 4:
            raise ValueError("gutter too narrow")
        material("shared", plan.paint(colours), plan.paint(relief))
    for name, patch in patches.items():
        if p.packed:
            out = plan.patches[name]
            rows = out.source_vertices
            if len(rows) <= len(uv):
                raise ValueError("fixture no longer exercises seam copies")
            panel = mesh(patch.positions[rows], out.indices, normals=normals[rows], uv0=out.uv0)
        else:
            material(name, colours[name], relief[name])
            panel = mesh(patch.positions, indices, normals=normals, uv0=uv)
        asset.part(panel, group=name, material="shared" if p.packed else name)
    return asset
"""

# 160 px focal length. Each tile covers 0.5 m. The middle distance blends mips 2 and 3.
SIZES = (128, 48, 32)
VIEWS = [dict(eye=[0, 1, 320 / width], target=[0, 1, 0], up=[0, 1, 0],
              fov_deg=53.13010235415598, size=[320, 160], ground=False) for width in SIZES]


def render(folder, name, *, packed=False, relief=True):
    _, _, data = build_bundle(str(folder / "panels.gw.py"), dict(packed=packed, relief=relief), PROGRAM)
    path = folder / name / "panels"
    write_bundle(data, path)
    bundle = read_bundle(path)
    draws = bundle.levels[0][1]
    if len(draws) != (1 if packed else 2) or sum(len(d.indices) for d in draws) != 64:
        raise AssertionError(f"{name}: unexpected batch or face count")
    if any(not d.base_image or (relief and (not d.normal_image or d.tangents is None))
           or (not relief and d.normal_image) for d in draws):
        raise AssertionError(f"{name}: missing channel or ineffective control")
    views = draw_views(bundle, views=VIEWS)["views"]
    print(name, len(draws), views[0]["device"])
    return [Image.frombytes("RGB", tuple(v["size"]), v["rgb"]) for v in views]


def main():
    root = Path("out/atlas-distance")
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(dir=root))
    print(folder.resolve(), flush=True)
    columns = {"Separate": render(folder, "original"),
               "Packed": render(folder, "packed", packed=True),
               "Without normals": render(folder, "control", relief=False)}
    sheet = Image.new("RGB", (960, 3*184), "#162027")
    label = ImageDraw.Draw(sheet)
    for col, (name, images) in enumerate(columns.items()):
        for row, (width, img) in enumerate(zip(SIZES, images, strict=True)):
            label.text((320*col+8, 184*row+5), f"{name}    {320/width:.2f} m    {width} px")
            sheet.paste(img, (320*col, 184*row+24))
    sheet.save(folder / "comparison.png")

    for row, width in enumerate(SIZES):
        # Include all four edges and every interior seam. Exclude empty background.
        for side in (-1, 1):
            x = 160 + side*width*9//16 - width//2
            y = 80 - width//2
            original, packed, flat = [np.asarray(c[row], dtype=np.int16)[y:y+width, x:x+width]
                                      for c in columns.values()]
            delta = np.abs(original - packed)
            signal = np.abs(original - flat).mean()
            print(width, side, "mean", delta.mean(), "peak", delta.max(), "normal signal", signal)
            if delta.mean() > .5 or delta.max() > 5 or signal < 2:
                raise AssertionError("visible mismatch or ineffective normal-map control")


if __name__ == "__main__":
    main()

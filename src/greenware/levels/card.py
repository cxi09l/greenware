"""Bake the full tree in two perpendicular views. The colour atlas is the only generated texture."""
from __future__ import annotations

import hashlib
from io import BytesIO

import numpy as np

from greenware.draw.merge import Level, Primitive
from greenware.draw.mesh import Mesh
from greenware.errors import GreenwareError

GUTTER = 4
SWITCH_PIXELS = 32.0


def _layers(record, full, binary):
    from PIL import Image
    from greenware.bundle.glb import material_definition
    from greenware.bundle.write import sheet_materials

    two_sided = sheet_materials(record)
    for primitive in full.primitives:
        mesh = primitive.mesh
        mat = (record.materials or {}).get(primitive.material)
        tex = None
        if mat and mat.base_map is not None:
            raw = binary.read_bytes(mat.base_map.model_dump())
            with Image.open(BytesIO(raw)) as im:
                tex = np.asarray(im.convert("RGBA"), dtype=float) / 255
            rgb = tex[:, :, :3]
            rgb[:] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
        spec = material_definition(primitive.material, primitive.material in two_sided, mat,
                                   base_tex=0 if tex is not None else None)
        factor = np.asarray(spec["pbrMetallicRoughness"]["baseColorFactor"])
        colors = np.broadcast_to(factor, (len(mesh.positions), 4)).copy()
        if mesh.colors is not None:
            colors[:, :mesh.colors.shape[1]] *= mesh.colors
        mode = spec.get("alphaMode")
        cutoff = .5 if mode == "BLEND" else spec.get("alphaCutoff", .5) if mode == "MASK" else -1.
        yield mesh, colors, tex, cutoff, spec.get("doubleSided", False)


def _view(layers, low, high, axis, size):
    """Opaque depth test after the base-colour cutout. Work on the same float32 positions as the GLB."""
    depth = np.full((size, size), -np.inf)
    picture = np.zeros((size, size, 4), dtype=np.uint8)
    for mesh, colors, tex, cutoff, both in layers:
        vertices = mesh.positions.astype(np.float32).astype(float)
        points = (vertices - low) / (high - low)
        xy = np.column_stack((points[:, axis], 1. - points[:, 2])) * size
        z = (-1 if axis == 0 else 1) * vertices[:, 1 - axis]
        triangles = mesh.indices
        projected = xy[triangles]
        starts = np.floor(projected.min(axis=1)).astype(int).clip(0, size)
        ends = np.ceil(projected.max(axis=1)).astype(int).clip(0, size)
        for tri, (a, b, c), (x0, y0), (x1, y1) in zip(triangles, projected, starts, ends):
            dx, dy = b - a
            ex, ey = c - a
            area = dx * ey - dy * ex
            if (area >= 0 and not both) or abs(area) < 1.e-12 or x0 >= x1 or y0 >= y1:
                continue
            x = np.arange(x0, x1)[None, :] + .5 - a[0]
            y = np.arange(y0, y1)[:, None] + .5 - a[1]
            u, v = (ey * x - ex * y) / area, (dx * y - dy * x) / area
            iy, ix = np.nonzero((u >= 0) & (v >= 0) & (u + v <= 1))
            if not len(ix):
                continue
            u, v = u[iy, ix], v[iy, ix]
            w = np.column_stack((1. - u - v, u, v))
            zz = w @ z[tri]
            rows, cols = iy + y0, ix + x0
            nearer = zz > depth[rows, cols]
            if not nearer.any():
                continue
            rgba = w @ colors[tri]
            if tex is not None:
                h, width, _ = tex.shape
                s, t = (w @ mesh.uv0[tri]).T
                rgba *= tex[np.floor(t * h).astype(int) % h, np.floor(s * width).astype(int) % width]
            visible = nearer & (rgba[:, 3] >= cutoff)
            rgb = rgba[visible, :3].clip(0, 1)
            srgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * rgb ** (1. / 2.4) - .055)
            hit = rows[visible], cols[visible]
            depth[hit] = zz[visible]
            picture[hit + (slice(3),)] = np.rint(srgb * 255).astype(np.uint8)
            picture[hit + (3,)] = 255
    if not picture[..., 3].any():
        raise GreenwareError("BAD_RECORD", "one card view has no visible texels",
                             "use a larger card(pixels=...) or keep the last mesh level")
    # Dilate colour, never alpha. This keeps dark outlines out of bilinear samples near a cut edge.
    image = np.pad(picture, ((GUTTER, GUTTER), (GUTTER, GUTTER), (0, 0)))
    filled = image[..., 3] != 0
    for _ in range(GUTTER):
        seen = filled.copy()
        for dim in (0, 1):
            for step in (-1, 1):
                mask = ~filled & np.roll(seen, step, axis=dim)
                image[mask, :3] = np.roll(image[..., :3], step, axis=dim)[mask]
                filled |= mask
    return image


def crossed(record, full, binary, index):
    from PIL import Image

    layers = list(_layers(record, full, binary))
    points = np.concatenate([layer[0].positions for layer in layers]).astype(np.float32).astype(float)
    low, high = points.min(axis=0), points.max(axis=0)
    if np.any(high <= low):
        raise GreenwareError("BAD_RECORD", "a pair of crossed cards needs visible width, depth and height",
                             "keep a flat asset as a single plane or remove last=card()")
    size = record.levels.card
    rgba = np.concatenate([_view(layers, low, high, axis, size) for axis in (0, 1)], axis=1)
    sink = BytesIO()
    Image.fromarray(rgba).save(sink, format="PNG")
    png = sink.getvalue()
    name = "canopy_" + hashlib.sha256(png).hexdigest()[:16]
    if name in (record.materials or {}) or any(name in (p.group, p.material) for p in record.parts):
        raise GreenwareError("BAD_RECORD", f"{name} is the generated card's role", "rename the conflicting group or material")
    xyz, uv, normals, faces = [], [], [], []
    for axis, normal in enumerate(((0., -1., 0.), (1., 0., 0.))):
        offset = axis * 4
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            p = (low + high) * .5
            p[axis], p[2] = (low, high)[u][axis], (low, high)[v][2]
            xyz.append(p)
            uv.append(((axis * (size + 2 * GUTTER) + GUTTER + size * u) / rgba.shape[1],
                       (GUTTER + size * (1 - v)) / rgba.shape[0]))
            normals.append(normal)
        faces.extend(((offset, offset + 1, offset + 2), (offset, offset + 2, offset + 3)))
    anchor = min(full.sizes)
    mesh = Mesh(np.asarray(xyz), np.asarray(normals), np.asarray(uv), np.asarray(faces, dtype=np.uint32),
                {"part": np.full(8, anchor, dtype=float)})
    return Level(index, [Primitive(name, mesh)], card=png)


def _rectangles(mask):
    """Vertical coalescing of horizontal opaque runs. A leaf's holes stay holes."""
    opened = {}
    for y, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        now = {}
        for run in zip(edges[::2], edges[1::2]):
            now[run] = opened.pop(run, y)
        for (x0, x1), start in opened.items():
            yield x0, x1, start, y
        opened = now
    for (x0, x1), start in opened.items():
        yield x0, x1, start, len(mask)


def cover_faces(bundle, index):
    """The union of actual opaque texel footprints on both planes, for silhouette and strip area only."""
    from PIL import Image
    from greenware.bundle.frame import from_gltf
    from greenware.bundle.storage import bad_bundle

    info = bundle.sidecar["levels"][index]["card"]
    doc, primitives = bundle.levels[index]
    size = info["pixels"]
    if (type(size) is not int or not 32 <= size <= 1024 or len(primitives) != 1
            or primitives[0].material != info["material"] or not primitives[0].base_image):
        raise bad_bundle("the tree card needs a matching cutout and two mesh planes")
    primitive = primitives[0]
    with Image.open(BytesIO(primitive.base_image)) as im:
        if im.size != (2 * (size + 2 * GUTTER), size + 2 * GUTTER):
            raise bad_bundle("the tree card image size differs from its recorded size")
        panels = np.hsplit(np.asarray(im.convert("RGBA"))[..., 3] >= 128, 2)
    points = from_gltf(primitive.positions.astype(float))
    all_faces = []
    for side, mask in enumerate(panels):
        cut = mask[GUTTER:-GUTTER, GUTTER:-GUTTER]
        rects = np.asarray(list(_rectangles(cut)), dtype=float)
        if not len(rects) or points.shape != (8, 3):
            raise bad_bundle("a tree card has no visible area or is missing vertices")
        x0, x1, y0, y1 = (rects / size).T
        u = np.column_stack((x0, x1, x1, x0))
        v = np.column_stack((y0, y0, y1, y1))
        a, b, _, d = points[4 * side:4 * side + 4]
        p = a + (b - a) * u[..., None] + (d - a) * (1 - v[..., None])
        all_faces.extend((p[:, [0, 1, 2]], p[:, [0, 2, 3]]))
    return np.concatenate(all_faces)

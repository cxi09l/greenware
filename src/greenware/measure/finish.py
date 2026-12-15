"""Check the actual delivered texture coordinates, colours and surface finishes."""
from __future__ import annotations

from io import BytesIO

import numpy as np

from greenware.bundle.storage import bad_bundle
from greenware.measure.uvs import DEGENERATE_M2, _dimensions
from greenware.record.limits import LIMITS


def densities(record, bundle, level, surfaces):
    """Texels per metre are the square root of the texel-area / surface-area ratio, triangle by triangle."""
    rows = []
    for i, images in sorted(_dimensions(bundle, level).items()):
        part = record.parts[i]
        surface = surfaces.get(i)
        if surface is None:
            continue
        a, b, c = surface.faces.astype(float, copy=False).transpose(1, 0, 2)
        area2 = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        u, v, w = surface.uv.astype(float, copy=False).transpose(1, 0, 2)
        x, y = v - u, w - u
        uv2 = np.abs(x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0])
        valid = area2 > 2 * DEGENERATE_M2
        ratio = uv2[valid] / area2[valid]
        if not np.isfinite(ratio).all():
            raise bad_bundle(f"non-finite texture coordinates or positions on part {i}")
        for name, (width, height) in images.items():
            if part.region is not None and record.materials[part.material].atlas.size != [width, height]:
                raise bad_bundle(f"part {i} uses {name} with different dimensions from its atlas")
            d = np.sqrt(ratio * width * height)
            row = dict(level=level, part=i, group=part.group, material=part.material, map=name, size=[width, height],
                       lowest=float(d.min()) if d.size else None, highest=float(d.max()) if d.size else None)
            if part.region is not None:
                row["region"] = part.region
            rows.append(row)
    return rows


def _image(raw):
    if not raw:
        return None
    from PIL import Image

    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format != "PNG" or max(im.size) > LIMITS["texture_dim"]:
                raise ValueError
            return np.asarray(im.convert("RGBA"))
    except (OSError, ValueError, Image.DecompressionBombError):
        raise bad_bundle("a material image cannot be read as a bounded PNG") from None


def _srgb(linear):
    return np.where(linear <= .0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - .055)


def _keys(values):
    """At the precision of an embedded image, keep the colour and finish of each slot together."""
    encoded = np.rint(np.clip(values, 0., 1.) * 255.).astype(np.uint64)
    key = encoded[..., 0]
    for i in range(1, 6):
        key = (key << 8) | encoded[..., i]
    return key


def _pairs(base, mr, axis):
    """All texel pairs with positive overlap, even at e.g. a two-to-three size ratio.

    Express both grids' boundaries as integers in units of 1/(a*b). The left endpoint
    of each nonempty half-open interval belongs to the same two texels as its interior.
    """
    a = base.shape[axis] if base is not None else 1
    b = mr.shape[axis] if mr is not None else 1
    start = np.union1d(np.arange(a) * b, np.arange(b) * a)
    return start // b, start // a


def _miss(name, desc, base, mr, slots):
    pbr = desc["pbrMetallicRoughness"]
    factor = np.array([*pbr["baseColorFactor"], pbr["roughnessFactor"], pbr["metallicFactor"]])
    mode = desc.get("alphaMode", "OPAQUE")
    allowed = slots.copy()
    if mode == "OPAQUE":
        allowed[:, 3] = 1.
        factor[3] = 1.
    # Keep untextured channels at their declared precision.
    if mr is None:
        allowed = allowed[np.isclose(allowed[:, 4:], factor[4:], rtol=0, atol=1.e-6).all(axis=1)]
    if base is None:
        allowed = allowed[np.isclose(allowed[:, :4], factor[:4], rtol=0, atol=1.e-6).all(axis=1)]
    allowed[:, :3] = _srgb(allowed[:, :3])
    keys = _keys(allowed)
    u, s = _pairs(base, mr, 1)
    v, t = _pairs(base, mr, 0)
    width, height = len(u), len(v)
    for top in range(0, height, 32):
        stop = min(top + 32, height)
        actual = np.broadcast_to(factor, (stop - top, width, 6)).copy()
        if base is not None:
            rgba = base[v[top:stop, None], u] / 255.
            rgb = rgba[..., :3]
            actual[..., :3] *= np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
            if mode != "OPAQUE":
                actual[..., 3] *= rgba[..., 3]
        actual[..., :3] = _srgb(actual[..., :3])
        if mr is not None:
            actual[..., 4:] *= mr[t[top:stop, None], s, 1:3] / 255.
        bad = ~np.isin(_keys(actual), keys)
        if mode == "MASK":
            bad &= actual[..., 3] >= desc.get("alphaCutoff", .5)
        elif mode == "BLEND":
            bad &= actual[..., 3] > 0
        if bad.any():
            y, x = np.unravel_index(bad.argmax(), bad.shape)
            rgba = actual[y, x]
            colour = "#" + "".join(f"{round(ch * 255):02X}" for ch in rgba[:4])
            where = f" pixel ({u[x]}, {v[top+y]})" if base is not None else ""
            if mr is not None and (base is None or base.shape != mr.shape):
                where += f" mr_map pixel ({s[x]}, {t[top+y]})"
            return (f"{name}{where} is outside the palette ({colour}, roughness {rgba[4]:.5g}, "
                    f"metallic {rgba[5]:.5g}). Use the colour and finish of one palette slot.")
    return None


def palette_misses(record, bundle):
    """One actionable witness per material or tile. Check each delivered material, even a far-only one."""
    slots = np.array([[*v.color, v.roughness, v.metallic] for v in record.palette.values()])
    seen = set()
    for doc, prims in bundle.levels:
        entries = {m["name"]: m for m in doc["materials"]}
        for prim in prims:
            desc = entries[prim.material]
            role = desc.get("extras", {}).get("greenware_role", prim.material)
            signature = (role, str(desc["pbrMetallicRoughness"]), prim.base_image, prim.mr_image,
                         prim.normal_image, prim.occlusion_image)
            if signature in seen:
                continue
            seen.add(signature)
            mat = (record.materials or {}).get(role)
            base, mr = _image(prim.base_image), _image(prim.mr_image)
            if mat and mat.atlas:
                if base is None or any([img.shape[1], img.shape[0]] != mat.atlas.size
                                       for img in (base, mr, _image(prim.normal_image), _image(prim.occlusion_image))
                                       if img is not None):
                    raise bad_bundle(f"atlas {role} has a missing or differently sized image")
                for key, (x, y, w, h) in mat.atlas.regions.items():
                    tile = mr[y:y+h, x:x+w] if mr is not None else None
                    issue = _miss(f"{role}.{key}", desc, base[y:y+h, x:x+w], tile, slots)
                    if issue:
                        yield issue
            else:
                issue = _miss(role, desc, base, mr, slots)
                if issue:
                    yield issue


def check_finish(record, bundle, rows, checked, notes):
    spec = record.targets or {}

    def add(name, passed, message, **fields):
        checked.append(dict(name=name, passed=passed, message=message, warning=name in spec.get("warn", []), **fields))

    if record.palette:
        misses = list(palette_misses(record, bundle))
        if "palette" in spec:
            if not misses:
                add("palette", True, "All materials and visible texture colours match the palette.")
            for issue in misses:
                add("palette", False, issue)
        else:
            notes.extend(misses)
    if "texels_per_metre" in spec:
        low, high = spec["texels_per_metre"]
        if not rows:
            add("texels_per_metre", False, "No part carries a texture map. Give a material a base_map, mr_map, normal_map or occlusion_map.")
        for r in rows:
            a, b = r["lowest"], r["highest"]
            passed = a is not None and a >= low * (1. - 1.e-6) and b <= high * (1. + 1.e-6)
            got = f"{a:.6g} to {b:.6g}" if a is not None else "no measurable area"
            message = (f"Level {r['level']} part {r['part']} ({r['group']}) {r['material']}.{r['map']} gives "
                       f"{got} texels per metre, target {low:g} to {high:g}.")
            if not passed:
                message += (' Resize the map or unwrap at the intended density. '
                            'Use mesh_uvs="unwrap" to replace coordinates on mesh parts.')
            add("texels_per_metre", bool(passed), message, **r, limit=[low, high])

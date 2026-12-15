"""What unwrap() gave, measured from the UVs the bundle stores: no xatlas is needed to read them (a proposal)."""
from __future__ import annotations

import struct

import numpy as np

RASTER = 1024  # overlaps are looked for at the image's size, or this many texels a side when the image is larger
DEGENERATE_M2 = 1e-10  # triangles smaller than this are left out of the density
GROUPS_SHOWN = 12  # the summary names at most this many groups of each image; the full measure names all


def _names(groups):
    more = len(groups) - GROUPS_SHOWN
    return ", ".join(groups[:GROUPS_SHOWN]) + (f" and {more} more" if more > 0 else "")


def _footprints(surface, size):
    """Connected pieces of this part in image space. Include the area between corners on a bend."""
    import shapely

    chart = charts(surface.faces, surface.uv)
    polygons = shapely.polygons(np.asarray(surface.uv, dtype=np.float64) * size)
    for name in np.unique(chart):
        region = shapely.union_all(polygons[chart == name])
        if region.area > 0:
            yield region


def _past_padding(zero, far, size):
    """Count texel centres beyond a full-detail chart's padding, once per affected texel."""
    import shapely

    from greenware.draw.unwrap import PADDING

    if np.array_equal(zero.uv, far.uv):
        return 0
    base = list(_footprints(zero, size))
    if not base:
        return 0
    tree = shapely.STRtree(base)
    missed = []
    for piece in _footprints(far, size):
        # The same part can have other islands close by. Only its corresponding chart can cover it.
        source = base[tree.nearest(piece.representative_point())]
        if not source.covers(piece):
            missed.append(piece.difference(source.buffer(PADDING)))
    count = 0
    for region in shapely.get_parts(shapely.union_all(missed)):
        if region.is_empty or not region.area:
            continue
        x1, y1, x2, y2 = region.bounds
        x = np.arange(max(0, int(x1)), min(size, int(x2) + 1)) + .5
        shapely.prepare(region)
        for start in range(max(0, int(y1)), min(size, int(y2) + 1), 128):
            y = np.arange(start, min(size, int(y2) + 1, start + 128)) + .5
            count += int(shapely.contains_xy(region, x, y[:, None]).sum())
    return count


def _rows(surfaces, ids):
    faces = [surfaces[i].faces for i in ids if i in surfaces]
    uv = [surfaces[i].uv for i in ids if i in surfaces]
    if not faces:
        return np.zeros((0, 3, 3)), np.zeros((0, 3, 2))
    return np.concatenate(faces).astype(np.float64), np.concatenate(uv).astype(np.float64)


def triangle_measures(faces: np.ndarray, uv: np.ndarray, size: int | tuple[int, int]):
    """Each triangle's 3D area (m2), texels a metre, and stretch: how much longer a texel is one way than the other
    (1 is square). Degenerate triangles give NaN."""
    e1, e2 = faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]
    area = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    f1, f2 = (uv[:, 1] - uv[:, 0]) * size, (uv[:, 2] - uv[:, 0]) * size
    # The triangle in its own plane, as 2D: x along e1.
    x = e1 / np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-300)
    a = np.stack([np.linalg.norm(e1, axis=1), np.zeros(len(e1))], axis=1)
    bx = (e2 * x).sum(axis=1)
    b = np.stack([bx, np.sqrt(np.maximum((e2 * e2).sum(axis=1) - bx * bx, 0.0))], axis=1)
    ok = (area > DEGENERATE_M2) & (b[:, 1] > 1e-9 * np.maximum(a[:, 0], 1e-300))
    density = np.full(len(faces), np.nan)
    stretch = np.full(len(faces), np.nan)
    e = np.stack([a, b], axis=2)  # columns: the 3D edges in the plane
    f = np.stack([f1, f2], axis=2)
    with np.errstate(all="ignore"):
        ok &= np.isfinite(f).all(axis=(1, 2)) & np.isfinite(e).all(axis=(1, 2))
    if ok.any():
        jac = f[ok] @ np.linalg.inv(e[ok])
        s = np.linalg.svd(jac, compute_uv=False)
        density[ok] = np.sqrt(s[:, 0] * s[:, 1])
        stretch[ok] = s[:, 0] / np.maximum(s[:, 1], 1e-300)
    return area, density, stretch


def charts(faces: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Each triangle's chart: triangles that share a corner in both place and UV are in one chart."""
    corners = np.concatenate([np.round(faces, 6), np.round(uv, 7)], axis=2).reshape(-1, 5)
    _, corner = np.unique(corners, axis=0, return_inverse=True)
    tri = corner.reshape(-1, 3)
    from greenware.draw.unwrap import regions

    return regions(tri, int(corner.max()) + 1 if len(corner) else 0)


def overlapping_texels(uv: np.ndarray, chart: np.ndarray, size: int) -> int:
    """Texels whose centre lies in triangles of two charts or more."""
    n = min(size, RASTER)
    owner = np.full((n, n), -1, dtype=np.int64)
    twice = np.zeros((n, n), dtype=bool)
    px = uv * n - 0.5  # texel centres at whole numbers
    for t in range(len(uv)):
        a, b, c = px[t]
        lo = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)).astype(int), 0)
        hi = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c)).astype(int), n - 1)
        if (hi < lo).any():
            continue
        xs, ys = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        p = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float64)
        d = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if d == 0:
            continue
        w1 = ((b[0] - p[:, 0]) * (c[1] - p[:, 1]) - (b[1] - p[:, 1]) * (c[0] - p[:, 0])) / d
        w2 = ((c[0] - p[:, 0]) * (a[1] - p[:, 1]) - (c[1] - p[:, 1]) * (a[0] - p[:, 0])) / d
        inside = (w1 > 0) & (w2 > 0) & (1 - w1 - w2 > 0)
        x, y = xs.ravel()[inside], ys.ravel()[inside]
        held = owner[y, x]
        twice[y, x] |= (held >= 0) & (held != chart[t])
        owner[y, x] = np.where(held >= 0, held, chart[t])
    return int(twice.sum())


def _number(x: float) -> float:
    return float(np.round(x, 3))


def _dimensions(bundle, level):
    """Read each primitive's actual PNG header. A material may carry maps with different image sizes."""
    from greenware.bundle.storage import bad_bundle

    layout = bundle.sidecar["values"]["part"]
    out = {}
    for prim in bundle.levels[level][1]:
        seen = {}
        for name, raw in (("base_map", prim.base_image), ("mr_map", prim.mr_image),
                          ("normal_map", prim.normal_image), ("occlusion_map", prim.occlusion_image)):
            if raw is None:
                continue
            if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
                raise bad_bundle(f"invalid embedded {name} on {prim.material}")
            seen[name] = struct.unpack_from(">II", raw, 16)
            if min(seen[name]) == 0:
                raise bad_bundle(f"empty embedded {name} on {prim.material}")
        if seen:
            owners = prim.uv_sets[layout["set"]][:, "xy".index(layout["channel"])]
            for i in np.unique(owners):
                out[int(i)] = seen
    return out


def _actual(record, ids, surfaces, dimensions, size, density, stretch):
    """Compute ranges across all bound maps. Without a map the layout remains the author's preview."""
    lo, hi, worst = density.copy(), density.copy(), stretch.copy()
    by_group, maps = {}, {}
    start = 0
    for i in ids:
        if i not in surfaces:
            continue
        surface = surfaces[i]
        sl = slice(start, start + len(surface.faces))
        start = sl.stop
        part = record.parts[i]
        group = part.group
        images = dimensions.get(i, {})
        if any(shape != (size, size) for shape in images.values()):
            lo[sl], hi[sl], worst[sl] = np.inf, -np.inf, 0.
            for name, shape in images.items():
                _, d, s = triangle_measures(surface.faces, surface.uv, shape)
                lo[sl], hi[sl] = np.fmin(lo[sl], d), np.fmax(hi[sl], d)
                worst[sl] = np.fmax(worst[sl], s)
                key = (group, part.material, name, shape)
                bottom, top, high = maps.get(key, (np.inf, -np.inf, 0.))
                maps[key] = (min(bottom, np.nanmin(d)), max(top, np.nanmax(d)), max(high, np.nanmax(s)))
        bottom, top = by_group.get(group, (np.inf, -np.inf))
        by_group[group] = (min(bottom, np.nanmin(lo[sl])), max(top, np.nanmax(hi[sl])))
    rows = [{"group": g, "material": m, "map": name, "size": list(shape), "lowest": _number(bottom),
             "highest": _number(top), "stretch": _number(high)}
            for (g, m, name, shape), (bottom, top, high) in maps.items()]
    return np.nanmin(lo), np.nanmax(hi), np.nanmax(worst), by_group, rows


def compact_image(row):
    """Limit names only after checking whether the whole report fits."""
    result = dict(row)
    if len(row["groups"]) > GROUPS_SHOWN:
        result["groups"] = row["groups"][:GROUPS_SHOWN]
        result["groups_not_shown"] = len(row["groups"]) - GROUPS_SHOWN
    result["levels"] = []
    for lv in row["levels"]:
        item = dict(lv)
        if "groups" in lv:
            item["groups"] = {g: lv["groups"][g] for g in result["groups"] if g in lv["groups"]}
        if len(lv.get("maps", [])) > GROUPS_SHOWN:
            item["maps"] = lv["maps"][:GROUPS_SHOWN]
            item["maps_not_shown"] = len(lv["maps"]) - GROUPS_SHOWN
        result["levels"].append(item)
    return result


def uv_measures(record, bundle, surfaces_by_level: list) -> tuple[list[dict], list[str]]:
    """For each unwrap(): its image's size and the density asked; then, at each level, the texels a metre each
    group gets (lowest and highest), the worst stretch, the share of the image filled, the charts, the texels two
    charts both cover and the UV corners outside 0 to 1. With the warnings these give, each with a step."""
    from greenware.draw.unwrap import unwrapped_parts

    images = (bundle.sidecar.get("uvs") or {}).get("images") or []
    dimensions = [_dimensions(bundle, k) for k in range(len(surfaces_by_level))]
    if any(mat.atlas for mat in (record.materials or {}).values()):
        # Evaluate each unwrap in the coordinates where its chart margin was requested.
        # The separate per-part measures read the final UVs and the complete PNG.
        from dataclasses import replace

        surfaces_by_level = [dict(level) for level in surfaces_by_level]
        for surfaces, shapes in zip(surfaces_by_level, dimensions):
            for i, surface in surfaces.items():
                part = record.parts[i]
                if part.region is None:
                    continue
                atlas = record.materials[part.material].atlas
                x, y, w, h = atlas.regions[part.region]
                surfaces[i] = replace(surface, uv=(surface.uv * atlas.size - [x, y]) / [w, h])
                shapes[i] = {key: (w, h) for key in shapes.get(i, {})}
    rows, warnings = [], []
    for u, image in zip(record.unwrap or [], images):
        size = int(image["size"])
        ids = unwrapped_parts(record, u)
        names = _names(image["groups"])
        row = {"groups": image["groups"], "size": size, "texels_per_metre": u.texels_per_metre, "within": u.within,
               "levels": []}
        low_ok, high_ok = u.texels_per_metre * (1 - u.within), u.texels_per_metre * (1 + u.within)
        for k, surfaces in enumerate(surfaces_by_level):
            faces, uv = _rows(surfaces, ids)
            if not len(faces):
                continue
            area, density, stretch = triangle_measures(faces, uv, size)
            chart = charts(faces, uv)
            uv_area = 0.5 * np.abs((uv[:, 1, 0] - uv[:, 0, 0]) * (uv[:, 2, 1] - uv[:, 0, 1])
                                   - (uv[:, 1, 1] - uv[:, 0, 1]) * (uv[:, 2, 0] - uv[:, 0, 0]))
            low, high, worst, by_group, maps = _actual(record, ids, surfaces, dimensions[k], size, density, stretch)
            level = {"level": k, "lowest": _number(low), "highest": _number(high),
                     "stretch": _number(worst), "fill": _number(uv_area.sum()),
                     "charts": int(chart.max()) + 1, "overlapping_texels": overlapping_texels(uv, chart, size),
                     "outside": int(((uv < 0) | (uv > 1)).any(axis=2).sum())}
            if maps:
                level["layout"] = {"lowest": _number(np.nanmin(density)), "highest": _number(np.nanmax(density))}
                level["maps"] = maps
                for item in maps:
                    w, h = item["size"]
                    if k == 0 and (w, h) != (size, size):
                        warnings.append(f"Group {item['group']} uses {item['material']}.{item['map']} at {w} by {h} "
                                        f"for a {size} by {size} layout. It gets {item['lowest']:g} to "
                                        f"{item['highest']:g} texels a metre. Supply a {size} by {size} map or "
                                        "choose a matching size= in unwrap().")
            if k == 0:
                level["groups"] = {g: {"lowest": _number(lo), "highest": _number(hi)} for g, (lo, hi) in by_group.items()}
                for g, (lo, hi) in by_group.items():
                    if any(r["group"] == g for r in maps):
                        continue
                    if lo < low_ok or hi > high_ok:
                        warnings.append(
                            f"group {g} gets {lo:.4g} to {hi:.4g} texels a metre, outside {u.within:.0%} of the "
                            f"{u.texels_per_metre:g} unwrap() asks for: a curved part is stretched where it was laid "
                            "flat; give it more sides, unwrap it apart from the rest, or widen within=")
            elif level["lowest"] < low_ok or level["highest"] > high_ok:
                warnings.append(
                    f"far level {k} gives {names} {level['lowest']:g} to {level['highest']:g} texels a "
                    f"metre, outside {u.within:.0%} of the {u.texels_per_metre:g} asked. Reduce the level count, "
                    f"drop optional detail with drop(from_level={k}) or widen within=")
            if k:
                affected = {}
                for i in ids:
                    if i in surfaces and i in surfaces_by_level[0]:
                        n = _past_padding(surfaces_by_level[0][i], surfaces[i], size)
                        if n:
                            group = record.parts[i].group
                            affected[group] = affected.get(group, 0) + n
                level["past_padding"] = sum(affected.values())
                if affected:
                    warnings.append(f"Far level {k} samples {level['past_padding']} texel centres beyond the "
                                    f"four-texel padding of {_names(list(affected))}. Check the texture at distance. "
                                    f"Reduce the level count, use drop(from_level={k}) for optional detail, "
                                    "or keep the shape at full detail with m = draw(shape) and "
                                    "mesh(m.positions, m.indices, normals=m.normals).")
            if level["overlapping_texels"]:
                warnings.append(f"level {k}: {level['overlapping_texels']} texels of the image unwrapping "
                                f"{names} are covered by two charts, so a texture shows twice there: "
                                "rebuild, and if it stays, report it")
            if level["outside"]:
                warnings.append(f"level {k}: {level['outside']} UV corners of {names} fall outside the "
                                "image: rebuild, and if it stays, report it")
            row["levels"].append(level)
        rows.append(row)
    return rows, warnings

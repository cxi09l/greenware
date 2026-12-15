"""A rail with posts along a curved path, and a flange with bolts around a circle (M1-05 helpers)."""
import numpy as np

from greenware import Asset, cylinder, geom, mesh, sweep

PARAMS = {
    "rail_length": 1.2, "rail_height": 0.9, "rail_radius": 0.02, "posts": 5, "post_width": 0.04,
    "flange_x": 1.0, "flange_radius": 0.16, "flange_thick": 0.03,
    "bolts": 8, "bolt_circle": 0.12, "bolt_radius": 0.012, "bolt_height": 0.015, "bolt_sink": 0.005,
}


def prism(outline, z0, z1):
    """A closed upright prism over a counter-clockwise outline, from z0 to z1, with crisp normals and UVs."""
    ring = np.asarray(outline, dtype=np.float64)
    k = len(ring)
    pos = np.vstack([np.column_stack([ring, np.full(k, z0)]), np.column_stack([ring, np.full(k, z1)]),
                     [(0.0, 0.0, z0), (0.0, 0.0, z1)]])
    tris = []
    for i in range(k):
        j = (i + 1) % k
        tris += [(i, j, k + j), (i, k + j, k + i), (2 * k, j, i), (2 * k + 1, k + i, k + j)]
    p, n, idx = geom.compute_normals(pos, np.array(tris), crease_deg=45.0)
    return p, idx, n, geom.box_project_uv(p, n)


def build(p):
    a = Asset("rail_and_flange")
    a.material("steel", base_color=geom.srgb_hex("#8A9097"), metallic=0.9, roughness=0.35)

    # The rail: a round bar swept along a level curve at rail height.
    half, h = p.rail_length / 2, p.rail_height
    ctrl = [(-half, 0.0, h), (-half / 3, 0.1, h), (half / 3, -0.1, h), (half, 0.0, h)]
    rail_path = geom.catmull_rom(ctrl, samples=(p.posts - 1) * 8 + 1)
    a.part(sweep(geom.profile_circle(p.rail_radius, sides=16), rail_path), group="rail", material="steel")

    # Posts: one per place on the same curve, each from the floor up to the rail's centre line.
    places = geom.catmull_rom(ctrl, samples=p.posts)
    pos, idx, nrm, uv = prism(geom.profile_rect(p.post_width, p.post_width), -h, 0.0)
    pp, pi, pn, puv = geom.place_copies(pos, idx, at=places, frames=geom.parallel_frames(places),
                                        normals=nrm, uv0=uv)
    a.part(mesh(pp, pi, normals=pn, uv0=puv), group="posts", material="steel")

    # The flange, and hex bolts around a circle on its top face, each sunk a little into it.
    a.part(cylinder(p.flange_radius, p.flange_thick, at=(p.flange_x, 0.0, 0.0)), group="flange", material="steel")
    pos, idx, nrm, uv = prism(geom.profile_circle(p.bolt_radius, sides=6), -p.bolt_sink, p.bolt_height)
    at, frames = geom.circle_frames(p.bolt_circle, p.bolts, center=(p.flange_x, 0.0, p.flange_thick))
    bp, bi, bn, buv = geom.place_copies(pos, idx, at=at, frames=frames, normals=nrm, uv0=uv)
    a.part(mesh(bp, bi, normals=bn, uv0=buv), group="bolts", material="steel")
    return a

"""The complete bent frame from the cantilever-chair pilot, without its separate seat and back.

Source: skills-arm author revision 17973455
SHA-256: d0fc8a3add66c958211f71c40d3b8a557de3b4f5afad606c888c0f3abfbb4982
Only the cross tube's axial phase varies. Its 32 facets, 11 mm radius and 4 mm inset are the author's.
"""
from __future__ import annotations

import math

import numpy as np

from greenware import Asset, cylinder, geom, join, mesh


PARAMS = {
    "tube_diameter": 0.022,
    "bend_radius": 0.045,
    "centreline_width": 0.458,
    "frame_depth": 0.6,
    "seat_top_height": 0.45,
    "back_recline_deg": 8.0,
    "top_rail_top": 0.82,
    "cross_tube_inset": 0.004,
    "tube_sides": 32,
    "bend_steps": 18,
    "phase_deg": 5.625,
}


def _filleted_polyline(corners: list[tuple[float, float, float]], radius: float, bend_steps: int) -> np.ndarray:
    """Replace each interior corner of a 3D polyline with an exact circular arc of centreline `radius`."""
    pts_in = [np.asarray(c, dtype=np.float64) for c in corners]
    out: list[np.ndarray] = [pts_in[0]]
    for i in range(1, len(pts_in) - 1):
        a, b, c = pts_in[i - 1], pts_in[i], pts_in[i + 1]
        v_in = b - a
        v_out = c - b
        l_in = float(np.linalg.norm(v_in))
        l_out = float(np.linalg.norm(v_out))
        u_in = v_in / l_in
        u_out = v_out / l_out
        cos_th = float(np.clip(np.dot(u_in, u_out), -1.0, 1.0))
        theta = math.acos(cos_th)
        if theta < 1e-6:
            out.append(b)
            continue
        t = radius * math.tan(theta / 2.0)
        if t >= l_in * 0.99 or t >= l_out * 0.99:
            raise ValueError(f"bend radius {radius} too large for segments at corner {i}")
        p0 = b - t * u_in
        bis = -u_in + u_out
        bis /= float(np.linalg.norm(bis))
        centre = b + (radius / math.cos(theta / 2.0)) * bis
        e0 = (p0 - centre) / radius
        angles = np.linspace(0.0, theta, bend_steps + 1)
        for ang in angles:
            pt = centre + radius * (math.cos(ang) * e0 + math.sin(ang) * u_in)
            if np.linalg.norm(pt - out[-1]) > 1e-7:
                out.append(pt)
    if np.linalg.norm(pts_in[-1] - out[-1]) > 1e-7:
        out.append(pts_in[-1])
    return np.asarray(out, dtype=np.float64)


def _build_smooth_tube_mesh(path: np.ndarray, radius: float, sides: int):
    """Build a closed manifold tube along `path` with smooth circumferential normals and crisp flat end caps."""
    T, N, B = geom.parallel_frames(path, closed=False)
    m = len(path)
    angles = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    ca = np.cos(angles)
    sa = np.sin(angles)

    # Arc-length V coordinate along the tube.
    seg_len = np.linalg.norm(np.diff(path, axis=0), axis=1)
    s_along = np.concatenate([[0.0], np.cumsum(seg_len)])

    # Side wall vertices (m * sides) with analytical smooth radial normals.
    wall_pos = np.empty((m, sides, 3), dtype=np.float64)
    wall_nrm = np.empty((m, sides, 3), dtype=np.float64)
    wall_uv = np.empty((m, sides, 2), dtype=np.float64)
    u_ring = angles / (2.0 * math.pi)
    for j in range(m):
        rad_dir = ca[:, None] * N[j] + sa[:, None] * B[j]
        wall_pos[j] = path[j] + radius * rad_dir
        wall_nrm[j] = rad_dir
        wall_uv[j, :, 0] = u_ring
        wall_uv[j, :, 1] = s_along[j] / max(2.0 * math.pi * radius, 1e-6)

    wall_pos_flat = wall_pos.reshape(-1, 3)
    wall_nrm_flat = wall_nrm.reshape(-1, 3)
    wall_uv_flat = wall_uv.reshape(-1, 2)

    # Verify outward orientation from first ring; N x B == T => tangent_theta x T == +radial.
    j_idx = np.arange(m - 1)[:, None]
    i_idx = np.arange(sides)[None, :]
    i_nxt = (i_idx + 1) % sides
    v00 = j_idx * sides + i_idx
    v01 = j_idx * sides + i_nxt
    v10 = (j_idx + 1) * sides + i_idx
    v11 = (j_idx + 1) * sides + i_nxt
    t1 = np.stack([v00, v01, v11], axis=-1).reshape(-1, 3)
    t2 = np.stack([v00, v11, v10], axis=-1).reshape(-1, 3)
    wall_tris = np.vstack([t1, t2]).astype(np.uint32)

    # Check winding of first triangle against wall_nrm[0, 0] and flip if needed.
    p0, p1, p2 = wall_pos_flat[wall_tris[0]]
    fn = np.cross(p1 - p0, p2 - p0)
    flipped = float(np.dot(fn, wall_nrm_flat[wall_tris[0, 0]])) < 0.0
    if flipped:
        wall_tris = wall_tris[:, [0, 2, 1]]

    # Start cap (at j = 0, normal = -T[0]) and end cap (at j = m - 1, normal = +T[-1]).
    # Copy exact ring positions so manifold3d welds them seamlessly while keeping crisp normals.
    base_start = len(wall_pos_flat)
    start_center_idx = base_start
    start_ring_pos = wall_pos[0].copy()
    start_pos = np.vstack([path[0:1], start_ring_pos])
    start_nrm = np.tile(-T[0], (sides + 1, 1))
    start_uv = np.vstack([[0.5, 0.5], np.column_stack([0.5 + 0.5 * ca, 0.5 + 0.5 * sa])])
    ii = np.arange(sides, dtype=np.uint32)
    ii_nxt = (ii + 1) % sides
    start_tris = np.column_stack([
        np.full(sides, start_center_idx, dtype=np.uint32),
        base_start + 1 + ii_nxt,
        base_start + 1 + ii,
    ])
    # Verify start cap winding matches -T[0].
    sp0, sp1, sp2 = start_pos[0], start_pos[1 + int(ii_nxt[0])], start_pos[1 + int(ii[0])]
    if float(np.dot(np.cross(sp1 - sp0, sp2 - sp0), -T[0])) < 0.0:
        start_tris = start_tris[:, [0, 2, 1]]

    base_end = base_start + sides + 1
    end_center_idx = base_end
    end_ring_pos = wall_pos[-1].copy()
    end_pos = np.vstack([path[-1:], end_ring_pos])
    end_nrm = np.tile(T[-1], (sides + 1, 1))
    end_uv = np.vstack([[0.5, 0.5], np.column_stack([0.5 + 0.5 * ca, 0.5 + 0.5 * sa])])
    end_tris = np.column_stack([
        np.full(sides, end_center_idx, dtype=np.uint32),
        base_end + 1 + ii,
        base_end + 1 + ii_nxt,
    ])
    ep0, ep1, ep2 = end_pos[0], end_pos[1 + int(ii[0])], end_pos[1 + int(ii_nxt[0])]
    if float(np.dot(np.cross(ep1 - ep0, ep2 - ep0), T[-1])) < 0.0:
        end_tris = end_tris[:, [0, 2, 1]]

    pos = np.vstack([wall_pos_flat, start_pos, end_pos])
    nrm = np.vstack([wall_nrm_flat, start_nrm, end_nrm])
    uv = np.vstack([wall_uv_flat, start_uv, end_uv])
    tris = np.vstack([wall_tris, start_tris, end_tris]).astype(np.uint32)
    return mesh(pos, tris, normals=nrm, uv0=uv)


def build(p) -> Asset:
    asset = Asset("grazing_frame")

    # Keep the author's frame material. The separate leather meshes are outside this fixture.
    asset.material("frame", base_color="#E4E9EF", metallic=1.0, roughness=0.14)

    r = p.tube_diameter / 2.0
    R = p.bend_radius
    if R < 0.040 - 1e-9:
        raise ValueError(f"bend_radius {R} m must be at least 0.040 m")

    x_half = p.centreline_width / 2.0
    y_front_outer = -p.frame_depth / 2.0
    y_rear_outer = p.frame_depth / 2.0
    y_front_cl = y_front_outer + r
    y_top_cl = y_rear_outer - r
    z_floor_cl = r
    z_seat_cl = p.seat_top_height - r
    z_top_cl = p.top_rail_top - r

    alpha = math.radians(p.back_recline_deg)
    sin_a = math.sin(alpha)
    cos_a = math.cos(alpha)
    tan_a = math.tan(alpha)

    # Back post runs from (y_sb_corner, z_seat_cl) up along (0, sin_a, cos_a) to (y_top_cl, z_top_cl).
    dz_back = z_top_cl - z_seat_cl
    y_sb_corner = y_top_cl - dz_back * tan_a

    # Continuous bent tube path:
    # left runner rear -> left front bottom -> left front top -> left seat-back -> left top ->
    # right top -> right seat-back -> right front top -> right front bottom -> right runner rear.
    world_corners = [
        (+x_half, y_rear_outer, z_floor_cl),
        (+x_half, y_front_cl, z_floor_cl),
        (+x_half, y_front_cl, z_seat_cl),
        (+x_half, y_sb_corner, z_seat_cl),
        (+x_half, y_top_cl, z_top_cl),
        (-x_half, y_top_cl, z_top_cl),
        (-x_half, y_sb_corner, z_seat_cl),
        (-x_half, y_front_cl, z_seat_cl),
        (-x_half, y_front_cl, z_floor_cl),
        (-x_half, y_rear_outer, z_floor_cl),
    ]
    world_path = _filleted_polyline(world_corners, R, int(p.bend_steps))

    # Keep the author's local frame and 180-degree part placement.
    local_path = world_path.copy()
    local_path[:, 0] *= -1.0
    local_path[:, 1] *= -1.0
    continuous_tube = _build_smooth_tube_mesh(local_path, r, int(p.tube_sides))

    # Straight rear floor cross tube joining the two runners' rear ends (inset slightly from flat end caps to
    # avoid tangent CSG degeneracy while staying flush on z = 0).
    y_cross_world = y_rear_outer - r - p.cross_tube_inset
    cross_tube = cylinder(
        radius=r,
        length=p.centreline_width,
        axis="+x",
        sides=int(p.tube_sides),
        at=(-x_half, -y_cross_world, z_floor_cl),
        turn=(p.phase_deg, 0.0, 0.0),
    )

    asset.part(
        join(continuous_tube, cross_tube),
        group="frame",
        material="frame",
        turn=(0.0, 0.0, 180.0),
    )
    return asset

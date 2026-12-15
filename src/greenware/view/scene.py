"""Mesh batches in glTF's Y-up frame. Asset vertices and all eight value slots come from the GLB."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


@dataclass
class Batch:
    vertices: np.ndarray
    indices: np.ndarray
    base_image: bytes | None = None
    mr_image: bytes | None = None
    see_through: bool = False  # its material's alpha mode is BLEND
    emission: tuple[float, float, float] = (0., 0., 0.)
    normal_image: bytes | None = None
    occlusion_image: bytes | None = None
    normal_scale: float = 1.
    occlusion_strength: float = 1.
    tangents: np.ndarray | None = None  # glTF tangent direction and bitangent sign


SEE_THROUGH = -2.0  # in a vertex's alpha cutoff: cut nothing away, and give the colour's own alpha
CLAY_BACKGROUND = (.028, .038, .052, 1.)  # keep the model's unlit side legible against the studio


def clay_view(bundle):
    """A render-only view. Share geometry, skin, part IDs and wind but send no paint to the worker."""
    def matte(material):
        return {"name": material["name"], "doubleSided": material.get("doubleSided", False),
                "pbrMetallicRoughness": {"baseColorFactor": [.52, .52, .52, 1.],
                                         "metallicFactor": 0., "roughnessFactor": .8}}

    levels = [({**doc, "materials": [matte(m) for m in doc["materials"]]},
               [replace(p, colors=None, base_image=None, mr_image=None, normal_image=None,
                        occlusion_image=None, tangents=None) for p in primitives])
              for doc, primitives in bundle.levels]
    side = bundle.sidecar
    # Early colour ramps apply their tint in the renderer instead of COLOR_0.
    behaviours = [b for b in side.get("behaviours", []) if b["name"] != "colour_ramp"]
    return replace(bundle, levels=levels, sidecar={**side, "behaviours": behaviours})


def value_column(slot: int) -> int:
    """Six original values, four wind and review fields, then the optional fourth UV set."""
    return (16 if slot < 6 else 20) + slot


def batch(pos, normals, indices, *, colour, metal=0.0, rough=0.8, two_sided=False, cutoff=-1.0, auxiliary=True):
    vertices = np.zeros((len(pos), 28), dtype=np.float32)
    vertices[:, :3] = pos
    vertices[:, 3:6] = normals
    vertices[:, 8:12] = colour
    vertices[:, 12:16] = (metal, rough, cutoff, two_sided)
    vertices[:, 24] = auxiliary
    return Batch(vertices, np.asarray(indices, dtype=np.uint32).reshape(-1))


def wind_roots(bundle):
    """Height of the first growing part on each rigid support, inherited by all its children."""
    parts = bundle.sidecar["parts"]
    fields = bundle.sidecar["values"]
    roots = np.full(len(parts), np.nan)
    if "kind" not in fields:
        return roots

    from greenware.measure.surface import read_surfaces

    def channel(primitive, name):
        field = fields[name]
        return primitive.uv_sets[field["set"]][:, "xy".index(field["channel"])]

    growing = set()
    for primitive in bundle.levels[0][1]:
        ids = channel(primitive, "part").astype(int)
        growing.update(np.unique(ids[channel(primitive, "kind") > 0.0]))
    if not growing:
        return roots
    # Surface.foot reads the emitted basal corners, including after unwrapping.
    surfaces, _ = read_surfaces(bundle, 0)
    for part in parts:
        i, parent = part["id"], part.get("on")
        if parent is not None and np.isfinite(roots[parent]):
            roots[i] = roots[parent]
        elif i in growing:
            roots[i] = surfaces[i].foot()[2]
    return roots


def level_mesh(bundle, level, selected, roots, *, sample=None):
    from greenware.bundle.glb import read_glow
    from greenware.bundle.read import node_rest

    side = bundle.sidecar
    doc = bundle.levels[level][0]
    materials = {m["name"]: m for m in doc["materials"]}
    channels = side["values"]
    meshes = []
    rest = None
    if sample is not None:
        from greenware.bundle.pose import skinning

        transforms = skinning(bundle.skin, sample)
    hidden = {s["node"] for s in side.get("gameplay", {}).get("damage", [])[1:]}
    for primitive, positions, normals in bundle.at_rest(level):
        if selected is None and primitive.node in hidden:
            continue
        mat = materials[primitive.material]
        indices = primitive.indices
        if selected is not None:
            field = channels["part"]
            part = primitive.uv_sets[field["set"]][:, "xy".index(field["channel"])]
            indices = indices[np.isin(part[indices[:, 0]], selected)]
            if len(indices) == 0:
                continue
        # Match at_rest's rigid node turn, then the clip's skinning. A direction
        # takes no translation. Keep each mirrored chart's sign in component 4.
        tangents = primitive.tangents if primitive.normal_image is not None else None
        if tangents is not None and (primitive.node is not None or sample is not None):
            tangents = tangents.copy()
            if primitive.node is not None:
                if rest is None:
                    rest = node_rest(doc)
                tangents[:, :3] = tangents[:, :3] @ rest[primitive.node][:3, :3].T
        if sample is not None:
            # Use the same linear blend as the test clip. All bones are rigid.
            matrix = np.zeros((len(positions), 3, 4))
            for joint, weight in zip(primitive.joints.T, primitive.weights.T):
                matrix += weight[:, None, None] * transforms[joint, :3]
            positions = np.einsum("vij,vj->vi", matrix[:, :, :3], positions) + matrix[:, :, 3]
            rotated = np.einsum("vij,vj->vi", matrix[:, :, :3], normals)
            length = np.linalg.norm(rotated, axis=1, keepdims=True)
            normals = np.divide(rotated, length, where=length > 1e-12, out=normals.copy())
            if tangents is not None:
                tangents[:, :3] = np.einsum("vij,vj->vi", matrix[:, :, :3], tangents[:, :3])
        pbr = mat.get("pbrMetallicRoughness", {})
        mesh = batch(
            positions,
            normals,
            indices,
            colour=pbr.get("baseColorFactor", [1] * 4),
            metal=pbr.get("metallicFactor", 1.0),
            rough=pbr.get("roughnessFactor", 1.0),
            two_sided=mat.get("doubleSided", False),
            auxiliary=False,
            cutoff={"MASK": mat.get("alphaCutoff", 0.5), "BLEND": SEE_THROUGH}.get(mat.get("alphaMode"), -1.0),
        )
        mesh.see_through = mat.get("alphaMode") == "BLEND"
        if light := read_glow(mat):
            mesh.emission = tuple(c * light["glow_strength"] for c in light["glow"])
        mesh.vertices[:, 6:8] = primitive.uv0
        if primitive.colors is not None:
            cols = np.asarray(primitive.colors, dtype=np.float32)
            if cols.shape[1] == 3:
                mesh.vertices[:, 8:11] *= cols
            else:
                mesh.vertices[:, 8:12] *= cols
        for b in side.get("behaviours", []):
            if b["name"] == "colour_ramp" and "vertex_colour" not in b:
                # Read the first experimental ramp bundles, before the tint was carried by COLOR_0.
                height = positions[:, 1:2].astype(float) - b["root_height"]
                weight = np.clip(height / b["reference_height"], 0., 1.)
                mesh.vertices[:, 8:11] *= (1 - weight) * b["root"] + weight * b["tip"]
        for name, field in channels.items():
            slot = 2 * (field["set"] - 1) + "xy".index(field["channel"])
            v = primitive.uv_sets[field["set"]][:, "xy".index(field["channel"])]
            mesh.vertices[:, value_column(slot)] = v
            if name == "phase":
                mesh.vertices[:, 22] = v
            if name == "part":
                # The full rest model supplies the anchor even when a selection hides the support.
                heights = roots[v.astype(int)]
                mesh.vertices[:, 23] = np.isfinite(heights)
                mesh.vertices[:, 25] = np.nan_to_num(heights)
        mesh.base_image = primitive.base_image
        mesh.mr_image = primitive.mr_image
        mesh.normal_image = primitive.normal_image
        mesh.occlusion_image = primitive.occlusion_image
        mesh.normal_scale = mat.get("normalTexture", {}).get("scale", 1.)
        mesh.occlusion_strength = mat.get("occlusionTexture", {}).get("strength", 1.)
        mesh.tangents = tangents
        meshes.append(mesh)
    return meshes


def bounds(meshes):
    corners = [m.vertices[np.unique(m.indices), :3] for m in meshes if m.indices.size]
    pts = np.concatenate(corners).astype(float)
    return pts.min(axis=0), pts.max(axis=0)


def floor_mesh(centre, radius, ground, *, clay=False):
    x, _, z = centre
    positions = np.array([[-1, 0, -1], [-1, 0, 1], [1, 0, 1], [1, 0, -1]]) * radius * 12
    return batch(
        positions + [x, ground, z],
        [[0.0, 1.0, 0.0]] * 4,
        [0, 1, 2, 0, 2, 3],
        colour=(.041, .051, .062, 1.) if clay else (0.38, 0.4, 0.42, 1),
        rough=0.94,
    )


def figure_mesh(x, y, z):
    """A 1.75 m standing figure assembled from ellipsoids between anatomical landmarks."""
    vertices, normals, indices = [], [], []
    for a, b, width, depth in [
        ((0, 1.50, 0), (0, 1.75, 0), 0.094, 0.103),
        ((0, 1.39, 0), (0, 1.56, 0), 0.061, 0.065),
        ((0, 0.88, 0), (0, 1.49, 0), 0.201, 0.123),
        ((0, 0.79, 0), (0, 1.0, 0), 0.163, 0.115),
        *[
            (p, q, w, d)
            for sign in (-1, 1)
            for p, q, w, d in [
                ((sign * 0.15, 1.44, 0), (sign * 0.235, 1.11, 0.006), 0.063, 0.066),
                ((sign * 0.233, 1.15, 0), (sign * 0.267, 0.86, 0.024), 0.049, 0.05),
                ((sign * 0.263, 0.9, 0.022), (sign * 0.273, 0.76, 0.031), 0.043, 0.032),
                ((sign * 0.083, 0.91, 0), (sign * 0.107, 0.46, 0.018), 0.087, 0.092),
                ((sign * 0.107, 0.51, 0.018), (sign * 0.12, 0.075, 0), 0.062, 0.065),
                ((sign * 0.12, 0.065, -0.06), (sign * 0.12, 0.056, 0.175), 0.064, 0.055),
            ]
        ],
    ]:
        a, b = np.array(a), np.array(b)
        mid = (a + b) / 2 + [x, y, z]
        axis = b - a
        axis /= np.linalg.norm(axis)
        right = np.cross(axis, [0.0, 0.0, 1.0])
        right /= np.linalg.norm(right)
        axes = np.column_stack((right * width, axis * np.linalg.norm(b - a) / 2, np.cross(right, axis) * depth))
        lat, lon = np.meshgrid(np.linspace(0, np.pi, 9), np.arange(12) * 2 * np.pi / 12, indexing="ij")
        sphere = np.stack([np.sin(lat) * np.cos(lon), np.cos(lat), np.sin(lat) * np.sin(lon)], axis=-1).reshape(
            -1, 3
        )
        start = len(vertices)
        vertices.extend(sphere @ axes.T + mid)
        n = sphere @ np.linalg.inv(axes)
        normals.extend(n / np.linalg.norm(n, axis=1)[:, None])
        for ring in range(8):
            for segment in range(12):
                i = start + 12 * ring + segment
                j = start + 12 * ring + (segment + 1) % 12
                indices.extend([i, j, i + 12, j, j + 12, i + 12])
    return batch(vertices, normals, indices, colour=(0.195, 0.22, 0.235, 1), rough=0.82)

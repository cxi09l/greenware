"""Read and restore native Blender geometry in stored order."""
from __future__ import annotations

from array import array
from dataclasses import dataclass
import hashlib
import re
import struct
import sys


BASELINE = "greenware_geometry_sha256_v1"


def _bytes_le(values):
    if values.itemsize > 1 and sys.byteorder != "little":
        values = values[:]
        values.byteswap()
    return values.tobytes()


# Blender stores topology, UVs, value sets, shading and packed corner normals as typed native arrays.
# Transfer these in their original order: rebuilding faces can reorder edges or re-encode normals.
_FIELDS = {
    "FLOAT_VECTOR": ("vector", 3, "f"),
    "FLOAT": ("value", 1, "f"),
    "FLOAT_COLOR": ("color", 4, "f"),
    "FLOAT2": ("vector", 2, "f"),
    "INT32_2D": ("value", 2, "i"),
    "INT16_2D": ("value", 2, "h"),
    "BOOLEAN": ("value", 1, "b"),
    "INT": ("value", 1, "i"),
}
_NATIVE = {"position", ".edge_verts", ".corner_vert", ".corner_edge", ".select_vert", ".select_edge",
           "COLOR_0", "greenware_has_color", "greenware_wind", ".select_poly", "sharp_face", "sharp_edge",
           "material_index", "custom_normal"}


def _read_values(data, key, width, code):
    values = array(code, [0]) * (len(data) * width)
    data.foreach_get(key, values)
    return values


@dataclass
class Geometry:
    counts: tuple
    loop_starts: array
    attributes: dict

    def digest(self):
        """Fingerprint stored authored geometry. Selection, slot materials and UV-editor choices belong to the user."""
        h = hashlib.sha256(struct.pack("<4Q", *self.counts))
        h.update(_bytes_le(self.loop_starts))
        for name in sorted(self.attributes):
            if name.startswith(".select_"):
                continue
            kind, domain, values = self.attributes[name]
            h.update(f"{name}\0{kind}\0{domain}\0".encode("utf-8"))
            h.update(struct.pack("<Q", len(values)))
            h.update(_bytes_le(values))
        return h.hexdigest()

    @classmethod
    def read(cls, mesh):
        attributes = {}
        for attr in mesh.attributes:
            if (attr.name not in _NATIVE and not re.fullmatch(r"UV[0-4]", attr.name)) or attr.data_type not in _FIELDS:
                raise ValueError(f"{mesh.name}: cannot replace project mesh attribute {attr.name!r}")
            data = _read_values(attr.data, *_FIELDS[attr.data_type])
            attributes[attr.name] = (attr.data_type, attr.domain, data)
        required = {"position", ".edge_verts", ".corner_vert", ".corner_edge", *mesh.uv_layers.keys()}
        if mesh.has_custom_normals:
            required.add("custom_normal")
        if not required.issubset(attributes):
            raise ValueError(f"{mesh.name}: this Blender version does not expose the complete mesh geometry")
        counts = tuple(map(len, (mesh.vertices, mesh.edges, mesh.loops, mesh.polygons)))
        return cls(counts, _read_values(mesh.polygons, "loop_start", 1, "i"), attributes)

    def apply(self, mesh):
        mesh.clear_geometry()  # keeps the mesh ID, ID properties and material slots
        for elements, count in zip((mesh.vertices, mesh.edges, mesh.loops, mesh.polygons), self.counts):
            elements.add(count)
        mesh.polygons.foreach_set("loop_start", self.loop_starts)
        for name, (kind, domain, values) in self.attributes.items():
            attr = mesh.attributes.get(name)
            if attr is None:
                attr = mesh.attributes.new(name, kind, domain)
            attr.data.foreach_set(_FIELDS[kind][0], values)
        mesh.update()

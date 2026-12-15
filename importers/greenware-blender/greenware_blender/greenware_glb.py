"""A small GLB reader, standard library only, for the importers that run inside an editor's own Python
(Unreal 5.9 embeds 3.11, Blender 5.2 embeds 3.13). It reads only self-contained GLBs and refuses any
external URI.
"""
from __future__ import annotations

import json
import struct
from array import array
from dataclasses import dataclass, field

_COMPONENTS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class GlbError(ValueError):
    pass


@dataclass
class Glb:
    json: dict
    bin: bytes

    def accessor(self, index: int) -> list:
        """An accessor's values: a flat list for SCALAR, else a list of tuples."""
        acc = self.json["accessors"][index]
        if "sparse" in acc:
            raise GlbError("sparse accessors are not supported")
        if "bufferView" not in acc:
            raise GlbError("accessors without a buffer view are not supported")
        view = self.json["bufferViews"][acc["bufferView"]]
        code = _COMPONENTS[acc["componentType"]]
        width = _WIDTH[acc["type"]]
        size = struct.calcsize(code)
        stride = view.get("byteStride") or size * width
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        count = acc["count"]
        if stride == size * width:
            arr = array(code)
            arr.frombytes(self.bin[start:start + count * stride])
            if arr.itemsize != size:
                raise GlbError("unexpected item size")
            if struct.pack("=H", 1) != struct.pack("<H", 1):
                arr.byteswap()
            flat = arr.tolist()
        else:
            fmt = "<" + code * width
            flat = []
            for i in range(count):
                flat.extend(struct.unpack_from(fmt, self.bin, start + i * stride))
        if width == 1:
            return flat
        return [tuple(flat[i:i + width]) for i in range(0, len(flat), width)]

    def primitives(self, mesh: int = 0) -> list[dict]:
        """Each primitive's attributes decoded: {'material': name, 'POSITION': [...], ..., 'indices': [...]}."""
        out = []
        for prim in self.json["meshes"][mesh]["primitives"]:
            d = {name: self.accessor(i) for name, i in prim["attributes"].items()}
            d["indices"] = self.accessor(prim["indices"]) if "indices" in prim else list(range(len(d["POSITION"])))
            mat = prim.get("material")
            d["material"] = self.json["materials"][mat]["name"] if mat is not None else None
            out.append(d)
        return out


    def nodes(self) -> list[dict]:
        """Every node in file order (a parent before its children): {'name', 'parent': index or None, 'mesh':
        index or None, 'translation', 'rotation' (x, y, z, w)}, in glTF's frame relative to the parent."""
        nodes = self.json.get("nodes") or []
        parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        return [{"name": n.get("name", f"node{i}"), "parent": parent.get(i), "mesh": n.get("mesh"),
                 "translation": list(n.get("translation", [0.0, 0.0, 0.0])),
                 "rotation": list(n.get("rotation", [0.0, 0.0, 0.0, 1.0]))} for i, n in enumerate(nodes)]


def read_glb(data: bytes) -> Glb:
    if len(data) < 20:
        raise GlbError("too short to be a GLB")
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2:
        raise GlbError("not a glTF 2.0 binary")
    if length != len(data):
        raise GlbError("the GLB's length does not match its header")
    offset, doc, binary = 12, None, b""
    while offset < length:
        if offset + 8 > length:
            raise GlbError("a chunk header runs past the end of the GLB")
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        if offset + 8 + chunk_len > length:
            raise GlbError(f"a chunk of {chunk_len} bytes runs past the end of the GLB")
        body = data[offset + 8:offset + 8 + chunk_len]
        if chunk_type == 0x4E4F534A:
            doc = json.loads(body.decode("utf-8"))
        elif chunk_type == 0x004E4942:
            binary = bytes(body)
        offset += 8 + chunk_len
    if doc is None:
        raise GlbError("no JSON chunk")
    for kind in ("buffers", "images"):
        for item in doc.get(kind, []):
            if "uri" in item:
                raise GlbError(f"{kind} with an external URI are refused; Greenware GLBs are self-contained")
    _check_bounds(doc, binary)
    return Glb(doc, binary)


def _check_bounds(doc: dict, binary: bytes) -> None:
    """Every buffer view and accessor lies inside the bytes the GLB carries (glTF 2.0, sections 3.6 and 4.4), so
    an importer can refuse a damaged GLB before it makes anything, rather than read short arrays from it."""
    buffers = doc.get("buffers", [])
    if len(buffers) > 1:
        raise GlbError("more than one buffer: a GLB carries one, in its binary chunk")
    have = buffers[0].get("byteLength", 0) if buffers else 0
    # The binary chunk may be padded by up to three bytes past the buffer.
    if buffers and not have <= len(binary) <= have + 3:
        raise GlbError(f"the binary chunk holds {len(binary)} bytes where the buffer says {have}")
    views = doc.get("bufferViews", [])
    for i, view in enumerate(views):
        if view.get("buffer", 0) != 0 or not buffers:
            raise GlbError(f"buffer view {i} names a buffer the GLB does not carry")
        offset, length = view.get("byteOffset", 0), view.get("byteLength")
        if not _whole(offset) or not _whole(length):
            raise GlbError(f"buffer view {i} has a negative or missing offset or length")
        if offset + length > have:
            raise GlbError(f"buffer view {i} runs to byte {offset + length}, past the buffer's {have}")
    for i, acc in enumerate(doc.get("accessors", [])):
        if "bufferView" not in acc:
            continue  # all zeros by the spec: it has no bytes to check (accessor() refuses to read it)
        index = acc["bufferView"]
        if not _whole(index) or index >= len(views):
            raise GlbError(f"accessor {i} names buffer view {index!r}, which the GLB does not carry")
        if acc.get("componentType") not in _COMPONENTS or acc.get("type") not in _WIDTH:
            raise GlbError(f"accessor {i} has a component type or type glTF does not allow")
        view = views[index]
        offset, count = acc.get("byteOffset", 0), acc.get("count")
        if not _whole(offset) or not _whole(count) or count < 1:
            raise GlbError(f"accessor {i} has a negative offset or a count below 1")
        size = struct.calcsize(_COMPONENTS[acc["componentType"]]) * _WIDTH[acc["type"]]
        stride = view.get("byteStride") or size
        if not _whole(stride) or stride < size:
            raise GlbError(f"accessor {i}'s view has a stride of {stride!r} bytes, "
                           f"narrower than its {size}-byte elements")
        end = offset + stride * (count - 1) + size
        if end > view["byteLength"]:
            raise GlbError(f"accessor {i} runs to byte {end} of its view, past the view's {view['byteLength']}")


def _whole(value) -> bool:
    """A non-negative integer, as glTF's offsets, lengths, counts and indices are (never a bool or a float)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0

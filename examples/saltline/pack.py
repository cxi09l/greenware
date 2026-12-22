"""Compact a Greenware scene GLB for the web. Placements stay where they are.

    python programs/saltline/pack.py SCENE.glb OUT.glb[.gz]

Materials and images shared by name become one each. Pieces too small to see
from anywhere the player can stand, and faces buried inside other pieces, are
left out (`distance.py`), so an asset placed at several distances gets a lighter mesh
for the far ones. Normals and texture coordinates become normalised integers,
positions of compact meshes 16-bit integers under a node scale
(KHR_mesh_quantization), and colours 8-bit square roots of the linear value,
which the player squares again (`extras.colour` on the asset).
"""
import gzip
import hashlib
import json
import struct
import sys

import numpy as np

import distance

TYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read(path):
    data = open(path, "rb").read()
    n = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20+n])
    return doc, data[28+n:]


def values(doc, binary, index):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    kind, width = TYPES[a["componentType"]], WIDTH[a["type"]]
    start = view.get("byteOffset", 0)+a.get("byteOffset", 0)
    size = width*np.dtype(kind).itemsize
    stride = view.get("byteStride") or size
    if stride == size:
        return np.frombuffer(binary, kind, a["count"]*width, start).reshape(-1, width)
    raw = np.frombuffer(binary, np.uint8, (a["count"]-1)*stride+size, start)
    rows = np.lib.stride_tricks.as_strided(raw, (a["count"], size), (stride, 1))
    return rows.copy().view(kind).reshape(-1, width)


def rotation(q):
    x, y, z, w = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


class Writer:
    def __init__(self):
        self.blob = bytearray()
        self.views, self.accessors = [], []

    def view(self, data, target=None, stride=None):
        while len(self.blob) % 4:
            self.blob.append(0)
        view = dict(buffer=0, byteOffset=len(self.blob), byteLength=len(data))
        if target:
            view["target"] = target
        if stride:
            view["byteStride"] = stride
        self.blob += data
        self.views.append(view)
        return len(self.views)-1

    def accessor(self, array, kind, component, target, normalized=False, bounds=False):
        array = np.ascontiguousarray(array)
        stride = None
        data = array.tobytes()
        if target == 34962 and array.ndim == 2:
            size = array.shape[1]*array.dtype.itemsize
            if size % 4:
                stride = (size+3)//4*4
                padded = np.zeros((len(array), stride), np.uint8)
                padded[:, :size] = array.view(np.uint8).reshape(len(array), size)
                data = padded.tobytes()
            else:
                stride = size
        a = dict(bufferView=self.view(data, target, stride), componentType=component, count=len(array), type=kind)
        if normalized:
            a["normalized"] = True
        if bounds:
            a["min"] = array.min(0).tolist()
            a["max"] = array.max(0).tolist()
        self.accessors.append(a)
        return len(self.accessors)-1


def pack(source, target):
    doc, binary = read(source)
    out = Writer()

    images, image_of, seen = [], {}, {}
    for i, image in enumerate(doc.get("images", [])):
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        data = binary[start:start+view["byteLength"]]
        digest = hashlib.sha256(data).hexdigest()
        if digest not in seen:
            seen[digest] = len(images)
            images.append(dict(bufferView=out.view(data), mimeType=image["mimeType"]))
        image_of[i] = seen[digest]

    textures, texture_of, seen = [], {}, {}
    for i, texture in enumerate(doc.get("textures", [])):
        key = (image_of[texture["source"]], json.dumps(doc["samplers"][texture["sampler"]], sort_keys=True))
        if key not in seen:
            seen[key] = len(textures)
            textures.append(dict(source=key[0], sampler=0))
        texture_of[i] = seen[key]

    materials, material_of, seen = [], {}, {}
    for i, material in enumerate(doc["materials"]):
        material = json.loads(json.dumps(material))
        slots = [material.get("pbrMetallicRoughness", {}).get("baseColorTexture"), material.get("emissiveTexture"),
                 material.get("normalTexture"), material.get("occlusionTexture"),
                 material.get("pbrMetallicRoughness", {}).get("metallicRoughnessTexture")]
        for slot in slots:
            if slot:
                slot["index"] = texture_of[slot["index"]]
        key = json.dumps(material, sort_keys=True)
        if key not in seen:
            seen[key] = len(materials)
            materials.append(material)
        material_of[i] = seen[key]

    views = distance.viewpoints()
    loaded, meshes, made, nodes = {}, [], {}, []
    triangles_drawn = 0

    def load(number):
        """One source mesh: its parts joined by material, with each piece's size and what is buried."""
        if number in loaded:
            return loaded[number]
        mesh = doc["meshes"][number]
        joined = {}
        for part in mesh["primitives"]:
            joined.setdefault(material_of[part["material"]], []).append(part)
        groups = []
        for material, parts in joined.items():
            textured = "baseColorTexture" in materials[material].get("pbrMetallicRoughness", {})
            pos, nrm, col, uv, idx, offset = [], [], [], [], [], 0
            for part in parts:
                a = part["attributes"]
                p = values(doc, binary, a["POSITION"])
                pos.append(p)
                nrm.append(values(doc, binary, a["NORMAL"]))
                col.append(values(doc, binary, a["COLOR_0"]))
                if textured:
                    uv.append(values(doc, binary, a["TEXCOORD_0"]))
                idx.append(values(doc, binary, part["indices"]).astype(np.uint32).reshape(-1, 3)+offset)
                offset += len(p)
            groups.append(dict(material=material, kind=materials[material]["name"], pos=np.vstack(pos).astype(float),
                               nrm=np.vstack(nrm), col=np.vstack(col), uv=np.vstack(uv) if textured else None,
                               idx=np.vstack(idx), name=mesh.get("name", "")))
        # Buried faces: a box of any opaque material can hide a triangle of any other.
        base = np.cumsum([0]+[len(g["pos"]) for g in groups])
        pos = np.vstack([g["pos"] for g in groups])
        tri = np.vstack([g["idx"]+o for g, o in zip(groups, base)])
        label, width, centre, boxes = distance.describe(pos, tri)
        opaque = np.concatenate([np.full(len(g["idx"]), materials[g["material"]].get("alphaMode", "OPAQUE") == "OPAQUE")
                                 for g in groups])
        hidden = distance.buried(pos, tri, label, boxes, opaque)
        start = 0
        for g in groups:
            end = start+len(g["idx"])
            g["label"], g["hidden"] = label[start:end], hidden[start:end]
            start = end
        loaded[number] = groups, width, centre
        return loaded[number]

    def emit(number, survivors, name):
        """Write the mesh made of the surviving triangles of each material."""
        primitives, count = [], 0
        groups = loaded[number][0]
        lo = np.min([g["pos"][g["idx"][m]].reshape(-1, 3).min(0) for g, m in zip(groups, survivors) if m.any()], axis=0)
        hi = np.max([g["pos"][g["idx"][m]].reshape(-1, 3).max(0) for g, m in zip(groups, survivors) if m.any()], axis=0)
        extent = float((hi-lo).max())
        # 16 bits resolve half a millimetre over 30 m; larger meshes keep floats.
        step = extent/65000 if extent < 30 else None
        middle = (lo+hi)/2
        for g, mask in zip(groups, survivors):
            if not mask.any():
                continue
            used = np.unique(g["idx"][mask])
            remap = np.zeros(len(g["pos"]), np.uint32)
            remap[used] = np.arange(len(used))
            # Widest pieces first, so the player can draw just the head of the list from far away.
            coarse = distance.classes(g["kind"], loaded[number][1])[g["label"][mask]]
            order = np.argsort(coarse, kind="stable")
            index = remap[g["idx"][mask][order]].reshape(-1)
            pos = g["pos"][used]
            if step:
                stored = out.accessor(np.round((pos-middle)/step).astype(np.int16), "VEC3", 5122, 34962, bounds=True)
            else:
                stored = out.accessor(pos.astype(np.float32), "VEC3", 5126, 34962, bounds=True)
            colour = np.clip(g["col"][used].astype(float), 0, 1)
            colour[:, :3] = np.sqrt(colour[:, :3])
            attributes = dict(
                POSITION=stored,
                NORMAL=out.accessor(np.round(np.clip(g["nrm"][used], -1, 1)*127).astype(np.int8), "VEC3", 5120, 34962,
                                    normalized=True),
                COLOR_0=out.accessor(np.round(colour*255).astype(np.uint8), "VEC4", 5121, 34962, normalized=True))
            if g["uv"] is not None:
                uvs = g["uv"][used]
                if uvs.min() < -1e-4 or uvs.max() > 1+1e-4:
                    raise ValueError(f"texture coordinates outside 0..1 in {g['name']}")
                attributes["TEXCOORD_0"] = out.accessor(np.round(np.clip(uvs, 0, 1)*65535).astype(np.uint16), "VEC2",
                                                        5123, 34962, normalized=True)
            small = len(used) < 65535
            primitives.append(dict(attributes=attributes, material=g["material"], mode=4,
                                   extras={"detail": [int((coarse <= level).sum()) for level in range(len(distance.COARSE))]},
                                   indices=out.accessor(index.astype(np.uint16 if small else np.uint32), "SCALAR",
                                                        5123 if small else 5125, 34963)))
            count += len(index)//3
        meshes.append(dict(name=name, primitives=primitives))
        return len(meshes)-1, count, (middle, step) if step else None

    placed = {}
    for node in doc["nodes"]:
        if "mesh" in node:
            placed[node["mesh"]] = placed.get(node["mesh"], 0)+1

    for node in doc["nodes"]:
        node = dict(node)
        if "mesh" not in node:
            nodes.append(node)
            continue
        number = node["mesh"]
        groups, width, centre = load(number)
        turn = rotation(node.get("rotation", (0, 0, 0, 1)))
        at = np.array(node.get("translation", (0, 0, 0)), float)
        name = doc["meshes"][number].get("name", "")
        if placed[number] == 1:
            # A single copy: judge every piece where it actually stands.
            world = centre @ turn.T+at
            level = np.array([distance.band(distance.box_distance(views, p-.3, p+.3)) for p in world])
            signature = (number, "own")
        else:
            points = np.vstack([g["pos"] for g in groups]) @ turn.T+at
            level = np.full(len(width), distance.band(distance.box_distance(views, points.min(0), points.max(0))))
            signature = (number, int(level[0]))
        if signature not in made:
            near = np.array(distance.BANDS)[level]
            survivors = []
            for g in groups:
                ok = distance.keep(g["kind"], width, near)
                survivors.append(ok[g["label"]] & ~g["hidden"])
            made[signature] = emit(number, survivors, name if signature[1] in ("own", 0) else f"{name}.far{signature[1]}")
        mesh, count, quantised = made[signature]
        node["mesh"] = mesh
        triangles_drawn += count
        if quantised:
            middle, step = quantised
            node["translation"] = (at+turn @ middle).tolist()
            node["scale"] = [step]*3
        nodes.append(node)

    packed = dict(
        asset={**doc["asset"], "extras": {"colour": "sqrt"}}, scene=0, scenes=doc["scenes"], nodes=nodes,
        meshes=meshes, materials=materials,
        accessors=out.accessors, bufferViews=out.views, buffers=[dict(byteLength=len(out.blob))],
        extensionsUsed=sorted(set(doc.get("extensionsUsed", [])) | {"KHR_mesh_quantization"}),
        extensionsRequired=["KHR_mesh_quantization"])
    if images:
        packed.update(images=images, textures=textures,
                      samplers=[dict(magFilter=9729, minFilter=9987, wrapS=33071, wrapT=33071)])
    text = json.dumps(packed, separators=(",", ":")).encode()
    text += b" "*(-len(text) % 4)
    blob = bytes(out.blob)+b"\0"*(-len(out.blob) % 4)
    whole = (struct.pack("<III", 0x46546C67, 2, 28+len(text)+len(blob))+struct.pack("<II", len(text), 0x4E4F534A)
             + text+struct.pack("<II", len(blob), 0x004E4942)+blob)
    # A target ending in .gz is what the player downloads; no host setting is needed to keep it small.
    stored = gzip.compress(whole, 9, mtime=0) if str(target).endswith(".gz") else whole
    with open(target, "wb") as f:
        f.write(stored)
    return dict(meshes=len(meshes), materials=len(materials), images=len(images), triangles=triangles_drawn,
                bytes=len(whole), stored=len(stored))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(pack(sys.argv[1], sys.argv[2]))

"""Pack a built Saltline character into the smaller GLB the page loads.

    greenware build --program programs/saltline/redline.gw.py --params '{"detail":"web"}' --out out
    python scripts/saltline/pack_cast.py out/redline/redline.glb .local/saltline/cast/redline.glb

Needs NumPy. The copy differs from the bundle's GLB in five ways. The gloves node holds its mesh as a
child. Vertex data is stored in normalised small integers (KHR_mesh_quantization; positions stay float),
and vertices that are then identical are joined. The second texture coordinate, which nothing reads, is
dropped. The glow palette moves from the occlusion slot, where Greenware can carry it, to the emissive
slot. The record of the program that made it is left out.
"""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'examples' / 'saltline'))

# The player curls the fingers of meshes whose parent is named for this slot. With one material the
# slot is one mesh, so its node holds it as a child to keep that parent.
NESTED = ('gloves',)

FLOAT, BYTE, U8, U16, U32 = 5126, 5120, 5121, 5123, 5125
KINDS = {FLOAT: '<f4', BYTE: 'i1', U8: 'u1', U16: '<u2', U32: '<u4'}
WIDTHS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class Glb:
    """A GLB read into its JSON and arrays, or one being written."""

    def __init__(self, path=None):
        self.doc, self.blob = {'bufferViews': [], 'accessors': []}, bytearray()
        if path:
            raw = path.read_bytes()
            end = 20 + struct.unpack_from('<I', raw, 12)[0]
            self.doc, self.blob = json.loads(raw[20:end]), bytearray(raw[end + 8:])

    def bytes_of(self, view):
        record = self.doc['bufferViews'][view]
        start = record.get('byteOffset', 0)
        return bytes(self.blob[start:start + record['byteLength']]), record

    def read(self, index):
        import numpy as np

        accessor = self.doc['accessors'][index]
        data, view = self.bytes_of(accessor['bufferView'])
        width, kind = WIDTHS[accessor['type']], np.dtype(KINDS[accessor['componentType']])
        size = width * kind.itemsize
        stride = view.get('byteStride') or size
        start = accessor.get('byteOffset', 0)
        rows = b''.join(data[start + i * stride:start + i * stride + size] for i in range(accessor['count']))
        return np.frombuffer(rows, kind).reshape(accessor['count'], width)

    def view(self, data, **fields):
        self.blob.extend(b'\0' * (-len(self.blob) % 4))
        self.doc['bufferViews'].append(dict(buffer=0, byteOffset=len(self.blob), byteLength=len(data), **fields))
        self.blob.extend(data)
        return len(self.doc['bufferViews']) - 1

    def add(self, array, shape, component, *, target=34962, normalized=False, bounds=False):
        import numpy as np

        array = np.ascontiguousarray(array, KINDS[component])
        rows, fields = array, {} if target is None else {'target': target}
        size = array.shape[1] * array.dtype.itemsize
        if target == 34962 and size % 4:
            # Vertex attributes start on four bytes.
            rows = np.zeros((len(array), array.shape[1] + (4 - size % 4) // array.dtype.itemsize), array.dtype)
            rows[:, :array.shape[1]] = array
            fields['byteStride'] = rows.shape[1] * rows.dtype.itemsize
        record = dict(bufferView=self.view(rows.tobytes(), **fields), componentType=component,
                      count=len(array), type=shape)
        if normalized:
            record['normalized'] = True
        if bounds:
            record.update(min=array.min(axis=0).tolist(), max=array.max(axis=0).tolist())
        self.doc['accessors'].append(record)
        return len(self.doc['accessors']) - 1

    def write(self, path):
        self.blob.extend(b'\0' * (-len(self.blob) % 4))
        self.doc['buffers'] = [{'byteLength': len(self.blob)}]
        text = json.dumps(self.doc, separators=(',', ':')).encode()
        text += b' ' * (-len(text) % 4)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(struct.pack('<4sII', b'glTF', 2, 28 + len(text) + len(self.blob))
                         + struct.pack('<I4s', len(text), b'JSON') + text
                         + struct.pack('<I4s', len(self.blob), b'BIN\0') + bytes(self.blob))


def byte_weights(weights):
    """Skin weights as bytes that still add to exactly 255 on every vertex."""
    import numpy as np

    scaled = weights / weights.sum(axis=1)[:, None] * 255
    whole = np.floor(scaled).astype(int)
    order = np.argsort(-(scaled - whole), axis=1, kind='stable')
    rank = np.argsort(order, axis=1)
    return whole + (rank < (255 - whole.sum(axis=1))[:, None])


def welded(columns):
    """Vertices that are identical in every column, as (rows to keep, new index of every row).

    Kept rows stay in their first-seen order, which keeps the index stream cache-friendly.
    """
    import numpy as np

    rows = np.hstack([np.ascontiguousarray(c).view(np.uint8).reshape(len(c), -1) for c in columns])
    _, first, inverse = np.unique(rows, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    return first[order], rank[inverse.ravel()]


def _copy(source, target, index):
    """Carry one accessor across unchanged."""
    record = dict(source.doc['accessors'][index])
    array = source.read(index)
    record['bufferView'] = target.view(array.tobytes())
    record.pop('byteOffset', None)
    target.doc['accessors'].append(record)
    return len(target.doc['accessors']) - 1


def _indices(glb, array):
    component = U16 if array.max() < 65535 else U32
    return glb.add(array, 'SCALAR', component, target=34963)


def runtime_glb(source_path, target_path):
    """The bundle's GLB as the player loads it: small vertex data, glow where glTF keeps it."""
    import numpy as np
    from wardrobe import GLOW

    source, target = Glb(source_path), Glb()
    doc = source.doc
    for key in ('scene', 'scenes', 'nodes', 'skins', 'meshes', 'materials', 'textures', 'samplers', 'animations'):
        if key in doc:
            target.doc[key] = json.loads(json.dumps(doc[key]))
    target.doc['asset'] = {'version': '2.0', 'generator': doc['asset'].get('generator', '')}
    target.doc['extensionsUsed'] = ['KHR_materials_emissive_strength', 'KHR_mesh_quantization']
    target.doc['extensionsRequired'] = ['KHR_mesh_quantization']
    if 'images' in doc:
        target.doc['images'] = [{'mimeType': image['mimeType'],
                                 'bufferView': target.view(source.bytes_of(image['bufferView'])[0])}
                                for image in doc['images']]
    for skin in target.doc['skins']:
        skin['inverseBindMatrices'] = _copy(source, target, skin['inverseBindMatrices'])
    for animation in target.doc.get('animations', []):
        for sampler in animation['samplers']:
            sampler['input'] = _copy(source, target, sampler['input'])
            sampler['output'] = _copy(source, target, sampler['output'])
    for material in target.doc['materials']:
        if material['name'] == 'finish' and 'occlusionTexture' in material:
            material['emissiveTexture'] = {'index': material.pop('occlusionTexture')['index']}
            material['emissiveFactor'] = [1, 1, 1]
            material.setdefault('extensions', {})['KHR_materials_emissive_strength'] = {'emissiveStrength': GLOW}
    for mesh in target.doc['meshes']:
        for primitive in mesh['primitives']:
            old = primitive['attributes']
            normal = source.read(old['NORMAL'])
            material = json.dumps(doc['materials'][primitive['material']])
            # name: (array, glTF type, component type, normalised)
            columns = {'POSITION': (source.read(old['POSITION']), 'VEC3', FLOAT, False),
                       'NORMAL': (np.round(normal * 127).astype('i1'), 'VEC3', BYTE, True),
                       'JOINTS_0': (source.read(old['JOINTS_0']).astype('u1'), 'VEC4', U8, False),
                       'WEIGHTS_0': (byte_weights(source.read(old['WEIGHTS_0']).astype(float)).astype('u1'),
                                     'VEC4', U8, True)}
            if 'COLOR_0' in old:
                color = source.read(old['COLOR_0'])
                columns['COLOR_0'] = (np.round(np.clip(color, 0, 1) * 65535).astype('<u2'),
                                      doc['accessors'][old['COLOR_0']]['type'], U16, True)
            if 'TEXCOORD_0' in old and 'Texture' in material:
                uv = source.read(old['TEXCOORD_0'])
                columns['TEXCOORD_0'] = (np.round(np.clip(uv, 0, 1) * 65535).astype('<u2'), 'VEC2', U16, True)
            keep, inverse = welded([array for array, *_ in columns.values()])
            primitive['attributes'] = {
                name: target.add(array[keep], shape, component, normalized=normalized, bounds=name == 'POSITION')
                for name, (array, shape, component, normalized) in columns.items()}
            primitive['indices'] = _indices(target, inverse[source.read(primitive['indices'])])
    nodes = target.doc['nodes']
    for node in list(nodes):
        if node.get('name') in NESTED and 'mesh' in node:
            nodes.append({'name': node['name'] + '_mesh', 'mesh': node.pop('mesh'), 'skin': node.pop('skin')})
            node['children'] = [*node.get('children', []), len(nodes) - 1]
    target.write(target_path)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python scripts/saltline/pack_cast.py BUILT.glb OUT.glb')
    runtime_glb(Path(sys.argv[1]), Path(sys.argv[2]))

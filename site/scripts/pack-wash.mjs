// Pack the Dove Wash ground for the ride. Run from site/ after wash_textures.py:
//   node scripts/pack-wash.mjs .local/wash
// The inspector keeps the reviewed originals. The ride never draws the full rock and
// gravel, so this file holds the reduced surfaces that dove-batches.js would make.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { MeshoptEncoder as encoder, MeshoptSimplifier } from 'meshoptimizer'
import { groundIndices } from '../src/dove-batches.js'

const textures = process.argv[2]
assert(textures, 'Provide the folder that wash_textures.py wrote')
await Promise.all([encoder.ready, MeshoptSimplifier.ready])
const digest = data => createHash('sha256').update(data).digest('hex')
const { media } = JSON.parse(readFileSync('public/library/workshops.json', 'utf8'))
const width = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }

function pack(id, key) {
  const raw = Buffer.concat(media[key].model.map(url => readFileSync('public' + url)))
  const size = raw.readUInt32LE(12)
  const doc = JSON.parse(raw.subarray(20, 20 + size).toString()), body = raw.subarray(28 + size)
  const read = index => {
    const a = doc.accessors[index], v = doc.bufferViews[a.bufferView]
    const Type = { 5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array }[a.componentType]
    const start = (v.byteOffset ?? 0) + (a.byteOffset ?? 0), length = a.count * width[a.type] * Type.BYTES_PER_ELEMENT
    assert(!v.byteStride || v.byteStride === width[a.type] * Type.BYTES_PER_ELEMENT)
    return new Type(new Uint8Array(body.subarray(start, start + length)).buffer)
  }
  const chunks = [], views = [], accessors = []
  let used = 0, fallback = 0
  function put(bytes, view = {}) {
    const pad = -used & 3
    if (pad) { chunks.push(Buffer.alloc(pad)); used += pad }
    chunks.push(Buffer.from(bytes))
    views.push({ buffer: 0, byteOffset: used, byteLength: bytes.length, ...view })
    used += bytes.length
    return views.length - 1
  }
  // Every view names the space it needs after decoding, in a buffer that holds no data.
  function meshopt(encoded, count, stride, mode, filter, target) {
    put(encoded)
    const { byteOffset, byteLength } = views.pop()
    views.push({
      buffer: 1, byteOffset: fallback, byteLength: count * stride, target,
      ...(mode === 'ATTRIBUTES' ? { byteStride: stride } : {}),
      extensions: { EXT_meshopt_compression: { buffer: 0, byteOffset, byteLength, byteStride: stride, count, mode, ...(filter ? { filter } : {}) } },
    })
    fallback += count * stride + (-(count * stride) & 3)
    return views.length - 1
  }
  function attribute(name, source, count, items) {
    if (name === 'NORMAL' || name === 'TANGENT') {
      const four = new Float32Array(count * 4)
      for (let i = 0; i < count; i++) for (let k = 0; k < 4; k++) four[4 * i + k] = k < items ? source[items * i + k] : 0
      const bytes = encoder.encodeFilterOct(four, count, 8, 12)
      accessors.push({ bufferView: meshopt(encoder.encodeGltfBuffer(bytes, count, 8, 'ATTRIBUTES'), count, 8, 'ATTRIBUTES', 'OCTAHEDRAL', 34962),
        componentType: 5122, normalized: true, count, type: items === 4 ? 'VEC4' : 'VEC3' })
    } else if (name === 'COLOR_0') {
      const bytes = new Uint8Array(Uint16Array.from(source, v => Math.round(Math.min(1, Math.max(0, v)) * 65535)).buffer)
      accessors.push({ bufferView: meshopt(encoder.encodeGltfBuffer(bytes, count, 8, 'ATTRIBUTES'), count, 8, 'ATTRIBUTES', undefined, 34962),
        componentType: 5123, normalized: true, count, type: 'VEC4' })
    } else {
      // Floats stay in metres. The road, joins and markers are edited at load.
      const bytes = encoder.encodeFilterExp(source, count, 4 * items, name === 'POSITION' ? 17 : 14, 'Separate')
      const entry = { bufferView: meshopt(encoder.encodeGltfBuffer(bytes, count, 4 * items, 'ATTRIBUTES'), count, 4 * items, 'ATTRIBUTES', 'EXPONENTIAL', 34962),
        componentType: 5126, count, type: 'VEC' + items }
      if (name === 'POSITION') {
        entry.min = [0, 1, 2].map(k => { let v = Infinity; for (let i = k; i < source.length; i += 3) v = Math.min(v, source[i]); return v - 1e-3 })
        entry.max = [0, 1, 2].map(k => { let v = -Infinity; for (let i = k; i < source.length; i += 3) v = Math.max(v, source[i]); return v + 1e-3 })
      }
      accessors.push(entry)
    }
    return accessors.length - 1
  }
  const meshes = doc.meshes.map(mesh => ({ name: mesh.name, primitives: mesh.primitives.map(p => {
    const mat = doc.materials[p.material], pbr = mat.pbrMetallicRoughness
    const textured = mat.normalTexture || pbr.baseColorTexture || pbr.metallicRoughnessTexture
    const position = read(p.attributes.POSITION)
    let index = Uint32Array.from(read(p.indices))
    if (['quartz', 'grit'].includes(mat.name)) index = groundIndices(MeshoptSimplifier, mat.name, index, position)
    // Drop the vertices the reduced surface leaves unused and order both for the GPU.
    const [remap, count] = encoder.reorderMesh(index, true, true)
    const attributes = {}
    for (const [name, at] of Object.entries(p.attributes)) {
      if (name === 'TEXCOORD_1' || name === 'TEXCOORD_0' && !textured || name === 'TANGENT' && !mat.normalTexture) continue
      const items = width[doc.accessors[at].type], source = read(at), next = new Float32Array(count * items)
      for (let i = 0; i < remap.length; i++) if (remap[i] !== 0xffffffff)
        for (let k = 0; k < items; k++) next[remap[i] * items + k] = source[i * items + k]
      attributes[name] = attribute(name, next, count, items)
    }
    const small = count < 65536, bytes = new Uint8Array((small ? Uint16Array.from(index) : index).buffer, 0, index.length * (small ? 2 : 4))
    const stride = small ? 2 : 4
    accessors.push({ bufferView: meshopt(encoder.encodeGltfBuffer(bytes, index.length, stride, 'TRIANGLES'), index.length, stride, 'TRIANGLES', undefined, 34963),
      componentType: small ? 5123 : 5125, count: index.length, type: 'SCALAR' })
    return { attributes, indices: accessors.length - 1, material: p.material }
  }) }))
  const images = doc.images.map(image => {
    const v = doc.bufferViews[image.bufferView], start = v.byteOffset ?? 0
    const webp = readFileSync(join(textures, digest(body.subarray(start, start + v.byteLength)).slice(0, 20) + '.webp'))
    return { bufferView: put(webp), mimeType: 'image/webp' }
  })
  // Count every placement, as the other models do.
  const placed = doc.nodes.flatMap(n => n.mesh === undefined ? [] : meshes[n.mesh].primitives)
  const triangles = placed.reduce((sum, p) => sum + accessors[p.indices].count, 0) / 3
  const extensions = ['EXT_meshopt_compression', 'EXT_texture_webp', 'KHR_mesh_quantization']
  const next = {
    asset: { version: '2.0', generator: doc.asset.generator }, extensionsUsed: extensions, extensionsRequired: extensions,
    scene: doc.scene, scenes: doc.scenes.map(({ name, nodes }) => ({ name, nodes })),
    nodes: doc.nodes.map(({ extras, extensions: _, ...node }) => node), meshes, materials: doc.materials.map(({ extras, ...m }) => m),
    textures: doc.textures.map(({ source, sampler }) => ({ sampler, extensions: { EXT_texture_webp: { source } } })),
    samplers: doc.samplers, images, accessors, bufferViews: views,
  }
  const bin = Buffer.concat(chunks, used + (-used & 3))
  next.buffers = [{ byteLength: bin.length }, { byteLength: fallback, extensions: { EXT_meshopt_compression: { fallback: true } } }]
  let text = Buffer.from(JSON.stringify(next))
  text = Buffer.concat([text, Buffer.alloc(-text.length & 3, 32)])
  const head = Buffer.alloc(20), mid = Buffer.alloc(8)
  const total = 28 + text.length + bin.length
  ;[0x46546c67, 2, total, text.length, 0x4e4f534a].forEach((v, i) => head.writeUInt32LE(v, 4 * i))
  mid.writeUInt32LE(bin.length, 0); mid.writeUInt32LE(0x004e4942, 4)
  const file = Buffer.concat([head, text, mid, bin]), sha256 = digest(file)
  assert(file.length < 25 * 1024 * 1024)
  mkdirSync('public/models', { recursive: true })
  const name = `${id}-${sha256.slice(0, 12)}.glb`
  writeFileSync('public/models/' + name, file)
  writeFileSync(`src/data/${id}.model.json`, JSON.stringify({ file: name, sha256, bytes: file.length, triangles,
    primitives: placed.length, joints: 0, clips: [] }) + '\n')
  console.log(id, `${(raw.length / 1e6).toFixed(1)} -> ${(file.length / 1e6).toFixed(1)} MB`, triangles, 'triangles')
}
pack('wash', 'local:dove/dove')
pack('runoff', 'runoff')

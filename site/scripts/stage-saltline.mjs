// Stage Saltline. Run from site/, after stage-examples.mjs:
//   node scripts/stage-saltline.mjs TOWN.glb.gz CAST_FOLDER GALLERY_FOLDER
// TOWN is what examples/saltline/pack.py wrote. CAST_FOLDER holds redline.glb and afterglow.glb from
// scripts/saltline/pack_cast.py. GALLERY_FOLDER holds one built GLB and one reviewed JPEG for each
// saltline entry in the example index, named for the program.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { gunzipSync } from 'node:zlib'
import { displaySources, spaced } from './sources.mjs'

const [town, cast, gallery] = process.argv.slice(2)
assert(town && cast && gallery, 'Provide the packed town, the cast folder and the gallery folder')
const digest = data => createHash('sha256').update(data).digest('hex')
const LIMIT = 25 * 1024 * 1024
const width = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 }
const size = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 }

function parse(raw) {
  assert.equal(raw.readUInt32LE(0), 0x46546c67)
  assert.equal(raw.readUInt32LE(8), raw.length)
  const n = raw.readUInt32LE(12)
  return { doc: JSON.parse(raw.subarray(20, 20 + n).toString()), body: raw.subarray(28 + n) }
}
function assemble(doc, body) {
  let text = Buffer.from(JSON.stringify(doc))
  text = Buffer.concat([text, Buffer.alloc(-text.length & 3, 32)])
  const head = Buffer.alloc(20), mid = Buffer.alloc(8)
  ;[0x46546c67, 2, 28 + text.length + body.length, text.length, 0x4e4f534a].forEach((v, i) => head.writeUInt32LE(v, 4 * i))
  mid.writeUInt32LE(body.length, 0)
  mid.writeUInt32LE(0x004e4942, 4)
  return Buffer.concat([head, text, mid, body])
}
/** Drop the notes that name the build. */
function plain(value) {
  if (Array.isArray(value)) return value.map(plain)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).filter(([key]) => key !== 'extras').map(([key, v]) => [key, plain(v)]))
}

/** A smaller copy that every glTF reader opens: 16-bit colours, weights and indices where they
 * fit, and no second UV set, which no material reads. Positions and normals stay as built. */
function compact(raw) {
  const { doc: before, body } = parse(raw), doc = plain(before)
  const chunks = [], views = [], accessors = [], moved = new Map()
  let used = 0
  function put(bytes, fields = {}) {
    const pad = -used & 3
    if (pad) { chunks.push(Buffer.alloc(pad)); used += pad }
    chunks.push(Buffer.from(bytes))
    views.push({ buffer: 0, byteOffset: used, byteLength: bytes.length, ...fields })
    used += bytes.length
    return views.length - 1
  }
  function carry(index, use) {
    const key = index + ' ' + use
    if (moved.has(key)) return moved.get(key)
    const a = doc.accessors[index], v = doc.bufferViews[a.bufferView], step = width[a.type] * size[a.componentType]
    assert(!a.sparse && (!v.byteStride || v.byteStride === step), 'Expected tightly packed data')
    const start = (v.byteOffset ?? 0) + (a.byteOffset ?? 0), bytes = body.subarray(start, start + a.count * step)
    const next = { ...a }
    delete next.byteOffset
    let data = bytes
    const floats = () => new Float32Array(new Uint8Array(bytes).buffer)
    if (use === 'share' && a.componentType === 5126) {
      const source = floats()
      if (source.every(x => x >= 0 && x <= 1)) {
        data = new Uint8Array(Uint16Array.from(source, x => Math.round(x * 65535)).buffer)
        Object.assign(next, { componentType: 5123, normalized: true })
        delete next.min
        delete next.max
      }
    } else if (use === 'index' && a.componentType === 5125) {
      const source = new Uint32Array(new Uint8Array(bytes).buffer)
      if (source.every(x => x < 65535)) {
        data = new Uint8Array(Uint16Array.from(source).buffer)
        next.componentType = 5123
        delete next.min
        delete next.max
      }
    }
    next.bufferView = put(data, use === 'other' ? {} : { target: use === 'index' ? 34963 : 34962 })
    accessors.push(next)
    moved.set(key, accessors.length - 1)
    return accessors.length - 1
  }
  for (const mesh of doc.meshes) for (const p of mesh.primitives) {
    const material = JSON.stringify(doc.materials?.[p.material] ?? {})
    assert(!material.includes('"texCoord":1') && !p.targets)
    p.attributes = Object.fromEntries(Object.entries(p.attributes).filter(([name]) => name !== 'TEXCOORD_1')
      .map(([name, at]) => [name, carry(at, /^(COLOR|WEIGHTS)_/.test(name) ? 'share' : 'vertex')]))
    p.indices = carry(p.indices, 'index')
  }
  for (const skin of doc.skins ?? []) if (skin.inverseBindMatrices !== undefined) skin.inverseBindMatrices = carry(skin.inverseBindMatrices, 'other')
  for (const animation of doc.animations ?? []) for (const s of animation.samplers) {
    s.input = carry(s.input, 'other')
    s.output = carry(s.output, 'other')
  }
  for (const image of doc.images ?? []) {
    const v = before.bufferViews[image.bufferView]
    image.bufferView = put(body.subarray(v.byteOffset ?? 0, (v.byteOffset ?? 0) + v.byteLength))
  }
  Object.assign(doc, { accessors, bufferViews: views })
  const data = Buffer.concat(chunks, used + (-used & 3))
  doc.buffers = [{ byteLength: data.length }]
  return assemble(doc, data)
}

function describe(id, raw) {
  const { doc, body } = parse(raw), file = assemble(plain(doc), body), sha256 = digest(file)
  assert(file.length < LIMIT)
  const parts = doc.nodes.flatMap(n => n.mesh === undefined ? [] : doc.meshes[n.mesh].primitives)
  const name = `${id}-${sha256.slice(0, 12)}.glb`
  mkdirSync('public/models', { recursive: true })
  writeFileSync('public/models/' + name, file)
  writeFileSync(`src/data/${id}.model.json`, JSON.stringify({
    file: name, sha256, bytes: file.length,
    triangles: parts.reduce((sum, p) => sum + doc.accessors[p.indices].count, 0) / 3, primitives: parts.length,
    joints: new Set((doc.skins ?? []).flatMap(s => s.joints)).size, clips: (doc.animations ?? []).map(a => a.name),
    textures: doc.images?.length ?? 0,
  }) + '\n')
  console.log(id, (file.length / 1e6).toFixed(1), 'MB')
  return name
}

const packed = readFileSync(town), scene = packed[0] === 0x1f ? gunzipSync(packed) : packed
// The player squares the colours again. See assembled/index.ts.
const { asset, meshes } = parse(scene).doc
assert.equal(asset.extras?.colour, 'sqrt', 'Pack the town with examples/saltline/pack.py')
const file = describe('saltline', scene)
// pack.py notes how many triangles of each part to draw from afar. A delivered GLB carries no
// notes, so they travel in the page's own code: one list per mesh, one entry per part.
const detail = meshes.map(mesh => mesh.primitives.map(p => p.extras?.detail))
assert(detail.flat().every(row => row?.length === 3), 'The packed town lacks its distance table')
writeFileSync('src/data/saltline.detail.json', JSON.stringify({ file, detail }) + '\n')
for (const name of ['redline', 'afterglow']) describe(name, readFileSync(join(cast, name + '.glb')))

const output = 'public/library'
mkdirSync(output, { recursive: true })
function stage(data, ext) {
  assert(data.length && data.length < LIMIT, 'Unexpected size')
  const name = digest(data).slice(0, 20) + ext
  writeFileSync(join(output, name), data)
  return '/library/' + name
}
const media = JSON.parse(readFileSync(join(output, 'index.json'), 'utf8'))
for (const id of Object.keys(media)) if (/^example:saltline(\/|$)/.test(id)) delete media[id]
const { examples } = JSON.parse(readFileSync('../examples/index.json', 'utf8'))
let before = 0, after = 0
for (const row of examples.filter(r => r.entry.startsWith('saltline/'))) {
  const name = row.entry.split('/')[1].split('.')[0]
  const raw = readFileSync(join(gallery, name + '.glb')), small = compact(raw)
  before += raw.length
  after += small.length
  media[row.id] = { model: stage(small, '.glb'), part: '', poster: stage(readFileSync(join(gallery, name + '.jpg')), '.jpg') }
  if (row.tags[0] === 'scene') console.log(name, 'download', (raw.length / 1e6).toFixed(1), '->', (small.length / 1e6).toFixed(1), 'MB')
}
writeFileSync(join(output, 'index.json'), JSON.stringify(media, null, 2) + '\n')
writeFileSync(join(output, 'sources.json'),
  JSON.stringify(Object.fromEntries(Object.entries(displaySources()).map(([path, text]) => [path, spaced(path, text)]))))
console.log('All downloads', (before / 1e6).toFixed(1), '->', (after / 1e6).toFixed(1), 'MB')

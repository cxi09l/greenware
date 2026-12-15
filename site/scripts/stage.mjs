// Run from site/. Only the GLB crosses into public/. Keep the build and report private.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile, rename, stat } from 'node:fs/promises'
import { join } from 'node:path'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'

const [, , id, source, folder] = process.argv
assert(['tides', 'figure', 'vault', 'aurelian', 'dock', 'sparse'].includes(id) && source && folder,
  'Usage: node scripts/stage.mjs ID ORIGINAL_GLB OPTIMIZER_OUTPUT_FOLDER')
const digest = data => createHash('sha256').update(data).digest('hex')
const report = JSON.parse(await readFile(join(folder, 'report.json'), 'utf8'))
assert.equal(report.format, 'greenware-web-1')
assert.match(report.file, /^[A-Za-z0-9_-]+\.glb$/)
const raw = await readFile(source)
const web = await readFile(join(folder, report.file))
assert.equal(web.length, report.output_bytes)
assert.equal(digest(raw), report.source_sha256)
assert.equal(digest(web), report.sha256)
assert(web.length < 25 * 1024 * 1024, 'A static file must fit the deployment limit')
await MeshoptDecoder.ready

function parse(buf) {
  assert.equal(buf.readUInt32LE(0), 0x46546c67)
  assert.equal(buf.readUInt32LE(4), 2)
  assert.equal(buf.readUInt32LE(8), buf.length)
  const n = buf.readUInt32LE(12)
  const doc = JSON.parse(buf.subarray(20, 20+n).toString())
  const bytes = buf.subarray(28+n)
  const cache = new Map()
  function read(index) {
    if (cache.has(index)) return cache.get(index)
    const a = doc.accessors[index]
    const v = doc.bufferViews[a.bufferView]
    assert(!a.byteOffset && !a.sparse)
    const ext = v.extensions?.EXT_meshopt_compression
    const span = ext ?? v
    assert.equal(span.buffer, 0)
    const start = span.byteOffset ?? 0
    let data = bytes.subarray(start, start+span.byteLength)
    if (ext) {
      const dst = Buffer.alloc(v.byteLength)
      MeshoptDecoder.decodeGltfBuffer(dst, ext.count, ext.byteStride, data, ext.mode, ext.filter)
      data = dst
    }
    assert.equal(data.length, v.byteLength)
    cache.set(index, data)
    return data
  }
  return {doc, read}
}
const original = parse(raw)
const delivery = parse(web)
const a = original.doc, b = delivery.doc
assert.equal(b.asset.generator, a.asset.generator)
assert.match(b.asset.generator, /^Greenware /)
function review(value) {
  if (!value || typeof value !== 'object') return
  for (const [key, child] of Object.entries(value)) {
    assert(!['uri', 'extras', 'recipe', 'history', 'sourcePath'].includes(key), 'Unexpected metadata ' + key)
    review(child)
  }
}
review(b)
for (const item of ['nodes', 'scenes', 'scene']) {
  const publicShape = JSON.parse(JSON.stringify(a[item], (key, value) => key === 'extras' ? undefined : value))
  assert.deepEqual(b[item], publicShape)
}
let exact = 0, shaded = 0, maxAngle = 0
function verify(i, j, field) {
  const old = a.accessors[i], next = b.accessors[j]
  assert.equal(old.count, next.count)
  assert.equal(old.type, next.type)
  const left = original.read(i), right = delivery.read(j)
  if (left.equals(right)) {
    assert.equal(old.componentType, next.componentType)
    assert.equal(old.normalized, next.normalized)
    exact++
    return
  }
  assert.equal(report.profile, 'compact')
  assert.equal(old.componentType, 5126)
  if (field === 'COLOR_0') {
    assert.equal(next.componentType, 5123)
    assert(next.normalized)
    for (let k=0; k<old.count*4; k++) {
      const change = Math.abs(left.readFloatLE(k*4)-right.readUInt16LE(k*2)/65535)
      assert(change <= 0.5/65535 + 1e-12)
      if (k%4 === 3) assert.equal(change, 0)
    }
  } else {
    assert(field === 'TANGENT' || field === 'NORMAL')
    assert.equal(next.componentType, 5126)
    const length = field === 'TANGENT' ? 16 : 12
    for (let k=0; k<left.length; k+=length) {
      let xx=0, yy=0, xy=0
      for (let t=k; t<k+12; t+=4) {
        const l = left.readFloatLE(t), r = right.readFloatLE(t)
        xx += l*l
        yy += r*r
        xy += l*r
      }
      if (length === 16) assert.equal(left.readFloatLE(k+12), right.readFloatLE(k+12))
      maxAngle = Math.max(maxAngle, Math.acos(Math.min(1, xy/Math.sqrt(xx*yy)))*180/Math.PI)
    }
    assert(maxAngle < .004)
  }
  shaded++
}
assert.equal(a.meshes.length, b.meshes.length)
a.meshes.forEach((m,i) => {
  assert.equal(m.primitives.length, b.meshes[i].primitives.length)
  m.primitives.forEach((p,k) => {
    const q = b.meshes[i].primitives[k]
    assert.equal(p.material, q.material)
    assert.deepEqual(Object.keys(p.attributes).sort(), Object.keys(q.attributes).sort())
    verify(p.indices,q.indices,'indices')
    Object.keys(p.attributes).forEach(key => verify(p.attributes[key],q.attributes[key],key))
  })
})
assert.equal(a.skins?.length,b.skins?.length)
a.skins?.forEach((skin,i) => {
  assert.deepEqual(skin.joints, b.skins[i].joints)
  verify(skin.inverseBindMatrices, b.skins[i].inverseBindMatrices,'bind')
})
const keep = (a.animations ?? []).filter(c => c.name !== 'test')
assert.deepEqual(keep.map(c=>c.name), (b.animations ?? []).map(c=>c.name))
keep.forEach((clip,i) => {
  const loaded = b.animations[i]
  assert.deepEqual(clip.channels,loaded.channels)
  assert.equal(clip.samplers.length,loaded.samplers.length)
  clip.samplers.forEach((sampler,k) => {
    const next = loaded.samplers[k]
    assert.equal(sampler.interpolation,next.interpolation)
    verify(sampler.input,next.input,'time')
    verify(sampler.output,next.output,'pose')
  })
})
// A staging directory may be the only surviving copy. Preserve each revision
// and let the production builder explicitly allow only the selected models.
await mkdir('public/models',{recursive:true})
await mkdir('src/data',{recursive:true})
const file = id+'-'+report.sha256.slice(0,12)+'.glb'
const location = join('public','models',file)
if (await stat(location).catch(()=>false)) assert.equal(digest(await readFile(location)),report.sha256)
else await writeFile(location,web,{flag:'wx'})
const row = {file, sha256: report.sha256, bytes:web.length, triangles:report.triangles, primitives:report.draws,
  joints:report.joints, clips:report.animations, textures:report.rgba_mip_bytes}
const entry = join('src','data',id+'.model.json')
await writeFile(entry+'.tmp',JSON.stringify(row)+'\n')
await rename(entry+'.tmp',entry)
console.log(id, {exact, shaded, maxAngle}, row)

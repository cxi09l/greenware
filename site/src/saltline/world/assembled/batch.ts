// Turns the scene's placed assets into a few large meshes: one for each shared
// material in each stretch of the town. Also gathers what can be walked on.
import { Box3, BufferAttribute, BufferGeometry, Mesh, Vector3, type Material, type MeshStandardMaterial, type Object3D } from 'three'
import { roles, type Kind } from './materials.ts'

/** Stretches of the town by distance down the street (world -Z), so the far ones can be culled.
 * The first holds what stands behind the top of the street, which the view downhill never sees. */
const STRETCHES = [12, -28, -95, -200, -700]
const stretch = (z: number) => {
  let i = 0
  while (i < STRETCHES.length && z < STRETCHES[i]) i++
  return i
}

/** Vertex colour alpha below this marks a piece too slight to stand on (see kit.py). */
const SOLID = .95

/** Bob of a moored or anchored boat: pivot x, pivot z, phase, height. */
export type Bob = [number, number, number, number]

type Piece = { mesh: Mesh; position: Float32Array; role: (typeof roles)[string]; bob?: Bob }

/** A stretch holding fewer triangles than this of an opaque kind joins its neighbour: a draw costs more than it culls. */
const SMALL = 6000
/** Kinds with so little in them that one draw each serves the whole town. */
const WHOLE_TOWN = new Set<Kind>(['vines', 'bloom', 'glazing', 'shade', 'halo'])

class Bucket {
  vertices = 0
  /** Triangles by how far they are worth drawing: list 0 from anywhere, the last only close by (see pack.py). */
  detail: [number[], number[], number[], number[]] = [[], [], [], []]
  sources: { piece: Piece; from: number; to: number }[] = []
}

/** Reads any attribute, normalised or interleaved, as plain floats. */
function floats(attribute: BufferAttribute | import('three').InterleavedBufferAttribute, size: number) {
  const out = new Float32Array(attribute.count * size)
  for (let i = 0; i < attribute.count; i++) for (let k = 0; k < size; k++) out[i * size + k] = attribute.getComponent(i, k)
  return out
}

export type Batch = { mesh: Mesh; kind: Kind; stretch: number; moving: boolean }

const size = (bucket: Bucket) => bucket.detail.reduce((n, list) => n + list.length, 0)

function merge(into: Bucket, from: Bucket) {
  const offset = into.vertices
  for (const s of from.sources) into.sources.push({ piece: s.piece, from: s.from, to: s.to + offset })
  from.detail.forEach((list, level) => { for (const i of list) into.detail[level].push(i + offset) })
  into.vertices += from.vertices
}

/** Fold the slight buckets into larger ones of the same kind, working from the far end up the town. */
function gather(buckets: Map<string, Bucket>) {
  for (let where = STRETCHES.length; where >= 0; where--) for (const key of [...buckets.keys()]) {
    const [kind, at] = key.split('|') as [Kind, string]
    if (at !== String(where)) continue
    const bucket = buckets.get(key)!
    if (!WHOLE_TOWN.has(kind) && size(bucket) >= SMALL * 3) continue
    const other = [...buckets.keys()].filter(k => k !== key && k.startsWith(`${kind}|`) && !k.endsWith('|boats'))
      .sort((p, q) => Math.abs(Number(p.split('|')[1]) - where) - Math.abs(Number(q.split('|')[1]) - where))[0]
    if (!other) continue
    merge(buckets.get(other)!, bucket)
    buckets.delete(key)
  }
}

/** `rooted` is true when the file holds square roots of the vertex colours (see pack.py). */
export function batch(placements: Object3D[], shared: Record<Kind, Material>, bobbing: (key: string) => Bob | undefined, rooted = false) {
  const buckets = new Map<string, Bucket>()
  const walk = new Map<string, number[]>()
  const a = new Vector3(), b = new Vector3(), c = new Vector3()

  for (const placement of placements) {
    const bob = bobbing(placement.name)
    placement.updateMatrixWorld(true)
    placement.traverse(object => {
      if (!(object instanceof Mesh)) return
      const material = object.material as MeshStandardMaterial
      const role = roles[material.name]
      if (!role) throw new Error('Unknown material ' + material.name)
      const geometry = object.geometry as BufferGeometry
      const source = geometry.getAttribute('position')
      const position = new Float32Array(source.count * 3)
      for (let i = 0; i < source.count; i++) a.fromBufferAttribute(source, i).applyMatrix4(object.matrixWorld).toArray(position, i * 3)
      const piece: Piece = { mesh: object, position, role, bob }
      const index = geometry.index!
      const colour = geometry.getAttribute('color')
      // How many of its triangles (widest first) belong to each coarser set.
      const heads = (geometry.userData.detail as number[] | undefined) ?? []
      // Vertex numbers this piece already has in each bucket.
      const seen = new Map<string, Int32Array>()
      for (let t = 0; t < index.count; t += 3) {
        const corners = [index.getX(t), index.getX(t + 1), index.getX(t + 2)]
        a.fromArray(position, corners[0] * 3)
        b.fromArray(position, corners[1] * 3)
        c.fromArray(position, corners[2] * 3)
        const z = (a.z + b.z + c.z) / 3
        const key = bob ? `${role.kind}|boats` : `${role.kind}|${stretch(z)}`
        let bucket = buckets.get(key)
        if (!bucket) buckets.set(key, bucket = new Bucket())
        let map = seen.get(key)
        if (!map) seen.set(key, map = new Int32Array(source.count).fill(-1))
        for (const v of corners) {
          if (map[v] < 0) {
            map[v] = bucket.vertices++
            bucket.sources.push({ piece, from: v, to: map[v] })
          }
          bucket.detail[heads.filter(n => t / 3 >= n).length].push(map[v])
        }
        // Walkable ground: substantial opaque triangles that reach the playable street and quay. A slab's
        // corners may lie far outside, so judge the whole triangle, not one corner.
        if (role.kind === 'solid' && !bob && Math.max(a.z, b.z, c.z) > -290 && Math.min(a.x, b.x, c.x) < 150 && Math.max(a.x, b.x, c.x) > -150 && (colour.itemSize < 4 || colour.getW(corners[0]) >= SOLID)) {
          const tile = `${Math.floor((a.x + b.x + c.x) / 48)},${Math.floor(z / 16)}`
          let list = walk.get(tile)
          if (!list) walk.set(tile, list = [])
          list.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z)
        }
      }
    })
  }

  gather(buckets)
  const batches: Batch[] = []
  const cache = new Map<BufferGeometry, { normal: Float32Array; colour: Float32Array; uv?: Float32Array }>()
  const arrays = (geometry: BufferGeometry) => {
    let found = cache.get(geometry)
    if (!found) cache.set(geometry, found = {
      normal: floats(geometry.getAttribute('normal') as BufferAttribute, 3),
      colour: floats(geometry.getAttribute('color') as BufferAttribute, 3),
      uv: geometry.hasAttribute('uv') ? floats(geometry.getAttribute('uv') as BufferAttribute, 2) : undefined,
    })
    return found
  }
  const normal = new Vector3()
  for (const [key, bucket] of buckets) {
    const [name, where] = key.split('|')
    const kind = name as Kind
    const n = bucket.vertices
    const painted = kind === 'solid' || kind === 'double'
    const textured = kind === 'needles' || kind === 'vines' || kind === 'bloom' || kind === 'shade' || kind === 'halo'
    const position = new Float32Array(n * 3)
    const normals = new Int8Array(n * 3)
    const colours = new Uint16Array(n * 3)
    const surf = painted ? new Uint8Array(n * 4) : undefined
    const uvs = textured ? new Uint16Array(n * 2) : undefined
    const bobs = where === 'boats' ? new Float32Array(n * 4) : undefined
    let last: Piece | undefined, data = undefined as ReturnType<typeof arrays> | undefined
    let matrix = [0, 0, 0, 0, 0, 0, 0, 0, 0]
    let numbers = [0, 0, 0, 0]
    for (const { piece, from, to } of bucket.sources) {
      if (piece !== last) {
        last = piece
        data = arrays(piece.mesh.geometry as BufferGeometry)
        matrix = piece.mesh.matrixWorld.elements.filter((_, i) => i % 4 < 3 && i < 11)
        const material = piece.mesh.material as MeshStandardMaterial
        numbers = [material.roughness * 255, material.metalness * 255, (piece.role.glow ?? 0) * 255, (piece.role.grain ?? 0) * 255]
      }
      position[to * 3] = piece.position[from * 3]
      position[to * 3 + 1] = piece.position[from * 3 + 1]
      position[to * 3 + 2] = piece.position[from * 3 + 2]
      const x = data!.normal[from * 3], y = data!.normal[from * 3 + 1], z = data!.normal[from * 3 + 2]
      // Placements are rigid, so the rotation part of the matrix turns normals too.
      normal.set(matrix[0] * x + matrix[3] * y + matrix[6] * z, matrix[1] * x + matrix[4] * y + matrix[7] * z,
        matrix[2] * x + matrix[5] * y + matrix[8] * z).normalize()
      normals[to * 3] = Math.round(normal.x * 127)
      normals[to * 3 + 1] = Math.round(normal.y * 127)
      normals[to * 3 + 2] = Math.round(normal.z * 127)
      for (let k = 0; k < 3; k++) {
        const value = data!.colour[from * 3 + k]
        colours[to * 3 + k] = Math.round((rooted ? value * value : value) * 65535)
      }
      if (surf) surf.set(numbers, to * 4)
      if (uvs && data!.uv) {
        uvs[to * 2] = Math.round(data!.uv[from * 2] * 65535)
        uvs[to * 2 + 1] = Math.round(data!.uv[from * 2 + 1] * 65535)
      }
      if (bobs) bobs.set(piece.bob!, to * 4)
    }
    const geometry = new BufferGeometry()
    const indices = n > 65535 ? new Uint32Array(size(bucket)) : new Uint16Array(size(bucket))
    let filled = 0
    // How many indices to draw at each distance: the widest pieces stand first.
    const reach = bucket.detail.map(list => { indices.set(list, filled); return filled += list.length })
    geometry.setIndex(new BufferAttribute(indices, 1))
    geometry.setAttribute('position', new BufferAttribute(position, 3))
    geometry.setAttribute('normal', new BufferAttribute(normals, 3, true))
    geometry.setAttribute('color', new BufferAttribute(colours, 3, true))
    if (surf) geometry.setAttribute('surf', new BufferAttribute(surf, 4, true))
    if (uvs) geometry.setAttribute('uv', new BufferAttribute(uvs, 2, true))
    if (bobs) geometry.setAttribute('bob', new BufferAttribute(bobs, 4))
    geometry.computeBoundingBox()
    geometry.computeBoundingSphere()
    const mesh = new Mesh(geometry, shared[kind])
    const moving = where === 'boats'
    const part = moving ? -1 : Number(where)
    mesh.name = `Saltline ${kind} ${moving ? 'boats' : part}`
    mesh.userData.reach = reach
    mesh.matrixAutoUpdate = false
    const soft = kind === 'glazing' || kind === 'shade' || kind === 'halo'
    // Beyond the last mark is across the strait, past any shadow.
    mesh.castShadow = !soft && part !== STRETCHES.length
    mesh.receiveShadow = !soft && part !== STRETCHES.length
    batches.push({ mesh, kind, stretch: part, moving })
  }

  const ground: Mesh[] = []
  for (const list of walk.values()) {
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(list), 3))
    geometry.boundingBox = new Box3().setFromBufferAttribute(geometry.getAttribute('position') as BufferAttribute)
    const mesh = new Mesh(geometry)
    mesh.updateMatrixWorld()
    ground.push(mesh)
  }
  return { batches, ground }
}

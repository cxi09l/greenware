import * as T from 'three'
import { MeshoptSimplifier as simplify } from 'three/addons/libs/meshopt_simplifier.module.js'

export const levelsReady = simplify.ready
// Fixed terrain and far variants share the authored vertex streams and
// replace only indices. Keep identical border samples on adjoining terrain.
const levels = new WeakMap()
// Rock and gravel keep one reduced surface at every distance, so the road cut and
// ridgeline never change. pack-wash.mjs stores the same indices in the ride's file.
export function groundIndices(tool, name, indices, positions, ratio=.085, error=name==='quartz' ? .00046 : .00087) {
  const count = Math.floor(indices.length * ratio / 3) * 3
  return tool.simplify(indices, positions, 3, count, error, name==='quartz' ? ['Permissive','LockBorder'] : ['LockBorder'])[0]
}
function reduce(g, name, tier) {
  if (!tier || !g.index || g.index.count < 9000 || g.userData.reduced) return g
  let variants = levels.get(g)
  if (!variants) levels.set(g, variants = [])
  if (variants[tier]) return variants[tier]
  const indices = g.index.array
  const positions = g.attributes.position.array
  const foliage = ['leaf','resin','cuticle'].includes(name)
  const ratio = tier === 1 ? (foliage ? .145 : .21) : (foliage ? .027 : .052)
  const count = Math.floor(indices.length * ratio / 3) * 3
  const [reduced] = foliage
    ? simplify.simplify(indices, positions, 3, count, .035)
    : name==='quartz'||name==='grit' ? [groundIndices(simplify, name, indices, positions)]
    : simplify.simplify(indices, positions, 3, count, .012, ['LockBorder'])
  if (!reduced.length || reduced.length >= indices.length) return variants[tier] = g
  const out = new T.BufferGeometry()
  for (const [key,a] of Object.entries(g.attributes)) out.setAttribute(key,a)
  out.setIndex(new T.BufferAttribute(reduced,1))
  out.boundingSphere = g.boundingSphere
  out.boundingBox = g.boundingBox
  return variants[tier] = out
}

// A distant tree on a phone: keep one leaf in every few, each widened to cover the
// same share of the sky. Leaves are separate pieces of the mesh.
export function thinLeaves(g, every) {
  let variants = levels.get(g)
  if (!variants) levels.set(g, variants = [])
  if (variants[-every]) return variants[-every]
  const index = g.index.array, position = g.attributes.position, root = Int32Array.from({length:position.count},(_,i)=>i)
  const find = i => { while (root[i]!==i) i = root[i] = root[root[i]]; return i }
  for (let i=0;i<index.length;i+=3) {
    root[find(index[i])] = find(index[i+1])
    root[find(index[i+1])] = find(index[i+2])
  }
  const order = new Map(), sums = []
  for (let i=0;i<position.count;i++) {
    const leaf = find(i)
    if (!order.has(leaf)) {order.set(leaf,order.size);sums.push([0,0,0,0])}
    const s = sums[order.get(leaf)]
    s[0]+=position.getX(i);s[1]+=position.getY(i);s[2]+=position.getZ(i);s[3]++
  }
  const kept = [], next = new Float32Array(position.count*3), widen = Math.sqrt(every)*.92
  for (let i=0;i<index.length;i+=3) if (order.get(find(index[i]))%every===0) kept.push(index[i],index[i+1],index[i+2])
  for (let i=0;i<position.count;i++) {
    const s = sums[order.get(find(i))]
    next[3*i] = s[0]/s[3]+(position.getX(i)-s[0]/s[3])*widen
    next[3*i+1] = s[1]/s[3]+(position.getY(i)-s[1]/s[3])*widen
    next[3*i+2] = s[2]/s[3]+(position.getZ(i)-s[2]/s[3])*widen
  }
  const out = new T.BufferGeometry()
  for (const [key,a] of Object.entries(g.attributes)) out.setAttribute(key,a)
  out.setAttribute('position',new T.BufferAttribute(next,3))
  out.setIndex(kept)
  out.boundingSphere = g.boundingSphere
  out.boundingBox = g.boundingBox
  return variants[-every] = out
}

// One lighter surface again at every distance for a phone, with the same joins between sections.
function phoneGround(whole, name) {
  const g = reduce(whole, name, 1)
  let variants = levels.get(g)
  if (!variants) levels.set(g, variants = [])
  if (variants.phone) return variants.phone
  const out = new T.BufferGeometry()
  for (const [key,a] of Object.entries(g.attributes)) out.setAttribute(key,a)
  out.setIndex(new T.BufferAttribute(groundIndices(simplify, name, g.index.array, g.attributes.position.array, .3, name==='quartz' ? .0011 : .0016),1))
  out.boundingSphere = g.boundingSphere
  out.boundingBox = g.boundingBox
  return variants.phone = out
}

export function tierFor(owner, distance, phone=false) {
  if (owner==='Joshua') return !phone || distance<9 ? 0 : distance<34 ? 1 : 2
  const near = owner === 'Scrub' ? 2.8 : 18
  return distance < near ? 0 : distance < near * 3 ? 1 : 2
}

export function batches(tiles, phone=false) {
  const group = new T.Group()
  const rows = [], groups = new Map()
  const flip = new T.Matrix4().makeScale(-1,1,1)
  tiles.updateMatrixWorld(true)
  for (const tile of tiles.children) {
    for (const node of tile.children) {
      const owner = node.name.startsWith('scrub') ? 'Scrub'
        : node.name.startsWith('joshua') ? 'Joshua'
        : node.name === 'fans' ? 'Terrain' : node.name === 'span' ? 'Culvert'
        : node.isMesh ? 'Hills' : 'Bridge'
      node.traverse(mesh => {
        if (!mesh.isMesh) return
        const g = mesh.geometry, mat = mesh.material, matrix = mesh.matrixWorld.clone()
        if (!g.boundingBox) g.computeBoundingBox()
        if (!g.boundingSphere) g.computeBoundingSphere()
        const box = g.boundingBox.clone().applyMatrix4(matrix)
        // InstancedMesh cannot handle reflected instance transforms. Put the
        // reflection on the draw itself so Three reverses the winding once.
        const reflected = matrix.determinant() < 0
        if (reflected) matrix.premultiply(flip)
        // Fixed topology for the road cut and outer ridgeline. Dropping 100k
        // facets at a station boundary moved silhouettes and UV seams at once.
        // The rock reduction uses a relative error limit of .00046 (~18 mm).
        const stable=mat.name==='quartz'||mat.name==='grit'||owner==='Hills'
        const draws = []
        for (let tier=0; tier<3; ++tier) {
          const geo = phone && (mat.name==='quartz'||mat.name==='grit') ? phoneGround(g, mat.name)
            : phone && tier && owner==='Joshua' && mat.name==='leaf' ? thinLeaves(g, tier===1 ? 3 : 8)
            : reduce(g, mat.name, stable ? 1 : owner==='Joshua' && tier===1 ? 0 : tier)
          const key = [geo.id,mat.id,reflected].join('/')
          if (!groups.has(key)) {
            const draw = new T.InstancedMesh(geo,mat,tiles.children.length * (owner === 'Scrub' ? 8 : owner === 'Joshua' ? 3 : 1))
            draw.name = mat.name==='quartz' ? 'Rocks' : owner
            if (reflected) draw.scale.x = -1
            draw.receiveShadow = true
            draw.frustumCulled = false
            draw.instanceMatrix.setUsage(T.DynamicDrawUsage)
            group.add(draw)
            groups.set(key,draw)
          }
          draws.push(groups.get(key))
        }
        rows.push({owner,box,matrix,draws})
      })
    }
  }
  const frustum = new T.Frustum(), vp = new T.Matrix4()
  function prepare(eye, baking=false, rear=false) {
    eye.updateMatrixWorld()
    frustum.setFromProjectionMatrix(vp.multiplyMatrices(eye.projectionMatrix,eye.matrixWorldInverse))
    for (const draw of group.children) draw.count = 0
    for (const {owner,box,matrix,draws} of rows) {
      if (!frustum.intersectsBox(box)) continue
      const range = box.distanceToPoint(eye.position)
      if (!baking && range > (owner === 'Scrub' ? 92 : owner === 'Joshua' ? 167 : 205)) continue
      if (rear && range > (owner === 'Scrub' ? (phone ? 0 : 29) : 77)) continue
      const tier = rear ? (['bitumen','blacktop','asphalt'].includes(draws[0].material.name) ? 0 : 2) : baking ? (owner === 'Scrub' ? 1 : 0) : tierFor(owner,range,phone)
      const draw = draws[tier]
      draw.setMatrixAt(draw.count++,matrix)
    }
    for (const draw of group.children) {
      draw.visible = draw.count > 0
      if (draw.visible) draw.instanceMatrix.needsUpdate = true
    }
  }
  return {group,prepare}
}
// Match the shadow map's scale (6 m / 1024 texels) without decimating
// the visible skin, changing the rig, or welding separate limb borders.
export function simplifyShadow(mesh,most=90000){
  const g=mesh.geometry
  if(!g.index || g.index.count<=most)return
  const [idx]=simplify.simplify(g.index.array,g.attributes.position.array,3,most,most<90000?.004:.0008)
  if(idx.length)g.setIndex(new T.BufferAttribute(idx,1))
}

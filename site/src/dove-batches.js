import * as T from 'three'
import { MeshoptSimplifier as simplify } from 'three/addons/libs/meshopt_simplifier.module.js'

export const levelsReady = simplify.ready
// Fixed terrain and far variants share the authored vertex streams and
// replace only indices. Keep identical border samples on adjoining terrain.
const levels = new WeakMap()
function reduce(g, name, tier) {
  if (!tier || !g.index || g.index.count < 9000) return g
  let variants = levels.get(g)
  if (!variants) levels.set(g, variants = [])
  if (variants[tier]) return variants[tier]
  const indices = g.index.array
  const positions = g.attributes.position.array
  const foliage = ['leaf','resin','cuticle'].includes(name)
  const ratio = name==='quartz'||name==='grit' ? .085 : tier === 1 ? (foliage ? .145 : .21) : (foliage ? .027 : .052)
  const count = Math.floor(indices.length * ratio / 3) * 3
  const [reduced] = foliage
    ? simplify.simplify(indices, positions, 3, count, .035)
    : simplify.simplify(indices, positions, 3, count, name==='quartz' ? .00046 : name==='grit' ? .00087 : .012, name === 'quartz' ? ['Permissive','LockBorder'] : ['LockBorder'])
  if (!reduced.length || reduced.length >= indices.length) return variants[tier] = g
  const out = new T.BufferGeometry()
  for (const [key,a] of Object.entries(g.attributes)) out.setAttribute(key,a)
  out.setIndex(new T.BufferAttribute(reduced,1))
  out.boundingSphere = g.boundingSphere
  out.boundingBox = g.boundingBox
  return variants[tier] = out
}

export function tierFor(owner, distance) {
  if (owner==='Joshua')return 0
  const near = owner === 'Scrub' ? 2.8 : 18
  return distance < near ? 0 : distance < near * 3 ? 1 : 2
}

export function batches(tiles) {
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
          const geo = reduce(g, mat.name, stable ? 1 : owner==='Joshua' && tier===1 ? 0 : tier)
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
      if (rear && range > (owner === 'Scrub' ? 29 : 77)) continue
      const tier = rear ? (['bitumen','blacktop','asphalt'].includes(draws[0].material.name) ? 0 : 2) : baking ? (owner === 'Scrub' ? 1 : 0) : tierFor(owner,range)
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
export function simplifyShadow(mesh){
  const g=mesh.geometry
  if(!g.index || g.index.count<=90000)return
  const [idx]=simplify.simplify(g.index.array,g.attributes.position.array,3,90000,.0008)
  if(idx.length)g.setIndex(new T.BufferAttribute(idx,1))
}

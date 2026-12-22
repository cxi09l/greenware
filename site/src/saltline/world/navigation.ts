import { Box3, DoubleSide, Mesh, MeshBasicMaterial, Object3D, Raycaster, Vector3, type Intersection } from 'three'
import { clamp } from './reach.ts'
import { columns } from './columns.ts'

export type Surface = { height: number; normal: Vector3 }
export const surface = (): Surface => ({ height: 0, normal: new Vector3(0, 1, 0) })

/** Everything the characters need from a level. The test course and the
 * city both provide this. Heights are world Y, the level is Y up. */
export interface Navigation {
  /** Highest walkable surface at (x, z) that lies at or below `below`.
   * Writes height and unit normal into `out`. Returns false over a hole. */
  ground(x: number, z: number, below: number, out: Surface): boolean
  /** True when solid geometry occupies the vertical span (from, to] at (x, z). */
  solid(x: number, z: number, from: number, to: number): boolean
  /** Distance along a unit ray to the first surface, or `far` if clear. */
  cast(origin: Vector3, direction: Vector3, far: number): number
}

/** Where to look for ground: at the point, then a little to each side, so that a
 * hairline crack between two slabs is not taken for a drop. */
const BESIDE = [[0, 0], [.006, 0], [-.006, 0], [0, .006], [0, -.006]]

/** Navigation by raycasting a set of meshes, for example the city's
 * collision meshes. Surfaces whose normal is steeper than `walkable` act as walls. */
export function meshNavigation(meshes: Object3D[], walkable = .64, include = (_mesh: Mesh) => true): Navigation {
  const ray = new Raycaster()
  const hits: Intersection[] = []
  // Two-sided proxies share each mesh's geometry and transform, so a column
  // test sees both the tops and undersides of closed solids.
  const both = new MeshBasicMaterial({ side: DoubleSide })
  const targets: Mesh[] = []
  const bounds: Box3[] = []
  const rayTargets: Mesh[] = []
  const span = new Box3(), endpoint = new Vector3()
  for (const m of meshes) m.traverse(o => {
    if (!(o instanceof Mesh) || !include(o)) return
    const proxy = new Mesh(o.geometry, both)
    proxy.matrixWorld = o.matrixWorld
    proxy.matrixAutoUpdate = false
    if (!o.geometry.boundingBox) o.geometry.computeBoundingBox()
    targets.push(proxy)
    bounds.push(o.geometry.boundingBox!.clone().applyMatrix4(o.matrixWorld))
  })
  const column = columns(targets)
  return {
    ground(x, z, below, out) {
      for (const [dx, dz] of BESIDE) {
        for (const hit of column(x + dx, z + dz, below + .001, below + 50)) {
          if (hit.normal.y < walkable) continue
          out.height = hit.height
          out.normal.copy(hit.normal)
          return true
        }
      }
      return false
    },
    solid(x, z, from, to) {
      // Walk down from high above, entering at upward faces and leaving at
      // downward ones, to know whether the span starts inside a solid.
      let inside = false
      for (const hit of column(x, z, to + 40, 40 + to - from)) {
        if (hit.height <= to) return hit.height > from + 1e-4 || inside
        inside = hit.normal.y > 0
      }
      return inside
    },
    cast(start, direction, far) {
      hits.length = 0
      ray.set(start, direction)
      ray.near = 0
      ray.far = far
      endpoint.copy(start).addScaledVector(direction, far)
      span.min.copy(start).min(endpoint)
      span.max.copy(start).max(endpoint)
      rayTargets.length = 0
      for (let i = 0; i < bounds.length; i++) if (span.intersectsBox(bounds[i])) rayTargets.push(targets[i])
      ray.intersectObjects(rayTargets, false, hits)
      return hits.length ? hits[0].distance : far
    },
  }
}

export type Body = {
  /** Feet position on the ground. */
  position: Vector3
  radius: number
  /** Highest ledge a step can climb, in metres. */
  climb: number
  /** Clear height above the ground the capsule needs. */
  height: number
}

const probe = surface()
// Eight directions round the capsule, kept flat so the sweep allocates nothing.
const ringX = Float64Array.from({ length: 8 }, (_, i) => Math.cos(i * Math.PI / 4))
const ringZ = Float64Array.from({ length: 8 }, (_, i) => Math.sin(i * Math.PI / 4))

/** Whether a capsule standing at (x, z) on the floor `y` fits. The floor
 * below a ring around the capsule may not rise more than one step. */
export function fits(nav: Navigation, body: Body, x: number, z: number, y: number) {
  if (!nav.ground(x, z, y + body.climb, probe)) return false
  const floor = probe.height
  if (nav.solid(x, z, floor + body.climb, floor + body.height)) return false
  for (let i = 0; i < ringX.length; i++) {
    const px = x + ringX[i] * body.radius, pz = z + ringZ[i] * body.radius
    if (nav.solid(px, pz, floor + body.climb, floor + body.height)) return false
    if (!nav.ground(px, pz, floor + body.climb, probe) || probe.height < floor - .9) return false
  }
  return true
}

/** Whether the capsule fits at (u, v), `air` metres off the floor. */
function clear(nav: Navigation, body: Body, u: number, v: number, air: number) {
  const at = body.position
  if (air <= 0) return fits(nav, body, u, v, at.y)
  const bottom = at.y + air
  if (!nav.ground(u, v, bottom + .03, probe) || probe.height < at.y - 1.5) return false
  for (let i = 0; i < ringX.length; i++) {
    if (nav.solid(u + ringX[i] * body.radius, v + ringZ[i] * body.radius, bottom + .04, bottom + body.height)) return false
  }
  return true
}

/** Sweep a standing capsule horizontally in short segments, sliding along
 * walls, then settle it onto the floor. Returns the horizontal distance moved. */
export function advance(nav: Navigation, body: Body, dx: number, dz: number, air=0) {
  if (Math.abs(dx) + Math.abs(dz) < 1e-6) return 0
  const at = body.position
  const steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / .06))
  dx /= steps
  dz /= steps
  const x0 = at.x, z0 = at.z
  for (let i = 0; i < steps; i++) {
    const x = at.x + dx, z = at.z + dz
    if (clear(nav, body, x, z, air)) { at.x = x; at.z = z }
    else if (dx && clear(nav, body, x, at.z, air)) at.x = x
    else if (dz && clear(nav, body, at.x, z, air)) at.z = z
    else break
    if (nav.ground(at.x, at.z, at.y + (air>0?air+.03:body.climb), probe)) at.y = probe.height
  }
  return Math.hypot(at.x - x0, at.z - z0)
}

/** Keep the camera boom outside geometry, retracting before it crosses a surface. */
export function boomLimit(nav: Navigation, target: Vector3, direction: Vector3, length: number) {
  const hit = nav.cast(target, direction, length + .2)
  return clamp(hit - .2, .6, length)
}

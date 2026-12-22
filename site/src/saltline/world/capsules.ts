import { Quaternion, SkinnedMesh, Vector3 } from 'three'
import { index, joints, type Joint } from './rig.ts'

/** A capsule fixed to one joint. `a` and `b` are bind-pose world points;
 * `start` and `end` are refreshed every frame in world space. */
export type Capsule = { bone: Joint; joint: number; a: Vector3; b: Vector3; radius: number; start: Vector3; end: Vector3 }

const next: Partial<Record<Joint, Joint>> = {
  spine: 'chest', chest: 'neck', neck: 'head',
  left_shoulder: 'left_upper_arm', left_upper_arm: 'left_lower_arm', left_lower_arm: 'left_hand',
  right_shoulder: 'right_upper_arm', right_upper_arm: 'right_lower_arm', right_lower_arm: 'right_hand',
  left_upper_leg: 'left_lower_leg', left_lower_leg: 'left_foot', left_foot: 'left_toes',
  right_upper_leg: 'right_lower_leg', right_lower_leg: 'right_foot', right_foot: 'right_toes',
}
/** Direction of bones that end a chain, in the bind pose. */
const tip: Partial<Record<Joint, [number, number, number]>> = {
  head: [0, 1, 0], left_hand: [1, 0, 0], right_hand: [-1, 0, 0], left_toes: [0, 0, 1], right_toes: [0, 0, 1],
}

const d1 = new Vector3(), d2 = new Vector3(), r = new Vector3()

/** Closest points between segments p1-q1 and p2-q2. Returns squared distance. */
export function closest(p1: Vector3, q1: Vector3, p2: Vector3, q2: Vector3, c1: Vector3, c2: Vector3) {
  d1.subVectors(q1, p1)
  d2.subVectors(q2, p2)
  r.subVectors(p1, p2)
  const a = d1.dot(d1), e = d2.dot(d2), f = d2.dot(r)
  let s = 0, t = 0
  if (a <= 1e-12 && e <= 1e-12) { s = t = 0 }
  else if (a <= 1e-12) { t = Math.min(1, Math.max(0, f / e)) }
  else {
    const c = d1.dot(r)
    if (e <= 1e-12) s = Math.min(1, Math.max(0, -c / a))
    else {
      const b = d1.dot(d2), denom = a * e - b * b
      s = denom > 1e-12 ? Math.min(1, Math.max(0, (b * f - c * e) / denom)) : 0
      t = (b * s + f) / e
      if (t < 0) { t = 0; s = Math.min(1, Math.max(0, -c / a)) }
      else if (t > 1) { t = 1; s = Math.min(1, Math.max(0, (b - c) / a)) }
    }
  }
  c1.copy(p1).addScaledVector(d1, s)
  c2.copy(p2).addScaledVector(d2, t)
  return c1.distanceToSquared(c2)
}

/** Distance from a point to a segment. */
function toSegment(p: Vector3, a: Vector3, b: Vector3) {
  const ab = b.clone().sub(a), t = Math.min(1, Math.max(0, p.clone().sub(a).dot(ab) / Math.max(1e-12, ab.lengthSq())))
  return p.distanceTo(a.clone().addScaledVector(ab, t))
}

/** Fit one capsule per joint from the skinned mesh in its bind pose. Each
 * vertex belongs to its heaviest joint; the radius is a high percentile of
 * the vertex distances so stray skin does not inflate it. */
export function fitCapsules(meshes: SkinnedMesh[], rest: Vector3[], quantile = .72): Capsule[] {
  const groups = joints.map(() => [] as Vector3[])
  for (const mesh of meshes) {
    mesh.updateMatrixWorld(true)
    const position = mesh.geometry.getAttribute('position')
    const skinIndex = mesh.geometry.getAttribute('skinIndex')
    const skinWeight = mesh.geometry.getAttribute('skinWeight')
    const bones = mesh.skeleton.bones.map(b => joints.indexOf(b.name as Joint))
    const step = Math.max(1, Math.floor(position.count / 40000))
    for (let i = 0; i < position.count; i += step) {
      let best = -1, weight = 0
      for (let k = 0; k < 4; k++) {
        const w = skinWeight.getComponent(i, k)
        if (w > weight) { weight = w; best = bones[skinIndex.getComponent(i, k)] }
      }
      if (best < 0 || weight < .5) continue
      groups[best].push(new Vector3().fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld))
    }
  }
  return joints.map((bone, j) => {
    const points = groups[j]
    let a = rest[j].clone(), b: Vector3
    if (bone === 'hips') { a = rest[index.left_upper_leg].clone(); b = rest[index.right_upper_leg].clone() }
    else if (next[bone]) b = rest[index[next[bone]!]].clone()
    else {
      const dir = new Vector3(...(tip[bone] ?? [0, 1, 0]))
      let far = .05
      for (const p of points) far = Math.max(far, p.clone().sub(a).dot(dir))
      b = a.clone().addScaledVector(dir, far)
    }
    const distances = points.map(p => toSegment(p, a, b)).sort((x, y) => x - y)
    let radius = distances.length ? distances[Math.floor((distances.length - 1) * quantile)] : .04
    radius = Math.max(.025, radius)
    if (!next[bone] && bone !== 'hips') {
      // A chain end stops at the surface rather than a radius beyond it.
      const dir = b.clone().sub(a), length = dir.length()
      b = a.clone().addScaledVector(dir.normalize(), Math.max(.01, length - radius))
    }
    return { bone, joint: j, a, b, radius, start: a.clone(), end: b.clone() }
  })
}

/** Proportional capsules when no mesh is available, for tests and fallbacks. */
export function estimateCapsules(rest: Vector3[]): Capsule[] {
  const radii: Partial<Record<Joint, number>> = {
    hips: .13, spine: .13, chest: .15, neck: .055, head: .1,
    left_upper_arm: .05, right_upper_arm: .05, left_lower_arm: .042, right_lower_arm: .042,
    left_hand: .045, right_hand: .045, left_upper_leg: .075, right_upper_leg: .075,
    left_lower_leg: .055, right_lower_leg: .055, left_foot: .045, right_foot: .045,
    left_toes: .03, right_toes: .03, left_shoulder: .05, right_shoulder: .05,
  }
  const host = joints
  return fitCapsules([], rest).map((c, j) => ({ ...c, radius: radii[host[j]] ?? .05, start: c.a.clone(), end: c.b.clone() }))
}

/** Carry capsules along with posed joints. */
export function moveCapsules(capsules: Capsule[], rest: Vector3[], place: Vector3[], turn: Quaternion[]) {
  for (const c of capsules) {
    const j = c.joint
    c.start.copy(c.a).sub(rest[j]).applyQuaternion(turn[j]).add(place[j])
    c.end.copy(c.b).sub(rest[j]).applyQuaternion(turn[j]).add(place[j])
  }
}

export type Touch = { capsule: Capsule; point: Vector3; depth: number; normal: Vector3 }

const c1 = new Vector3(), c2 = new Vector3()
/** Deepest overlap between one striking capsule and a set of capsules. The
 * normal points from the striker into the struck body. */
export function touch(striker: Capsule, body: Capsule[], ignore?: (c: Capsule) => boolean): Touch | null {
  let best: Touch | null = null
  for (const c of body) {
    if (ignore?.(c)) continue
    const d2 = closest(striker.start, striker.end, c.start, c.end, c1, c2)
    const reach = striker.radius + c.radius
    if (d2 >= reach * reach) continue
    const d = Math.sqrt(d2), depth = reach - d
    if (best && depth <= best.depth) continue
    const normal = d > 1e-6 ? c2.clone().sub(c1).divideScalar(d) : new Vector3(0, 0, 1)
    const point = c1.clone().addScaledVector(normal, striker.radius - depth / 2)
    best = { capsule: c, point, depth, normal }
  }
  return best
}

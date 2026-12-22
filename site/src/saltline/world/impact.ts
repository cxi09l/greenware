import { Quaternion, Vector3 } from 'three'
import type { Move } from './moves.ts'
import { joints, type Joint } from './rig.ts'

/** A landed strike. Cloth and soft tissue subscribe to these. */
export type Impact = {
  /** Character that was struck and the joint whose capsule was touched. */
  target: string
  bone: Joint
  /** World contact point, on the struck capsule's surface. */
  point: Vector3
  /** World impulse in N s, along the strike. */
  impulse: Vector3
  striker: string
  move: Move
  blocked: boolean
}
export type ImpactListener = (bone: Joint, point: Vector3, impulse: Vector3, impact: Impact) => void

const stiffness = 150, damping = 9, limit = .55

/** Angular springs on the joints between a struck bone and the pelvis. A
 * strike kicks their angular velocity with the torque about each joint and
 * the springs return the chain to the animated pose, like a brief partial
 * ragdoll that never leaves the character's control. */
export function reactions(parent: number[]) {
  const angle = joints.map(() => new Vector3())
  const velocity = joints.map(() => new Vector3())
  const q = joints.map(() => new Quaternion())
  const r = new Vector3(), torque = new Vector3(), axis = new Vector3()
  let active = false

  function kick(bone: number, point: Vector3, impulse: Vector3, place: Vector3[], scale: number) {
    let j = bone, depth = 0
    while (j > 0 && depth < 5) {
      r.subVectors(point, place[j])
      torque.crossVectors(r, impulse)
      // Joints near the contact turn most; the trunk absorbs the rest.
      const share = scale * [1, .7, .45, .3, .2][depth] / Math.max(.15, r.length())
      velocity[j].addScaledVector(torque, share * .6)
      j = parent[j]
      depth++
    }
    active = true
  }

  function update(dt: number) {
    if (!active) return
    let energy = 0
    const steps = Math.ceil(dt / (1 / 240))
    const h = dt / steps
    for (let s = 0; s < steps; s++) for (let j = 0; j < joints.length; j++) {
      const a = angle[j], v = velocity[j]
      v.addScaledVector(a, -stiffness * h).multiplyScalar(Math.exp(-damping * h))
      a.addScaledVector(v, h)
      if (a.length() > limit) a.setLength(limit)
    }
    for (let j = 0; j < joints.length; j++) {
      const a = angle[j]
      energy += a.lengthSq() + velocity[j].lengthSq() * .01
      const l = a.length()
      if (l > 1e-6) q[j].setFromAxisAngle(axis.copy(a).divideScalar(l), l)
      else q[j].identity()
    }
    if (energy < 1e-7) {
      active = false
      for (let j = 0; j < joints.length; j++) { angle[j].set(0, 0, 0); velocity[j].set(0, 0, 0); q[j].identity() }
    }
  }

  return { kick, update, rotation: q, get active() { return active } }
}

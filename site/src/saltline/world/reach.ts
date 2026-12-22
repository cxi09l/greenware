import { MathUtils, Matrix4, Quaternion, Vector3 } from 'three'

export const clamp = MathUtils.clamp
export const smooth = (value: number, a: number, b: number) => MathUtils.smoothstep(value, a, b)
export const shortest = (radians: number) => Math.atan2(Math.sin(radians), Math.cos(radians))
export const damp = MathUtils.damp

export type Reach = {
  /** Middle joint (knee or elbow) and end joint (ankle or wrist). */
  mid: Vector3
  end: Vector3
  /** Bending plane normal, root to end crossed with the pole side. */
  hinge: Vector3
  /** How far the target lies beyond the softened reach, in metres. */
  error: number
}

export const reachResult = (): Reach => ({ mid: new Vector3(), end: new Vector3(), hinge: new Vector3(), error: 0 })

/** Ease the last few percent of a limb's length so a straightening knee or
 * elbow approaches full extension gradually instead of snapping. */
export function soften(distance: number, total: number, start = .975) {
  if (start === 1) return Math.min(distance, total)
  const soft = total * start
  if (distance <= soft) return distance
  const band = total - soft
  return soft + band * (1 - Math.exp(-(distance - soft) / band))
}

const axis = new Vector3(), side = new Vector3(), spare = new Vector3()

/** Two-bone solve in world space. The middle joint always bends toward the
 * pole, even through full extension, so the knee or elbow never flips. */
export function reach(root: Vector3, target: Vector3, upper: number, lower: number, pole: Vector3,
  out: Reach, start = .975) {
  axis.subVectors(target, root)
  const distance = axis.length()
  const total = upper + lower
  const span = clamp(soften(distance, total, start), Math.abs(upper - lower) + 1e-4, total - 1e-5)
  if (distance < 1e-6) axis.set(0, -1, 0)
  else axis.multiplyScalar(1 / distance)
  side.copy(pole).addScaledVector(axis, -pole.dot(axis))
  if (side.lengthSq() < 1e-10) {
    spare.set(Math.abs(axis.y) < .9 ? 0 : 1, Math.abs(axis.y) < .9 ? 1 : 0, 0)
    side.crossVectors(axis, spare)
  }
  side.normalize()
  const along = (upper * upper - lower * lower + span * span) / (2 * span)
  const radial = Math.sqrt(Math.max(0, upper * upper - along * along))
  out.mid.copy(root).addScaledVector(axis, along).addScaledVector(side, radial)
  out.end.copy(root).addScaledVector(axis, span)
  out.hinge.crossVectors(axis, side).normalize()
  out.error = Math.max(0, distance - span)
  return out
}

const basis = new Matrix4(), x = new Vector3(), y = new Vector3(), z = new Vector3()

/** Rotation of a frame whose Y follows a bone and X its hinge axis. */
export function frame(direction: Vector3, hinge: Vector3, out = new Quaternion()) {
  y.copy(direction).normalize()
  x.copy(hinge).addScaledVector(y, -hinge.dot(y))
  if (x.lengthSq() < 1e-10) x.set(1, 0, 0).addScaledVector(y, -y.x)
  x.normalize()
  z.crossVectors(x, y)
  return out.setFromRotationMatrix(basis.makeBasis(x, y, z))
}

/** World rotation that carries a bone from its bind direction and hinge to a
 * solved direction and hinge. Keeping the hinge avoids arbitrary roll. */
export class Limb {
  private readonly restUpper: Quaternion
  private readonly restLower: Quaternion
  readonly upper: number
  readonly lower: number
  private readonly q = new Quaternion()
  private readonly d = new Vector3()

  constructor(root: Vector3, mid: Vector3, end: Vector3, restPole: Vector3) {
    this.upper = root.distanceTo(mid)
    this.lower = mid.distanceTo(end)
    const line = end.clone().sub(root).normalize()
    const bend = restPole.clone().addScaledVector(line, -restPole.dot(line)).normalize()
    const hinge = line.clone().cross(bend).normalize()
    this.restUpper = frame(mid.clone().sub(root), hinge).invert()
    this.restLower = frame(end.clone().sub(mid), hinge).invert()
  }

  /** World delta rotations for both segments from a reach solution. */
  turns(root: Vector3, solved: Reach, upper: Quaternion, lower: Quaternion) {
    frame(this.d.subVectors(solved.mid, root), solved.hinge, this.q)
    upper.multiplyQuaternions(this.q, this.restUpper)
    frame(this.d.subVectors(solved.end, solved.mid), solved.hinge, this.q)
    lower.multiplyQuaternions(this.q, this.restLower)
  }
}

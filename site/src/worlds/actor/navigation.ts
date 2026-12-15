import { MathUtils, Vector3 } from 'three'
import vault from '../../data/vault.json'

// The survey uses engineering coordinates. Keep the navigation surface and the
// loaded model together even when changing an arch, pier or staircase.
export { vault }
export const point = ([x, y, h]: number[]) => new Vector3(x, h, -y)
export const clamp = MathUtils.clamp
export const smooth = (value: number, a: number, b: number) => MathUtils.smoothstep(value, a, b)
export const shortest = (radians: number) => Math.atan2(Math.sin(radians), Math.cos(radians))
const flights = vault.stairs.map(({ foot: [x, y], head, width, z0, z1, steps }) => {
  const dx = head[0] - x, dz = y - head[1], length = Math.hypot(dx, dz)
  return { x, z: -y, ux: dx / length, uz: dz / length, length, width, z0, z1, steps }
})

/** A continuous grade for the camera, or tread elevations for the boots. */
export function ground(x: number, z: number, boots = false) {
  for (const f of flights) {
    const dx = x - f.x, dz = z - f.z
    const across = dx * f.uz - dz * f.ux
    if (Math.abs(across) > f.width / 2) continue
    const u = (dx * f.ux + dz * f.uz) / f.length
    if (u < 0 || u > 1) continue
    const h = (f.z1 - f.z0) / f.steps
    if (!boots) return f.z0 + u * (f.z1 - f.z0)
    const i = Math.floor(u * f.steps)
    return f.z0 + Math.min(f.steps, i + smooth(u * f.steps - i, 0, .13)) * h + .008
  }
  for (const [l, b, r, t, h] of vault.floors) {
    if (x >= l && x <= r && -z >= b && -z <= t) return h
  }
  return NaN
}

export function stairInfluence(p: Vector3) {
  let amount = 0
  for (const f of flights) {
    const dx = p.x - f.x, dz = p.z - f.z
    if (Math.abs(dx * f.uz - dz * f.ux) > f.width / 2) continue
    const t = dx * f.ux + dz * f.uz
    amount = Math.max(amount, 1 - smooth(Math.max(-t, t - f.length), .18, .86))
  }
  return amount
}

function blocked(x: number, z: number, margin: number, eye = -Infinity) {
  if (Math.abs(x) > vault.boundary[0] - margin || Math.abs(z) > vault.boundary[1] - margin) return true
  for (const [l, b, r, t] of vault.blocks) {
    if (x <= l - margin || x >= r + margin || -z <= b - margin || -z >= t + margin) continue
    const dx = x - clamp(x, l, r), dz = z + clamp(-z, b, t)
    if (dx * dx + dz * dz >= margin * margin) continue
    // Both bridge sides and the channel guards have rail tops 1.1 m above
    // grade. A high boom passes above them, avoiding a camera snap on stairs.
    if (eye > 1.1 && (r - l < .34 || t - b < .15)) {
      const grade = .96 * clamp((Math.abs(x) - 4.59) / 2.25,0,1)
      if (eye > grade + 1.1 + margin) continue
    }
    return true
  }
  for (const [cx, cy, radius] of vault.disks as number[][]) {
    if (Math.hypot(x - cx, z + cy) < radius + margin) return true
  }
  return false
}

function pass(x: number, z: number) {
  return !blocked(x, z, .374) && Number.isFinite(ground(x, z))
}

/** Sweep horizontally in short segments, sliding along edges at a grazing angle. */
export function advance(at: Vector3, dx: number, dz: number) {
  const steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / .058))
  dx /= steps
  dz /= steps
  const x0 = at.x, z0 = at.z
  for (let i = 0; i < steps; i++) {
    const x = at.x + dx, z = at.z + dz
    if (pass(x, z)) { at.x = x; at.z = z }
    else if (dx && pass(x, at.z)) at.x = x
    else if (dz && pass(at.x, z)) at.z = z
  }
  at.y = ground(at.x, at.z)
  return Math.hypot(at.x - x0, at.z - z0)
}

/** Probe the boom using the same solid survey as movement. Ease back out
 * after a wall, but retract before allowing the camera to cross one. */
export function boomLimit(target: Vector3, dir: Vector3, length: number) {
  for (let t = .16; t < length + .09; t += .085) {
    const x = target.x + t * dir.x, z = target.z + t * dir.z, h = target.y + t * dir.y
    const floor = ground(x, z)
    if (blocked(x, z, .14, h) || (Number.isFinite(floor) && h < floor + .16)
      || (Math.abs(x) > 7.15 && h > 3.25)) return Math.max(.54, t - .11)
  }
  return length
}

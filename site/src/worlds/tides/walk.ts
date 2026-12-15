import { MathUtils, type PerspectiveCamera } from 'three'
import type { Controls } from '../../world'
import survey from '../../data/tides.json'

// The model and its clearance survey use metres, +Z up. Work in plan until the
// very last step so that tall, narrow stair flights share the author's slopes.
const r = .287
const stairs = survey.stairs.map(s => {
  const [x, y] = s.foot
  const u = s.head[0] - x, v = s.head[1] - y
  const length = Math.hypot(u, v)
  return { x, y, u, v, cross: length * s.width / 2, square: length * length, from: s.z0, rise: s.z1 - s.z0 }
})

export function floorAt(x: number, y: number): number | undefined {
  const [a, b, c] = survey.boundary
  if (Math.abs(x) > a - r || Math.abs(y) > b - r || Math.abs(x) + Math.abs(y) > c - 1.415 * r) return
  for (const box of survey.blocks) {
    const dx = Math.max(box[0] - x, x - box[2], 0)
    const dy = Math.max(box[1] - y, y - box[3], 0)
    if (dx * dx + dy * dy < r * r) return
  }
  for (const [cx, cy, radius] of survey.disks) {
    if ((x - cx) ** 2 + (y - cy) ** 2 < (radius + r) ** 2) return
  }
  for (const s of stairs) {
    const dx = x - s.x, dy = y - s.y
    const t = (dx * s.u + dy * s.v) / s.square
    if (t >= 0 && t <= 1 && Math.abs(dx * s.v - dy * s.u) <= s.cross) return s.from + s.rise * t
  }
  for (let i = survey.floors.length - 1; i >= 0; i--) {
    const [x0, y0, x1, y1, h] = survey.floors[i]
    if (x >= x0 && x <= x1 && y >= y0 && y <= y1) return h
  }
}

export function promenade(camera: PerspectiveCamera) {
  let active = false, yaw = 0, pitch = 0, fov = 68
  let x = 0, y = 0, ground = 0, vx = 0, vy = 0

  function view() {
    camera.position.set(x, ground + 1.65, -y)
    camera.rotation.set(-pitch, -yaw, 0, 'YXZ')
    if (camera.fov !== fov) {
      camera.fov = fov
      camera.updateProjectionMatrix()
    }
  }

  function play(enabled: boolean) {
    active = enabled
    if (!active) return
    x = survey.spawn[0]
    y = survey.spawn[1]
    ground = survey.spawn[2]
    yaw = Math.atan2(survey.facing[0], survey.facing[1])
    pitch = -.16
    fov = camera.aspect >= 1 ? 66 : 80
    vx = vy = 0
    view()
  }

  function step(dx: number, dy: number) {
    const z = floorAt(x + dx, y + dy)
    if (z === undefined || Math.abs(z - ground) > .06) return false
    x += dx
    y += dy
    ground = z
    return true
  }

  function update(dt: number, input: Controls) {
    if (!active) return
    yaw += input.dx
    pitch = MathUtils.clamp(pitch + input.dy, -1.53, 1.53)
    fov = MathUtils.clamp(fov * Math.exp(.28 * input.zoom), 32, 92)
    const run = input.held.has('ShiftLeft') || input.held.has('ShiftRight')
    const speed = (run ? 5.25 : 2.95) / Math.max(1, Math.hypot(input.right, input.forward))
    const c = Math.cos(yaw), s = Math.sin(yaw)
    vx = MathUtils.damp(vx, (c * input.right + s * input.forward) * speed, 15, dt)
    vy = MathUtils.damp(vy, (c * input.forward - s * input.right) * speed, 15, dt)
    const distance = Math.hypot(vx, vy) * dt
    if (distance > .00001) {
      const count = Math.ceil(distance / .045)
      const dx = vx * dt / count, dy = vy * dt / count
      for (let i = 0; i < count; i++) {
        if (step(dx, dy)) continue
        if (dx) step(dx, 0)
        if (dy) step(0, dy)
      }
    }
    view()
  }

  function status() {
    if (ground < -.1) return 'Quay'
    if (Math.abs(x) > 14 || Math.abs(y) > 22) return y < 0 ? 'South terrace' : 'North terrace'
    if (y > 6) return 'Solar clock'
    if (Math.abs(x) > 9) return x > 0 ? 'East gallery' : 'West gallery'
    return 'Grand nave'
  }

  return { play, update, status }
}

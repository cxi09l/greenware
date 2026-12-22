import { type SkinnedMesh, Quaternion, Vector3 } from 'three'
import type { Capsule } from './capsules.ts'
import { Limb, reach, reachResult } from './reach.ts'
import { index, sides, type Joint, type Rig, type Side } from './rig.ts'

/** Keeps a figure's arms out of its own chest and head.
 *
 * The clothed trunk and the head are each measured once, in the bind pose, as a
 * table of radii around an upright axis: how far the surface stands out at each
 * height and direction. Every frame a few points along the forearm and hand are
 * looked up in those tables, and the arm is moved out by what it is inside. */

const TURNS = 36, ROWS = 24
/** Space left between the arm and the surface, metres. */
const SKIN = .006
/** Points along the arm, from the elbow (0) to the wrist (1) and on to the knuckles. */
const SAMPLES = [0, .25, .5, .75, 1, 1.32]
const PASSES = 12
/** Hair further out than this from the middle of the head gives way to a hand, metres. */
const SKULL = .125

export type Shell = {
  joint: number
  /** Axis position in the bind pose, and the heights the table covers. */
  x: number; z: number; low: number; high: number
  radii: Float32Array
}

/** Measure the surface carried by some joints around the axis through `at`. */
export function measureShell(meshes: SkinnedMesh[], joint: Joint, carriers: Joint[], at: Vector3, low: number, high: number,
  most = 1): Shell {
  const radii = new Float32Array(TURNS * ROWS), p = new Vector3(), corner = [new Vector3(), new Vector3(), new Vector3()]
  const shell = { joint: index[joint], x: at.x, z: at.z, low, high, radii }
  for (const mesh of meshes) {
    const position = mesh.geometry.getAttribute('position')
    const skinIndex = mesh.geometry.getAttribute('skinIndex'), skinWeight = mesh.geometry.getAttribute('skinWeight')
    const carried = mesh.skeleton.bones.map(b => carriers.includes(b.name as Joint))
    const faces = mesh.geometry.index
    const share = (i: number) => {
      let sum = 0
      for (let k = 0; k < 4; k++) if (carried[skinIndex.getComponent(i, k)]) sum += skinWeight.getComponent(i, k)
      return sum
    }
    const count = faces ? faces.count : position.count
    for (let f = 0; f < count; f += 3) {
      let own = true
      for (let k = 0; k < 3; k++) {
        const i = faces ? faces.getX(f + k) : f + k
        own &&= share(i) > .7
        corner[k].fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld)
      }
      if (!own) continue
      // Corners and the middle of each edge, so that large triangles leave no holes.
      for (let k = 0; k < 6; k++) {
        if (k < 3) p.copy(corner[k])
        else p.addVectors(corner[k - 3], corner[(k - 2) % 3]).multiplyScalar(.5)
        const row = (p.y - low) / (high - low) * (ROWS - 1)
        if (row < -.5 || row > ROWS - .5) continue
        const turn = Math.round(Math.atan2(p.x - at.x, p.z - at.z) / (2 * Math.PI) * TURNS + TURNS) % TURNS
        const cell = Math.min(ROWS - 1, Math.max(0, Math.round(row))) * TURNS + turn
        radii[cell] = Math.max(radii[cell], Math.hypot(p.x - at.x, p.z - at.z))
      }
    }
  }
  for (let i = 0; i < radii.length; i++) radii[i] = Math.min(radii[i], most)
  // Fill cells no vertex fell in from their neighbours on the same row, then even out.
  for (let row = 0; row < ROWS; row++) {
    const line = radii.subarray(row * TURNS, (row + 1) * TURNS)
    for (let pass = 0; pass < TURNS && line.some(r => !r) && line.some(r => r); pass++) {
      const before = line.slice()
      for (let i = 0; i < TURNS; i++) if (!before[i]) line[i] = Math.max(before[(i + 1) % TURNS], before[(i + TURNS - 1) % TURNS])
    }
  }
  return shell
}

/** Radius of the shell toward (x, z) at height y, easing to nothing past both ends. */
function radiusAt(shell: Shell, x: number, y: number, z: number) {
  const { radii, low, high } = shell
  const row = (y - low) / (high - low) * (ROWS - 1)
  if (row <= -2 || row >= ROWS + 1) return 0
  const end = row < 0 ? 1 + row / 2 : row > ROWS - 1 ? 1 - (row - ROWS + 1) / 2 : 1
  const r0 = Math.min(ROWS - 2, Math.max(0, Math.floor(row))), fr = Math.min(1, Math.max(0, row - r0))
  const turn = Math.atan2(x, z) / (2 * Math.PI) * TURNS + TURNS
  const t0 = Math.floor(turn) % TURNS, t1 = (t0 + 1) % TURNS, ft = turn - Math.floor(turn)
  const a = radii[r0 * TURNS + t0] * (1 - ft) + radii[r0 * TURNS + t1] * ft
  const b = radii[(r0 + 1) * TURNS + t0] * (1 - ft) + radii[(r0 + 1) * TURNS + t1] * ft
  return (a * (1 - fr) + b * fr) * end
}

const local = new Vector3(), back = new Quaternion()

/** Bring a world point into a shell's bind frame, about its axis. */
function toShell(shell: Shell, body: Rig, p: Vector3) {
  const j = shell.joint
  local.subVectors(p, body.place[j]).applyQuaternion(back.copy(body.turn[j]).invert()).add(body.restPosition[j])
  local.x -= shell.x
  local.z -= shell.z
  return local
}

/** How far round the front an arm may cross to the other side, radians from straight ahead. */
const CROSS = .75
/** Directions an arm at rest or swung back never needs: past CROSS, up to straight behind. */
const EDGE = .35

/** Swing a point that has crossed too far back round the front, at the distance it had.
 * Returns whether it moved. */
function uncross(shell: Shell, body: Rig, p: Vector3, side: Side) {
  const { x, y, z } = toShell(shell, body, p), own = side === 'left' ? 1 : -1
  const around = Math.atan2(x * own, z), away = Math.hypot(x, z)
  if (around >= -CROSS || y < shell.low - .1 || y > shell.high + .1) return false
  // Eased, so a hand slows into the limit rather than hitting it.
  const over = -CROSS - around, held = -CROSS - EDGE * (1 - Math.exp(-over / EDGE))
  local.set(Math.sin(held) * away * own + shell.x, y, Math.cos(held) * away + shell.z)
  const j = shell.joint
  p.copy(local).sub(body.restPosition[j]).applyQuaternion(body.turn[j]).add(body.place[j])
  return true
}

/** How far a ball is inside the shell, and the world direction out of it. */
export function inside(shell: Shell, body: Rig, p: Vector3, radius: number, out: Vector3) {
  const { turn } = body, j = shell.joint
  const { x, z } = toShell(shell, body, p), away = Math.hypot(x, z)
  const depth = radiusAt(shell, x, local.y, z) + radius - away
  if (away < 1e-5) out.set(0, 0, 1)
  else out.set(x / away, 0, z / away)
  out.applyQuaternion(turn[j])
  return depth
}

export type ArmClearance = { shells: Shell[]; limbs: Record<Side, Limb>; radius: Record<Side, [number, number]> }

export function armClearance(meshes: SkinnedMesh[], body: Rig, capsules: Capsule[]): ArmClearance {
  const rest = body.restPosition, behind = new Vector3(0, 0, -1)
  const chest = rest[index.chest], neck = rest[index.neck], head = rest[index.head]
  const limb = (s: Side) => new Limb(rest[index[`${s}_upper_arm`]], rest[index[`${s}_lower_arm`]], rest[index[`${s}_hand`]], behind)
  const size = (s: Side): [number, number] => [capsules[index[`${s}_lower_arm`]].radius, capsules[index[`${s}_hand`]].radius]
  return {
    shells: meshes.length ? [
      measureShell(meshes, 'chest', ['hips', 'spine', 'chest'], chest, chest.y - .12, neck.y),
      measureShell(meshes, 'head', ['head'], head, head.y - .01, head.y + .24, SKULL),
    ] : [],
    limbs: { left: limb('left'), right: limb('right') },
    radius: { left: size('left'), right: size('right') },
  }
}

const elbow = new Vector3(), wrist = new Vector3(), knuckles = new Vector3(), point = new Vector3(), way = new Vector3()
const pole = new Vector3(), line = new Vector3(), moveElbow = new Vector3(), moveWrist = new Vector3()
const upper = new Quaternion(), lower = new Quaternion(), hold = new Quaternion(), solved = reachResult()

/** Place one of the sample points between elbow, wrist and knuckles. */
function along(t: number) {
  if (t <= 1) return point.lerpVectors(elbow, wrist, t)
  return point.copy(knuckles).sub(wrist).multiplyScalar((t - 1) / .32).add(wrist)
}

/** Deepest any part of the forearm or hand is inside the trunk or head, metres. */
export function armDepth(clear: ArmClearance, body: Rig, side: Side) {
  let worst = -1
  read(body, side)
  for (const shell of clear.shells) for (const t of SAMPLES) {
    const [arm, hand] = clear.radius[side]
    worst = Math.max(worst, inside(shell, body, along(t), t < 1 ? arm + (hand - arm) * t : hand, way))
  }
  return worst
}

function read(body: Rig, side: Side) {
  elbow.copy(body.place[index[`${side}_lower_arm`]])
  const hand = index[`${side}_hand`]
  wrist.copy(body.place[hand])
  // The fingers run out along the arm in the bind pose.
  knuckles.set(side === 'left' ? .085 : -.085, 0, 0).applyQuaternion(body.turn[hand]).add(wrist)
}

/** Move both arms out of the trunk and head. Call after the pose is final and before it is written. */
export function clearArms(clear: ArmClearance, body: Rig) {
  if (!clear.shells.length) return
  for (const side of sides) {
    const up = index[`${side}_upper_arm`], mid = index[`${side}_lower_arm`], hand = index[`${side}_hand`]
    const limb = clear.limbs[side], [thick, thin] = clear.radius[side], root = body.place[up]
    for (let pass = 0; pass < PASSES; pass++) {
      read(body, side)
      moveElbow.set(0, 0, 0)
      moveWrist.set(0, 0, 0)
      let deepest = 0
      const chest = clear.shells[0]
      point.copy(wrist)
      if (uncross(chest, body, wrist, side)) {
        knuckles.add(wrist).sub(point)
        deepest = wrist.distanceTo(point)
      }
      for (const shell of clear.shells) for (const t of SAMPLES) {
        const depth = inside(shell, body, along(t), t < 1 ? thick + (thin - thick) * t : thin, way) + SKIN
        if (depth <= 0) continue
        deepest = Math.max(deepest, depth)
        // Share the push between the joints it lies between; keep the largest asked of each.
        const w = Math.min(1, t)
        if (depth * (1 - w) > moveElbow.length()) moveElbow.copy(way).multiplyScalar(depth * (1 - w))
        if (depth * w > moveWrist.length()) moveWrist.copy(way).multiplyScalar(depth * w)
      }
      if (deepest < .001) break
      elbow.add(moveElbow)
      wrist.add(moveWrist)
      line.subVectors(wrist, root).normalize()
      pole.subVectors(elbow, root)
      pole.addScaledVector(line, -pole.dot(line))
      if (pole.lengthSq() < 1e-6) pole.set(side === 'left' ? 1 : -1, -1, 0)
      hold.copy(body.turn[mid]).invert().multiply(body.turn[hand])
      reach(root, wrist, limb.upper, limb.lower, pole, solved, 1)
      limb.turns(root, solved, upper, lower)
      body.set(up, upper)
      body.set(mid, lower)
      body.set(hand, hold.premultiply(lower))
    }
  }
}

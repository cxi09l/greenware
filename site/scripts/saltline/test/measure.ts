/** Run a figure through the public actor interface and measure what a viewer
 * would see: joint angles, weight over the feet, planted-foot sliding. */
import { readFile } from 'node:fs/promises'
import type { TestContext } from 'node:test'
import { Vector3, type Quaternion } from 'three'
import { driveActor, loadActor, placeActor, requestMove, type Actor, type CastName } from '../../../src/saltline/world/actor.ts'
import type { Move } from '../../../src/saltline/world/moves.ts'
import type { Navigation } from '../../../src/saltline/world/navigation.ts'
import { index, type Joint, type Side } from '../../../src/saltline/world/rig.ts'
import { modelFile } from './skeleton.ts'

export const flat: Navigation = {
  ground(_x, _z, _below, out) { out.height = 0; out.normal.set(0, 1, 0); return true },
  solid() { return false },
  cast(_origin, _direction, distance) { return distance },
}

export const RATE = 60

/** The same GLB with plain materials: Node cannot decode pictures, and motion does not need them. */
export function untextured(glb: Uint8Array<ArrayBuffer>) {
  const head = new DataView(glb.buffer), length = head.getUint32(12, true)
  const json = JSON.parse(new TextDecoder().decode(glb.subarray(20, 20 + length)))
  json.materials = json.materials?.map((m: { name?: string }) => ({ name: m.name }))
  for (const key of ['textures', 'images', 'samplers']) delete json[key]
  // Blanks keep the length, so the rest of the file stays where it was.
  glb.set(new TextEncoder().encode(JSON.stringify(json).padEnd(length)), 20)
  return glb
}

/** Load a character's GLB and motion data from disk. */
export async function load(_t: TestContext, name: CastName) {
  const model = untextured(Uint8Array.from(await readFile(modelFile(name))))
  const motion = await readFile(new URL(`../../../src/saltline/motion/${name}.json`, import.meta.url), 'utf8')
  const actor = await loadActor(name, model.buffer, JSON.parse(motion))
  placeActor(actor, 0, 0, 0, 0, flat)
  return actor
}

export type Frame = {
  place: Vector3[]
  /** Heading of the pelvis and ribcage in degrees. */
  hips: number
  chest: number
  position: Vector3
  heading: number
  air: number
  /** Whether the motion holds both feet to the floor. */
  planted: boolean
}

function yaw(q: Quaternion) {
  const left = new Vector3(1, 0, 0).applyQuaternion(q)
  return Math.atan2(-left.z, left.x) * 180 / Math.PI
}

export function snapshot(actor: Actor): Frame {
  return {
    place: actor.rig.place.map(v => v.clone()),
    hips: yaw(actor.rig.turn[index.hips]),
    chest: yaw(actor.rig.turn[index.chest]),
    position: actor.step.position.clone(),
    heading: actor.step.heading,
    air: actor.air,
    planted: actor.shown.foot.every(contact => contact > 0),
  }
}

export type Input = { x?: number; z?: number; running?: boolean; jump?: boolean; blocking?: boolean; move?: Move; partner?: Actor }

/** Drive for `count` frames; `input` gives the controls for each. */
export function drive(actor: Actor, count: number, input: (frame: number) => Input = () => ({})) {
  return Array.from({ length: count }, (_, i) => {
    const { x = 0, z = 0, running, jump, blocking = false, move, partner } = input(i)
    if (move) requestMove(actor, move)
    driveActor(actor, 1 / RATE, { wishX: x, wishZ: z, running, jump, blocking, partner }, flat)
    return snapshot(actor)
  })
}

export const at = (f: Frame, joint: Joint) => f.place[index[joint]]

/** Knee bend in degrees; zero is a straight leg. */
export function knee(f: Frame, side: Side) {
  const bend = at(f, `${side}_lower_leg`)
  const thigh = at(f, `${side}_upper_leg`).clone().sub(bend)
  return 180 - thigh.angleTo(at(f, `${side}_foot`).clone().sub(bend)) * 180 / Math.PI
}

export const range = (values: number[]) => Math.max(...values) - Math.min(...values)

/** Share of the stance, from the rear foot (0) to the lead foot (1), that the
 * pelvis stands over. */
export function weightForward(f: Frame) {
  const rear = at(f, 'right_foot'), span = at(f, 'left_foot').clone().sub(rear).setY(0)
  return at(f, 'hips').clone().sub(rear).setY(0).dot(span) / span.lengthSq()
}

/** Mean horizontal speed, in m/s, of toe joints that are down on the floor on
 * consecutive frames. A toe is down within 2 cm of its lowest height, which
 * takes in the flat of the stance and the push off the ball of the foot. */
export function slide(frames: Frame[]) {
  let total = 0, count = 0
  for (const toe of ['left_toes', 'right_toes'] as const) {
    const floor = Math.min(...frames.map(f => at(f, toe).y))
    for (let i = 1; i < frames.length; i++) {
      const now = at(frames[i], toe), before = at(frames[i - 1], toe)
      if (now.y > floor + .02 || before.y > floor + .02) continue
      total += Math.hypot(now.x - before.x, now.z - before.z) * RATE
      count++
    }
  }
  return { speed: count ? total / count : 0, share: count / (2 * frames.length) }
}

export function speed(frames: Frame[], joint: Joint) {
  return frames.slice(1).map((f, i) => at(f, joint).distanceTo(at(frames[i], joint)) * RATE)
}

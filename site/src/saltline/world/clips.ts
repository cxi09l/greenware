/** Motion clips as data. They are compiled from the hand-keyed library in
 * `scripts/saltline/motion` into `src/saltline/motion/<character>.json`, one file per figure.
 *
 * A pose is a pelvis position relative to the character's root on the floor,
 * in the character's own frame (+Z forward, +X left), and a world-space
 * rotation from the bind pose for every joint. */
import { Quaternion, Vector3 } from 'three'
import { joints } from './rig.ts'

/** How a foot bears on the floor. It pivots about the heel or ball when
 * those are what touch. */
export const Contact = { none: 0, heel: 1, flat: 2, ball: 3 } as const

export type Pose = { pelvis: Vector3; turn: Quaternion[]; foot: [number, number]; fist: number }

export const makePose = (): Pose => ({
  pelvis: new Vector3(), turn: joints.map(() => new Quaternion()), foot: [0, 0], fist: 0,
})

export function copyPose(from: Pose, to: Pose) {
  to.pelvis.copy(from.pelvis)
  for (let i = 0; i < joints.length; i++) to.turn[i].copy(from.turn[i])
  to.foot[0] = from.foot[0]
  to.foot[1] = from.foot[1]
  to.fist = from.fist
  return to
}

export type Clip = {
  name: string
  frames: number
  seconds: number
  loop: boolean
  /** Ground covered by one loop, metres. */
  stride: number
  hit: [number, number] | null
  turns: Float32Array
  pelvis: Float32Array
  feet: Uint8Array
  fist: Float32Array
  /** Forward root motion, metres from the start. */
  travel: Float32Array | null
  /** Heading change, radians from the start. */
  heading: Float32Array | null
}

export type ClipData = {
  version: 2
  character: string
  joints: string[]
  clips: Record<string, {
    frames: number; seconds: number; loop?: boolean; stride?: number; hit?: number[]
    /** Quaternions x 10000, four per joint per frame. */
    turns: number[]
    /** Metres x 10000. */
    pelvis: number[]; travel?: number[]
    feet: number[]
    /** Percent. */
    fist: number[]
    /** Radians x 10000. */
    heading?: number[]
  }>
}

export type Clips = Map<string, Clip>

export function parseClips(data: ClipData, character: string): Clips {
  const fail = (what: string) => new Error('Incompatible motion data for ' + character + ': ' + what)
  if (data.version !== 2 || data.character !== character) throw fail('header')
  if (data.joints.join() !== joints.join()) throw fail('joint order')
  const out: Clips = new Map()
  const scaled = (a: number[]) => Float32Array.from(a, v => v / 10000)
  for (const [name, c] of Object.entries(data.clips)) {
    const n = c.frames
    if (!(n > 0) || !(c.seconds > 0) || c.turns.length !== n * joints.length * 4 || c.pelvis.length !== n * 3
      || c.feet.length !== n * 2 || c.fist.length !== n || (c.travel && c.travel.length !== n)
      || (c.heading && c.heading.length !== n)) throw fail(name)
    out.set(name, {
      name, frames: n, seconds: c.seconds, loop: !!c.loop, stride: c.stride ?? 0,
      hit: c.hit ? [c.hit[0], c.hit[1]] : null,
      turns: scaled(c.turns), pelvis: scaled(c.pelvis), feet: Uint8Array.from(c.feet),
      fist: Float32Array.from(c.fist, v => v / 100),
      travel: c.travel ? scaled(c.travel) : null, heading: c.heading ? scaled(c.heading) : null,
    })
  }
  return out
}

/** Frame pair and blend at a time, reused so sampling allocates nothing. */
const at = { a: 0, b: 0, f: 0 }

/** Loops wrap; other clips hold their ends. */
function seek(clip: Clip, t: number) {
  const n = clip.frames
  if (clip.loop) {
    const p = ((t / clip.seconds) % 1 + 1) % 1 * n
    at.a = Math.floor(p) % n
    at.b = (at.a + 1) % n
    at.f = p - Math.floor(p)
  } else {
    const p = Math.max(0, Math.min(1, t / clip.seconds)) * (n - 1)
    at.a = Math.floor(p)
    at.b = Math.min(n - 1, at.a + 1)
    at.f = p - at.a
  }
  return at
}

const next = new Quaternion(), end = new Vector3()

export function sample(clip: Clip, t: number, out: Pose) {
  const { a, b, f } = seek(clip, t)
  out.pelvis.fromArray(clip.pelvis, a * 3).lerp(end.fromArray(clip.pelvis, b * 3), f)
  const n = joints.length * 4
  for (let i = 0; i < joints.length; i++) {
    out.turn[i].fromArray(clip.turns, a * n + i * 4).slerp(next.fromArray(clip.turns, b * n + i * 4), f).normalize()
  }
  const nearest = f < .5 ? a : b
  out.foot[0] = clip.feet[nearest * 2]
  out.foot[1] = clip.feet[nearest * 2 + 1]
  out.fist = clip.fist[a] + (clip.fist[b] - clip.fist[a]) * f
  return out
}

function scalar(values: Float32Array | null, clip: Clip, t: number) {
  if (!values) return 0
  const { a, b, f } = seek(clip, t)
  return values[a] + (values[b] - values[a]) * f
}
export const travelAt = (clip: Clip, t: number) => scalar(clip.travel, clip, t)
export const headingAt = (clip: Clip, t: number) => scalar(clip.heading, clip, t)

/** Blend toward another pose, for gait and direction mixes. */
export function mixPose(into: Pose, other: Pose, weight: number) {
  if (weight <= 0) return into
  into.pelvis.lerp(other.pelvis, weight)
  for (let i = 0; i < joints.length; i++) into.turn[i].slerp(other.turn[i], weight)
  into.fist += (other.fist - into.fist) * weight
  if (weight > .5) { into.foot[0] = other.foot[0]; into.foot[1] = other.foot[1] }
  return into
}

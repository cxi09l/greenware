/** Frames to the player's clip data, shared by the keyed and the generated
 * motion so both are stored the same way. */
import { Quaternion, Vector3 } from 'three'
import type { ClipData } from '../../../src/saltline/world/clips.ts'
import { joints } from '../../../src/saltline/world/rig.ts'

export type Frame = {
  /** World rotation from the bind pose per joint, with the clip heading removed. */
  turns: Quaternion[]
  pelvis: Vector3
  /** Contact code for the left and right foot. */
  feet: [number, number]
  fist: number
  /** Forward root motion in metres. */
  travel?: number
  /** Heading change in radians. */
  heading?: number
}

type Stored = ClipData['clips'][string]

export function encode(frames: Frame[], meta: Pick<Stored, 'seconds' | 'loop' | 'stride' | 'hit'>): Stored {
  const turns: number[] = [], pelvis: number[] = [], feet: number[] = [], fist: number[] = []
  const travel: number[] = [], heading: number[] = []
  const previous = joints.map(() => new Quaternion())
  // Fixed point keeps the file small and compresses well.
  const fixed = (v: number) => Math.round(v * 10000)
  for (const [i, f] of frames.entries()) {
    for (let j = 0; j < joints.length; j++) {
      const q = f.turns[j].clone().normalize()
      // Keep neighbouring frames on the same side of the quaternion sphere.
      if (i && q.dot(previous[j]) < 0) q.set(-q.x, -q.y, -q.z, -q.w)
      previous[j].copy(q)
      turns.push(fixed(q.x), fixed(q.y), fixed(q.z), fixed(q.w))
    }
    pelvis.push(fixed(f.pelvis.x), fixed(f.pelvis.y), fixed(f.pelvis.z))
    feet.push(...f.feet)
    fist.push(Math.round(Math.max(0, Math.min(1, f.fist)) * 100))
    if (f.travel !== undefined) travel.push(fixed(f.travel))
    heading.push(fixed(f.heading ?? 0))
  }
  return {
    frames: frames.length, ...meta, turns, pelvis, feet, fist,
    ...(travel.length ? { travel } : {}),
    ...(heading.some(v => v) ? { heading } : {}),
  }
}

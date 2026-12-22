/** How each figure carries the same choreography. Applied to the keyed poses
 * before they are fitted to the skeleton, so stances, gaits and transitions all
 * agree. Contact timing is shared: only what happens around it changes. */
import type { Motion } from './library.ts'
import type { Pose } from './pose.ts'

export type Style = {
  /** Each foot this much further from the midline, metres. */
  width: number
  /** Loose arms held this much further from the body, degrees. */
  arms: number
  /** Changes to the raised rear hand and its elbow, to sit clear of this figure's jacket. */
  rear: Pose
  /** In loops, scale on the swing about its mean of: the turn of hips and chest,
   * the dip of the shoulders, the hip roll and the bounce. */
  twist: number
  shoulders: number
  hips: number
  bounce: number
  /** How strikes come back after contact: above zero snaps back early, below
   * zero hangs on the follow-through. Keep within ±.3. */
  snap: number
}

export const styles: Record<'redline' | 'afterglow', Style> = {
  // Heavy and wide, rolling the shoulders.
  redline: { width: .028, arms: 6, rear: { r_ex: .4, r_x: .06, r_z: .06 }, twist: 1.3, shoulders: 1.9, hips: .8, bounce: .75, snap: -.16 },
  // Light and narrow, springing from the feet and quick to recover.
  afterglow: { width: -.026, arms: 1, rear: { r_x: .06, r_z: .06 }, twist: .85, shoulders: .7, hips: 1.7, bounce: 1.5, snap: .18 },
}

const scaled = { yaw: 'twist', cy: 'twist', cr: 'shoulders', roll: 'hips', py: 'bounce' } as const

export function styled(motion: Motion, style: Style): Motion {
  const mean: Pose = {}
  if (motion.loop) {
    for (const channel of Object.keys(scaled)) {
      let sum = 0
      for (let i = 0; i < 48; i++) sum += motion.at(i / 48 * motion.seconds)[channel]
      mean[channel] = sum / 48
    }
  }
  const end = motion.hit?.[1]
  // A leg comes back a third as sharply: any faster and it outruns the kick.
  const snap = motion.name === 'front_kick' || motion.name === 'roundhouse' ? style.snap / 3 : style.snap
  /** Time in the keyed strike that shows at time t. Both ends stay put. */
  const warp = (t: number) => {
    if (end === undefined || t <= end) return t
    const span = motion.seconds - end, u = (t - end) / span
    return end + span * (u + snap * Math.sin(Math.PI * u) ** 2)
  }
  return {
    ...motion,
    at: t => {
      const out = { ...motion.at(warp(t)) }
      if (motion.loop) {
        for (const [channel, scale] of Object.entries(scaled)) out[channel] = mean[channel] + (out[channel] - mean[channel]) * style[scale]
      }
      for (const s of ['l', 'r']) {
        out[s + '_fx'] += style.width
        out[s + '_aa'] += style.arms
      }
      // Only while it guards: a punch still goes where it was keyed.
      const up = out.r_ik * Math.max(0, Math.min(1, (.75 - out.r_z) / .25))
      for (const [channel, change] of Object.entries(style.rear)) out[channel] += change * up
      return out
    },
  }
}

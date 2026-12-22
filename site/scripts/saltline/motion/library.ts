/** Every motion the player uses, keyed by hand here. Nothing is captured,
 * generated or retargeted from anyone else's animation.
 *
 * Loops are written over one stride with the left heel striking at phase 0 and
 * the right at .5. One-shot motions are written in seconds. */
import { blend, both, curve, ease, keyed, mirror, pose, rest, window, type Key, type Pose, type Tracks } from './pose.ts'

export type Motion = {
  name: string
  seconds: number
  rate: number
  loop?: boolean
  at: (t: number) => Pose
  /** Which feet bear weight; by default, any foot on the floor. */
  plant?: (t: number) => [boolean, boolean]
  /** Ground covered by one loop. */
  stride?: number
  /** Forward root motion of a one-shot, metres at time t. */
  travel?: (t: number) => number
  /** Window in which a strike can land. */
  hit?: [number, number]
}

const wrap = (v: number) => ((v % 1) + 1) % 1
const cos = (p: number, shift = 0) => Math.cos(2 * Math.PI * (p - shift))
const sin = (p: number, shift = 0) => Math.sin(2 * Math.PI * (p - shift))

// ---------------------------------------------------------------- stances

export const stand = pose({ ...both({ fx: .15, fw: 9 }) })

/** Orthodox fighting stance: left side and foot lead. */
export const guard = pose({
  py: -.085, pz: -.01, yaw: -32, pitch: 5, cy: -30, cg: -30, cp: 11, hy: -5, hp: 7, fist: 1,
  l_fx: .11, l_fz: .2, l_fw: -14, l_fp: 0, l_kx: 4,
  r_fx: .17, r_fz: -.22, r_fw: 44, r_fp: 17,
  l_ik: 1, l_x: .085, l_y: .1, l_z: .63, l_ex: .2, l_ey: -1, l_ez: -.1, l_sf: 6, l_sh: 3,
  r_ik: 1, r_x: .19, r_y: .16, r_z: .42, r_ex: .35, r_ey: -1, r_ez: -.25, r_sf: 4, r_sh: 4,
})

/** Fists at the cheeks, elbows in. The player takes only the arms from this,
 * and its lean in the trunk as a change from the guard. */
export const block = pose({
  py: -.12, cp: 17, hp: 14, l_ik: 1, l_x: .1, l_y: .06, l_z: .55, l_ex: .02, l_ey: -1, l_ez: .1, l_sh: 7, l_sf: 9,
  r_ik: 1, r_x: .17, r_y: .05, r_z: .5, r_ex: .02, r_ey: -1, r_ez: .1, r_sh: 7, r_sf: 9,
}, guard)

// ---------------------------------------------------------------- gaits

type FootPlace = { fx: number; fz: number; fw: number }
type GaitShape = {
  stride: number
  duty: number
  /** How far ahead of its home a foot lands, in the direction of travel. */
  reach: number
  dir: [number, number]
  home: [FootPlace, FootPlace]
  stancePitch: Key[]
  swingPitch: Key[]
  lift: Key[]
}

/** One foot through a stride. While planted it moves back at ground speed. */
function footAt(g: GaitShape, p: number, home: FootPlace, sign: number) {
  let along: number, pitch: number, lift = 0
  if (p < g.duty) {
    along = g.reach - g.stride * p
    pitch = curve(g.stancePitch, p)
  } else {
    const s = (p - g.duty) / (1 - g.duty)
    const from = g.reach - g.stride * g.duty, to = g.reach
    // Leave and arrive moving with the ground, so the foot does not jerk.
    const m = -g.stride * (1 - g.duty)
    const s2 = s * s, s3 = s2 * s
    along = (2 * s3 - 3 * s2 + 1) * from + (s3 - 2 * s2 + s) * m + (-2 * s3 + 3 * s2) * to + (s3 - s2) * m
    pitch = curve(g.swingPitch, s)
    lift = curve(g.lift, s)
  }
  const x = sign * home.fx + g.dir[0] * along
  return { fx: sign * x, fz: home.fz + g.dir[1] * along, fy: lift, fp: pitch, fw: home.fw }
}

function gait(g: GaitShape, body: (p: number) => Pose) {
  return {
    at(p: number): Pose {
      const out = body(wrap(p))
      for (const [s, offset, sign] of [['l', 0, 1], ['r', .5, -1]] as const) {
        const f = footAt(g, wrap(p - offset), g.home[sign > 0 ? 0 : 1], sign)
        for (const [k, v] of Object.entries(f)) out[s + '_' + k] = v
      }
      return out
    },
    plant: (p: number): [boolean, boolean] => [wrap(p) < g.duty, wrap(p - .5) < g.duty],
  }
}

const walkShape: GaitShape = {
  stride: 1.5, duty: .61, reach: .37, dir: [0, 1],
  home: [{ fx: .11, fz: 0, fw: 7 }, { fx: .11, fz: 0, fw: 7 }],
  stancePitch: [[0, -22], [.1, 0, 'f'], [.34, 0, 'f'], [.5, 26], [.61, 56]],
  swingPitch: [[0, 56], [.22, 41], [.52, 6], [.76, -12], [.9, -25], [1, -22]],
  // Enough clearance for the knee to fold to about 60 degrees in early swing.
  lift: [[0, 0], [.2, .09], [.5, .048, 'f'], [.8, .04], [1, 0, 'f']],
}

/** A relaxed walk: hips drop and turn with each step, the chest turns against
 * them, the arms swing from the shoulder with the elbow following late. */
const walkBody = (p: number): Pose => pose({
  px: .03 * sin(p, .05), py: -.03 + .023 * cos(2 * p, .6), pz: .008 * sin(2 * p),
  yaw: -7 * cos(p), pitch: 3, roll: 4.5 * sin(p, -.1),
  cy: 8 * cos(p, .03), cp: 4 + .9 * cos(2 * p, .12), cr: -2.4 * sin(p, -.05),
  hp: 3 - .5 * cos(2 * p, .12), hy: -.8 * cos(p), fist: .25,
  // The hands pass as far behind the hips as they come forward.
  l_af: -10 - 22 * cos(p, .03), r_af: -10 + 22 * cos(p, .03),
  l_ae: 32 - 6 * cos(p, .11), r_ae: 32 + 6 * cos(p, .11),
  l_aa: 8, r_aa: 8, l_at: 8, r_at: 8,
  l_sf: -4.5 * cos(p), r_sf: 4.5 * cos(p),
  l_aw: 5 * cos(p, .18), r_aw: -5 * cos(p, .18),
})

const runShape: GaitShape = {
  stride: 2.6, duty: .31, reach: .27, dir: [0, 1],
  home: [{ fx: .09, fz: 0, fw: 4 }, { fx: .09, fz: 0, fw: 4 }],
  stancePitch: [[0, 4], [.07, 0, 'f'], [.16, 8], [.25, 36], [.31, 58]],
  swingPitch: [[0, 58], [.22, 84], [.45, 48], [.68, 2], [.88, -8], [1, 4]],
  lift: [[0, 0], [.2, .27], [.4, .39, 'f'], [.62, .24], [.85, .12], [1, 0]],
}

const runBody = (p: number): Pose => pose({
  px: .012 * sin(p, -.02), py: -.052 - .036 * cos(2 * p, .32), pz: 0,
  yaw: -11 * cos(p), pitch: 8 + 1.5 * cos(2 * p, .3), roll: 5 * sin(p, -.06),
  cy: 15 * cos(p, .02), cp: 14 + 2.5 * cos(2 * p, .36), cr: -2.5 * sin(p),
  hp: 4 - cos(2 * p, .36), hy: -cos(p), fist: .75,
  l_af: -3 - 44 * cos(p, .02), r_af: -3 + 44 * cos(p, .02),
  l_ae: 90 - 20 * cos(p, .07), r_ae: 90 + 20 * cos(p, .07),
  l_aa: 14, r_aa: 14, l_at: 14, r_at: 14,
  l_sf: -8 * cos(p), r_sf: 8 * cos(p), l_sh: 3 - 2 * cos(p), r_sh: 3 + 2 * cos(p),
})

export const walk = gait(walkShape, walkBody)
export const run = gait(runShape, runBody)

/** Stepping while guarded: short quick steps that never cross the feet. */
function guardGait(dir: [number, number], stride: number) {
  const shape: GaitShape = {
    stride, duty: .64, reach: stride * .64 / 2, dir,
    home: [{ fx: .15, fz: .2, fw: -12 }, { fx: .22, fz: -.23, fw: 40 }],
    stancePitch: dir[1] < 0 ? [[0, 6], [.12, 0, 'f'], [.64, 4]] : [[0, 0, 'f'], [.45, 3], [.64, 18]],
    swingPitch: dir[1] < 0 ? [[0, 4], [.5, 10], [1, 6]] : [[0, 18], [.45, 12], [1, 0]],
    lift: [[0, 0], [.4, .055], [.75, .035], [1, 0]],
  }
  const lean = dir[1] * 3, side = dir[0]
  // A bounce on every step, the shoulders turning against the hips, and the
  // hands riding on both.
  return gait(shape, p => pose({
    px: .026 * sin(p, .07) + side * .01, py: -.098 + .028 * cos(2 * p, .62), pz: -.01 + lean * .004,
    pitch: 5 + lean, cp: 11 + lean + 1.5 * cos(2 * p, .7), cr: -side * 2.5 + 3 * sin(p),
    roll: side * 1.5 + 2.5 * sin(p), yaw: -32 - 6 * cos(p), cy: -30 + 7 * cos(p),
    hp: 7 - 2 * cos(2 * p, .7),
    l_y: .1 + .03 * cos(2 * p, .78), r_y: .16 + .026 * cos(2 * p, .72),
    l_z: .63 + .045 * cos(p, .1), r_z: .42 - .03 * cos(p, .1),
    l_sh: 3 + 2.5 * cos(2 * p, .75), r_sh: 4 + 2.5 * cos(2 * p, .75),
  }, guard))
}

export const guardForward = guardGait([0, 1], .72)
export const guardBack = guardGait([0, -1], .66)
export const guardLeft = guardGait([1, 0], .62)
export const guardRight = guardGait([-1, 0], .62)

// ---------------------------------------------------------------- idles

const idle = (t: number) => {
  // Breathing every 4 s; weight settles onto one leg, then the other.
  const b = Math.sin(t * Math.PI / 2), shift = curve([[0, 0], [1.4, 1], [3.6, .9], [5.2, -.9], [7, -1], [8, 0]], t, 8)
  return pose({
    px: .036 * shift, py: -.016 - .008 * Math.abs(shift) + .002 * b, roll: 2.6 * shift, yaw: 2.2 * shift,
    cr: -1.6 * shift, cy: -1.5 * shift, cp: 2 - 1.3 * b, hr: .8 * shift, hy: 3.5 * Math.sin(t * Math.PI / 4), hp: 2 + .6 * b,
    l_sh: 1.6 * b, r_sh: 1.6 * b, l_af: 3.5 - .8 * b, r_af: 4 - .8 * b, l_aa: 8 + .9 * b, r_aa: 8 + .9 * b,
    l_ae: 14 + b - 2 * shift, r_ae: 14 + b + 2 * shift,
  }, stand)
}

const guardIdle = (t: number) => {
  // On the toes: two bounces to each sway, breathing over the sway.
  const b = Math.sin(t * Math.PI * 2 / 1.1), slow = Math.sin(t * Math.PI * 2 / 2.2), late = Math.sin(t * Math.PI * 2 / 2.2 - 1)
  return pose({
    py: -.088 + .022 * b, pz: -.012 + .022 * slow, px: .022 * slow,
    yaw: -32 - 3 * slow, cy: -30 + 6 * slow, cr: 2 * late, cp: 11 + 1.8 * late,
    l_x: .085 + .025 * late, l_y: .1 + .024 * b, r_y: .16 + .016 * b, l_z: .63 + .06 * slow, r_z: .42 - .025 * slow,
    l_sh: 3 + 2 * b, r_sh: 4 + 2 * b, hy: -5 - slow, r_fp: 17 + 6 * b,
  }, guard)
}

// ---------------------------------------------------------------- strikes

const jab = keyed(guard, {
  pz: [[0, -.01], [.04, -.022], [.12, .07, 'h'], [.17, .075], [.34, -.005], [.44, -.01]],
  py: [[0, -.085], [.04, -.095], [.12, -.075], [.2, -.09], [.44, -.085]],
  yaw: [[0, -32], [.03, -29], [.11, -48, 'f'], [.18, -48], [.36, -30], [.44, -32]],
  cy: [[0, -30], [.045, -25], [.13, -58, 'h'], [.19, -56], [.38, -28], [.44, -30]],
  cp: [[0, 11], [.13, 13], [.44, 11]],
  cr: [[0, 0], [.13, -5], [.2, -4], [.44, 0]],
  hy: [[0, -5], [.13, -8], [.44, -5]],
  l_z: [[0, .63], [.05, .57], [.13, 1.02, 'h'], [.17, 1.0], [.31, .57], [.44, .63]],
  l_x: [[0, .085], [.05, .11], [.13, .02], [.19, .03], [.33, .1], [.44, .085]],
  l_y: [[0, .1], [.05, .1], [.13, .15, 'h'], [.19, .14], [.33, .08], [.44, .1]],
  l_ex: [[0, .2], [.13, .7], [.3, .2], [.44, .2]], l_ey: [[0, -1], [.13, -.7], [.3, -1]],
  l_pr: [[0, 0], [.06, 0], [.13, 75, 'h'], [.2, 70], [.36, 0]],
  l_sf: [[0, 6], [.05, 2], [.13, 20, 'h'], [.2, 18], [.38, 6]], l_sh: [[0, 3], [.13, 10], [.38, 3]],
  // The lead foot steps in as the arm goes.
  l_fz: [[0, .2], [.035, .2], [.115, .29, 'h'], [.3, .29], [.44, .29]],
  l_fy: [[0, 0], [.035, 0], [.075, .032], [.115, 0, 'h']],
  r_fp: [[0, 17], [.04, 14], [.12, 34], [.2, 30], [.44, 17]],
  r_ch: [[0, 1]], r_y: [[0, .16], [.12, .19], [.44, .16]],
})

const cross = keyed(guard, {
  // Load onto the rear leg, then drive: foot, hips, chest, shoulder, fist.
  pz: [[0, -.01], [.09, -.05, 'f'], [.21, .1, 'h'], [.27, .11], [.44, .01], [.56, -.01]],
  px: [[0, 0], [.09, -.035], [.21, .035], [.3, .035], [.56, 0]],
  py: [[0, -.085], [.09, -.125, 'f'], [.21, -.1], [.3, -.11], [.56, -.085]],
  yaw: [[0, -32], [.085, -42, 'f'], [.19, 24, 'h'], [.27, 27], [.45, -20], [.56, -32]],
  pitch: [[0, 5], [.09, 3], [.21, 9], [.3, 9], [.56, 5]],
  cy: [[0, -30], [.1, -40, 'f'], [.215, 42, 'h'], [.28, 46], [.47, -16], [.56, -30]],
  cp: [[0, 11], [.09, 9], [.22, 19], [.3, 19], [.56, 11]],
  cr: [[0, 0], [.09, -4], [.22, 7], [.3, 6], [.56, 0]],
  hy: [[0, -5], [.21, 5], [.56, -5]], hp: [[0, 7], [.21, 11], [.56, 7]],
  r_fw: [[0, 44], [.075, 46], [.19, 0, 'f'], [.34, 4], [.5, 44]],
  r_fp: [[0, 17], [.075, 8], [.19, 46, 'f'], [.3, 44], [.5, 17]],
  r_fz: [[0, -.22], [.1, -.22], [.22, -.17], [.34, -.17], [.5, -.22]],
  r_x: [[0, .19], [.1, .23], [.14, .19], [.215, -.02, 'h'], [.29, -.01], [.44, .21], [.56, .19]],
  r_y: [[0, .16], [.12, .17], [.215, .12, 'h'], [.29, .11], [.44, .12], [.56, .16]],
  r_z: [[0, .42], [.09, .32], [.125, .42], [.215, 1.03, 'h'], [.27, 1.03], [.42, .42], [.56, .42]],
  r_ex: [[0, .35], [.13, .5], [.215, .9], [.42, .35]], r_ey: [[0, -1], [.215, -.55], [.42, -1]],
  r_pr: [[0, 0], [.12, 0], [.215, 80, 'h'], [.29, 75], [.46, 0]],
  r_sf: [[0, 4], [.09, -8], [.22, 24, 'h'], [.29, 24], [.5, 4]], r_sh: [[0, 4], [.215, 14], [.5, 4]],
  // The lead hand comes back to the cheek and turns with the chest.
  l_ch: [[0, 1]], l_z: [[0, .63], [.09, .66], [.2, .5], [.32, .48], [.56, .63]],
  l_y: [[0, .1], [.2, .17], [.32, .17], [.56, .1]],
  l_kx: [[0, 4], [.21, 8], [.56, 4]],
})

const hook = keyed(guard, {
  // Sit onto the lead leg, then whip round it with the elbow out and bent.
  px: [[0, 0], [.12, .065, 'f'], [.25, -.03, 'h'], [.34, -.035], [.66, 0]],
  pz: [[0, -.01], [.12, .04], [.25, -.01], [.66, -.01]],
  py: [[0, -.085], [.12, -.135, 'f'], [.25, -.095], [.34, -.1], [.66, -.085]],
  yaw: [[0, -32], [.12, -12, 'f'], [.24, -64, 'h'], [.32, -68], [.66, -32]],
  cy: [[0, -30], [.13, 0, 'f'], [.255, -76, 'h'], [.33, -82], [.52, -40], [.66, -30]],
  cp: [[0, 11], [.12, 15], [.25, 10], [.66, 11]],
  cr: [[0, 0], [.12, -9], [.25, 8], [.34, 7], [.66, 0]],
  hy: [[0, -5], [.12, -2], [.25, -14], [.66, -5]],
  l_fw: [[0, -14], [.12, -10], [.245, -52, 'h'], [.36, -52], [.6, -14]],
  l_fp: [[0, 0], [.13, 0], [.24, 26, 'h'], [.36, 22], [.58, 0]],
  l_x: [[0, .085], [.115, .3], [.18, .34], [.255, -.02, 'h'], [.33, -.18], [.48, .02], [.66, .085]],
  l_y: [[0, .1], [.12, .0], [.19, .1], [.255, .15], [.33, .13], [.66, .1]],
  l_z: [[0, .63], [.115, .36], [.18, .6], [.255, .66, 'h'], [.33, .42], [.48, .4], [.66, .63]],
  l_ex: [[0, .2], [.12, 1], [.4, 1], [.55, .3], [.66, .2]], l_ey: [[0, -1], [.11, -.5], [.19, .06], [.34, .06], [.52, -1]],
  l_ez: [[0, -.1], [.12, -.3], [.25, -.15], [.66, -.1]],
  l_pr: [[0, 0], [.19, 70], [.34, 70], [.55, 0]], l_sh: [[0, 3], [.2, 16], [.36, 14], [.6, 3]], l_sf: [[0, 6], [.25, 14], [.55, 6]],
  r_ch: [[0, 1]], r_y: [[0, .16], [.25, .2], [.66, .16]],
  r_fp: [[0, 17], [.12, 8], [.25, 26], [.66, 17]],
})

const uppercut = keyed(guard, {
  // Drop and load the right side, then extend the legs under a rising fist.
  px: [[0, 0], [.14, -.06, 'f'], [.29, .025], [.7, 0]],
  py: [[0, -.085], [.14, -.195, 'f'], [.29, -.035, 'h'], [.37, -.03], [.56, -.1], [.7, -.085]],
  pz: [[0, -.01], [.14, -.02], [.29, .08], [.38, .09], [.7, -.01]],
  yaw: [[0, -32], [.14, -44, 'f'], [.27, 12, 'h'], [.37, 16], [.7, -32]],
  pitch: [[0, 5], [.14, 12], [.29, -2], [.38, -3], [.7, 5]],
  cy: [[0, -30], [.155, -48, 'f'], [.29, 24, 'h'], [.39, 30], [.7, -30]],
  cp: [[0, 11], [.15, 24], [.29, 1], [.39, -2], [.7, 11]],
  cr: [[0, 0], [.14, 13], [.29, -6], [.4, -6], [.7, 0]],
  hy: [[0, -5], [.29, 2], [.7, -5]], hp: [[0, 7], [.14, 12], [.3, 4], [.7, 7]],
  r_x: [[0, .19], [.15, .27], [.22, .23], [.29, .01, 'h'], [.38, -.01], [.7, .19]],
  r_y: [[0, .16], [.15, -.45, 'f'], [.21, -.42], [.29, .04], [.38, .17], [.5, .17], [.7, .16]],
  r_z: [[0, .42], [.15, .32], [.21, .42], [.29, .62], [.38, .5], [.7, .42]],
  r_ex: [[0, .35], [.15, .45], [.29, .2], [.7, .35]], r_ez: [[0, -.25], [.15, -.6], [.29, .1], [.7, -.25]],
  r_pr: [[0, 0], [.15, -30], [.29, -70], [.4, -60], [.7, 0]],
  r_sh: [[0, 4], [.15, -4], [.31, 16], [.4, 16], [.7, 4]], r_sf: [[0, 4], [.15, 0], [.29, 14], [.7, 4]],
  r_fw: [[0, 44], [.14, 46], [.29, 6, 'f'], [.42, 6], [.66, 44]],
  r_fp: [[0, 17], [.14, 5], [.29, 50], [.4, 46], [.7, 17]],
  l_fp: [[0, 0], [.2, 0], [.31, 16], [.42, 12], [.6, 0]],
  l_ch: [[0, 1]], l_z: [[0, .63], [.15, .55], [.29, .5], [.7, .63]], l_y: [[0, .1], [.29, .17], [.7, .1]],
})

const frontKick = keyed(guard, {
  // Weight back, chamber the knee, thrust the hips through the shin, rechamber.
  px: [[0, 0], [.13, -.11], [.3, -.1], [.62, -.1], [.76, -.03], [.86, 0]],
  pz: [[0, -.01], [.13, -.06], [.24, -.02], [.36, .13, 'h'], [.44, .13], [.56, .02], [.86, -.01]],
  py: [[0, -.085], [.13, -.07], [.28, -.035], [.56, -.05], [.76, -.1], [.86, -.085]],
  yaw: [[0, -32], [.2, -6], [.36, -12], [.6, -16], [.86, -32]],
  pitch: [[0, 5], [.2, 0], [.36, -13], [.46, -12], [.66, 2], [.86, 5]],
  cy: [[0, -30], [.2, -14], [.36, -8], [.6, -20], [.86, -30]],
  cp: [[0, 11], [.2, 9], [.36, -12], [.46, -11], [.66, 8], [.86, 11]],
  hp: [[0, 7], [.36, 16], [.86, 7]],
  r_fw: [[0, 44], [.16, 56], [.62, 56], [.82, 44]], r_fp: [[0, 17], [.12, 0], [.62, 0], [.86, 17]],
  r_fx: [[0, .17], [.13, .15], [.7, .15], [.86, .17]],
  l_fk: [[0, 0], [.075, 0], [.17, 1, 'f'], [.62, 1], [.74, 0]],
  l_lf: [[0, 24], [.13, 40], [.24, 102, 'f'], [.36, 89, 'h'], [.46, 88], [.56, 82], [.7, 30], [.74, 24]],
  l_kn: [[0, 30], [.13, 80], [.24, 126, 'f'], [.35, 6, 'h'], [.43, 8], [.56, 112], [.7, 34], [.74, 28]],
  l_an: [[0, 0], [.24, 20], [.34, -16, 'h'], [.46, -12], [.62, 10], [.74, 0]],
  l_la: [[0, 6], [.24, 4], [.74, 6]],
  l_fz: [[0, .2], [.6, .2], [.72, .22], [.86, .2]],
  // Both hands stay up in front and turn with the chest.
  l_ch: [[0, 1]], l_z: [[0, .63], [.2, .56], [.36, .5], [.56, .55], [.86, .63]],
  l_y: [[0, .1], [.36, .0], [.66, .06], [.86, .1]], l_x: [[0, .085], [.36, .16], [.86, .085]],
  r_ch: [[0, 1]], r_z: [[0, .42], [.36, .46], [.86, .42]], r_y: [[0, .16], [.36, .2], [.86, .16]],
})

const roundhouse = keyed(guard, {
  // Pivot on the lead foot, open the hips, sweep the rear leg through at rib
  // height while the upper body leans away. Both hands stay up in front of the
  // chest and turn with it; the right one drops a little to balance the leg.
  px: [[0, 0], [.15, .08], [.34, .14], [.62, .12], [.86, .04], [1.06, 0]],
  pz: [[0, -.01], [.14, -.02], [.3, .08], [.44, .15, 'h'], [.62, .13], [.86, .01], [1.06, -.01]],
  py: [[0, -.085], [.13, -.12, 'f'], [.32, -.04], [.62, -.04], [.86, -.11], [1.06, -.085]],
  yaw: [[0, -32], [.1, -40, 'f'], [.3, 20], [.44, 78, 'h'], [.55, 92, 'f'], [.68, 66], [.9, -10], [1.06, -32]],
  roll: [[0, 0], [.2, -3], [.36, -16], [.44, -20], [.6, -16], [.82, 0]],
  cy: [[0, -30], [.12, -36], [.3, -2], [.45, 44, 'h'], [.57, 62], [.72, 34], [.92, -20], [1.06, -30]],
  cr: [[0, 0], [.22, -8], [.36, -28], [.46, -32], [.62, -26], [.86, -4], [1.06, 0]],
  cp: [[0, 11], [.3, 4], [.44, -4], [.6, -2], [.86, 10], [1.06, 11]],
  hy: [[0, -5], [.3, 8], [.46, 16], [.62, 14], [1.06, -5]],
  l_fw: [[0, -14], [.1, -14], [.34, 58], [.44, 92, 'h'], [.62, 92], [.9, 6], [1.06, -14]],
  l_fp: [[0, 0], [.1, 0], [.2, 14], [.4, 16], [.5, 2], [.74, 12], [.95, 0]],
  l_fx: [[0, .11], [.3, .08], [.7, .08], [1.06, .11]],
  r_fk: [[0, 0], [.12, 0], [.22, 1, 'f'], [.8, 1], [.94, 0]],
  r_lf: [[0, -16], [.12, -12], [.24, 24], [.34, 38], [.44, 40], [.56, 42], [.7, 56], [.84, 14], [.94, -16]],
  r_la: [[0, 8], [.12, 10], [.24, 46], [.34, 74], [.44, 80, 'h'], [.56, 68], [.7, 34], [.84, 12], [.94, 8]],
  r_lt: [[0, 20], [.3, 8], [.44, -14], [.56, -10], [.74, 4], [.94, 20]],
  r_kn: [[0, 30], [.12, 46], [.24, 122], [.345, 112, 'g'], [.445, 10, 'h'], [.52, 20], [.66, 110], [.84, 70], [.94, 28]],
  r_an: [[0, 0], [.34, 30], [.56, 30], [.94, 0]],
  r_fz: [[0, -.22], [.8, -.22], [1.06, -.22]],
  r_ch: [[0, 1]], r_x: [[0, .19], [.44, .24], [.62, .23], [1.06, .19]],
  r_y: [[0, .16], [.24, .1], [.44, -.12], [.6, -.08], [.86, .1], [1.06, .16]],
  r_z: [[0, .42], [.24, .44], [.44, .56], [.62, .53], [.86, .44], [1.06, .42]],
  l_ch: [[0, 1]], l_z: [[0, .63], [.3, .56], [.44, .5], [.62, .5], [.9, .58], [1.06, .63]],
  l_y: [[0, .1], [.44, .14], [1.06, .1]],
})

/** Head off the line toward the left; mirrored for the right. */
const slipLeft = keyed(guard, {
  px: [[0, 0], [.13, .1, 'h'], [.26, .1], [.5, 0]],
  py: [[0, -.085], [.13, -.19, 'h'], [.26, -.185], [.5, -.085]],
  yaw: [[0, -32], [.13, -44], [.26, -44], [.5, -32]],
  roll: [[0, 0], [.13, -7], [.26, -7], [.5, 0]],
  cy: [[0, -30], [.14, -44], [.27, -44], [.5, -30]],
  cp: [[0, 11], [.14, 28], [.27, 27], [.5, 11]],
  cr: [[0, 0], [.14, -23, 'h'], [.27, -21], [.5, 0]],
  hy: [[0, -5], [.14, -2], [.5, -5]], hr: [[0, 0], [.14, -12], [.27, -11], [.5, 0]],
  l_y: [[0, .1], [.13, -.06], [.27, -.05], [.5, .1]], r_y: [[0, .16], [.13, .1], [.5, .16]],
})

/** The same turn of the body to the other side of an orthodox stance. */
const slipRight = keyed(guard, {
  px: [[0, 0], [.13, -.11, 'h'], [.26, -.11], [.5, 0]],
  py: [[0, -.085], [.13, -.19, 'h'], [.26, -.185], [.5, -.085]],
  yaw: [[0, -32], [.13, -10], [.26, -10], [.5, -32]],
  roll: [[0, 0], [.13, 7], [.26, 7], [.5, 0]],
  cy: [[0, -30], [.14, 4], [.27, 4], [.5, -30]],
  cp: [[0, 11], [.14, 29], [.27, 28], [.5, 11]],
  cr: [[0, 0], [.14, 21, 'h'], [.27, 20], [.5, 0]],
  hy: [[0, -5], [.14, 0], [.5, -5]], hr: [[0, 0], [.14, 11], [.27, 10], [.5, 0]],
  l_y: [[0, .1], [.13, -.02], [.5, .1]], r_y: [[0, .16], [.13, .02], [.27, .02], [.5, .16]],
})

// ---------------------------------------------------------------- reactions
// Keyed over a neutral stance; the player adds the change from frame 0 on top
// of whatever it is doing, and slides the root away from the blow. A foot marked
// as stepping here is let go for that time, so it catches up with the body.

type Steps = { l?: [number, number]; r?: [number, number] }

function reaction(name: string, seconds: number, tracks: Tracks, steps: Steps): Motion {
  const body = keyed(stand, tracks)
  const stepping = (s: 'l' | 'r', t: number) => {
    const span = steps[s]
    return span && t > span[0] && t < span[1] ? Math.sin(Math.PI * (t - span[0]) / (span[1] - span[0])) : 0
  }
  return {
    name, seconds, rate: 30,
    at: t => {
      const out = body(t)
      for (const s of ['l', 'r'] as const) out[s + '_fy'] += .07 * stepping(s, t)
      return out
    },
    plant: t => [!stepping('l', t), !stepping('r', t)],
  }
}

/** Struck square on the face: the head snaps back and the chest follows. */
const reactHead = reaction('react_head', .55, {
  hp: [[0, 2], [.06, -32, 'g'], [.18, -15], [.34, 8], [.55, 2]],
  cp: [[0, 2], [.09, -14], [.26, 5], [.55, 2]], cy: [[0, 0], [.1, 12], [.3, -3], [.55, 0]],
  pitch: [[0, 1], [.1, -6], [.3, 2], [.55, 1]], py: [[0, -.012], [.12, -.042], [.55, -.012]],
  l_af: [[0, 4], [.12, -14], [.3, 14], [.55, 4]], r_af: [[0, 4], [.12, -22], [.3, 10], [.55, 4]],
  l_aa: [[0, 9], [.12, 30], [.55, 9]], r_aa: [[0, 9], [.12, 24], [.55, 9]],
  l_sh: [[0, 0], [.09, 10], [.55, 0]], r_sh: [[0, 0], [.09, 8], [.55, 0]],
}, { r: [.06, .24], l: [.22, .42] })

/** Struck on the left of the head: it is thrown right and the shoulders follow. */
const reactHeadLeft = reaction('react_head_l', .55, {
  hy: [[0, 0], [.06, -48, 'g'], [.2, -26], [.38, 4], [.55, 0]],
  hr: [[0, 0], [.07, -20], [.28, -5], [.55, 0]],
  cy: [[0, 0], [.11, -28], [.32, 3], [.55, 0]], cr: [[0, 0], [.1, -13], [.32, 2], [.55, 0]],
  yaw: [[0, 0], [.14, -11], [.55, 0]], py: [[0, -.012], [.12, -.042], [.55, -.012]],
  l_aa: [[0, 9], [.14, 34], [.55, 9]], r_aa: [[0, 9], [.14, 16], [.55, 9]],
  l_af: [[0, 4], [.14, 24], [.55, 4]], r_af: [[0, 4], [.14, -18], [.55, 4]],
}, { r: [.06, .24], l: [.22, .42] })

/** A blow to the middle: the trunk folds round it and the hips give way. */
const reactBody = reaction('react_body', .55, {
  cp: [[0, 2], [.08, 27, 'g'], [.22, 20], [.55, 2]], pitch: [[0, 1], [.09, 8], [.55, 1]],
  cy: [[0, 0], [.1, -9], [.3, 2], [.55, 0]],
  pz: [[0, 0], [.09, -.05], [.26, -.03], [.55, 0]], py: [[0, -.012], [.11, -.05], [.3, -.04], [.55, -.012]],
  hp: [[0, 2], [.06, -8], [.18, 18], [.55, 2]],
  l_sf: [[0, 0], [.12, 14], [.55, 0]], r_sf: [[0, 0], [.12, 14], [.55, 0]],
  l_aa: [[0, 9], [.14, 20], [.55, 9]], r_aa: [[0, 9], [.14, 20], [.55, 9]],
  l_ae: [[0, 14], [.14, 55], [.55, 14]], r_ae: [[0, 14], [.14, 55], [.55, 14]],
  l_af: [[0, 4], [.14, 24], [.55, 4]], r_af: [[0, 4], [.14, 24], [.55, 4]],
}, { r: [.06, .26], l: [.24, .42] })

/** Struck in the left ribs: the trunk bends over that side and turns away. */
const reactBodyLeft = reaction('react_body_l', .55, {
  cr: [[0, 0], [.09, -17, 'g'], [.26, -9], [.55, 0]], cy: [[0, 0], [.11, -19], [.32, 2], [.55, 0]],
  cp: [[0, 2], [.1, 16], [.55, 2]], hp: [[0, 2], [.14, 12], [.55, 2]], hr: [[0, 0], [.14, -8], [.55, 0]],
  yaw: [[0, 0], [.12, -10], [.55, 0]], py: [[0, -.012], [.11, -.048], [.55, -.012]],
  l_aa: [[0, 9], [.12, 2], [.55, 9]], r_aa: [[0, 9], [.14, 30], [.55, 9]],
  l_ae: [[0, 14], [.14, 68], [.55, 14]], r_ae: [[0, 14], [.14, 40], [.55, 14]],
}, { r: [.06, .26], l: [.24, .42] })

/** A kick to the left leg: it buckles and the trunk goes over it. */
const reactLegLeft = reaction('react_leg_l', .5, {
  roll: [[0, 0], [.09, -9, 'g'], [.28, -3], [.5, 0]], py: [[0, -.012], [.1, -.055], [.5, -.012]],
  cr: [[0, 0], [.11, -10], [.5, 0]], cp: [[0, 2], [.12, 13], [.5, 2]], hp: [[0, 2], [.12, 10], [.5, 2]],
  l_aa: [[0, 9], [.14, 30], [.5, 9]], r_aa: [[0, 9], [.14, 40], [.5, 9]],
}, { l: [.02, .28] })

// ---------------------------------------------------------------- jumping

/** A dip with the arms swung back, then everything thrown upward. The player
 * leaves the floor at the end of it. */
const takeoff = keyed(stand, {
  py: [[0, -.012], [.13, -.3, 'f'], [.2, -.02, 'g']],
  pitch: [[0, 1], [.13, 22], [.2, 3]], cp: [[0, 2], [.13, 32], [.2, 2]], hp: [[0, 2], [.13, -8], [.2, -2]],
  l_af: [[0, 4], [.12, -62], [.2, 40]], r_af: [[0, 4], [.12, -62], [.2, 40]],
  l_ae: [[0, 14], [.12, 26], [.2, 48]], r_ae: [[0, 14], [.12, 26], [.2, 48]],
  l_fp: [[0, 0], [.13, 0], [.2, 44]], r_fp: [[0, 0], [.13, 0], [.2, 44]],
})

/** Keyed by vertical speed: 0 leaving the floor, .5 at the top, 1 about to land. */
const air = keyed(pose({ ...both({ fx: .14, fw: 8 }) }), {
  py: [[0, .0], [.5, -.02], [1, -.02]],
  pitch: [[0, 2], [.5, 8], [1, 5]], cp: [[0, 3], [.5, 14], [1, 8]], hp: [[0, -2], [.5, 2], [1, 8]],
  l_fy: [[0, .03], [.3, .3], [.5, .38], [.75, .2], [1, .04]],
  r_fy: [[0, .02], [.3, .16], [.5, .25], [.75, .12], [1, .03]],
  l_fz: [[0, .02], [.5, .2], [1, .1]], r_fz: [[0, -.06], [.5, -.12], [1, .0]],
  l_fp: [[0, 46], [.5, 24], [.75, 4], [1, -6]], r_fp: [[0, 52], [.5, 44], [.75, 18], [1, -4]],
  l_af: [[0, 52], [.3, 66], [.5, 42], [1, 20]], r_af: [[0, 52], [.3, 60], [.5, 34], [1, 16]],
  l_aa: [[0, 14], [.5, 40], [1, 40]], r_aa: [[0, 14], [.5, 40], [1, 40]],
  l_ae: [[0, 46], [.5, 58], [1, 34]], r_ae: [[0, 46], [.5, 58], [1, 34]],
})

const leap = keyed(pose({ ...both({ fx: .1, fw: 5 }), fist: .6 }, rest), {
  pitch: [[0, 7], [.5, 8], [1, 2]], cp: [[0, 14], [.5, 12], [1, 8]], cy: [[0, 16], [.5, 12], [1, 4]],
  yaw: [[0, -9], [.5, -8], [1, -3]],
  l_fz: [[0, .24], [.35, .46], [.7, .42], [1, .3]], l_fy: [[0, .3], [.35, .42], [.7, .26], [1, .04]],
  l_fp: [[0, 14], [.5, -6], [1, -12]],
  r_fz: [[0, -.42], [.35, -.55], [.7, -.34], [1, -.16]], r_fy: [[0, .1], [.35, .28], [.7, .24], [1, .14]],
  r_fp: [[0, 62], [.5, 66], [1, 30]],
  l_af: [[0, -46], [.5, -34], [1, 4]], r_af: [[0, 62], [.5, 52], [1, 24]],
  l_ae: [[0, 76], [1, 60]], r_ae: [[0, 70], [1, 56]], l_aa: [[0, 18], [.5, 34], [1, 26]], r_aa: [[0, 18], [.5, 34], [1, 26]],
})

const land = keyed(stand, {
  py: [[0, -.04], [.085, -.25, 'f'], [.19, -.15], [.36, -.012]],
  pitch: [[0, 4], [.085, 18], [.36, 1]], cp: [[0, 8], [.095, 31], [.22, 16], [.36, 2]], hp: [[0, 8], [.095, -4], [.36, 2]],
  l_af: [[0, 20], [.09, 38], [.36, 4]], r_af: [[0, 16], [.09, 32], [.36, 4]],
  l_aa: [[0, 38], [.11, 24], [.36, 9]], r_aa: [[0, 38], [.11, 24], [.36, 9]],
  l_ae: [[0, 34], [.09, 52], [.36, 14]], r_ae: [[0, 34], [.09, 52], [.36, 14]],
  l_fx: [[0, .17], [.36, .15]], r_fx: [[0, .17], [.36, .15]],
})

// ---------------------------------------------------------------- transitions

/** From standing to the first left heel strike. The right foot stays where it
 * is while the body falls forward over it. */
function start(shape: GaitShape, cycle: typeof walk, seconds: number, name: string, rate = 60): Motion {
  const end = cycle.at(0)
  const distance = shape.stride * .5 - shape.reach
  const running = shape.duty < .5
  const travel = (t: number) => distance * (t / seconds) ** 2
  const at = (t: number) => {
    const u = t / seconds, root = travel(t)
    const out = blend(stand, end, window(t, seconds * .08, seconds))
    const bump = Math.sin(Math.PI * u)
    out.px -= .035 * Math.sin(Math.PI * Math.min(1, u * 1.6))
    out.pitch += (running ? 9 : 4) * bump
    out.cp += (running ? 9 : 4) * bump
    out.py -= (running ? .05 : .018) * bump
    // Planted right foot, peeling from the heel as the body passes over.
    out.r_fz = -root
    out.r_fy = 0
    out.r_fx = stand.r_fx + (end.r_fx - stand.r_fx) * window(u, .5, 1)
    out.r_fp = end.r_fp * window(u, .55, 1)
    out.r_fw = stand.r_fw + (end.r_fw - stand.r_fw) * window(u, .6, 1)
    if (running) {
      // The push foot has left the ground by the time the lead foot lands.
      const leave = window(u, .62, 1)
      out.r_fz = -root * (1 - leave) + (end.r_fz) * leave
      out.r_fy = end.r_fy * leave
      out.r_fp = 40 * window(u, .4, .62) * (1 - leave) + end.r_fp * leave
    }
    const swing = window(u, .12, 1)
    out.l_fz = (distance + shape.reach) * swing - root
    out.l_fy = (running ? .2 : .085) * Math.sin(Math.PI * Math.max(0, (u - .12) / .88))
    out.l_fx = stand.l_fx + (end.l_fx - stand.l_fx) * swing
    out.l_fp = curve([[0, 0], [.12, 0], [.3, 22], [.7, 4], [1, end.l_fp]], u)
    return out
  }
  return { name, seconds, rate, at, travel, plant: t => [t / seconds <= .12 || t >= seconds, !running || t / seconds < .64] }
}

/** From a left heel strike to standing, on a shortened last step: the lead foot
 * is drawn back under the body before it takes weight and the other closes up.
 * The root stops moving at the moment both feet are down. */
function stop(shape: GaitShape, cycle: typeof walk, seconds: number, name: string): Motion {
  const begin = cycle.at(0)
  const distance = .2, lead = .1, down = .3
  const travel = (t: number) => distance * (1 - (1 - Math.min(1, t / down)) ** 2)
  const at = (t: number) => {
    const root = travel(t)
    const out = blend(begin, stand, window(t, 0, down + .08))
    const brake = Math.sin(Math.PI * Math.min(1, t / (down + .08)))
    out.py -= .032 * brake
    out.cp -= 4 * brake
    out.pitch -= 3 * brake
    out.l_fz = shape.reach + (distance - shape.reach) * window(t, 0, lead) - root
    out.l_fy = .035 * Math.sin(Math.PI * Math.min(1, t / lead))
    out.l_fp = begin.l_fp * (1 - window(t, 0, lead))
    out.l_fx = begin.l_fx + (stand.l_fx - begin.l_fx) * window(t, 0, down)
    const from = shape.reach - shape.stride * .5
    const swing = window(t, .02, down)
    out.r_fz = from + (distance - from) * swing - root
    out.r_fy = .08 * Math.sin(Math.PI * Math.min(1, t / (down - .02))) ** .6
    out.r_fx = begin.r_fx + (stand.r_fx - begin.r_fx) * swing
    out.r_fp = curve([[0, begin.r_fp], [.06, 36], [.17, 6], [down, 0]], t)
    return out
  }
  return { name, seconds, rate: 60, at, travel, plant: t => [t >= lead, t <= .02 || t >= down] }
}

/** A hard stop from a run: heel planted ahead, trunk thrown back, one short
 * step through and the feet closed. The root stops as the second foot lands. */
function runStop(seconds: number): Motion {
  const begin = run.at(0), distance = .8, down = .86
  const travel = (t: number) => distance * (1 - (1 - Math.min(1, t / seconds / down)) ** 2)
  const at = (t: number) => {
    const u = t / seconds, root = travel(t)
    const out = blend(begin, stand, window(u, .15, 1))
    const brake = Math.sin(Math.PI * Math.min(1, u * 1.15))
    out.pitch -= 16 * brake
    out.cp -= 14 * brake
    out.hp += 10 * brake
    out.py -= .15 * brake
    out.l_af += 26 * brake
    out.r_af += 10 * brake
    out.l_aa += 24 * brake
    out.r_aa += 24 * brake
    // Left holds where it landed, then comes up to finish.
    const leftLift = window(u, .42, down)
    out.l_fz = runShape.reach + (distance + .02 - runShape.reach) * leftLift - root
    out.l_fy = .09 * Math.sin(Math.PI * Math.max(0, Math.min(1, (u - .42) / (down - .42))))
    out.l_fp = curve([[0, -20], [.14, -8], [.22, 0], [.34, 0], [.46, 34], [.68, 10], [down, 0]], u)
    out.l_fx = .12 + (stand.l_fx - .12) * leftLift
    // Right swings through to catch the weight out in front.
    const caught = distance + .09
    const swing = window(u, 0, .4)
    out.r_fz = (begin.r_fz + (caught - begin.r_fz) * swing) - root * (u < .4 ? swing : 1)
    out.r_fy = curve([[0, begin.r_fy], [.07, .17], [.2, .15], [.4, 0, 'f'], [1, 0]], u)
    out.r_fp = curve([[0, begin.r_fp], [.2, -12], [.4, 0, 'f'], [1, 0]], u)
    out.r_fx = .12 + (stand.r_fx - .12) * window(u, .5, down)
    return out
  }
  return { name: 'run_stop_l', seconds, rate: 60, at, travel,
    plant: t => [t / seconds < .42 || t / seconds >= down, t / seconds >= .4] }
}

/** Turn on the spot toward the left. The head goes first, then the shoulders,
 * then the hips, and the feet step round one at a time. */
function turn(base: Pose, angle: 90 | 180, name: string): Motion {
  const seconds = angle === 90 ? .62 : .9
  const rad = Math.PI / 180
  const spin = (x: number, z: number, a: number) => [x * Math.cos(a * rad) + z * Math.sin(a * rad), -x * Math.sin(a * rad) + z * Math.cos(a * rad)]
  const home = { l: [base.l_fx, base.l_fz, base.l_fw], r: [-base.r_fx, base.r_fz, -base.r_fw] }
  const foot = (s: 'l' | 'r', a: number) => {
    const [x, z] = spin(home[s][0], home[s][1], a)
    return [x, z, home[s][2] + a]
  }
  const steps: { s: 'l' | 'r'; from: number; to: number; a: number; b: number }[] = angle === 90
    ? [{ s: 'l', from: 0, to: 90, a: .13, b: .36 }, { s: 'r', from: 0, to: 90, a: .33, b: .55 }]
    : [{ s: 'l', from: 0, to: 112, a: .13, b: .39 }, { s: 'r', from: 0, to: 180, a: .35, b: .66 }, { s: 'l', from: 112, to: 180, a: .63, b: .84 }]
  // How far one part of the body may lead the pelvis, degrees.
  const within = (lead: number, limit: number) => limit * Math.tanh(lead / limit)
  const at = (t: number) => {
    const turned = (delay: number) => angle * window(t, delay, delay + seconds - .32)
    // Raised hands go round with the chest.
    const out = { ...base, l_ch: 1, r_ch: 1 }
    const hips = turned(.14)
    out.ry = hips
    out.yaw = hips + base.yaw
    out.cy = hips + within(turned(.05) - hips, 30) + base.cy
    out.hy = hips + within(turned(0) - hips, 55) + base.hy
    const bump = Math.sin(Math.PI * t / seconds)
    out.py -= (angle === 90 ? .035 : .06) * bump
    const [cx, cz] = spin(base.px, base.pz, out.ry)
    out.px = cx
    out.pz = cz
    out.roll = 3 * Math.sin(2 * Math.PI * t / seconds)
    out.l_af += 7 * bump
    out.r_aa += 5 * bump
    out.l_aa += 5 * bump
    for (const s of ['l', 'r'] as const) {
      let [x, z, yaw] = foot(s, 0), lift = 0, heel = base[s + '_fp']
      for (const step of steps.filter(step => step.s === s)) {
        if (t < step.a) break
        const u = window(t, step.a, step.b)
        const [x0, z0, y0] = foot(s, step.from), [x1, z1, y1] = foot(s, step.to)
        x = x0 + (x1 - x0) * u
        z = z0 + (z1 - z0) * u
        yaw = y0 + (y1 - y0) * u
        const phase = Math.max(0, Math.min(1, (t - step.a) / (step.b - step.a)))
        lift = .065 * Math.sin(Math.PI * phase)
        heel = base[s + '_fp'] + 24 * Math.sin(Math.PI * phase)
      }
      const sign = s === 'l' ? 1 : -1
      out[s + '_fx'] = sign * x
      out[s + '_fz'] = z
      out[s + '_fw'] = sign * yaw
      out[s + '_fy'] = lift
      out[s + '_fp'] = heel
    }
    return out
  }
  return { name, seconds, rate: 60, at, plant: t => ['l', 'r'].map(s => !steps.some(step => step.s === s && t > step.a && t < step.b)) as [boolean, boolean] }
}

// ---------------------------------------------------------------- the set

const flip = (m: Motion, name: string): Motion => ({
  ...m, name, at: t => mirror(m.at(t)),
  plant: m.plant && (t => { const [l, r] = m.plant!(t); return [r, l] }),
})

/** A mirrored loop is the same loop half a stride later. */
const loop = (name: string, g: typeof walk, stride: number, seconds: number): Motion =>
  ({ name, seconds, rate: 30, loop: true, stride, at: t => g.at(t / seconds), plant: t => g.plant(t / seconds) })

const strike = (name: string, at: Motion['at'], seconds: number, hit?: [number, number]): Motion =>
  ({ name, seconds, rate: 60, at, hit })

export function motions(): Motion[] {
  const pairs: Motion[] = [
    start(walkShape, walk, .52, 'start_l'), start(runShape, run, .54, 'run_start_l'),
    stop(walkShape, walk, .42, 'stop_l'), runStop(.56),
    turn(stand, 90, 'turn90_l'), turn(stand, 180, 'turn180_l'),
    reactHeadLeft, reactBodyLeft, reactLegLeft,
  ]
  return [
    loop('walk', walk, walkShape.stride, 1.06), loop('run', run, runShape.stride, .68),
    loop('guard_forward', guardForward, .72, .64), loop('guard_back', guardBack, .66, .62),
    loop('guard_left', guardLeft, .62, .6), loop('guard_right', guardRight, .62, .6),
    { name: 'idle', seconds: 8, rate: 15, loop: true, at: idle, plant: () => [true, true] },
    { name: 'guard', seconds: 2.2, rate: 30, loop: true, at: guardIdle, plant: () => [true, true] },
    { name: 'block', seconds: .1, rate: 10, at: () => block },
    strike('jab', jab, .44, [.09, .18]), strike('cross', cross, .56, [.17, .27]),
    strike('hook', hook, .66, [.2, .31]), strike('uppercut', uppercut, .7, [.23, .36]),
    strike('front_kick', frontKick, .86, [.34, .42]), strike('roundhouse', roundhouse, 1.06, [.39, .53]),
    strike('slip_l', slipLeft, .5), strike('slip_r', slipRight, .5),
    reactHead, reactBody,
    { name: 'takeoff', seconds: .2, rate: 60, at: takeoff },
    { name: 'air', seconds: 1, rate: 30, at: air, plant: () => [false, false] },
    { name: 'leap', seconds: 1, rate: 30, at: leap, plant: () => [false, false] },
    { name: 'land', seconds: .36, rate: 60, at: land },
    ...pairs.flatMap(m => [m, flip(m, m.name.replace(/_l$/, '_r'))]),
    // The guard is not symmetric: a right turn starts from the mirrored stance, so flipping it gives the guard back.
    ...([90, 180] as const).flatMap(a => [turn(guard, a, `guard_turn${a}_l`), flip(turn(mirror(guard), a, ''), `guard_turn${a}_r`)]),
  ]
}

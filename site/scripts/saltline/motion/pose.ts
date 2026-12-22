/** The authoring model for hand-keyed motion.
 *
 * A pose is a flat set of named channels: angles in degrees, distances in
 * metres for the reference figure. The character faces +Z with its left on +X.
 * Channels starting `l_` or `r_` are side-symmetric ("outward" is positive on
 * either side), so a motion is mirrored by swapping them.
 *
 * Centre channels
 *   px py pz          pelvis offset from the standing position (left, up, forward)
 *   yaw pitch roll    pelvis: turn toward the left, lean forward, raise the left hip
 *   cy cp cr          chest, measured in the body frame (not relative to the pelvis)
 *   cg                chest heading the carried hands were placed for (see ch)
 *   hy hp hr          gaze; the neck takes half of it
 *   ry                heading of the whole clip, for turns
 *   fist              0 relaxed hand, 1 closed
 * Arm channels
 *   sh sf             collarbone up, forward
 *   af aa at ae aw    shoulder forward, away from the body, inward twist, elbow bend, wrist
 *   ik                blend from those angles to the hand position below
 *   x y z             wrist: x from the midline, y and z from the shoulder in arm
 *                     lengths, in the facing frame rather than the chest's
 *   ex ey ez          elbow direction (out, up, forward)
 *   ch                1 lets the chest carry the hand and elbow as it turns away from
 *                     cg. Use it for a hand that is guarding, not striking
 *   pr                forearm roll
 * Leg channels
 *   fx fz             where the flat foot stands: ankle from the midline, ahead of the hips
 *   fy                height of the foot above the floor
 *   fw                toes turned outward
 *   fp                positive raises the heel about the ball, negative the toes about the heel
 *   kx                knee turned outward from the foot
 *   fk                blend from the foot position to the joint angles below
 *   lf la lt kn an    hip forward, hip out, thigh turn out, knee bend, toes down
 */
export type Pose = Record<string, number>
export type Side = 'l' | 'r'

const side: Record<string, number> = {
  sh: 0, sf: 0, af: 4, aa: 9, at: 6, ae: 14, aw: 0, ik: 0, x: .2, y: -.8, z: .1, ex: .3, ey: -1, ez: -.4, ch: 0, pr: 0,
  fx: .15, fz: 0, fy: 0, fw: 8, fp: 0, kx: 0, fk: 0, lf: 0, la: 0, lt: 0, kn: 0, an: 0,
}
const centre: Record<string, number> = {
  px: 0, py: -.012, pz: 0, yaw: 0, pitch: 1, roll: 0, cy: 0, cp: 2, cr: 0, cg: 0, hy: 0, hp: 2, hr: 0, ry: 0, fist: .22,
}
export const rest: Pose = { ...centre }
for (const s of ['l', 'r']) for (const [k, v] of Object.entries(side)) rest[s + '_' + k] = v

export const pose = (changes: Pose = {}, base: Pose = rest): Pose => ({ ...base, ...changes })

/** Both sides at once. */
export function both(changes: Pose): Pose {
  const out: Pose = {}
  for (const [k, v] of Object.entries(changes)) out['l_' + k] = out['r_' + k] = v
  return out
}

const lateral = new Set(['px', 'yaw', 'roll', 'cy', 'cr', 'cg', 'hy', 'hr', 'ry'])
export function mirror(p: Pose): Pose {
  const out: Pose = {}
  for (const [k, v] of Object.entries(p)) {
    if (k.startsWith('l_')) out['r_' + k.slice(2)] = v
    else if (k.startsWith('r_')) out['l_' + k.slice(2)] = v
    else out[k] = lateral.has(k) ? -v : v
  }
  return out
}

export function blend(a: Pose, b: Pose, t: number): Pose {
  const out: Pose = {}
  for (const k of Object.keys(a)) out[k] = a[k] + (b[k] - a[k]) * t
  return out
}

/** A key is [time, value, shape]. Shapes: by default a smooth curve that never
 * overshoots; 'f' comes to rest; 'h' arrives fast and stops, for an impact;
 * 'g' leaves fast. */
export type Key = [number, number, ('f' | 'h' | 'g')?]
export type Tracks = Record<string, Key[]>

export function curve(keys: Key[], t: number, period = 0) {
  const n = keys.length
  if (n === 1) return keys[0][1]
  const at = (i: number): Key => {
    if (!period) return keys[Math.max(0, Math.min(n - 1, i))]
    const k = keys[((i % n) + n) % n]
    return [k[0] + Math.floor(i / n) * period, k[1], k[2]]
  }
  if (period) t = ((t - keys[0][0]) % period + period) % period + keys[0][0]
  else if (t <= keys[0][0]) return keys[0][1]
  else if (t >= keys[n - 1][0]) return keys[n - 1][1]
  let i = 0
  while (i < n - 1 && keys[i + 1][0] <= t) i++
  const a = at(i), b = at(i + 1)
  const span = b[0] - a[0]
  if (span <= 0) return b[1]
  const slope = (p: Key, q: Key) => q[0] > p[0] ? (q[1] - p[1]) / (q[0] - p[0]) : 0
  const tangent = (j: number, outgoing: boolean) => {
    const k = at(j)
    if (k[2] === 'f') return 0
    if (!period && (j === 0 || j === n - 1) && !k[2]) return 0
    const before = slope(at(j - 1), k), after = slope(k, at(j + 1))
    if (k[2] === 'h') return outgoing ? 0 : before * 2.1
    if (k[2] === 'g') return outgoing ? after * 2.1 : 0
    return before * after <= 0 ? 0 : 2 * before * after / (before + after)
  }
  const u = (t - a[0]) / span, u2 = u * u, u3 = u2 * u
  return (2 * u3 - 3 * u2 + 1) * a[1] + (u3 - 2 * u2 + u) * span * tangent(i, true)
    + (-2 * u3 + 3 * u2) * b[1] + (u3 - u2) * span * tangent(i + 1, false)
}

/** A motion keyed over a base pose. */
export function keyed(base: Pose, tracks: Tracks, period = 0) {
  return (t: number): Pose => {
    const out = { ...base }
    for (const [name, keys] of Object.entries(tracks)) {
      if (!(name in base)) throw new Error('Unknown channel ' + name)
      out[name] = curve(keys, t, period)
    }
    return out
  }
}

export const ease = (t: number) => { const u = Math.max(0, Math.min(1, t)); return u * u * (3 - 2 * u) }
export const window = (t: number, a: number, b: number) => ease((t - a) / (b - a))

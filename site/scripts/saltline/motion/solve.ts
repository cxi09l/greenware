import { Quaternion, Vector3 } from 'three'
import { Limb, reach, reachResult } from '../../../src/saltline/world/reach.ts'
import { index, type Joint, type Rig } from '../../../src/saltline/world/rig.ts'
import type { Pose, Side } from './pose.ts'

const X = new Vector3(1, 0, 0), Y = new Vector3(0, 1, 0), Z = new Vector3(0, 0, 1)
const rad = Math.PI / 180
const rx = (d: number) => new Quaternion().setFromAxisAngle(X, d * rad)
const ry = (d: number) => new Quaternion().setFromAxisAngle(Y, d * rad)
const rz = (d: number) => new Quaternion().setFromAxisAngle(Z, d * rad)
const euler = (yaw: number, pitch: number, roll: number) => ry(yaw).multiply(rx(pitch)).multiply(rz(roll))

/** Posing for one character's proportions. */
export function solver(rig: Rig) {
  const at = (j: Joint) => rig.restPosition[index[j]]
  const hipHeight = at('hips').y
  // The reference figure the channels are written for.
  const legScale = hipHeight / 1.002
  const footScale = at('left_foot').x / .177
  const armLength = at('left_upper_arm').distanceTo(at('left_lower_arm')) + at('left_lower_arm').distanceTo(at('left_hand'))
  const bodyScale = armLength / .532
  const limb = (a: Joint, b: Joint, c: Joint, pole: number) => new Limb(at(a), at(b), at(c), new Vector3(0, 0, pole))
  const limbs = {
    l: { arm: limb('left_upper_arm', 'left_lower_arm', 'left_hand', -1), leg: limb('left_upper_leg', 'left_lower_leg', 'left_foot', 1) },
    r: { arm: limb('right_upper_arm', 'right_lower_arm', 'right_hand', -1), leg: limb('right_upper_leg', 'right_lower_leg', 'right_foot', 1) },
  }
  const solved = reachResult(), upper = new Quaternion(), lower = new Quaternion()
  const clearance = at('left_upper_arm').x < .2 ? 3 : 0

  /** Ankle position and foot rotation for a placed foot. */
  function foot(p: Pose, s: Side) {
    const sign = s === 'l' ? 1 : -1
    const full = s === 'l' ? 'left' : 'right'
    const ankle = at(`${full}_foot` as Joint), ball = at(`${full}_toes` as Joint)
    const yaw = ry(sign * p[s + '_fw'])
    const flat = new Vector3(sign * p[s + '_fx'] * footScale, ankle.y + p[s + '_fy'] * legScale, p[s + '_fz'] * legScale)
    const pitch = p[s + '_fp']
    const pivot = new Vector3(0, -ankle.y, pitch >= 0 ? ball.z - ankle.z : -.06)
    const turn = yaw.clone().multiply(rx(pitch))
    const point = pivot.clone().applyQuaternion(yaw).add(flat)
    const position = pivot.clone().negate().applyQuaternion(turn).add(point)
    return { position, turn, yaw }
  }

  function arm(p: Pose, s: Side, chest: Quaternion) {
    const sign = s === 'l' ? 1 : -1, full = s === 'l' ? 'left' : 'right'
    const c = (name: string) => p[s + '_' + name]
    const joint = (name: string) => index[`${full}_${name}` as Joint]
    rig.set(joint('shoulder'), chest.clone().multiply(rz(sign * c('sh'))).multiply(ry(-sign * c('sf'))))
    rig.follow(joint('upper_arm'))
    let a = chest.clone().multiply(rx(-c('af'))).multiply(rz(-sign * (90 - c('aa') - clearance))).multiply(rx(c('at')))
    let b = a.clone().multiply(ry(-sign * c('ae')))
    if (c('ik') > 0) {
      // Targets are in the facing frame, hung from wherever the shoulder has
      // got to, so turning the chest into a punch does not swing it off line.
      const middle = rig.where(index.chest)
      // A carried hand is placed as if the chest still faced `cg`, then turned with it.
      const carry = ry((p.cy - p.cg) * c('ch')), undo = carry.clone().invert()
      const shoulder = rig.where(joint('upper_arm')).clone().sub(middle).applyQuaternion(undo)
      const target = new Vector3(sign * c('x') * bodyScale, shoulder.y + c('y') * armLength, shoulder.z + c('z') * armLength)
        .applyQuaternion(carry).add(middle)
      const pole = new Vector3(sign * c('ex'), c('ey'), c('ez')).applyQuaternion(carry)
      const l = limbs[s].arm
      reach(rig.where(joint('upper_arm')), target, l.upper, l.lower, pole, solved, .985)
      l.turns(rig.where(joint('upper_arm')), solved, upper, lower)
      a = a.slerp(upper, c('ik'))
      b = b.slerp(lower, c('ik'))
    }
    rig.set(joint('upper_arm'), a)
    rig.set(joint('lower_arm'), b)
    rig.set(joint('hand'), b.clone().multiply(rx(sign * c('pr'))).multiply(rz(-sign * c('aw'))))
  }

  function leg(p: Pose, s: Side, pelvis: Quaternion) {
    const sign = s === 'l' ? 1 : -1, full = s === 'l' ? 'left' : 'right'
    const c = (name: string) => p[s + '_' + name]
    const joint = (name: string) => index[`${full}_${name}` as Joint]
    rig.follow(joint('upper_leg'))
    const placed = foot(p, s)
    const knee = (sign * (c('fw') * .7 + c('kx'))) * rad
    const pole = new Vector3(Math.sin(knee), 0, Math.cos(knee))
    const l = limbs[s].leg
    reach(rig.where(joint('upper_leg')), placed.position, l.upper, l.lower, pole, solved, .992)
    l.turns(rig.where(joint('upper_leg')), solved, upper, lower)
    let thigh = upper.clone(), shin = lower.clone(), turn = placed.turn
    const planted = c('fy') < .004 && c('fk') < .5
    // A planted foot lifting its heel leaves the toes flat on the floor.
    let toes = planted && c('fp') >= 0 ? placed.yaw : turn.clone()
    if (c('fk') > 0) {
      const a = pelvis.clone().multiply(ry(sign * c('lt'))).multiply(rz(sign * c('la'))).multiply(rx(-c('lf')))
      const b = a.clone().multiply(rx(c('kn')))
      const f = b.clone().multiply(rx(c('an')))
      thigh = thigh.slerp(a, c('fk'))
      shin = shin.slerp(b, c('fk'))
      turn = turn.clone().slerp(f, c('fk'))
      toes = toes.clone().slerp(f, c('fk'))
    }
    rig.set(joint('upper_leg'), thigh)
    rig.set(joint('lower_leg'), shin)
    rig.set(joint('foot'), turn)
    rig.set(joint('toes'), toes)
    return placed
  }

  /** Pose the rig. `drop` lowers the pelvis further, to keep planted feet in reach. */
  function apply(p: Pose, drop = 0) {
    rig.reset()
    const pelvis = euler(p.yaw, p.pitch, p.roll), chest = euler(p.cy, p.cp, p.cr), head = euler(p.hy, p.hp, p.hr)
    rig.place[0].set(p.px * legScale, hipHeight + p.py * legScale - drop, p.pz * legScale)
    rig.set(index.hips, pelvis)
    rig.set(index.spine, pelvis.clone().slerp(chest, .45))
    rig.set(index.chest, chest)
    rig.set(index.neck, chest.clone().slerp(head, .5))
    rig.set(index.head, head)
    arm(p, 'l', chest)
    arm(p, 'r', chest)
    leg(p, 'l', pelvis)
    leg(p, 'r', pelvis)
  }

  /** How much lower the pelvis must sit for both planted feet to be reachable. */
  function shortfall(p: Pose) {
    apply(p)
    let drop = 0
    for (const s of ['l', 'r'] as const) {
      if (p[s + '_fy'] >= .004 || p[s + '_fk'] >= .5) continue
      const thigh = rig.where(index[s === 'l' ? 'left_upper_leg' : 'right_upper_leg'])
      const ankle = foot(p, s).position, l = limbs[s].leg
      const length = (l.upper + l.lower) * .992
      const flat = Math.hypot(thigh.x - ankle.x, thigh.z - ankle.z)
      drop = Math.max(drop, thigh.y - ankle.y - Math.sqrt(Math.max(0, length * length - flat * flat)))
    }
    return drop
  }

  return { apply, shortfall, hipHeight, legScale }
}

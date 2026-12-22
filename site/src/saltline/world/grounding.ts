/** Foot contact correction on top of a clip. A foot the clip says is planted
 * stays where it touched down, and feet and pelvis follow the height of the
 * ground. With flat ground and matching speed this changes nothing. */
import { Quaternion, SkinnedMesh, Vector3 } from 'three'
import { Contact } from './clips.ts'
import { surface, type Navigation } from './navigation.ts'
import { clamp, damp, Limb, reach, reachResult } from './reach.ts'
import { index, type Rig, type Side, sides } from './rig.ts'

/** Sole points from the ankle, in the bind pose. */
export type FootShape = { heel: Vector3; ball: Vector3 }

export function measureFoot(meshes: SkinnedMesh[], side: Side, rest: Vector3[]): FootShape {
  const ankle = rest[index[`${side}_foot`]], toes = rest[index[`${side}_toes`]]
  let minY = Infinity, minZ = Infinity
  const v = new Vector3()
  for (const mesh of meshes) {
    mesh.updateMatrixWorld(true)
    const { position, skinIndex, skinWeight } = mesh.geometry.attributes
    for (let i = 0; i < position.count; i++) {
      let best = 0, weight = 0
      for (let k = 0; k < 4; k++) {
        const w = skinWeight.getComponent(i, k)
        if (w > weight) { weight = w; best = skinIndex.getComponent(i, k) }
      }
      const bone = mesh.skeleton.bones[best]?.name
      if (weight < .35 || (bone !== side + '_foot' && bone !== side + '_toes')) continue
      v.fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld)
      minY = Math.min(minY, v.y)
      minZ = Math.min(minZ, v.z)
    }
  }
  const floor = Number.isFinite(minY) ? minY : 0
  const back = Number.isFinite(minZ) ? minZ : ankle.z - .06
  return {
    heel: new Vector3(0, floor - ankle.y, back - ankle.z),
    ball: new Vector3(toes.x - ankle.x, floor - ankle.y, toes.z - ankle.z),
  }
}

type Foot = {
  kind: number
  anchor: Vector3
  /** How far the foot is being held from where the clip puts it. */
  offset: Vector3
  lift: number
  tilt: Quaternion
  swivel: number
  steerAtLock: number
}

const up = new Vector3(0, 1, 0), forward = new Vector3(0, 0, 1)

export function grounding(rig: Rig, shapes: [FootShape, FootShape]) {
  const rest = rig.restPosition
  const legs = sides.map(side => {
    const bone = (name: 'upper_leg' | 'lower_leg' | 'foot' | 'toes') => index[`${side}_${name}`]
    const thigh = bone('upper_leg'), shin = bone('lower_leg'), foot = bone('foot'), toes = bone('toes')
    return { thigh, shin, foot, toes, limb: new Limb(rest[thigh], rest[shin], rest[foot], forward) }
  })
  const feet: Foot[] = legs.map(() => ({
    kind: 0, anchor: new Vector3(), offset: new Vector3(), lift: 0, tilt: new Quaternion(), swivel: 0, steerAtLock: 0,
  }))
  const ground = surface()
  const solved = reachResult(), upper = new Quaternion(), lower = new Quaternion()
  const ankles = [new Vector3(), new Vector3()], knees = [new Vector3(), new Vector3()]
  const pivot = new Vector3(), heel = new Vector3(), ball = new Vector3(), target = new Vector3()
  const pole = new Vector3(), line = new Vector3()
  const spin = new Quaternion(), turn = new Quaternion(), wanted = new Quaternion(), toes = new Quaternion()
  let drop = 0, release = 0, hop = 0, hopSeconds = 0
  // One foot swinging clear while the other may stay held.
  let swung = 0, swingLeft = 0, swingSeconds = 0, swingHeight = 0

  function reset() {
    for (const f of feet) {
      f.kind = f.lift = f.swivel = 0
      f.offset.set(0, 0, 0)
      f.tilt.identity()
    }
    drop = release = hop = swingLeft = 0
  }

  /** Let the feet travel for a while, for a change of stance or a step in,
   * lifting them `height` metres on the way. */
  function free(seconds: number, height = 0) {
    release = Math.max(release, seconds)
    if (height) { hop = height; hopSeconds = seconds }
  }

  /** Carry one free foot `height` metres clear of the floor on its way. */
  function swing(side: number, seconds: number, height: number) {
    swung = side
    swingLeft = swingSeconds = seconds
    swingHeight = height
  }

  function update(dt: number, nav: Navigation, root: Vector3, contacts: [number, number], airborne: boolean,
    steer: number, velocity: Vector3) {
    release = Math.max(0, release - dt)
    if (!release) hop = 0
    const arc = hop && release < hopSeconds ? hop * Math.sin(Math.PI * release / hopSeconds) : 0
    swingLeft = Math.max(0, swingLeft - dt)
    const clear = swingLeft ? swingHeight * Math.sin(Math.PI * swingLeft / swingSeconds) : 0
    const speed = Math.hypot(velocity.x, velocity.z)
    let lowest = 0
    for (let i = 0; i < 2; i++) {
      const f = feet[i], leg = legs[i], q = rig.turn[leg.foot]
      const ankle = ankles[i].copy(rig.place[leg.foot])
      knees[i].copy(rig.place[leg.shin])
      heel.copy(shapes[i].heel).applyQuaternion(q).add(ankle)
      ball.copy(shapes[i].ball).applyQuaternion(q).add(ankle)
      const kind = airborne || release > 0 ? Contact.none : contacts[i]
      if (kind !== Contact.none) {
        pivot.copy(kind === Contact.heel ? heel : kind === Contact.ball ? ball : ankle)
        // Touching down, or rolling to another part of the sole: hold the new
        // pivot where it is now.
        if (kind !== f.kind) {
          f.anchor.copy(pivot).add(f.offset)
          if (f.kind === Contact.none) f.steerAtLock = steer + f.swivel
        }
        f.offset.subVectors(f.anchor, pivot).setY(0)
        if (f.offset.lengthSq() > .3 * .3) { f.anchor.copy(pivot); f.offset.set(0, 0, 0) }
        f.swivel = clamp(f.steerAtLock - steer, -.6, .6)
      } else {
        f.offset.multiplyScalar(Math.exp(-11 * dt))
        f.swivel = damp(f.swivel, 0, 11, dt)
      }
      f.kind = kind

      let height = 0
      wanted.identity()
      const x = (heel.x + ball.x) / 2 + f.offset.x, z = (heel.z + ball.z) / 2 + f.offset.z
      if (!airborne && nav.ground(x, z, root.y + .55, ground)) {
        height = ground.height - root.y
        if (kind !== Contact.none) wanted.setFromUnitVectors(up, ground.normal)
      }
      // A swinging foot rises early to clear a step it is about to reach.
      if (!airborne && kind === Contact.none && speed > .2 &&
        nav.ground(ball.x + velocity.x / speed * .2, ball.z + velocity.z / speed * .2, root.y + .55, ground)) {
        height = Math.max(height, ground.height - root.y)
      }
      if (height < -.55) height = 0
      f.lift = damp(f.lift, clamp(height, -.45, .45), kind !== Contact.none ? 26 : 13, dt)
      f.tilt.slerp(wanted, 1 - Math.exp(-14 * dt))
      lowest = Math.min(lowest, f.lift)
    }

    // Sit the pelvis low enough for the lower foot, and for a held foot the
    // body has moved away from.
    let need = -lowest
    for (let i = 0; i < 2; i++) {
      if (!feet[i].kind) continue
      const hip = rig.place[legs[i].thigh], f = feet[i]
      target.copy(ankles[i]).add(f.offset)
      target.y += f.lift
      const length = (legs[i].limb.upper + legs[i].limb.lower) * .996
      const flat = Math.hypot(hip.x - target.x, hip.z - target.z)
      need = Math.max(need, hip.y - target.y - Math.sqrt(Math.max(0, length * length - flat * flat)))
    }
    drop = damp(drop, clamp(need, 0, .4), 16, dt)
    if (drop > 1e-4) {
      rig.place[0].y -= drop
      for (let i = 1; i < rig.place.length; i++) rig.follow(i)
    }

    for (let i = 0; i < 2; i++) {
      const f = feet[i], leg = legs[i]
      const changed = f.offset.lengthSq() > 1e-7 || Math.abs(f.lift) > 1e-4 || Math.abs(f.swivel) > 1e-4
        || drop > 1e-4 || arc > 1e-4 || (clear > 1e-4 && i === swung) || Math.abs(f.tilt.w) < .99999
      if (!changed) continue
      const ankle = ankles[i], q = rig.turn[leg.foot]
      // Swivel about the part of the sole that is held.
      spin.setFromAxisAngle(up, f.swivel)
      pivot.copy(shapes[i][f.kind === Contact.heel ? 'heel' : 'ball']).applyQuaternion(q).add(ankle)
      target.subVectors(ankle, pivot).applyQuaternion(spin).add(pivot).add(f.offset)
      target.y += f.lift + arc + (i === swung && !f.kind ? clear : 0)
      const hip = rig.place[leg.thigh]
      line.subVectors(ankle, hip).normalize()
      pole.subVectors(knees[i], hip)
      pole.addScaledVector(line, -pole.dot(line))
      if (pole.lengthSq() < 1e-4) pole.copy(forward).applyQuaternion(q)
      pole.applyQuaternion(spin)
      reach(hip, target, leg.limb.upper, leg.limb.lower, pole, solved, 1)
      leg.limb.turns(hip, solved, upper, lower)
      turn.copy(f.tilt).multiply(spin)
      wanted.copy(turn).multiply(q)
      toes.copy(rig.turn[leg.toes]).premultiply(turn)
      rig.set(leg.thigh, upper)
      rig.set(leg.shin, lower)
      rig.set(leg.foot, wanted)
      rig.set(leg.toes, toes)
    }
  }

  return { update, reset, free, swing, feet }
}

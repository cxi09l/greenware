import { Object3D, Quaternion, Vector3 } from 'three'
import { clamp, ground, stairInfluence } from './navigation'

const unit = new Quaternion()
const up = new Vector3(0, 1, 0)
const worldRotation = (bone: Object3D) => bone.getWorldQuaternion(new Quaternion())
const position = (bone: Object3D) => new Vector3().setFromMatrixPosition(bone.matrixWorld)

/** Restore the untouched authored pose before reading the next mixer sample.
 * Three can skip unchanged tracks, so a procedural offset cannot be left in a joint. */
export function steps(model: Object3D) {
  const bone = (name: string) => {
    const node = model.getObjectByName(name)
    if (!node) throw new Error('Missing joint ' + name)
    return node
  }
  const motion = bone('motion')
  const legs = ['left', 'right'].map(side => ({
    hip: bone(side + '_upper_leg'), knee: bone(side + '_lower_leg'),
    foot: bone(side + '_foot'), toes: bone(side + '_toes'),
    hipRoll: bone('hip_roll_' + side), kneeRoll: bone('knee_roll_' + side),
  }))
  const saved = legs.flatMap(({ hip, knee, foot, hipRoll, kneeRoll }) =>
    [hip, knee, foot, hipRoll, kneeRoll].map(j => ({ joint: j, q: new Quaternion() })))
  let baseY = 0, changed = false
  function restore() {
    if (!changed) return
    motion.position.y = baseY
    for (const { joint, q } of saved) joint.quaternion.copy(q)
    changed = false
  }
  function correct() {
    const influence = stairInfluence(model.position)
    if (influence <= 0) return
    for (const { joint, q } of saved) q.copy(joint.quaternion)
    baseY = motion.position.y
    changed = true
    model.updateMatrixWorld(true)
    let lower = 0
    const poses = legs.map(({ hip, knee, foot, toes }) => {
      const h = position(hip), k = position(knee), a = position(foot), b = position(toes)
      const center = a.clone().lerp(b, .55)
      // Raise a swinging foot early enough to clear the stone lip.
      const pitch = clamp((a.y - model.position.y - .121) / .085, 0, 1)
      let surface = ground(center.x, center.z, true)
      for (const s of [-.23, 1.19]) {
        const x = a.x + s * (b.x - a.x), z = a.z + s * (b.z - a.z)
        const y = ground(x, z, true)
        if (Number.isFinite(y)) surface = Number.isFinite(surface) ? Math.max(surface, y) : y
      }
      if (!Number.isFinite(surface)) surface = model.position.y
      const shift = influence * (surface - model.position.y + .037 * pitch)
      const target = a.clone().addScaledVector(up, shift)
      const first = h.distanceTo(k), second = k.distanceTo(a)
      const maxY = Math.sqrt(Math.max(0, (first + second - .003) ** 2
        - (target.x - h.x) ** 2 - (target.z - h.z) ** 2))
      lower = Math.min(lower, target.y + maxY - h.y)
      return { h, k, a, target, first, second, parent: worldRotation(hip.parent!),
        hipQ: worldRotation(hip), kneeQ: worldRotation(knee), footQ: worldRotation(foot) }
    })
    motion.position.y += lower
    legs.forEach(({ hip, knee, foot, hipRoll, kneeRoll }, i) => {
      const { h, k, a, target, first, second, parent, hipQ, kneeQ, footQ } = poses[i]
      const upper = k.clone().sub(h), shin = a.clone().sub(k)
      h.y += lower
      const ray = target.clone().sub(h)
      const distance = Math.max(.001, ray.length())
      ray.normalize()
      const d = (first ** 2 - second ** 2 + distance ** 2) / (2 * distance)
      const radial = Math.sqrt(Math.max(0, first ** 2 - d ** 2))
      const pole = upper.clone().addScaledVector(ray, -upper.dot(ray))
      if (pole.lengthSq() < .0001) {
        pole.set(0, 0, 1).applyQuaternion(model.quaternion)
        pole.addScaledVector(ray, -pole.dot(ray))
      }
      const bent = h.clone().addScaledVector(ray, d).addScaledVector(pole.normalize(), radial)
      const q1 = new Quaternion().setFromUnitVectors(upper.normalize(), bent.clone().sub(h).normalize())
        .multiply(hipQ)
      const q2 = new Quaternion().setFromUnitVectors(shin.normalize(), target.sub(bent).normalize()).multiply(kneeQ)
      const thigh = parent.invert().multiply(q1)
      const calf = q1.clone().invert().multiply(q2)
      const half = (goal: Quaternion, original: Quaternion) =>
        goal.clone().multiply(original.clone().invert()).slerp(unit, .5)
      hipRoll.quaternion.premultiply(half(thigh, hip.quaternion))
      kneeRoll.quaternion.premultiply(half(calf, knee.quaternion))
      hip.quaternion.copy(thigh)
      knee.quaternion.copy(calf)
      foot.quaternion.copy(q2.invert().multiply(footQ))
    })
  }
  return { restore, correct }
}

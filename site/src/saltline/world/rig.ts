import { Matrix4, Object3D, Quaternion, Vector3 } from 'three'

/** Humanoid joints in the skin joint order of the character GLBs, which is
 * also parent-first. Matrices published per frame use this order. */
export const joints = [
  'hips', 'spine', 'chest', 'neck', 'head',
  'left_shoulder', 'left_upper_arm', 'left_lower_arm', 'left_hand',
  'left_upper_leg', 'left_lower_leg', 'left_foot', 'left_toes',
  'right_shoulder', 'right_upper_arm', 'right_lower_arm', 'right_hand',
  'right_upper_leg', 'right_lower_leg', 'right_foot', 'right_toes',
] as const
export type Joint = typeof joints[number]
export const index = Object.fromEntries(joints.map((name, i) => [name, i])) as Record<Joint, number>
export const sides = ['left', 'right'] as const
export type Side = typeof sides[number]

const one = new Vector3(1, 1, 1)

/** Poses are world-space rotations relative to the bind pose plus a pelvis
 * position. The bind is a T-pose facing +Z with the character's left on +X.
 * Forward kinematics keeps every bone length from the GLB. */
export function rig(root: Object3D) {
  root.updateMatrixWorld(true)
  const bones = joints.map(name => {
    const bone = root.getObjectByName(name)
    if (!bone) throw new Error('Missing joint ' + name)
    return bone
  })
  const parent = bones.map(b => bones.indexOf(b.parent as Object3D))
  const toRoot = root.matrixWorld.clone().invert()
  const restPosition = bones.map(b => new Vector3().setFromMatrixPosition(b.matrixWorld).applyMatrix4(toRoot))
  const restRotation = bones.map(b => {
    const q = b.getWorldQuaternion(new Quaternion())
    return root.getWorldQuaternion(new Quaternion()).invert().multiply(q)
  })
  const offset = bones.map((_, i) => parent[i] < 0 ? new Vector3() : restPosition[i].clone().sub(restPosition[parent[i]]))
  const turn = bones.map(() => new Quaternion())
  const place = restPosition.map(p => p.clone())
  const world = bones.map(() => new Quaternion())
  /** Column-major world matrices, 16 floats per joint, refreshed by write(). */
  const matrices = new Float32Array(joints.length * 16)
  const local = new Quaternion(), inverse = new Quaternion(), m = new Matrix4()
  // Model space to the space of the object holding the pelvis.
  const holder = bones[0].parent!.matrixWorld.clone().invert().multiply(root.matrixWorld)
  const holderQ = new Quaternion().setFromRotationMatrix(holder)

  /** Recompute a joint position from its parent's rotation. */
  function follow(i: number) {
    const p = parent[i]
    if (p >= 0) place[i].copy(offset[i]).applyQuaternion(turn[p]).add(place[p])
  }
  /** Set a world rotation delta for a joint and move it with its parent. */
  function set(i: number, q: Quaternion) {
    turn[i].copy(q)
    follow(i)
  }
  function where(i: number) { return place[i] }

  /** Point in the bind pose carried by a joint's current transform. */
  function carry(i: number, rest: Vector3, out: Vector3) {
    return out.copy(rest).sub(restPosition[i]).applyQuaternion(turn[i]).add(place[i])
  }

  function write() {
    for (let i = 0; i < bones.length; i++) {
      world[i].multiplyQuaternions(turn[i], restRotation[i])
      m.compose(place[i], world[i], one).toArray(matrices, i * 16)
      const p = parent[i]
      if (p < 0) {
        bones[i].position.copy(place[i]).applyMatrix4(holder)
        local.copy(holderQ).multiply(world[i])
      } else local.copy(inverse.copy(world[p]).invert()).multiply(world[i])
      bones[i].quaternion.copy(local)
    }
  }

  function reset() {
    for (let i = 0; i < bones.length; i++) { turn[i].identity(); place[i].copy(restPosition[i]) }
  }

  return { bones, parent, restPosition, restRotation, turn, place, world, matrices, set, follow, where, carry, write, reset }
}
export type Rig = ReturnType<typeof rig>

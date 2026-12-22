import { BufferAttribute, type SkinnedMesh, Vector3 } from 'three'
import { index, type Rig } from './rig.ts'

/** Finger curl measured on the built hands, in metres along a full-size hand
 * whose palm faces down in the bind pose. */
const knuckle = .086, finger = .092
/** The modelled fingers already droop this far below the back of the hand. */
const droop = .45
/** Total bend of a closed finger, radians. It brings the tip back to the palm. */
const closed = 3.6
/** A wrist this far from the midline is a full-size hand; smaller figures are scaled. */
const fullSizeWrist = .74, smallHand = .84

const Z = new Vector3(0, 0, 1)

/** Add a morph target that closes each hand, and return the control for it.
 * The glove and its lining share the bend, so they stay together. */
export function fistTargets(meshes: SkinnedMesh[], rig: Rig) {
  const affected: SkinnedMesh[] = []
  const v = new Vector3()
  const scale = rig.restPosition[index.left_hand].x > fullSizeWrist ? 1 : smallHand
  const along = Math.cos(droop), down = Math.sin(droop)
  const curvature = closed / finger
  for (const mesh of meshes) {
    const material = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material
    if (material.name !== 'hand_lining' && mesh.parent?.name !== 'gloves') continue
    const { position, normal } = mesh.geometry.attributes
    const points = new Float32Array(position.count * 3), normals = new Float32Array(points.length)
    let changed = false
    for (let i = 0; i < position.count; i++) {
      const side = Math.sign(position.getX(i))
      const wrist = rig.restPosition[side > 0 ? index.left_hand : index.right_hand]
      v.fromBufferAttribute(position, i)
      // Coordinates from the knuckle, along the finger and out of its back.
      const x = side * (v.x - wrist.x) / scale - knuckle
      const y = (v.y - wrist.y) / scale
      const s = x * along - y * down
      const h = x * down + y * along
      let bend = 0
      if (s > 0) {
        bend = closed * Math.min(1, s / finger)
        const past = Math.max(0, s - finger)
        // An arc of constant curvature, then straight for anything beyond it.
        const run = Math.sin(bend) / curvature + past * Math.cos(bend) + h * Math.sin(bend)
        const rise = -(1 - Math.cos(bend)) / curvature - past * Math.sin(bend) + h * Math.cos(bend)
        v.x = wrist.x + side * scale * (knuckle + run * along + rise * down)
        v.y = wrist.y + scale * (rise * along - run * down)
        changed = true
      }
      v.toArray(points, i * 3)
      v.fromBufferAttribute(normal, i).applyAxisAngle(Z, -side * bend).toArray(normals, i * 3)
    }
    if (!changed) continue
    mesh.geometry.morphAttributes.position = [new BufferAttribute(points, 3)]
    mesh.geometry.morphAttributes.normal = [new BufferAttribute(normals, 3)]
    mesh.updateMorphTargets()
    affected.push(mesh)
  }
  return (amount: number) => {
    for (const mesh of affected) mesh.morphTargetInfluences![0] = amount
  }
}

/** Inertial transitions. A change of clip takes effect at once; the difference
 * from the pose on screen is then eased out on top of the new clip, so the new
 * motion keeps its own timing instead of being averaged with the old one. */
import { Quaternion, Vector3 } from 'three'
import type { Pose } from './clips.ts'
import { joints } from './rig.ts'

export function transition() {
  const turn = joints.map(() => new Quaternion())
  const pelvis = new Vector3()
  const inverse = new Quaternion(), part = new Quaternion(), identity = new Quaternion()
  let time = 1, seconds = 0

  return {
    /** `shown` is the last pose drawn, `next` the first pose of the new clip. */
    start(shown: Pose, next: Pose, duration: number) {
      for (let i = 0; i < joints.length; i++) turn[i].multiplyQuaternions(shown.turn[i], inverse.copy(next.turn[i]).invert())
      pelvis.subVectors(shown.pelvis, next.pelvis)
      time = 0
      seconds = duration
    },
    apply(pose: Pose, dt: number) {
      time += dt
      if (time >= seconds) return
      const u = time / seconds
      const left = 1 - u * u * u * (u * (6 * u - 15) + 10)
      for (let i = 0; i < joints.length; i++) pose.turn[i].premultiply(part.copy(identity).slerp(turn[i], left))
      pose.pelvis.addScaledVector(pelvis, left)
    },
    clear() { time = seconds },
    get active() { return time < seconds },
  }
}

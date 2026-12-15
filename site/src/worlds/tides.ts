import { Vector3 } from 'three'
import type { Shot, Stage, World } from '../world'
import survey from '../data/tides.json'
import { daylight } from './tides/daylight'
import { reflection } from './tides/reflection'
import { sea } from './tides/sea'
import { surfaces } from './tides/surfaces'
import { promenade } from './tides/walk'

const xyz = ([x, y, z]: number[]) => new Vector3(x, z, -y)
const viewpoints: [keyof typeof survey.frames, string][] = [
  ['hero', 'Grand nave'],
  ['clock', 'Solar clock'],
  ['orbit', 'Celestial rings'],
  ['vault', 'Painted vault'],
  ['lion', 'Marble lion'],
  ['griffin', 'Bronze griffin'],
  ['aisle', 'West gallery'],
  ['painting', 'Seascape'],
  ['south', 'South approach'],
  ['aerial', 'Above the strait'],
  ['rose', 'North rose'],
  ['bell', 'Tide bells'],
  ['quay', 'Along the quay'],
]

function frames(aspect: number): Shot[] {
  return viewpoints.map(([key, name]) => {
    const [position, focus, lens] = survey.frames[key] as [number[], number[], number]
    const eye = xyz(position), target = xyz(focus)
    if (key === 'hero') eye.z += 3.8 * Math.max(0, Math.min(1, (1 - aspect) / .36))
    const distance = eye.distanceTo(target)
    const factor = Math.min(1.91, Math.max(1, 1.38 / aspect))
    const vfov = Math.min(90, 360 / Math.PI * Math.atan(factor * Math.tan(lens * Math.PI / 360)))
    return { name, eye, target, vfov, min: .45, max: Math.max(36, 2.3 * distance) }
  })
}

export function tides(stage: Stage): World {
  const light = daylight(stage)
  const mirror = reflection(stage)
  surfaces(stage, mirror)
  const water = sea(stage, mirror)
  const walk = promenade(stage.camera)
  return {
    shots: frames(stage.camera.aspect),
    play: walk.play,
    status: walk.status,
    update(dt, input) {
      walk.update(dt, input)
      water(dt)
    },
    beforeRender() {
      light.update()
      mirror.update()
    },
    dispose() {
      mirror.dispose()
      light.dispose()
    },
  }
}

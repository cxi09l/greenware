import { AnimationMixer, LoopOnce, LoopRepeat, MathUtils } from 'three'
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'
import sheet from '../../data/actions.json'
import { smooth } from './navigation'

export type Move = keyof typeof sheet.clips
export const keys = {
  Space: 'Jump', KeyJ: 'Strike', KeyK: 'Slam', KeyC: 'Crouch', KeyG: 'Guard', KeyT: 'Challenge',
} as const
const takes = Object.keys(sheet.clips) as Move[]
const gait = (key: Move) => key === 'Walk' || key === 'Run'

/** All joints, switches and loose straps come from the GLB. A normalized
 * blend keeps the bind pose out, including when the player changes their
 * mind during a transition. The two strides share the same contact phase. */
export function playback(asset: GLTF) {
  const mixer = new AnimationMixer(asset.scene)
  const tracks = takes.map(name => {
    const clip = asset.animations.find(c => c.name === name)
    if (!clip) throw new Error('Missing movement ' + name)
    const { loop, travel_m_s } = sheet.clips[name]
    const action = mixer.clipAction(clip)
    action.setLoop(loop ? LoopRepeat : LoopOnce, loop ? Infinity : 1)
    action.clampWhenFinished = true
    action.play()
    action.paused = true
    const weight = name === 'Stand' ? 1 : 0
    action.setEffectiveWeight(weight)
    return { action, name, loop, duration: clip.duration, speed: travel_m_s, weight, origin: weight }
  })
  let selected: Move = 'Stand', phase = 0, elapsed = 0, fade = 0
  let speed = 0, carry = 0
  const time = () => elapsed / sheet.clips[selected].duration_s

  function choose(name: Move, transition = .24, restart = false) {
    if (!Object.hasOwn(sheet.clips, name)) return
    if (name === selected && !restart) return
    const current = tracks.find(t => t.name === name)!
    const walking = selected === 'Walk' || selected === 'Run'
    if (gait(name) && (!walking || restart) && speed < .1) phase = 0
    if (name === 'Jump') carry = speed
    selected = name
    elapsed = 0
    current.action.time = 0
    fade = transition
    for (const t of tracks) t.origin = t.weight
  }

  function tick(dt: number, rate = 1) {
    elapsed += dt
    const fraction = fade === 0 ? 1 : smooth(elapsed, 0, fade)
    let strideHz = 0, gaitShare = 0
    speed = 0
    for (const t of tracks) {
      t.weight = MathUtils.lerp(t.origin, t.name === selected ? 1 : 0, fraction)
      if (!t.speed) continue
      strideHz += t.weight / t.duration
      gaitShare += t.weight
      speed += t.weight * t.speed * rate
    }
    if (gaitShare > 0) phase = (phase + dt * rate * strideHz / gaitShare) % 1
    for (const t of tracks) {
      t.action.setEffectiveWeight(t.weight)
      if (t.weight <= 0) continue
      if (gait(t.name)) t.action.time = phase * t.duration
      else if (t.loop) t.action.time = (t.action.time + dt) % t.duration
      else t.action.time = Math.min(t.duration, t.action.time + dt)
    }
    // The GLB jump has a measured 480 ms of free flight. Carry forward
    // momentum then, leaving the preparatory dip and landing planted.
    if (selected === 'Jump') {
      speed += carry * smooth(elapsed, .46, .55) * (1 - smooth(elapsed, .96, 1.02))
    }
    mixer.update(0)
    return speed
  }

  function reset(name: Move = 'Stand') {
    speed = carry = phase = 0
    choose(name, 0, true)
    tick(0)
  }

  function steer(input: { pressed: ReadonlySet<string>; held: ReadonlySet<string> }, target: Move) {
    const single = !sheet.clips[selected].loop
    // Finish the loaded portion before allowing a new input to interrupt a landing.
    if (single && time() < (selected === 'Jump' ? .78 : selected === 'Crouch' ? .6 : .72)) return
    for (const [key, name] of Object.entries(keys)) {
      if (!input.pressed.has(key)) continue
      if (selected === name && sheet.clips[name].loop) choose('Stand')
      else choose(name, name === 'Strike' ? .13 : name === 'Jump' ? .17 : .25, true)
      return
    }
    if (single && time() < .90 && target === 'Stand') return
    if (selected === 'Challenge' && time() < 1 && target === 'Stand') return
    if (selected === 'Guard' && target === 'Stand' && (input.held.has('KeyG') || elapsed < 1.48)) return
    const next = input.held.has('KeyG') && target === 'Stand' ? 'Guard' : target
    if (next !== selected) choose(next, gait(next) && gait(selected) ? .28 : .22)
  }

  function dispose() {
    mixer.stopAllAction()
    mixer.uncacheRoot(asset.scene)
  }
  reset()
  return { choose, tick, steer, reset, dispose, current: () => selected, fraction: time }
}

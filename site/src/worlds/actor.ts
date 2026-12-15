import { MathUtils, SkinnedMesh, Vector3 } from 'three'
import { characterPasses } from '../character-passes'
import type { Shot, Stage, World } from '../world'
import { advance, boomLimit, clamp, point, shortest, smooth, stairInfluence, vault } from './actor/navigation'
import { playback, type Move } from './actor/motion'
import { steps } from './actor/steps'
import { atmosphere } from './actor/atmosphere'

export function actor(stage: Stage): World {
  const { camera } = stage
  const model = stage.asset.scene
  model.traverse(object => {
    if (!(object instanceof SkinnedMesh)) return
    object.frustumCulled = false
    object.castShadow = object.receiveShadow = !stage.low
  })
  const passes = stage.low ? undefined : characterPasses(model)
  passes?.camera(camera)
  const origin = point(vault.track.end)
  model.position.copy(origin)
  const figure = playback(stage.asset)
  const soles = steps(model)
  const room = atmosphere(stage, passes)
  const curtain = new Vector3(-2.05,0,17.65)
  const guard = new Vector3(-2.05,0,17.55)
  const shot = (name: string, eye: number[], target: number[], vfov: number, clip: Move = 'Stand',
    min = .32, max = 7, width = 1.15, mark = origin): Shot => {
    const from = new Vector3(...eye).add(mark), aim = new Vector3(...target).add(mark)
    return {
      name, eye: from, target: aim, clip, min, max,
      // Evaluate on selection so a rotation between shots also updates framing.
      get vfov() {
        const half = width / (2 * Math.max(.3,camera.aspect) * aim.distanceTo(from))
        return Math.max(vfov, MathUtils.radToDeg(2 * Math.atan(half)))
      },
    }
  }
  const shots = [
    shot('Full figure', [1.12, 1.29, 3.26], [0, .98, .02], 37),
    shot('Mask', [.52, 1.76, 1.08], [0, 1.701, .095], 31, 'Stand', .235, 2.4, .38),
    shot('Gauntlet', [-1.06, .98, .77], [-.32, 1.075, .085], 36, 'Stand', .22, 2.7, .54),
    shot('Open arms', [3.65, .74, -1.07], [0, 1, .05], 35, 'Challenge', .32, 4.32, 2.14, curtain),
    shot('Guard', [3.77, .31, -1.77], [0, 1.2, -.05], 36, 'Guard', .32, 4.32, 1.32, guard),
    shot('Profile', [3.14, 1.20, .61], [0, .995, .16], 40),
    shot('Boots', [1.11, .30, 1.20], [.06, .27, .03], 30, 'Stand', .25, 3, .78),
  ]
  let playing = false, yaw = 0, pitch = .113, zoom = 3.68, boom = 3
  let impact = 0, lastFrame = 0, blocked = false, heading = Math.PI
  let lookY = 0, wide = 0
  const dir = new Vector3(), target = new Vector3(), shoulder = new Vector3()

  function play(value: boolean) {
    playing = value
    soles.restore()
    figure.reset()
    model.position.copy(value ? point(vault.spawn) : origin)
    heading = Math.atan2(vault.facing[0], -vault.facing[1])
    yaw = Math.PI - heading
    model.rotation.y = value ? heading : 0
    pitch = .113
    zoom = stage.mobile ? 3.93 : 3.68
    boom = zoom
    lookY = model.position.y + 1.14
    impact = lastFrame = wide = 0
    blocked = false
    model.updateMatrixWorld(true)
  }

  return {
    shots, play,
    shot(selected) {
      if (playing) return
      const wide = selected.name === 'Open arms', low = selected.name === 'Guard'
      model.position.copy(wide ? curtain : low ? guard : origin)
      model.rotation.y = wide ? -1.41 : low ? 1.69 : 0
      model.updateMatrixWorld(true)
    },
    clip(name) {
      if (playing) return
      figure.choose(name as Move, .27, true)
    },
    update(dt, input) {
      soles.restore()
      if (playing) {
        yaw += input.dx
        pitch = clamp(pitch + input.dy, -.285, .79)
        zoom = clamp(zoom * Math.exp(input.zoom), 1.7, 5.9)
        const strength = Math.min(1, Math.hypot(input.forward, input.right))
        const walk = strength > .12
        const fast = input.held.has('ShiftLeft') || input.held.has('ShiftRight')
        const angle = Math.PI - yaw - Math.atan2(input.right, input.forward)
        const before = figure.current()
        const canSteer = ['Walk', 'Run', 'Stand', 'Challenge', 'Guard'].includes(before)
        const slope = stairInfluence(model.position)
        if (walk && canSteer) {
          const delta = shortest(angle - heading)
          heading += clamp(delta * (1 - Math.exp(-18 * dt)), -11 * dt, 11 * dt)
        }
        model.rotation.y = heading
        const facing = !walk || Math.abs(shortest(angle - heading)) < 1.04
        const striding = walk && facing && !blocked
        figure.steer(input, striding ? (fast && slope < .27 ? 'Run' : 'Walk') : 'Stand')
        const rate = (1 - slope * .20) * (walk ? Math.max(.54, strength) : 1)
        const speed = figure.tick(dt, rate)
        const moving = speed * dt
        const moved = advance(model.position, Math.sin(heading) * moving, Math.cos(heading) * moving)
        if (walk && facing) {
          if (!blocked && moving > .0001) blocked = moved < moving * .08
          else if (blocked) {
            const probe = target.copy(model.position)
            blocked = advance(probe, Math.sin(heading) * .032, Math.cos(heading) * .032) < .003
          }
        } else blocked = false
        soles.correct()
        const current = figure.current(), frame = figure.fraction()
        const hit = current === 'Slam' ? .552 : current === 'Jump' ? .57 : 2
        if (before === current && lastFrame < hit && frame >= hit) impact = current === 'Slam' ? .07 : .036
        lastFrame = frame
        impact *= Math.exp(-dt * 13)

        // Decouple eye height from the pelvis. The dolly absorbs the lift
        // of each stair, following the crouch and landing more slowly.
        const low = current === 'Crouch' ? smooth(frame, .10, .29) * (1 - smooth(frame, .66, .9)) : 0
        lookY = MathUtils.damp(lookY, model.position.y + 1.14 - .20 * low, 10, dt)
        target.copy(model.position)
        target.y = lookY - impact
        shoulder.set(Math.cos(yaw), 0, Math.sin(yaw))
        wide = MathUtils.damp(wide, current === 'Challenge' ? 1 : 0, 8, dt)
        target.addScaledVector(shoulder, (1-wide) * Math.min(.27, .075 * boom))
        const c = Math.cos(pitch)
        dir.set(-c * Math.sin(yaw), Math.sin(pitch), c * Math.cos(yaw))
        const limit = boomLimit(target, dir, zoom)
        boom = Math.min(limit, MathUtils.damp(boom, limit, 8, dt))
        // After retracting to clear a wall, frame the upper body and
        // widen the lens gently. This also handles the short arrival bay.
        const close = 1 - smooth(boom, 1.07, 2.92)
        target.y += close * .24
        camera.position.copy(target).addScaledVector(dir, boom)
        camera.lookAt(target)
        const width = 1.34 + wide * .8
        const span = 2*Math.atan(.5*width / (Math.max(.3,camera.aspect) * Math.max(1.95,boom)))
        const normal = 43 + 8*(1-smooth(camera.aspect,.58,.94))
        const vfov = Math.min(80,Math.max(normal + Math.min(1,speed/2.72)*5 + 22*close,
          MathUtils.radToDeg(span)))
        camera.fov = MathUtils.damp(camera.fov, vfov, 8, dt)
        camera.updateProjectionMatrix()
      } else figure.tick(dt)
      room.update(dt)
    },
    status: figure.current,
    beforeRender: room.beforeRender,
    dispose() {
      soles.restore()
      figure.dispose()
      passes?.dispose()
      room.dispose()
    },
  }
}

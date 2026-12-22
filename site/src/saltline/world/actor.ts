/** A playable figure: which clip it is in, how it moves over the ground, and
 * the corrections laid on top of the clip. */
import { Object3D, Quaternion, SkinnedMesh, Vector3, type Mesh } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'
import { armClearance, clearArms, type ArmClearance } from './clearance.ts'
import { estimateCapsules, fitCapsules, moveCapsules, touch, type Capsule, type Touch } from './capsules.ts'
import { copyPose, headingAt, makePose, parseClips, mixPose, sample, travelAt, type Clip, type ClipData, type Clips, type Pose } from './clips.ts'
import { fistTargets } from './fists.ts'
import { grounding, measureFoot, type FootShape } from './grounding.ts'
import { reactions } from './impact.ts'
import { moveRunner, moves, stage, type Move, type MoveRunner, type Playing } from './moves.ts'
import { advance, type Body as NavBody, type Navigation } from './navigation.ts'
import { clamp, damp, Limb, reach, reachResult, shortest, smooth } from './reach.ts'
import { index, joints, rig, type Rig } from './rig.ts'
import { transition } from './transition.ts'

export type CastName = 'redline' | 'afterglow'

type ActionKind = 'strike' | 'start' | 'stop' | 'turn' | 'takeoff' | 'land'
type Action = {
  kind: ActionKind
  clip: Clip
  time: number
  /** Names this playing of the clip, so a replay transitions again. */
  key: string
  side: number
  /** Turns: heading at the start and the share of the clip's turn to make. */
  from: number
  scale: number
}

export type Body = {
  position: Vector3
  velocity: Vector3
  heading: number
  yawRate: number
  moving: boolean
}

export type Actor = {
  name: CastName
  root: Object3D
  rig: Rig
  meshes: SkinnedMesh[]
  capsules: Capsule[]
  /** Keeps the arms out of the figure's own chest and head. */
  clearance: ArmClearance
  clips: Clips
  step: Body
  nav: NavBody
  moves: MoveRunner
  react: ReturnType<typeof reactions>
  ground: ReturnType<typeof grounding>
  hipHeight: number
  blocking: boolean
  stance: 'stand' | 'guard'
  action: Action | null
  striking: Playing | null
  /** A reaction in progress, and how far the blow slides the figure, metres. */
  hurt: { clip: Clip; time: number; scale: number; x: number; z: number } | null
  /** How far ahead of its root each strike lands. */
  reach: Partial<Record<Move, number>>
  /** Gait cycle position: the left heel strikes at 0. */
  phase: number
  speed: number
  /** Heading change made by steering, which held feet must not follow. */
  steer: number
  age: number
  air: number
  rise: number
  leap: boolean
  crouch: number
  /** Time left of a landing. */
  landing: number
  /** How fully the figure is walking, and how far that is a run, 0 to 1. */
  pace: number
  sprint: number
  /** Time left before relaxing out of the fighting stance. */
  fight: number
  /** How far the guard is up, 0 to 1. */
  guard: number
  /** How closed the hands are, 0 to 1. */
  fist: number
  blockWeight: number
  /** What was being sampled last frame. */
  source: string
  serial: number
  shown: Pose
  fade: ReturnType<typeof transition>
  fists: (amount: number) => void
  dispose: () => void
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
const Y = new Vector3(0, 1, 0)
const yaw = new Quaternion(), part = new Quaternion(), relative = new Quaternion()
const pose = makePose(), other = makePose(), layer = makePose(), first = makePose()
const v = new Vector3()

function skinned(root: Object3D) {
  const meshes: SkinnedMesh[] = []
  root.traverse(o => { if ((o as SkinnedMesh).isSkinnedMesh) meshes.push(o as SkinnedMesh) })
  return meshes
}

/** Set up a figure from its GLB and motion data. */
export async function loadActor(name: CastName, model: ArrayBuffer, motion: ClipData): Promise<Actor> {
  const gltf = await loader.parseAsync(model, '')
  return createActor(name, gltf.scene, parseClips(motion, name))
}

/** Depth of a target ahead of its root, and the nearest two figures stand. */
const TARGET_DEPTH = .12, CLOSEST = .66

/** The distance each strike wants, read from where its clip puts the limb. */
function reaches(body: Rig, clips: Clips) {
  const out: Actor['reach'] = {}
  for (const name of Object.keys(moves) as Move[]) {
    const { limb } = moves[name]
    const clip = clips.get(name)
    if (!limb || !clip?.hit) continue
    const end = index[limb], hand = limb.endsWith('hand')
    let far = 0
    for (let t = clip.hit[0]; t <= clip.hit[1]; t += 1 / 60) {
      sample(clip, t, first)
      body.reset()
      body.place[0].copy(first.pelvis)
      for (let i = 0; i < joints.length; i++) body.set(i, first.turn[i])
      // The knuckles lie past the wrist, along the forearm.
      v.subVectors(body.place[end], body.place[end - 1]).setLength(hand ? .08 : 0)
      far = Math.max(far, body.place[end].z + v.z)
    }
    out[name] = Math.max(CLOSEST, far + TARGET_DEPTH)
  }
  body.reset()
  return out
}

export function createActor(name: CastName, root: Object3D, clips: Clips): Actor {
  root.name = name
  root.updateMatrixWorld(true)
  for (const joint of joints) {
    if (!root.getObjectByName(joint)) throw new Error(name + ' is missing joint ' + joint)
  }
  const body = rig(root)
  const meshes = skinned(root)
  for (const mesh of meshes) {
    mesh.frustumCulled = false
    mesh.castShadow = true
    mesh.receiveShadow = true
  }
  const shapes: [FootShape, FootShape] = [
    measureFoot(meshes, 'left', body.restPosition), measureFoot(meshes, 'right', body.restPosition),
  ]
  const capsules = meshes.length ? fitCapsules(meshes, body.restPosition) : estimateCapsules(body.restPosition)
  const step: Body = { position: new Vector3(), velocity: new Vector3(), heading: 0, yawRate: 0, moving: false }
  return {
    name, root, rig: body, meshes, capsules, clearance: armClearance(meshes, body, capsules), clips, step,
    nav: { position: step.position, radius: .28, climb: .28, height: 1.55 },
    moves: moveRunner(), react: reactions(body.parent), ground: grounding(body, shapes), reach: reaches(body, clips),
    hipHeight: body.restPosition[index.hips].y,
    blocking: false, stance: 'stand', action: null, striking: null, hurt: null,
    phase: 0, speed: 0, steer: 0, age: 0, air: 0, rise: 0, leap: false, crouch: 0, fight: 0, guard: 0,
    landing: 0, pace: 0, sprint: 0, fist: 0,
    blockWeight: 0, source: '', serial: 0, shown: makePose(), fade: transition(),
    fists: fistTargets(meshes, body),
    dispose() {
      root.removeFromParent()
      root.traverse(o => {
        const mesh = o as Mesh
        if (!mesh.isMesh) return
        mesh.geometry.dispose()
        const material = mesh.material
        if (Array.isArray(material)) for (const m of material) m.dispose()
        else material.dispose()
      })
    },
  }
}

const groundSample = { height: 0, normal: new Vector3(0, 1, 0) }

export function placeActor(actor: Actor, x: number, y: number, z: number, heading: number, navigation: Navigation) {
  Object.assign(actor, {
    blocking: false, stance: 'stand', action: null, striking: null, hurt: null, phase: 0, speed: 0, steer: 0,
    age: actor.name === 'redline' ? 0 : 3.1, air: 0, rise: 0, leap: false, crouch: 0, fight: 0, guard: 0,
    landing: 0, pace: 0, sprint: 0, fist: 0,
    blockWeight: 0, source: '', serial: 0,
  })
  actor.step.position.set(x, y, z)
  actor.step.velocity.set(0, 0, 0)
  actor.step.heading = heading
  actor.step.yawRate = 0
  actor.step.moving = false
  actor.moves.interrupt()
  actor.fade.clear()
  actor.ground.reset()
  if (navigation.ground(x, z, y + .8, groundSample)) actor.step.position.y = groundSample.height
  poseActor(actor, 0, navigation)
}

type Drive = {
  running?: boolean
  jump?: boolean
  partner?: Actor
  /** Heading the camera looks along. */
  facing?: number
  wishX: number
  wishZ: number
  blocking: boolean
}

function clipOf(actor: Actor, name: string) {
  const clip = actor.clips.get(name)
  if (!clip) throw new Error(actor.name + ' has no motion ' + name)
  return clip
}

function begin(actor: Actor, kind: ActionKind, name: string, extra: Partial<Action> = {}) {
  actor.action = {
    kind, clip: clipOf(actor, name), time: 0, key: name + ++actor.serial, side: name.endsWith('_r') ? 1 : 0,
    from: actor.step.heading, scale: 1, ...extra,
  }
}

/** A stop's clip opens at the lead foot's heel strike. When that foot is
 * already under the body, start as far in as it has got, so it stays put. */
function seekPlanted(actor: Actor, clip: Clip, side: 0 | 1) {
  if (!actor.shown.foot[side]) return 0
  const foot = side ? index.right_foot : index.left_foot
  const { position, heading } = actor.step, body = actor.rig
  const ahead = (body.place[foot].x - position.x) * Math.sin(heading) + (body.place[foot].z - position.z) * Math.cos(heading)
  let t = 0
  // The pose is worked out on the figure's own rig, which is written again
  // before anything reads it.
  for (; t < clip.seconds * .35; t += 1 / 60) {
    sample(clip, t, first)
    body.reset()
    body.place[0].copy(first.pelvis)
    for (let i = 0; i < joints.length; i++) body.set(i, first.turn[i])
    if (body.place[foot].z - travelAt(clip, t) <= ahead + .05) break
  }
  return t
}

function leaveFloor(actor: Actor, leap: boolean) {
  actor.crouch = 0
  actor.rise = TAKEOFF_SPEED
  actor.air = .001
  actor.leap = leap
  actor.action = null
}

/** Turn by stepping round, sized to the angle wanted. */
function beginTurn(actor: Actor, angle: number) {
  const big = Math.abs(angle) > 2.35
  const stem = (actor.stance === 'guard' ? 'guard_' : '') + (big ? 'turn180' : 'turn90')
  const clip = clipOf(actor, stem + (angle >= 0 ? '_l' : '_r'))
  const full = headingAt(clip, clip.seconds)
  begin(actor, 'turn', clip.name, { scale: clamp(angle / full, .55, 1.3) })
}

function setStance(actor: Actor, stance: 'stand' | 'guard') {
  if (stance === actor.stance) return
  actor.stance = stance
  actor.ground.free(.2)
}

/** Ground speeds in m/s. */
const WALK = 1.42, RUN = 3.8
/** Jump: takeoff speed in m/s and fall in m/s², about .9 m of rise. The feet
 * leave the floor as the takeoff clip ends. */
const TAKEOFF_SPEED = 4.45, GRAVITY = 10.8
/** Fastest a figure shuffles to range while winding up, m/s. */
const STEP_SPEED = 3
/** Seconds a blow slides the figure and holds off its own movement. */
const STAGGER = .3

/** Rotate the body toward a heading at a limited rate. */
function steerTo(actor: Actor, heading: number, rate: number, dt: number) {
  const turn = shortest(heading - actor.step.heading)
  const by = clamp(turn * 12, -rate, rate) * dt
  const made = Math.abs(by) > Math.abs(turn) ? turn : by
  actor.step.heading += made
  actor.steer += made
}

/** Sweep the capsule, keeping clear of the other figure. */
function travel(actor: Actor, dx: number, dz: number, navigation: Navigation, opponent?: Actor) {
  const step = actor.step
  if (opponent && Math.abs(step.position.y + actor.air - opponent.step.position.y - opponent.air) < 1.55) {
    const px = step.position.x - opponent.step.position.x, pz = step.position.z - opponent.step.position.z
    const distance = Math.hypot(px, pz) || 1
    const allowed = actor.nav.radius + opponent.nav.radius + .055
    const approach = (px * dx + pz * dz) / distance
    const push = Math.max(0, allowed - distance - approach)
    dx += px * push / distance
    dz += pz * push / distance
  }
  return advance(navigation, actor.nav, dx, dz, actor.air)
}

/** Step in or out through the wind-up, so the strike lands from its own range. */
function space(actor: Actor, opponent: Actor | undefined, playing: Playing, dt: number, navigation: Navigation) {
  const range = actor.reach[playing.name]
  if (!range || !opponent?.root.visible) return
  const step = actor.step
  const dx = opponent.step.position.x - step.position.x, dz = opponent.step.position.z - step.position.z
  const distance = Math.hypot(dx, dz), error = distance - range
  // Only for a target in front and near enough to be the one meant.
  if (error > .45 || Math.abs(shortest(Math.atan2(dx, dz) - step.heading)) > 1) return
  // A small hop carries the feet over the ground they make up.
  if (playing.time <= dt && Math.abs(error) > .05) actor.ground.free(playing.spec.windup, .045)
  const share = Math.min(1, dt / (playing.spec.windup - playing.time + dt))
  // No faster than a quick step, even if a short wind-up leaves it short.
  const stride = clamp(error * share, -STEP_SPEED * dt, STEP_SPEED * dt)
  travel(actor, dx / distance * stride, dz / distance * stride, navigation, opponent)
}

/** Slide away from a blow, fast at first. */
function shove(actor: Actor, dt: number, navigation: Navigation, opponent?: Actor) {
  const hurt = actor.hurt
  if (!hurt || hurt.time >= STAGGER) return
  const gone = (t: number) => 1 - (1 - Math.min(1, t / STAGGER)) ** 2
  const share = gone(hurt.time + dt) - gone(hurt.time)
  travel(actor, hurt.x * share, hurt.z * share, navigation, opponent)
}

function aimHeading(actor: Actor, drive: Drive) {
  const opponent = drive.partner, step = actor.step
  if (opponent && opponent.root.visible) {
    const dx = opponent.step.position.x - step.position.x, dz = opponent.step.position.z - step.position.z
    if (Math.hypot(dx, dz) < 2) return Math.atan2(dx, dz)
  }
  const facing = drive.facing ?? step.heading
  return Math.abs(shortest(facing - step.heading)) < 1.3 ? facing : step.heading
}

export function driveActor(actor: Actor, dt: number, drive: Drive, navigation: Navigation) {
  const step = actor.step
  const heading0 = step.heading
  actor.age += dt
  actor.fight = Math.max(0, actor.fight - dt)
  actor.blocking = drive.blocking && !actor.moves.current && !actor.air
  const staggered = !!actor.hurt && actor.hurt.time < STAGGER
  const wish = !staggered && Math.hypot(drive.wishX, drive.wishZ) > .08
  const toward = Math.atan2(drive.wishX, drive.wishZ)

  // Strikes take over the whole body until they recover.
  actor.moves.update(dt)
  const playing = actor.moves.current
  if (playing) {
    if (playing !== actor.striking) {
      actor.striking = playing
      setStance(actor, 'guard')
      const name = playing.name === 'slip' ? (playing.side > 0 ? 'slip_l' : 'slip_r') : playing.name
      begin(actor, 'strike', name)
    }
    actor.action!.time = playing.time
    if (stage(playing.spec, playing.time).stage === 'windup') {
      steerTo(actor, aimHeading(actor, drive), 7, dt)
      space(actor, drive.partner, playing, dt, navigation)
    }
  } else if (actor.striking) {
    actor.striking = null
    actor.action = null
    actor.fight = 2.5
  }

  if (drive.jump && !actor.air && !actor.crouch && !playing && actor.action?.kind !== 'takeoff') {
    // A runner leaves from the stride; only a standing figure has to dip first.
    if (actor.speed > 2.2) leaveFloor(actor, true)
    else {
      begin(actor, 'takeoff', 'takeoff')
      actor.crouch = dt
    }
  }
  if (actor.crouch > 0) {
    actor.crouch += dt
    // One step early, so the last crouched frame is the clip's push-off.
    if (actor.crouch > clipOf(actor, 'takeoff').seconds - dt) {
      leaveFloor(actor, actor.speed > 2.2)
    }
  }

  const grounded = !actor.air && !actor.crouch && !playing
  const guarded = actor.blocking || (actor.fight > 0 && !wish)
  // A blow lands on the stance it finds; the guard comes up once it has passed.
  if (grounded && !actor.hurt) setStance(actor, guarded ? 'guard' : 'stand')

  let action = actor.action
  if (action && action.kind !== 'strike') action.time += dt
  if (action?.kind === 'land' && (action.time >= action.clip.seconds || (wish && action.time > .16))) action = actor.action = null

  const gait = actor.blocking ? 1.1 : drive.running ? RUN : WALK
  let moved = 0

  if (actor.air || actor.crouch) {
    // Momentum carries through the air with a little steering.
    const rate = actor.air ? 2.5 : 4
    step.velocity.x = damp(step.velocity.x, wish ? Math.sin(toward) * Math.max(actor.speed, WALK) : 0, rate, dt)
    step.velocity.z = damp(step.velocity.z, wish ? Math.cos(toward) * Math.max(actor.speed, WALK) : 0, rate, dt)
    if (wish && !drive.blocking) steerTo(actor, toward, 4, dt)
  } else if (playing) {
    step.velocity.multiplyScalar(Math.exp(-14 * dt))
  } else {
    const difference = wish ? shortest(toward - step.heading) : 0
    const settled = actor.speed < .25

    if (!wish && action?.kind === 'start') action = actor.action = null
    // Releasing the keys always ends in a stop; nothing keeps walking.
    if (!wish && !action && actor.speed > .55 && !actor.blocking) {
      const leftAhead = actor.phase > .75 || actor.phase < .25
      begin(actor, 'stop', (actor.speed > 2.4 ? 'run_stop' : 'stop') + (leftAhead ? '_l' : '_r'))
      action = actor.action!
      action.time = seekPlanted(actor, action.clip, leftAhead ? 0 : 1)
      // A trailing foot caught in the air swings through without scraping.
      const trailing = leftAhead ? 1 : 0
      if (!actor.shown.foot[trailing]) actor.ground.swing(trailing, .2, .09)
    }
    if (wish && (action?.kind === 'stop' || action?.kind === 'land')) action = actor.action = null

    if (!action && wish && !actor.blocking) {
      if (settled && Math.abs(difference) > 1.15) {
        beginTurn(actor, difference)
      } else if (settled) {
        begin(actor, 'start', (drive.running ? 'run_start' : 'start') + (difference >= 0 ? '_l' : '_r'))
      } else if (Math.abs(difference) > 2.35) {
        beginTurn(actor, difference)
      }
      action = actor.action
    }
    if (!action && actor.blocking && !wish && drive.facing !== undefined) {
      const off = shortest(drive.facing - step.heading)
      if (Math.abs(off) > .75) { beginTurn(actor, off); action = actor.action }
    }
    // A clip begun this frame has already played for one step; sampling its
    // root motion from zero would stand the figure still for a frame.
    if (action && action.time === 0) action.time = dt

    if (action?.kind === 'turn') {
      step.velocity.multiplyScalar(Math.exp(-9 * dt))
      step.heading = action.from + headingAt(action.clip, action.time) * action.scale
      if (action.time >= action.clip.seconds) {
        actor.action = null
        actor.phase = action.side ? .5 : 0
      }
    } else if (action?.kind === 'start') {
      if (!actor.blocking) steerTo(actor, toward, 8, dt)
      const distance = travelAt(action.clip, action.time) - travelAt(action.clip, action.time - dt)
      step.velocity.set(Math.sin(step.heading), 0, Math.cos(step.heading)).multiplyScalar(distance / dt)
      if (action.time >= action.clip.seconds) {
        actor.action = null
        actor.phase = action.side ? .5 : 0
        step.velocity.setLength(drive.running ? RUN * .9 : WALK)
      }
    } else if (action?.kind === 'stop') {
      const distance = travelAt(action.clip, action.time) - travelAt(action.clip, action.time - dt)
      step.velocity.set(Math.sin(step.heading), 0, Math.cos(step.heading)).multiplyScalar(distance / dt)
      if (action.time >= action.clip.seconds) {
        actor.action = null
        step.velocity.set(0, 0, 0)
      }
    } else if (wish) {
      if (actor.blocking) steerTo(actor, drive.facing ?? step.heading, 8, dt)
      else steerTo(actor, toward, drive.running ? 7 : 9, dt)
      // Slow through a corner rather than skating round it.
      const corner = actor.blocking ? 1 : 1 - .55 * smooth(Math.abs(shortest(toward - step.heading)), .5, 1.8)
      step.velocity.x = damp(step.velocity.x, Math.sin(toward) * gait * corner, 8, dt)
      step.velocity.z = damp(step.velocity.z, Math.cos(toward) * gait * corner, 8, dt)
    } else {
      step.velocity.multiplyScalar(Math.exp(-18 * dt))
      if (step.velocity.lengthSq() < .0009) step.velocity.set(0, 0, 0)
    }
  }

  const oldHeight = step.position.y
  moved = travel(actor, step.velocity.x * dt, step.velocity.z * dt, navigation, drive.partner)
  shove(actor, dt, navigation, drive.partner)
  if (actor.air && actor.rise > 0 && navigation.solid(step.position.x, step.position.z,
    step.position.y + actor.air + actor.nav.height, step.position.y + actor.air + actor.nav.height + .18)) actor.rise = 0
  actor.speed = actor.air ? Math.hypot(step.velocity.x, step.velocity.z) : moved / Math.max(1e-5, dt)
  step.moving = !!wish && actor.speed > .1
  actor.pace = damp(actor.pace, actor.air ? 0 : clamp(actor.speed / WALK, 0, 1), 12, dt)
  actor.sprint = damp(actor.sprint, smooth(actor.speed, 1.7, RUN), 8, dt)
  actor.landing = actor.action?.kind === 'land' ? actor.action.clip.seconds - actor.action.time : 0

  if (actor.air) {
    actor.air += oldHeight - step.position.y + actor.rise * dt - GRAVITY / 2 * dt * dt
    actor.rise -= GRAVITY * dt
    if (actor.air <= 0) {
      actor.air = actor.rise = 0
      actor.ground.reset()
      if (!wish || actor.speed < 2) begin(actor, 'land', 'land')
    }
  }

  step.yawRate = shortest(step.heading - heading0) / Math.max(1e-5, dt)
  advancePhase(actor, moved)
  poseActor(actor, dt, navigation, drive.partner)
}

const directions = ['guard_forward', 'guard_back', 'guard_left', 'guard_right'] as const

const share = [0, 0, 0, 0]

/** Share of each guarded step direction, from the motion in the body frame. */
function weights(actor: Actor) {
  const { velocity, heading } = actor.step
  const forward = velocity.x * Math.sin(heading) + velocity.z * Math.cos(heading)
  const left = velocity.x * Math.cos(heading) - velocity.z * Math.sin(heading)
  share[0] = Math.max(0, forward)
  share[1] = Math.max(0, -forward)
  share[2] = Math.max(0, left)
  share[3] = Math.max(0, -left)
  const sum = share[0] + share[1] + share[2] + share[3]
  for (let i = 0; i < 4; i++) share[i] = sum > 1e-4 ? share[i] / sum : Number(i === 0)
  return share
}

/** The stride clock runs on ground covered, so feet keep pace with the body. */
function advancePhase(actor: Actor, moved: number) {
  if (actor.action || actor.air) return
  let stride = 0
  if (actor.stance === 'guard') {
    const w = weights(actor)
    for (let i = 0; i < directions.length; i++) stride += w[i] * clipOf(actor, directions[i]).stride
  } else {
    const run = smooth(actor.speed, 1.7, 3.4)
    stride = clipOf(actor, 'walk').stride * (1 - run) + clipOf(actor, 'run').stride * run
  }
  actor.phase = (actor.phase + moved / stride) % 1
}

/** Sample the clip or blend the figure is in; returns a name for it. */
function evaluate(actor: Actor, out: Pose): string {
  const action = actor.action
  if (action) {
    sample(action.clip, action.time, out)
    return action.key
  }
  if (actor.air) {
    const name = actor.leap ? 'leap' : 'air'
    // The air clips run from takeoff (0) through the apex to touchdown (1).
    sample(clipOf(actor, name), clamp((TAKEOFF_SPEED - actor.rise) / (2 * TAKEOFF_SPEED), 0, 1), out)
    return name
  }
  const moving = smooth(actor.speed, .05, .7)
  if (actor.stance === 'guard') {
    sample(clipOf(actor, 'guard'), actor.age, out)
    if (moving > 0) {
      const w = weights(actor)
      let total = 0
      for (let i = 0; i < directions.length; i++) {
        if (w[i] <= 0) continue
        const clip = clipOf(actor, directions[i])
        sample(clip, actor.phase * clip.seconds, total ? layer : other)
        total += w[i]
        if (total !== w[i]) mixPose(other, layer, w[i] / total)
      }
      mixPose(out, other, moving)
    }
    return 'guard'
  }
  sample(clipOf(actor, 'idle'), actor.age, out)
  if (moving > 0) {
    const walk = clipOf(actor, 'walk'), run = clipOf(actor, 'run')
    sample(walk, actor.phase * walk.seconds, other)
    mixPose(other, sample(run, actor.phase * run.seconds, layer), smooth(actor.speed, 1.7, 3.4))
    mixPose(out, other, moving)
  }
  return 'loco'
}

/** Seconds to ease from the pose on screen into a new clip. */
function easing(actor: Actor) {
  const kind = actor.action?.kind
  // From relaxed arms a strike needs longer to come up than from the guard.
  if (kind === 'strike') return actor.guard < .5 ? .16 : .09
  if (kind === 'takeoff' || kind === 'land') return .08
  if (kind === 'start') return .12
  if (actor.air) return actor.leap ? .16 : .1
  return .2
}

/** Change from a reaction's first frame, laid over the current pose. */
function addHurt(actor: Actor, out: Pose, dt: number) {
  const hurt = actor.hurt
  if (!hurt) return
  hurt.time += dt
  if (hurt.time >= hurt.clip.seconds) { actor.hurt = null; return }
  sample(hurt.clip, hurt.time, layer)
  sample(hurt.clip, 0, first)
  for (let i = 0; i < joints.length; i++) {
    relative.copy(first.turn[i]).invert().premultiply(layer.turn[i])
    out.turn[i].premultiply(part.identity().slerp(relative, hurt.scale))
  }
  out.pelvis.addScaledVector(v.subVectors(layer.pelvis, first.pelvis), hurt.scale)
  // A foot the reaction steps with is let go, to catch up with the body.
  if (!layer.foot[0]) out.foot[0] = 0
  if (!layer.foot[1]) out.foot[1] = 0
}

const trunk = [index.spine, index.chest, index.neck, index.head]
const arms = joints.map((name, i) => /shoulder|arm|hand/.test(name) ? i : -1).filter(i => i >= 0)

/** Seconds to bring the hands up to block, or to let them go. */
const BLOCK_SECONDS = .22

/** Guard hands up over whatever the body is doing. Only the arms are taken from
 * the block pose, so the trunk and head keep bouncing, turning and leading. */
function addBlock(actor: Actor, out: Pose, dt: number) {
  actor.blockWeight = clamp(actor.blockWeight + (actor.blocking ? dt : -dt) / BLOCK_SECONDS, 0, 1)
  const weight = smooth(actor.blockWeight, 0, 1)
  if (weight <= 0) return
  sample(clipOf(actor, 'block'), 0, layer)
  sample(clipOf(actor, 'guard'), 0, first)
  // The trunk leans in by as much as block differs from the guard.
  for (let i = 0; i < trunk.length; i++) {
    const j = trunk[i]
    relative.copy(first.turn[j]).invert().premultiply(layer.turn[j])
    out.turn[j].premultiply(part.identity().slerp(relative, weight))
  }
  // The arms keep their place on the chest wherever it has got to.
  relative.copy(layer.turn[index.chest]).invert().premultiply(out.turn[index.chest])
  for (let i = 0; i < arms.length; i++) out.turn[arms[i]].slerp(part.copy(relative).multiply(layer.turn[arms[i]]), weight)
  out.fist += (1 - out.fist) * weight
}

const hands = {
  left: { upper: index.left_upper_arm, lower: index.left_lower_arm, hand: index.left_hand },
  right: { upper: index.right_upper_arm, lower: index.right_lower_arm, hand: index.right_hand },
}
type Aim = { left: Limb; right: Limb; side: 'left' | 'right'; offset: Vector3 }
const aims = new WeakMap<Actor, Aim>()
const solved = reachResult(), upper = new Quaternion(), lower = new Quaternion()
const target = new Vector3(), pole = new Vector3(), line = new Vector3()
const twist = new Quaternion(), hold = new Quaternion()
/** Fastest the nudge may move a fist off its keyed path, m/s. */
const AIM_SPEED = 3

/** Nudge a punching fist onto the opponent when it is close to the line. */
function aimHand(actor: Actor, opponent: Actor | undefined, dt: number) {
  const body = actor.rig, playing = actor.striking
  let found = aims.get(actor)
  if (!found) {
    const rest = body.restPosition, back = new Vector3(0, 0, -1)
    found = {
      left: new Limb(rest[hands.left.upper], rest[hands.left.lower], rest[hands.left.hand], back),
      right: new Limb(rest[hands.right.upper], rest[hands.right.lower], rest[hands.right.hand], back),
      side: 'left', offset: new Vector3(),
    }
    aims.set(actor, found)
  }
  const punch = opponent?.root.visible && playing?.spec.limb?.endsWith('hand') ? playing : null
  line.set(0, 0, 0)
  if (punch) {
    const { windup, strike } = punch.spec
    const weight = smooth(punch.time, windup - .07, windup) * (1 - smooth(punch.time, windup + strike, windup + strike + .1))
    const side = punch.spec.limb === 'left_hand' ? 'left' : 'right'
    if (side !== found.side) found.offset.set(0, 0, 0)
    found.side = side
    const head = opponent!.capsules[index.head], wrist = body.place[hands[side].hand]
    target.lerpVectors(head.start, head.end, .4)
    // Stop at the near surface of the head.
    target.add(pole.subVectors(wrist, target).setLength(head.radius + .02))
    const miss = target.distanceTo(wrist)
    line.subVectors(target, wrist).multiplyScalar(weight * (1 - smooth(miss, .25, .4)))
  }
  line.sub(found.offset)
  found.offset.add(line.clampLength(0, AIM_SPEED * dt))
  if (found.offset.lengthSq() < 1e-6) return

  const side = found.side, { upper: up, lower: mid, hand } = hands[side]
  const limb = found[side], root = body.place[up], wrist = body.place[hand]
  target.copy(wrist).add(found.offset)
  line.subVectors(wrist, root).normalize()
  pole.subVectors(body.place[mid], root)
  pole.addScaledVector(line, -pole.dot(line))
  if (pole.lengthSq() < 1e-5) pole.set(side === 'left' ? 1 : -1, -1, 0)
  // Keep the wrist's own angle against the forearm.
  twist.copy(body.turn[mid]).invert().multiply(body.turn[hand])
  reach(root, target, limb.upper, limb.lower, pole, solved, 1)
  limb.turns(root, solved, upper, lower)
  body.set(up, upper)
  body.set(mid, lower)
  body.set(hand, hold.copy(lower).multiply(twist))
}

export function poseActor(actor: Actor, dt: number, navigation: Navigation, opponent?: Actor) {
  const body = actor.rig
  const source = evaluate(actor, pose)
  if (source !== actor.source) {
    if (actor.source) actor.fade.start(actor.shown, pose, easing(actor))
    actor.source = source
  }
  actor.fade.apply(pose, dt)
  copyPose(pose, actor.shown)
  addBlock(actor, pose, dt)
  addHurt(actor, pose, dt)

  yaw.setFromAxisAngle(Y, actor.step.heading)
  body.reset()
  body.place[0].copy(pose.pelvis).applyQuaternion(yaw).add(actor.step.position)
  body.place[0].y += actor.air
  for (let i = 0; i < joints.length; i++) body.set(i, part.copy(yaw).multiply(pose.turn[i]))
  actor.react.update(dt)
  if (actor.react.active) {
    for (let i = 0; i < joints.length; i++) {
      body.turn[i].premultiply(actor.react.rotation[i])
      body.follow(i)
    }
  }
  actor.ground.update(dt, navigation, actor.step.position, pose.foot, actor.air > 0, actor.steer, actor.step.velocity)
  aimHand(actor, opponent, dt)
  clearArms(actor.clearance, body)
  actor.guard = damp(actor.guard, actor.stance === 'guard' ? 1 : 0, 14, dt)
  actor.fist = damp(actor.fist, pose.fist, 25, dt)
  actor.fists(actor.fist)
  body.write()
  actor.root.updateMatrixWorld(true)
  moveCapsules(actor.capsules, body.restPosition, body.place, body.turn)
}

/** The figure that is not being played: it holds its ground, squares up to the
 * other when they are close and finishes anything it was doing. */
const idleDrive: Drive = { wishX: 0, wishZ: 0, blocking: false }

export function standActor(actor: Actor, dt: number, navigation: Navigation, opponent?: Actor) {
  let facing: number | undefined
  if (opponent && opponent.root.visible && actor.fight > 0) {
    const dx = opponent.step.position.x - actor.step.position.x, dz = opponent.step.position.z - actor.step.position.z
    if (Math.hypot(dx, dz) < 3) facing = Math.atan2(dx, dz)
  }
  actor.step.velocity.set(0, 0, 0)
  idleDrive.facing = facing
  driveActor(actor, dt, idleDrive, navigation)
  if (facing !== undefined && !actor.action && !actor.hurt && !actor.air && Math.abs(shortest(facing - actor.step.heading)) > .8) {
    beginTurn(actor, shortest(facing - actor.step.heading))
  }
}

const ignoreStrike = (c: Capsule) => c.bone.endsWith('_hand') || c.bone.endsWith('_foot') || c.bone.endsWith('_toes')

export function strikeTouch(attacker: Actor, defender: Actor) {
  const playing = attacker.moves.current
  if (!playing || !playing.spec.limb || playing.landed) return null
  if (!stage(playing.spec, playing.time).active) return null
  const striker = attacker.capsules[index[playing.spec.limb]]
  const hit = touch(striker, defender.capsules, ignoreStrike)
  if (!hit) return null
  playing.landed = true
  // Push along the blow, away from the striker.
  const impulse = new Vector3().copy(hit.normal).multiplyScalar(playing.spec.power)
  const scale = defender.blocking ? .25 : 1
  defender.react.kick(hit.capsule.joint, hit.point, impulse, defender.rig.place, scale * .45)
  recoil(attacker, defender, hit, scale)
  defender.fight = Math.max(defender.fight, 3)
  return { hit, move: playing.name, blocked: defender.blocking, impulse: impulse.clone() }
}

/** Metres a cross to each part slides the figure; lighter and heavier blows scale it. */
const give = { head: .24, body: .2, leg: .1 }

/** Choose the reaction for where and from which side the blow arrived. */
function recoil(attacker: Actor, defender: Actor, hit: Touch, scale: number) {
  const { place } = defender.rig
  const zone = hit.point.y > place[index.neck].y - .04 ? 'head' : hit.point.y < place[index.hips].y - .05 ? 'leg' : 'body'
  const heading = defender.step.heading
  // Positive when the blow travels toward the defender's left.
  const across = hit.normal.x * Math.cos(heading) - hit.normal.z * Math.sin(heading)
  // A limb or shoulder says which side; the head and trunk go by the blow.
  const bone = hit.capsule.bone
  const side = bone.startsWith('left_') ? '_l' : bone.startsWith('right_') ? '_r'
    : zone === 'leg' ? (across > 0 ? '_r' : '_l') : Math.abs(across) < .45 ? '' : across < 0 ? '_l' : '_r'
  // Away from the striker, leaning toward the way the blow was travelling.
  v.subVectors(defender.step.position, attacker.step.position).setY(0).normalize()
  v.x += hit.normal.x
  v.z += hit.normal.z
  v.setY(0).setLength(give[zone] * (attacker.moves.current?.spec.power ?? 15) / 15 * (scale < 1 ? .3 : 1))
  if (defender.action && defender.action.kind !== 'strike') defender.action = null
  defender.hurt = { clip: clipOf(defender, `react_${zone}${side}`), time: 0, scale, x: v.x, z: v.z }
}

export function requestMove(actor: Actor, name: Move, side = 1) {
  if (!actor.air && !actor.crouch) actor.moves.request(name, side)
}

export function faceForward(actor: Actor, out: Vector3) {
  actor.rig.bones[index.left_toes].getWorldPosition(out)
  actor.rig.bones[index.left_foot].getWorldPosition(v)
  return out.sub(v).setY(0).normalize()
}

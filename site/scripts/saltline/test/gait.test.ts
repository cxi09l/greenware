/** Behaviour of the playable figures. Each test stands for something a player
 * complained about, and reads only what a player could see. */
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { Vector3 } from 'three'
import { placeActor, requestMove, strikeTouch } from '../../../src/saltline/world/actor.ts'
import { parseClips } from '../../../src/saltline/world/clips.ts'
import { heldKeys, type KeyInput } from '../../../src/saltline/world/input.ts'
import { moves, type Move } from '../../../src/saltline/world/moves.ts'
import { index, type Joint } from '../../../src/saltline/world/rig.ts'
import { at, drive, flat, knee, load, range, RATE, slide, snapshot, speed, weightForward, type Frame } from './measure.ts'
import { modelFile } from './skeleton.ts'

const press = (code: string, extra: Partial<KeyInput> = {}): KeyInput => ({
  code, key: code, repeat: false, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...extra,
})

test('a held key is forgotten whenever its release can be lost', () => {
  const input = heldKeys()
  const wish = { x: 0, z: 0 }
  const length = () => Math.hypot(input.wish(0, wish).x, wish.z)

  input.down(press('KeyW'))
  assert.equal(length(), 1)
  input.up(press('KeyW'))
  assert.equal(length(), 0)

  // Focus loss, the context menu and pointer lock changes all call clear.
  input.down(press('KeyW'))
  input.clear('window blur')
  assert.equal(length(), 0)

  input.down(press('KeyA'))
  assert.equal(input.down(press('AltLeft', { key: 'Alt', altKey: true })), false)
  assert.equal(length(), 0)

  // Still physically held: the next auto-repeat brings it back.
  assert.equal(input.down(press('KeyW', { repeat: true })), false)
  assert.equal(length(), 1)
  input.clear('reset')

  // A browser shortcut must not start the figure walking.
  input.down(press('KeyW', { ctrlKey: true }))
  assert.equal(length(), 0)

  // Shift released while the page was not listening.
  input.down(press('ShiftLeft', { key: 'Shift', shiftKey: true }))
  input.down(press('KeyW', { shiftKey: true }))
  assert.equal(input.running(), true)
  input.up(press('KeyW'))
  assert.equal(input.running(), false)
})

test('the move table lands its hit when the clips do', async () => {
  for (const name of ['redline', 'afterglow'] as const) {
    const data = await readFile(new URL(`../../../src/saltline/motion/${name}.json`, import.meta.url), 'utf8')
    const clips = parseClips(JSON.parse(data), name)
    for (const move of ['jab', 'cross', 'hook', 'uppercut', 'front_kick', 'roundhouse'] as const) {
      const spec = moves[move], clip = clips.get(move)!
      assert.ok(Math.abs(clip.hit![0] - spec.windup) < .025, `${move} starts its hit at ${clip.hit![0]}, table ${spec.windup}`)
      assert.ok(Math.abs(clip.hit![1] - spec.windup - spec.strike) < .025, `${move} ends its hit at ${clip.hit![1]}`)
      assert.ok(Math.abs(clip.seconds - spec.windup - spec.strike - spec.recover) < .025, `${move} length`)
    }
  }
})

/** Least a strike must turn the pelvis and ribcage, in degrees, the joint that
 * lands it, and the least speed that joint reaches in m/s. */
const strikes: [Move, number, number, Joint, number][] = [
  ['jab', 14, 22, 'left_hand', 6],
  ['cross', 55, 70, 'right_hand', 10],
  ['hook', 45, 70, 'left_hand', 6],
  ['uppercut', 45, 70, 'right_hand', 7],
  ['front_kick', 20, 15, 'left_toes', 10],
  ['roundhouse', 100, 70, 'right_toes', 18],
]

for (const name of ['redline', 'afterglow'] as const) {
  const skip = !existsSync(modelFile(name))

  test(`${name} puts the hips and body into each strike`, { skip }, async t => {
    for (const [move, hips, chest, limb, fast] of strikes) {
      const actor = await load(t, name)
      drive(actor, 90, () => ({ blocking: true }))
      const frames = drive(actor, 90, i => ({ move: i === 0 ? move : undefined }))
      assert.ok(range(frames.map(f => f.hips)) > hips, `${move}: pelvis turned ${range(frames.map(f => f.hips)).toFixed(0)}`)
      assert.ok(range(frames.map(f => f.chest)) > chest, `${move}: chest turned ${range(frames.map(f => f.chest)).toFixed(0)}`)
      const velocity = speed(frames, limb)
      const peak = velocity.indexOf(Math.max(...velocity))
      const spec = moves[move]
      assert.ok(velocity[peak] > fast, `${move}: peaked at ${velocity[peak].toFixed(1)} m/s`)
      // The limb accelerates into the hit; a jolt on the first frames is a pop.
      const peakTime = (peak + 1) / RATE
      assert.ok(peakTime > spec.windup * .5 && peakTime < spec.windup + spec.strike,
        `${move}: fastest at ${peakTime.toFixed(2)} s, contact at ${spec.windup} s`)
      // A punch is driven from the pelvis, so it turns no later than the ribcage.
      const quickest = (joint: 'hips' | 'chest') => {
        const rate = frames.slice(1, peak + 3).map((f, i) => Math.abs(f[joint] - frames[i][joint]))
        return rate.indexOf(Math.max(...rate))
      }
      if (limb.endsWith('hand')) assert.ok(quickest('hips') <= quickest('chest') + 1, `${move}: chest led the pelvis`)
      // Recovers to where it started without sliding away.
      assert.ok(frames.at(-1)!.position.distanceTo(frames[0].position) < .05, `${move}: drifted`)
    }
  })

  test(`${name} shifts weight onto the lead foot for a cross and pivots the rear foot`, { skip }, async t => {
    const actor = await load(t, name)
    drive(actor, 90, () => ({ blocking: true }))
    const frames = drive(actor, 40, i => ({ move: i === 0 ? 'cross' : undefined }))
    const weight = frames.map(weightForward)
    assert.ok(Math.max(...weight) - weight[0] > .2, `weight moved ${(Math.max(...weight) - weight[0]).toFixed(2)} of the stance`)
    const rear = frames.map(f => {
      const toe = at(f, 'right_toes').clone().sub(at(f, 'right_foot'))
      return Math.atan2(toe.x, toe.z) * 180 / Math.PI
    })
    assert.ok(range(rear) > 35, `rear foot pivoted ${range(rear).toFixed(0)} degrees`)
  })

  test(`${name} walks with bending knees, swinging arms and feet that hold`, { skip }, async t => {
    const actor = await load(t, name)
    const frames = drive(actor, 260, () => ({ z: 1 })).slice(90)
    for (const side of ['left', 'right'] as const) {
      const bend = frames.map(f => knee(f, side))
      assert.ok(Math.max(...bend) > 55 && Math.max(...bend) < 80, `${side} knee peaked at ${Math.max(...bend).toFixed(0)}`)
      assert.ok(Math.min(...bend) < 20, `${side} knee never straightened`)
      assert.ok(frames.every(f => at(f, `${side}_hand`).y < at(f, `${side}_upper_arm`).y - .3), `${side} arm held up in a guard`)
      const reach = frames.map(f => at(f, `${side}_hand`).z - at(f, 'chest').z)
      assert.ok(range(reach) > .2, `${side} arm swung ${range(reach).toFixed(2)} m`)
    }
    const held = slide(frames)
    assert.ok(held.share > .4, `feet were down only ${(held.share * 100).toFixed(0)}% of the time`)
    assert.ok(held.speed < .15, `planted feet slid at ${held.speed.toFixed(2)} m/s`)
  })

  test(`${name} runs: leaning, with flight, high knees and held feet`, { skip }, async t => {
    const actor = await load(t, name)
    const frames = drive(actor, 260, () => ({ z: 1, running: true })).slice(120)
    const floor = Math.min(...frames.map(f => at(f, 'left_toes').y))
    const flight = frames.filter(f => at(f, 'left_toes').y > floor + .05 && at(f, 'right_toes').y > floor + .05)
    assert.ok(flight.length / frames.length > .1, 'no flight phase')
    assert.ok(Math.max(...frames.map(f => knee(f, 'left'))) > 115, 'heel does not come up behind')
    assert.ok(frames.every(f => at(f, 'neck').z > at(f, 'hips').z), 'trunk is not leaning into the run')
    assert.ok(slide(frames).speed < .35, `planted feet slid at ${slide(frames).speed.toFixed(2)} m/s`)
    assert.ok((frames.at(-1)!.position.z - frames[0].position.z) / (frames.length / RATE) > 3.3, 'run is slow')
  })

  test(`${name} stops when the keys are released, from a walk or a run`, { skip }, async t => {
    // Released at different points of the stride, so either foot leads.
    for (const running of [false, true]) for (const released of [120, 135, 150, 165]) {
      const actor = await load(t, name)
      drive(actor, released, () => ({ z: 1, running }))
      const after = drive(actor, 240)
      const rest = after.at(-1)!.position
      assert.ok(after.slice(75).every(f => f.position.distanceTo(rest) < .002), 'still moving after release')
      const travelled = rest.distanceTo(after[0].position)
      assert.ok(travelled < (running ? .9 : .25), `slid ${travelled.toFixed(2)} m after release`)
      // Speed falls away smoothly, without a frame of standing still first.
      const first = after[1].position.distanceTo(after[0].position) * RATE
      assert.ok(first > (running ? 2 : .6), `halted dead on release (${first.toFixed(2)} m/s)`)
      // Once both feet are down to stay, the figure goes nowhere.
      const settled = after.map(f => f.planted).lastIndexOf(false) + 1
      const drift = after[settled].position.distanceTo(rest)
      assert.ok(drift < .003, `drifted ${(drift * 1000).toFixed(0)} mm on planted feet`)
    }
  })

  test(`${name} steps round to turn on the spot instead of dragging its feet`, { skip }, async t => {
    for (const wish of [{ x: 1 }, { z: -1 }]) {
      const actor = await load(t, name)
      drive(actor, 30)
      const frames = drive(actor, 40, () => wish)
      for (const toe of ['left_toes', 'right_toes'] as const) {
        assert.ok(range(frames.map(f => at(f, toe).y)) > .04, `${toe} never left the floor`)
      }
      assert.ok(slide(frames).speed < .15, `planted feet slid at ${slide(frames).speed.toFixed(2)} m/s`)
    }
  })

  test(`${name} crouches, flies and absorbs the landing`, { skip }, async t => {
    const actor = await load(t, name)
    drive(actor, 30)
    const frames = drive(actor, 100, i => ({ jump: i === 0 }))
    const hips = frames.map(f => at(f, 'hips').y)
    const takeoff = frames.findIndex(f => f.air > 0)
    assert.ok(takeoff >= 6, 'left the ground without anticipation')
    assert.ok(hips[0] - Math.min(...hips.slice(0, takeoff)) > .1, 'no crouch before takeoff')
    assert.ok(Math.max(...frames.map(f => f.air)) > .7, 'barely left the ground')
    const landing = frames.findIndex((f, i) => i > takeoff && f.air === 0)
    assert.ok(hips.at(-1)! - Math.min(...hips.slice(landing)) > .1, 'landing was not absorbed')
  })

  test(`${name} cannot walk through the other figure`, { skip }, async t => {
    const actor = await load(t, name)
    const other = await load(t, name === 'redline' ? 'afterglow' : 'redline')
    placeActor(other, 0, 0, 2, Math.PI, flat)
    const frames = drive(actor, 300, () => ({ z: 1, running: true, partner: other }))
    const nearest = Math.min(...frames.map(f => Math.hypot(f.position.x - other.step.position.x, f.position.z - other.step.position.z)))
    assert.ok(nearest > actor.nav.radius + other.nav.radius, `came within ${nearest.toFixed(2)} m`)
  })

  test(`${name} is knocked away from the blow, not toward it`, { skip }, async t => {
    const actor = await load(t, name)
    const other = await load(t, name === 'redline' ? 'afterglow' : 'redline')
    placeActor(other, 0, 0, .75, Math.PI, flat)
    drive(actor, 60, () => ({ blocking: true }))
    let struck: { capsule: number; from: Vector3; along: Vector3 } | null = null
    let pushed = 0
    const middle = (i: number) => other.capsules[i].start.clone().add(other.capsules[i].end).multiplyScalar(.5)
    for (let i = 0; i < 30; i++) {
      drive(actor, 1, () => ({ move: i === 0 ? 'jab' : undefined, partner: other }))
      drive(other, 1)
      const hit = strikeTouch(actor, other)
      if (hit) {
        const capsule = other.capsules.indexOf(hit.hit.capsule)
        struck = { capsule, from: middle(capsule), along: hit.hit.normal.clone() }
      }
      if (struck) pushed = Math.max(pushed, middle(struck.capsule).sub(struck.from).dot(struck.along))
    }
    assert.ok(struck, 'a jab at arm\'s length missed')
    assert.ok(pushed > .05, `the struck part gave ${pushed.toFixed(3)} m`)
  })

  const other = name === 'redline' ? 'afterglow' : 'redline'

  test(`${name} steps in or out to the range of a strike before it lands`, { skip }, async t => {
    for (const [move, from] of [['cross', .65], ['hook', .95], ['front_kick', .7]] as const) {
      const actor = await load(t, name), target = await load(t, other)
      placeActor(target, 0, 0, from, Math.PI, flat)
      let gap = 0
      for (let i = 0; i < 60 && !gap; i++) {
        drive(actor, 1, () => ({ move: i === 0 ? move : undefined, partner: target }))
        drive(target, 1)
        if (strikeTouch(actor, target)) gap = target.step.position.distanceTo(actor.step.position)
      }
      const range = actor.reach[move]!
      assert.ok(gap, `${move} from ${from} m missed`)
      assert.ok(Math.abs(gap - range) < .08, `${move} landed at ${gap.toFixed(2)} m, wants ${range.toFixed(2)} m`)
    }
  })

  test(`${name} reacts from the top down and gives ground when struck`, { skip }, async t => {
    const actor = await load(t, name), target = await load(t, other)
    placeActor(target, 0, 0, .75, Math.PI, flat)
    const before = snapshot(target)
    const frames: Frame[] = []
    for (let i = 0; i < 60; i++) {
      drive(actor, 1, () => ({ move: i === 0 ? 'jab' : undefined, partner: target }))
      frames.push(...drive(target, 1))
      if (strikeTouch(actor, target)) frames.length = 0
    }
    const drop = at(before, 'hips').y - Math.min(...frames.slice(0, 30).map(f => at(f, 'hips').y))
    assert.ok(drop < .06, `the hips dropped ${drop.toFixed(3)} m`)
    const head = Math.max(...frames.slice(0, 15).map(f => at(f, 'head').distanceTo(at(frames[0], 'head'))))
    assert.ok(head > .04, `the head only gave ${head.toFixed(3)} m`)
    const back = target.step.position.z - before.position.z
    assert.ok(back > .1, `stood its ground (${back.toFixed(2)} m)`)
  })

  test(`${name} takes head, body and leg blows differently`, { skip }, async t => {
    const actor = await load(t, name)
    const chosen: string[] = []
    for (const bone of ['head', 'chest', 'left_lower_leg'] as const) {
      const target = await load(t, other)
      placeActor(target, 0, 0, 3, Math.PI, flat)
      drive(target, 1)
      requestMove(actor, 'jab')
      drive(actor, 7)
      // Put the fist on the part, so the blow lands there whatever the range.
      const part = target.capsules[index[bone]], fist = actor.capsules[index.left_hand]
      fist.start.copy(part.start).lerp(part.end, .5)
      fist.end.copy(fist.start)
      assert.ok(strikeTouch(actor, target), `nothing landed on the ${bone}`)
      chosen.push(target.hurt!.clip.name)
      drive(actor, 60)
    }
    assert.match(chosen[0], /^react_head/)
    assert.match(chosen[1], /^react_body/)
    assert.equal(chosen[2], 'react_leg_l')
  })
}

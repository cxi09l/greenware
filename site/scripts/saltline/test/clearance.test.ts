import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import test from 'node:test'
import { armDepth } from '../../../src/saltline/world/clearance.ts'
import { drive, flat, load, type Input } from './measure.ts'
import { modelFile } from './skeleton.ts'
import { placeActor, strikeTouch } from '../../../src/saltline/world/actor.ts'
import { index, sides } from '../../../src/saltline/world/rig.ts'
import type { Move } from '../../../src/saltline/world/moves.ts'

for (const name of ['redline', 'afterglow'] as const) {
  const skip = !existsSync(modelFile(name))
  test(`${name} keeps both arms out of the chest and head`, { skip }, async t => {
    const actor = await load(t, name), other = await load(t, name === 'redline' ? 'afterglow' : 'redline')
    const deepest: Record<string, number> = {}
    const run = (label: string, frames: number, input: (f: number) => Input) => {
      placeActor(actor, 0, 0, 0, 0, flat)
      let worst = -1
      for (let i = 0; i < frames; i++) {
        drive(actor, 1, () => input(i))
        for (const side of sides) worst = Math.max(worst, armDepth(actor.clearance, actor.rig, side))
      }
      deepest[label] = Math.round(worst * 1000)
    }
    run('idle', 120, () => ({}))
    run('walk', 120, () => ({ z: 1 }))
    run('run', 120, () => ({ z: 1, running: true }))
    run('block', 120, () => ({ blocking: true }))
    run('block and step', 180, i => ({ blocking: true, x: i < 90 ? 1 : -1 }))
    for (const move of ['jab', 'cross', 'hook', 'uppercut', 'front_kick', 'roundhouse', 'slip'] as const)
      run(move, 80, i => ({ move: i === 4 ? move : undefined }))
    // Struck by the other figure, with the hands up and with them down.
    for (const blocking of [false, true]) for (const move of ['jab', 'cross', 'hook', 'roundhouse'] as const) {
      placeActor(actor, 0, 0, 0, 0, flat)
      placeActor(other, 0, 0, .8, Math.PI, flat)
      let worst = -1, landed = false
      for (let i = 0; i < 90; i++) {
        drive(other, 1, () => ({ move: i === 4 ? move : undefined, partner: actor }))
        drive(actor, 1, () => ({ blocking, partner: other }))
        landed ||= !!strikeTouch(other, actor)
        for (const side of sides) worst = Math.max(worst, armDepth(actor.clearance, actor.rig, side))
      }
      assert.ok(landed, `${move} missed`)
      deepest[`${blocking ? 'blocks' : 'takes'} ${move}`] = Math.round(worst * 1000)
    }
    t.diagnostic(`deepest, mm: ${JSON.stringify(deepest)}`)
    const over = Object.entries(deepest).filter(([, mm]) => mm > 10)
    assert.deepEqual(over, [], 'an arm goes more than 10 mm into the figure')
  })
  // The clearance step is a safety net. A pose that leans on it can throw the elbow from one side to the other.
  test(`${name} strikes are keyed clear of the jacket`, { skip }, async t => {
    const actor = await load(t, name), shells = actor.clearance.shells
    const arms = ['left_lower_arm', 'left_hand', 'right_lower_arm', 'right_hand'] as const
    const trace = (move: Move, clear: boolean) => {
      actor.clearance.shells = clear ? shells : []
      placeActor(actor, 0, 0, 0, 0, flat)
      return Array.from({ length: 110 }, (_, i) => {
        drive(actor, 1, () => ({ move: i === 4 ? move : undefined }))
        const back = actor.rig.turn[index.chest].clone().invert(), chest = actor.rig.place[index.chest]
        return arms.map(j => actor.rig.place[index[j]].clone().sub(chest).applyQuaternion(back))
      })
    }
    const moved: Record<string, number> = {}, behind: Record<string, number> = {}
    for (const move of ['jab', 'cross', 'hook', 'uppercut', 'front_kick', 'roundhouse', 'slip'] as const) {
      const keyed = trace(move, false), shown = trace(move, true)
      moved[move] = Math.round(1000 * Math.max(...keyed.flatMap((f, i) => f.map((p, k) => p.distanceTo(shown[i][k])))))
      if (move === 'front_kick' || move === 'roundhouse')
        behind[move] = Math.round(1000 * Math.min(...shown.flatMap(f => f.map(p => p.z))))
    }
    t.diagnostic(`moved, mm: ${JSON.stringify(moved)}; furthest back in a kick, mm: ${JSON.stringify(behind)}`)
    assert.deepEqual(Object.entries(moved).filter(([, mm]) => mm > 15), [], 'an arm is keyed through the jacket')
    assert.deepEqual(Object.entries(behind).filter(([, mm]) => mm < 0), [], 'an arm swings behind the chest in a kick')
  })
}

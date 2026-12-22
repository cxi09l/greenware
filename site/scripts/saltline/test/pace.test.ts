import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Pace, SCALES } from '../../../src/saltline/pace.ts'

/** Run a machine whose frame takes `fixed` ms plus `pixels` ms at full size, on a screen of one frame per `tick` ms. */
function play(fixed: number, pixels: number, seconds: number, tick = 1000 / 60) {
  const pace = new Pace(), scales = [pace.scale]
  for (let t = 0; t < seconds * 1000;) {
    const frame = Math.max(tick, fixed + pixels * pace.scale ** 2)
    t += frame
    const scale = pace.next(frame)
    if (scale !== null) scales.push(scale)
  }
  return { scales, last: pace.scale }
}

test('a fast machine is left at full size', () => {
  assert.deepEqual(play(2, 3, 60).scales, [1])
  assert.deepEqual(play(2, 3, 60, 1000 / 120).scales, [1])
})

test('a slow graphics chip gets the largest picture that keeps pace', () => {
  assert.equal(play(6, 13, 15).last, .85)
})

test('quick frames between late ones do not hide them', () => {
  // A 120 Hz screen shows an uneven game as a mix of one, two and three ticks.
  const pace = new Pace()
  const scales: number[] = []
  for (let i = 0; i < 400; i++) {
    const scale = pace.next(pace.scale < 1 ? 16.7 : i % 4 === 0 ? 25 : i % 4 === 1 ? 8.3 : 16.7)
    if (scale !== null) scales.push(scale)
  }
  assert.deepEqual(scales, [.85])
})

test('a slow processor keeps its sharp picture', () => {
  assert.deepEqual(play(25, 0, 60).scales, [1, SCALES[1], 1])
})

test('trying a larger picture gets rarer when it keeps failing', () => {
  const { scales } = play(6, 13, 600)
  assert.ok(scales.length < 14, `${scales.length} changes in ten minutes`)
})

test('a stall or a hidden tab changes nothing', () => {
  const pace = new Pace()
  for (let i = 0; i < 500; i++) assert.equal(pace.next(i % 3 ? 16 : 900), null)
})

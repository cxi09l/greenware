import assert from 'node:assert/strict'
import test from 'node:test'
import { PerspectiveCamera, Vector3 } from 'three'
import { inspectionFlight } from '../src/inspect.ts'

function rig() {
  const canvas = new EventTarget()
  const document = Object.assign(new EventTarget(), { defaultView: new EventTarget(), activeElement: canvas })
  canvas.ownerDocument = document
  const camera = new PerspectiveCamera()
  const target = new Vector3(3, 4, 0)
  camera.lookAt(target)
  const life = new AbortController()
  const fly = inspectionFlight(canvas, camera, target, life.signal)
  const key = (code, type = 'keydown', extra = {}) =>
    canvas.dispatchEvent(Object.assign(new Event(type, { cancelable: true }), { code, ...extra }))
  fly.active(true)
  return { canvas, document, camera, target, life, fly, key }
}

test('gallery forward follows the pitched lens and carries the orbit centre', () => {
  const { camera, target, fly, key } = rig()
  const original = target.clone()
  assert.equal(key('KeyW'), false)
  fly.update(.05)
  assert.ok(camera.position.distanceTo(new Vector3(.12, .16, 0)) < 1e-8)
  key('KeyD')
  key('ShiftRight')
  const before = camera.position.clone()
  fly.update(.05)
  assert.ok(Math.abs(camera.position.distanceTo(before) - .8) < 1e-8)
  assert.ok(target.clone().sub(camera.position).distanceTo(original) < 1e-8)
})

test('E and Q travel along world up and down while WASD remains camera-relative', () => {
  const { camera, fly, key } = rig()
  key('KeyE')
  fly.update(.05)
  assert.deepEqual(camera.position.toArray(), [0, .2, 0])
  key('KeyE', 'keyup')
  key('KeyQ')
  fly.update(.05)
  assert.deepEqual(camera.position.toArray(), [0, 0, 0])
  key('KeyQ', 'keyup')
  key('KeyA')
  fly.update(.05)
  assert.ok(camera.position.distanceTo(new Vector3(0, 0, -.2)) < 1e-8)
})

test('gallery clears held keys on blur, mode changes, pause and teardown', () => {
  const { canvas, document, camera, life, fly, key } = rig()
  for (const [owner, event] of [[canvas, 'blur'], [document.defaultView, 'blur'],
    [document.defaultView, 'pagehide'], [document, 'visibilitychange']]) {
    key('KeyW')
    owner.dispatchEvent(new Event(event))
    fly.update(.05)
  }
  document.activeElement = null
  assert.equal(key('KeyW'), true)
  document.activeElement = canvas
  assert.equal(key('KeyW', 'keydown', { ctrlKey: true }), true)
  fly.update(.05)
  key('KeyD')
  fly.active(false)
  assert.equal(key('KeyQ'), true)
  fly.active(true)
  key('KeyD', 'keydown', { repeat: true })
  fly.update(.05)
  key('KeyS')
  life.abort()
  fly.update(.05)
  assert.equal(camera.position.length(), 0)
})

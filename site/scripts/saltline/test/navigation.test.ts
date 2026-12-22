import assert from 'node:assert/strict'
import { test } from 'node:test'
import { BoxGeometry, Group, Mesh, MeshBasicMaterial, Vector3 } from 'three'
import { meshNavigation, surface } from '../../../src/saltline/world/navigation.ts'

test('navigation columns find separate support levels and blocking walls', () => {
  const map = new Group()
  const material = new MeshBasicMaterial()
  const ground = new Mesh(new BoxGeometry(8, .25, 8), material)
  ground.position.y = -.125
  const step = new Mesh(new BoxGeometry(1, .4, 1), material)
  step.position.set(-1.7, .2, .7)
  map.add(ground, step)
  map.updateMatrixWorld(true)
  const nav = meshNavigation([map])
  const probe = surface()

  assert.equal(nav.ground(-1.7, .7, .8, probe), true)
  assert.ok(Math.abs(probe.height - .4) < 1e-7)
  assert.deepEqual(probe.normal.toArray(), [0, 1, 0])
  assert.equal(nav.ground(-1.7, .7, .35, probe), true)
  assert.ok(Math.abs(probe.height) < 1e-7)
  assert.equal(nav.solid(-1.7, .7, .2, .5), true)
  assert.equal(nav.solid(-1.7, .7, .5, 1), false)
  assert.equal(nav.ground(6, 0, 1, probe), false)
  assert.ok(Math.abs(nav.cast(new Vector3(-3, .2, .7), new Vector3(1, 0, 0), 4) - .8) < 1e-7)
})

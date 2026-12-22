/** The staged town must keep its distance levels: without them it looks the same and costs far more. */
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { test } from 'node:test'
import { Mesh, PerspectiveCamera } from 'three'
import { district, levels } from '../../../src/saltline/world/assembled/index.ts'
import { untextured } from './measure.ts'
import { modelFile } from './skeleton.ts'

// The sky and materials paint small canvases. Nothing here looks at them.
const ink: object = new Proxy(() => ink, { get: (_, key) => key === Symbol.toPrimitive ? () => 0 : ink })
Object.assign(globalThis, { document: { createElement: () => ({ width: 1, height: 1, getContext: () => ink }) } })

const path = modelFile('saltline')
test('the town draws fewer pieces from afar', { skip: !existsSync(path) }, async () => {
  const table = JSON.parse(readFileSync(new URL('../../../src/data/saltline.detail.json', import.meta.url), 'utf8'))
  assert(path.href.endsWith('/' + table.file), 'The distance table belongs to another build')
  const town = await district(untextured(Uint8Array.from(readFileSync(path))).buffer)
  const camera = new PerspectiveCamera(), drawn = () => Object.values(levels.counts()).reduce((n, count) => n + count, 0) / 3
  const at = (level: number) => { levels.force = level; town.update(0, camera); return drawn() }
  const [far, , near, full] = [0, 1, 2, 3].map(at)
  levels.force = -1
  assert(far < full * .75, `${far} of ${full} triangles from afar`)
  assert(near <= full)
  // From the start of play, most of the street is far enough away to be simplified.
  camera.position.set(1.95, 2, 6)
  town.update(0, camera)
  assert(drawn() < full * .9, `${drawn()} of ${full} at the start`)
  assert(town.group.children.some(o => o instanceof Mesh))
})

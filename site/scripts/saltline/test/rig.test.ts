import {modelFile} from './skeleton.ts'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { joints, rig } from '../../../src/saltline/world/rig.ts'
import { skeleton } from './skeleton.ts'

const names = ['redline', 'afterglow'] as const

function glbPath(name: typeof names[number]) {
  return fileURLToPath(modelFile(name))
}

for (const name of names) {
  const path = glbPath(name)
  test(`rig loads ${name} joint names from the built GLB`, { skip: !existsSync(path) }, () => {
    const root = skeleton(name)
    const body = rig(root)
    assert.deepEqual(body.bones.map(bone => bone.name), [...joints])
    for (const joint of joints) assert.equal(root.getObjectByName(joint)?.name, joint)
  })
}

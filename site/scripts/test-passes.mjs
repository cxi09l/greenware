import assert from 'node:assert/strict'
import test from 'node:test'
import {
  Bone, BoxGeometry, Color, DirectionalLight, Group, MeshStandardMaterial, PerspectiveCamera, Skeleton, SkinnedMesh,
  Uint8BufferAttribute, Uint16BufferAttribute, Vector3,
} from 'three'
import { characterPasses, PASS_LAYERS } from '../src/character-passes.ts'

// A neutral two-joint test figure: a hip, a spine and an arm, in three separately bound pieces.
function figure() {
  const root = new Group()
  const hip = new Bone(), spine = new Bone(), arm = new Bone()
  hip.position.set(0, 1, 0)
  spine.position.set(0, .4, 0)
  arm.position.set(.3, .2, 0)
  hip.add(spine)
  spine.add(arm)
  root.add(hip)
  root.updateMatrixWorld(true)

  function piece(size, at, bones, joints, colour, extra = {}) {
    const geometry = new BoxGeometry(...size, 2, 3, 2)
    const n = geometry.attributes.position.count
    // Quantized, normalized shares as an optimized delivery stores them.
    const index = new Uint8Array(4 * n), share = new Uint16Array(4 * n)
    for (let i = 0; i < n; i++) {
      const y = geometry.attributes.position.getY(i) / size[1] + .5
      index[4 * i] = joints[0]
      index[4 * i + 1] = joints[1]
      const s = Math.round(65535 * y)
      share[4 * i] = 65535 - s
      share[4 * i + 1] = s
    }
    geometry.setAttribute('skinIndex', new Uint8BufferAttribute(index, 4))
    geometry.setAttribute('skinWeight', new Uint16BufferAttribute(share, 4, true))
    const mesh = new SkinnedMesh(geometry, new MeshStandardMaterial({ color: colour, roughness: .7, metalness: .1, ...extra }))
    mesh.position.set(...at)
    mesh.scale.setScalar(1.25)
    root.add(mesh)
    mesh.updateMatrixWorld(true)
    // Each piece owns a skeleton listing the shared bones in its own order, as separate glTF primitives do.
    const inverses = bones.map(b => b.matrixWorld.clone().invert())
    mesh.bind(new Skeleton(bones, inverses), mesh.matrixWorld)
    mesh.castShadow = mesh.receiveShadow = true
    return mesh
  }
  const torso = piece([.4, .6, .25], [0, 1.2, 0], [hip, spine], [0, 1], 0xb84a2a)
  const sleeve = piece([.12, .4, .12], [.35, 1.4, .02], [arm, spine, hip], [1, 0], 0x2a6ab8)
  const cape = piece([.5, .7, .02], [0, 1.2, -.2], [spine, hip], [1, 0], 0x40a050, { alphaTest: .5 })
  return { root, hip, spine, arm, torso, sleeve, cape }
}

function pose({ hip, spine, arm }) {
  hip.rotation.set(.1, .6, 0)
  spine.rotation.set(.4, 0, .2)
  arm.rotation.set(0, .3, 1.1)
}

function worldVertices(mesh) {
  mesh.updateMatrixWorld(true)
  mesh.skeleton.update()
  const out = [], v = new Vector3()
  for (let i = 0; i < mesh.geometry.attributes.position.count; i++) {
    out.push(mesh.getVertexPosition(i, v).applyMatrix4(mesh.matrixWorld).clone())
  }
  return out
}

test('both stand-ins follow the posed pieces vertex for vertex', () => {
  const f = figure()
  const passes = characterPasses(f.root)
  assert.deepEqual(passes.merged, [f.torso, f.sleeve])
  assert.deepEqual(passes.separate, [f.cape])
  pose(f)
  f.root.updateMatrixWorld(true)
  const expected = [...worldVertices(f.torso), ...worldVertices(f.sleeve)]
  for (const stand of [passes.shadow, passes.reflection]) {
    const got = worldVertices(stand)
    assert.equal(got.length, expected.length)
    const worst = Math.max(...got.map((v, i) => v.distanceTo(expected[i])))
    assert.ok(worst < 1e-5, `${stand.name} drifts ${worst} m`)
  }
})

test('each stand-in is one draw on its own layer', () => {
  const f = figure()
  const { shadow, reflection } = characterPasses(f.root)
  for (const stand of [shadow, reflection]) {
    assert.equal(Array.isArray(stand.material), false)
    assert.ok(stand.geometry.groups.length <= 1)
    assert.equal(stand.frustumCulled, false)
  }
  assert.equal(shadow.layers.mask, 1 << PASS_LAYERS.shadow)
  assert.equal(reflection.layers.mask, 1 << PASS_LAYERS.reflection)
  assert.equal(shadow.castShadow, true)
  assert.equal(shadow.material.colorWrite, false)
  assert.equal(reflection.castShadow, false)
  assert.equal(reflection.material.vertexColors, true)
  // Both stand-ins share one skeleton, so the bone matrices upload once per frame.
  assert.equal(shadow.skeleton, reflection.skeleton)
  assert.equal(shadow.skeleton.bones.length, 3)
})

test('the main view, the light and a reflection each see only their own version', () => {
  const f = figure()
  const passes = characterPasses(f.root)
  const camera = new PerspectiveCamera(), observer = new PerspectiveCamera(), light = new DirectionalLight()
  passes.camera(camera)
  passes.light(light)
  passes.reflect(observer, camera)
  const sees = (eye, mesh) => mesh.layers.test(eye.layers)
  assert.ok(sees(camera, f.torso) && sees(camera, f.cape))
  assert.ok(!sees(camera, passes.shadow) && !sees(camera, passes.reflection))
  assert.ok(sees(light.shadow.camera, passes.shadow))
  assert.ok(!f.torso.castShadow && !f.sleeve.castShadow)
  // A cut-out keeps its own shadow and draws in every view as before.
  assert.ok(f.cape.castShadow && sees(light.shadow.camera, f.cape) && sees(observer, f.cape))
  assert.ok(sees(observer, passes.reflection))
  assert.ok(!sees(observer, f.torso) && !sees(observer, passes.shadow))
})

test('reflection colours come from each piece, and dispose restores the pieces', () => {
  const f = figure()
  const passes = characterPasses(f.root)
  const colours = passes.reflection.geometry.attributes.color
  const first = new Color().fromBufferAttribute(colours, 0)
  const last = new Color().fromBufferAttribute(colours, colours.count - 1)
  const close = (a, b) => Math.max(Math.abs(a.r - b.r), Math.abs(a.g - b.g), Math.abs(a.b - b.b)) < 1e-6
  assert.ok(close(first, f.torso.material.color))
  assert.ok(close(last, f.sleeve.material.color))
  passes.dispose()
  assert.equal(f.torso.layers.mask, 1)
  assert.ok(f.torso.castShadow && f.sleeve.castShadow)
  assert.equal(passes.shadow.parent, null)
  assert.equal(passes.reflection.parent, null)
})

test('a piece whose shared bone disagrees on its rest pose stays separate', () => {
  const f = figure()
  // Rebind the sleeve with a different inverse for the shared spine bone.
  const bones = f.sleeve.skeleton.bones
  const inverses = f.sleeve.skeleton.boneInverses.map(m => m.clone())
  inverses[1].makeTranslation(0, -9, 0)
  f.sleeve.bind(new Skeleton(bones, inverses), f.sleeve.matrixWorld)
  const passes = characterPasses(f.root)
  assert.deepEqual(passes.merged, [f.torso])
  assert.ok(passes.separate.includes(f.sleeve))
})

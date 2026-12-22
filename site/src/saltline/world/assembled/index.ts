// Saltline, played from the scene Greenware builds. `district()` returns the
// shape main.ts expects: { group, navigation, spawn, update(seconds, camera) }.
//
// Assets come from examples/saltline/*.gw.py through saltline.scene.gw.py and
// pack.py, staged by scripts/stage-saltline.mjs; the sky, the water and the far ridges are drawn here.
import { Box3, Group, Mesh, PerspectiveCamera, Vector3, type MeshStandardMaterial, type Object3D, type Texture } from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import table from '../../../data/saltline.detail.json' with { type: 'json' }
import { meshNavigation } from '../navigation.ts'
import { batch, type Bob } from './batch.ts'
import { clock, materials, rock } from './materials.ts'
import { ridges } from './ridges.ts'
import { sky } from './sky.ts'
import { water, type Shadow } from './water.ts'

/** Each boat rocks a little about its own middle; the big ship barely moves. */
function bobbing(placements: Object3D[]) {
  const boats = new Map<string, Bob>()
  placements.filter(o => o.name.startsWith('vessel_')).forEach((o, i) => {
    const big = new Box3().setFromObject(o).getSize(new Vector3()).length() > 30
    boats.set(o.name, [o.position.x, o.position.z, (i * 2.4) % (Math.PI * 2), big ? .025 : .07])
  })
  return boats
}

/** Dark broken water under each hull. Quay walls get none: a flat patch there reads as a hard band. */
function reflections(placements: Object3D[]) {
  const found: Shadow[] = []
  const box = new Box3(), size = new Vector3(), centre = new Vector3()
  for (const placement of placements) {
    if (!placement.name.startsWith('vessel_')) continue
    // Measure the hull in the boat's own frame, then turn it back.
    const turned = placement.quaternion.clone(), at = placement.position.clone()
    placement.quaternion.identity()
    placement.position.set(0, 0, 0)
    placement.updateMatrixWorld(true)
    box.setFromObject(placement)
    box.getSize(size)
    box.getCenter(centre).applyQuaternion(turned).add(at)
    placement.quaternion.copy(turned)
    placement.position.copy(at)
    placement.updateMatrixWorld(true)
    const forward = new Vector3(1, 0, 0).applyQuaternion(turned)
    found.push({ x: centre.x, z: centre.z + size.z * .55, length: size.x * 1.14, width: size.z * 2.8, yaw: Math.atan2(-forward.z, forward.x) })
  }
  return found
}

/** Camera distances beyond which ever wider pieces stop being drawn (metres; distance.py has the widths). */
const DROP = [28, 85, 170]

/** What the distance levels are doing. `version` goes up whenever any batch changes what it draws, so a
 * cached shadow map knows to redraw. `force` pins every batch to one level (3 is full detail) for tests. */
export const levels = { force: -1, version: 0, counts: () => ({} as Record<string, number>) }

/** `model` is the packed scene. Its colours are stored as square roots. */
export async function district(model: ArrayBuffer) {
  const gltf = await new GLTFLoader().parseAsync(model, '')
  gltf.scene.updateMatrixWorld(true)
  // How much of each part to draw from afar.
  gltf.scene.traverse(o => {
    if (!(o instanceof Mesh)) return
    const from = gltf.parser.associations.get(o) as { meshes: number, primitives: number }
    o.geometry.userData.detail = table.detail[from.meshes][from.primitives]
  })
  const placements = [...gltf.scene.children]

  // One copy of each cut-out sheet, taken from whichever asset used it first.
  const maps: Record<string, Texture> = {}
  gltf.scene.traverse(o => {
    if (!(o instanceof Mesh)) return
    const material = o.material as MeshStandardMaterial
    if (material.map) maps[material.name] ??= material.map
  })

  const boats = bobbing(placements)
  const shared = materials(maps as Parameters<typeof materials>[0])
  // Rocking is added in the vertex shader, so all the boats stay in one draw.
  const afloat = (kind: 'solid' | 'double') => {
    const material = shared[kind].clone() as import('three/webgpu').MeshStandardNodeMaterial
    material.positionNode = rock()
    return material
  }
  const { batches, ground } = batch(placements, shared, key => boats.get(key), true)
  const moored = { solid: afloat('solid'), double: afloat('double') }

  const group = new Group()
  group.name = 'Saltline'
  for (const { mesh, kind, moving } of batches) {
    if (moving && (kind === 'solid' || kind === 'double')) mesh.material = moored[kind]
    // For shadow caching: `dynamic` marks what moves on screen; `staticShadow`
    // marks movers whose shadow is drawn at rest (the swaying sprays).
    const swaying = kind === 'needles' || kind === 'vines' || kind === 'bloom'
    if (moving || swaying) mesh.userData.dynamic = true
    if (swaying && !moving) mesh.userData.staticShadow = true
    group.add(mesh)
  }
  // With ?profile, say what each draw holds: triangles and bytes of vertex data.
  if (globalThis.location?.search.includes('profile')) console.info('district batches ' + JSON.stringify(batches.map(({ mesh }) => {
    const { attributes, index } = mesh.geometry
    const bytes = Object.values(attributes).reduce((n, a) => n + (a as import('three').BufferAttribute).array.byteLength, index!.array.byteLength)
    const box = mesh.geometry.boundingBox!
    return [mesh.name, index!.count / 3, bytes, (mesh.userData.reach as number[]).map(n => n / 3), box.min.toArray(), box.max.toArray()]
  })))
  const shadows = reflections(placements)
  // From afar only the wider pieces of a stretch are drawn: the thin ones are under a pixel there.
  const stretches = batches.map(({ mesh }) => ({ mesh, box: mesh.geometry.boundingBox!, reach: mesh.userData.reach as number[] }))
  levels.counts = () => Object.fromEntries(stretches.map(({ mesh }) => [mesh.name, mesh.geometry.drawRange.count]))
  for (const o of [...water(clock, shadows), ...ridges()]) {
    o.matrixAutoUpdate = false
    o.updateMatrix()
    group.add(o)
  }
  const dome = sky(clock)
  dome.userData.dynamic = true
  group.add(dome)

  // The parsed scene is no longer needed; its geometry lives in the batches now.
  gltf.scene.traverse(o => {
    if (o instanceof Mesh) o.geometry.dispose()
  })

  return {
    group,
    navigation: meshNavigation(ground),
    spawn: [new Vector3(1.95, -.145, 1.23), new Vector3(3.03, -.145, .82)],
    update(seconds: number, camera: PerspectiveCamera) {
      clock.value = seconds
      dome.position.copy(camera.position)
      for (const { mesh, box, reach } of stretches) {
        const away = box.distanceToPoint(camera.position)
        const count = reach[levels.force < 0 ? DROP.filter(limit => away < limit).length : levels.force]
        if (mesh.geometry.drawRange.count === count) continue
        mesh.geometry.setDrawRange(0, count)
        levels.version++
      }
    },
  }
}

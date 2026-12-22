import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { Bone, Group, Object3D } from 'three'

/** The staged character that the page loads. A checkout without the staged models has none. */
export function modelFile(name: string) {
  const { file } = JSON.parse(readFileSync(new URL(`../../../src/data/${name}.model.json`, import.meta.url), 'utf8'))
  return new URL(`../../../public/models/${file}`, import.meta.url)
}

/** Build the bone hierarchy of a character GLB without a loader, so tests
 * can pose the real skeleton in Node. Meshes are not needed. */
export function skeleton(name: 'redline' | 'afterglow') {
  const path = fileURLToPath(modelFile(name))
  const data = readFileSync(path)
  const length = data.readUInt32LE(12)
  const json = JSON.parse(data.subarray(20, 20 + length).toString('utf8')) as {
    nodes: { name?: string; translation?: number[]; rotation?: number[]; children?: number[] }[]
    scenes: { nodes: number[] }[]
  }
  const make = (i: number): Object3D => {
    const node = json.nodes[i]
    const object = node.children?.length || i > 0 ? new Bone() : new Group()
    object.name = node.name ?? ''
    if (node.translation) object.position.fromArray(node.translation)
    if (node.rotation) object.quaternion.fromArray(node.rotation)
    for (const c of node.children ?? []) object.add(make(c))
    return object
  }
  const root = new Group()
  for (const n of json.scenes[0].nodes) root.add(make(n))
  root.updateMatrixWorld(true)
  return root
}

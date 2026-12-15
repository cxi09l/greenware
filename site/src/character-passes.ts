import {
  AttachedBindMode, BufferGeometry, Color, Float32BufferAttribute, Matrix3, Matrix4, MeshBasicMaterial,
  MeshStandardMaterial, Skeleton, SkinnedMesh, SRGBColorSpace, Uint16BufferAttribute, Uint32BufferAttribute,
  Vector3,
} from 'three'
import type { Bone, Camera, Light, Material, Object3D, Texture } from 'three'

/** Render layers for a character's extra passes. Layer 0 stays the scene's default. */
export const PASS_LAYERS = { detail: 4, shadow: 5, reflection: 6 } as const

export type PassOptions = {
  /** Linear colour standing in for a material in the reflection. Defaults to its colour times its map's mean. */
  colour?: (material: Material) => Color
}

export type CharacterPasses = {
  /** One depth-only draw in the shadow map. */
  shadow: SkinnedMesh
  /** One flat-coloured draw in a second colour view, such as a wet floor. */
  reflection: SkinnedMesh
  /** Pieces folded into both stand-ins. They now draw only in the main view. */
  merged: SkinnedMesh[]
  /** Pieces kept as they were: cut-outs, blending, morphs, detached binds or a conflicting rest pose. */
  separate: SkinnedMesh[]
  /** The main camera sees the full pieces and neither stand-in. */
  camera(camera: Camera): void
  /** A shadow-casting light sees the shadow stand-in and the scene's default layer. */
  light(light: Light): void
  /** A reflection camera sees what the main camera sees, with the reflection stand-in in place of the pieces. */
  reflect(observer: Camera, camera: Camera): void
  /** Put the pieces back as they were and free both stand-ins. */
  dispose(): void
}

const EPSILON = 1e-6

function plain(mesh: SkinnedMesh): Material | null {
  const material = mesh.material
  if (Array.isArray(material)) return null
  if (material.transparent || material.alphaTest > 0) return null
  if (mesh.morphTargetInfluences?.length || mesh.bindMode !== AttachedBindMode) return null
  const g = mesh.geometry
  if (!g.attributes.position || !g.attributes.skinIndex || !g.attributes.skinWeight) return null
  return material
}

/** The mean of a texture's pixels, where the page can read them. */
function meanTexel(map: Texture | null | undefined): Color | null {
  const image = map?.image as CanvasImageSource & { width?: number, height?: number } | undefined
  if (!image || typeof OffscreenCanvas === 'undefined' || !image.width || !image.height) return null
  try {
    const canvas = new OffscreenCanvas(4, 4)
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (!context) return null
    context.drawImage(image, 0, 0, 4, 4)
    const data = context.getImageData(0, 0, 4, 4).data
    let r = 0, g = 0, b = 0
    for (let i = 0; i < data.length; i += 4) { r += data[i]; g += data[i + 1]; b += data[i + 2] }
    const n = 255 * data.length / 4
    const colour = new Color()
    return map!.colorSpace === SRGBColorSpace ? colour.setRGB(r / n, g / n, b / n, SRGBColorSpace) : colour.setRGB(r / n, g / n, b / n)
  } catch {
    return null
  }
}

function defaultColour(material: Material): Color {
  const m = material as Material & { color?: Color, map?: Texture | null }
  const colour = m.color ? m.color.clone() : new Color(1, 1, 1)
  const mean = meanTexel(m.map)
  return mean ? colour.multiply(mean) : colour
}

/** Merge a skinned character into two stand-ins that follow the same bones: one for the shadow map and one
 * for a reflection. Each is a single draw. Positions and normals are baked through each piece's bind matrix
 * and bone slots are remapped to one skeleton, so a posed stand-in matches the posed pieces. */
export function characterPasses(root: Object3D, options: PassOptions = {}): CharacterPasses {
  root.updateMatrixWorld(true)
  const pieces: SkinnedMesh[] = []
  root.traverse(node => { if ((node as SkinnedMesh).isSkinnedMesh) pieces.push(node as SkinnedMesh) })
  const bones: Bone[] = [], inverses: Matrix4[] = [], slot = new Map<Bone, number>()
  const merged: SkinnedMesh[] = [], separate: SkinnedMesh[] = []
  const materials = new Map<SkinnedMesh, Material>()
  for (const mesh of pieces) {
    const material = plain(mesh)
    const { bones: own, boneInverses } = mesh.skeleton
    const agrees = own.every((bone, i) => {
      const at = slot.get(bone)
      return at === undefined || inverses[at].elements.every((v, k) => Math.abs(v - boneInverses[i].elements[k]) < EPSILON)
    })
    if (!material || !agrees) { separate.push(mesh); continue }
    own.forEach((bone, i) => {
      if (slot.has(bone)) return
      slot.set(bone, bones.length)
      bones.push(bone)
      inverses.push(boneInverses[i].clone())
    })
    merged.push(mesh)
    materials.set(mesh, material)
  }

  let vertices = 0, corners = 0
  for (const mesh of merged) {
    const g = mesh.geometry
    vertices += g.attributes.position.count
    corners += g.index ? g.index.count : g.attributes.position.count
  }
  const position = new Float32Array(3 * vertices), normal = new Float32Array(3 * vertices)
  const colour = new Float32Array(3 * vertices), joint = new Uint16Array(4 * vertices)
  const weight = new Float32Array(4 * vertices)
  const index = vertices > 65535 ? new Uint32Array(corners) : new Uint16Array(corners)
  const p = new Vector3(), normalMatrix = new Matrix3()
  let base = 0, at = 0
  let roughness = 0, metalness = 0
  for (const mesh of merged) {
    const g = mesh.geometry, count = g.attributes.position.count
    const { position: pos, normal: nor, skinIndex, skinWeight } = g.attributes
    const material = materials.get(mesh)!
    const tint = (options.colour ?? defaultColour)(material)
    const standard = material as Material & { roughness?: number, metalness?: number }
    roughness += (standard.roughness ?? 1) * count
    metalness += (standard.metalness ?? 0) * count
    normalMatrix.getNormalMatrix(mesh.bindMatrix)
    const remap = mesh.skeleton.bones.map(bone => slot.get(bone)!)
    for (let i = 0; i < count; i++) {
      const v = base + i
      p.fromBufferAttribute(pos, i).applyMatrix4(mesh.bindMatrix)
      p.toArray(position, 3 * v)
      if (nor) p.fromBufferAttribute(nor, i).applyMatrix3(normalMatrix).normalize().toArray(normal, 3 * v)
      tint.toArray(colour, 3 * v)
      for (let k = 0; k < 4; k++) {
        const share = skinWeight.getComponent(i, k)
        weight[4 * v + k] = share
        joint[4 * v + k] = share > 0 ? remap[skinIndex.getComponent(i, k)] : 0
      }
    }
    if (g.index) for (let c = 0; c < g.index.count; c++) index[at++] = base + g.index.getX(c)
    else for (let c = 0; c < count; c++) index[at++] = base + c
    base += count
  }

  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(position, 3))
  geometry.setAttribute('skinIndex', new Uint16BufferAttribute(joint, 4))
  geometry.setAttribute('skinWeight', new Float32BufferAttribute(weight, 4))
  geometry.setIndex(index instanceof Uint32Array ? new Uint32BufferAttribute(index, 1) : new Uint16BufferAttribute(index, 1))
  const shaded = geometry.clone()
  shaded.setAttribute('normal', new Float32BufferAttribute(normal, 3))
  shaded.setAttribute('color', new Float32BufferAttribute(colour, 3))

  const skeleton = new Skeleton(bones, inverses)
  const identity = new Matrix4()
  const stand = (shape: BufferGeometry, material: Material, name: string, layer: number) => {
    const mesh = new SkinnedMesh(shape, material)
    mesh.name = name
    mesh.bind(skeleton, identity)
    mesh.frustumCulled = false
    mesh.layers.set(layer)
    root.add(mesh)
    return mesh
  }
  const shadow = stand(geometry, new MeshBasicMaterial({ colorWrite: false }), 'shadow stand-in', PASS_LAYERS.shadow)
  shadow.castShadow = true
  shadow.receiveShadow = false
  const reflection = stand(shaded, new MeshStandardMaterial({
    vertexColors: true, roughness: vertices ? roughness / vertices : 1, metalness: vertices ? metalness / vertices : 0,
  }), 'reflection stand-in', PASS_LAYERS.reflection)
  reflection.castShadow = false
  reflection.receiveShadow = merged.some(m => m.receiveShadow)

  const saved = merged.map(mesh => ({ mesh, mask: mesh.layers.mask, cast: mesh.castShadow }))
  for (const mesh of merged) {
    mesh.layers.set(PASS_LAYERS.detail)
    mesh.castShadow = false
  }

  return {
    shadow, reflection, merged, separate,
    camera(camera) {
      camera.layers.enable(PASS_LAYERS.detail)
      camera.layers.disable(PASS_LAYERS.shadow)
      camera.layers.disable(PASS_LAYERS.reflection)
    },
    light(light) {
      const shadowCamera = (light as Light & { shadow?: { camera: Camera } }).shadow?.camera
      if (!shadowCamera) return
      // Three uses a shadow camera's own layers once any layer besides 0 is set on it.
      shadowCamera.layers.enable(0)
      shadowCamera.layers.enable(PASS_LAYERS.shadow)
    },
    reflect(observer, camera) {
      observer.layers.mask = camera.layers.mask
      observer.layers.disable(PASS_LAYERS.detail)
      observer.layers.disable(PASS_LAYERS.shadow)
      observer.layers.enable(PASS_LAYERS.reflection)
    },
    dispose() {
      for (const { mesh, mask, cast } of saved) {
        mesh.layers.mask = mask
        mesh.castShadow = cast
      }
      for (const stand of [shadow, reflection]) {
        stand.removeFromParent()
        stand.geometry.dispose()
        ;(stand.material as Material).dispose()
      }
    },
  }
}

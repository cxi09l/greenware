import { readBytes } from './transfer'
import {
  ACESFilmicToneMapping, BufferGeometry, Group, InstancedMesh, Material, Mesh,
  Object3D, PCFShadowMap, PerspectiveCamera, PMREMGenerator, Scene, SkinnedMesh, Texture, WebGLRenderer,
} from 'three'
import { GLTFLoader, type GLTF } from 'three/addons/loaders/GLTFLoader.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import type { Stage, World } from './world'
import { works, type Model, type Key } from './works'

declare const __FIGURE__: boolean

export async function readModel(model: Model, signal: AbortSignal, progress?: (n: number) => void) {
  const bytes = await readBytes(model, signal, progress)
  signal.throwIfAborted()
  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(bytes,'')
  if (signal.aborted) disposeTree(gltf.scene)
  signal.throwIfAborted()
  return gltf
}

export function disposeTree(root: Object3D) {
  const materials = new Set<Material>(), geometry = new Set<BufferGeometry>(), textures = new Set<Texture>()
  root.traverse(o => {
    if (o instanceof SkinnedMesh) o.skeleton?.dispose()
    if (o instanceof InstancedMesh) o.dispose()
    if (o instanceof Mesh) {
      geometry.add(o.geometry)
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) materials.add(m)
    }
  })
  materials.forEach(m => {
    for (const prop of Object.values(m)) if (prop instanceof Texture) textures.add(prop)
    m.dispose()
  })
  geometry.forEach(g=>g.dispose())
  textures.forEach(t => {
    t.dispose()
    const image = t.image
    if (image && typeof image === 'object' && 'close' in image && typeof image.close === 'function') image.close()
  })
  root.clear()
}

// Keep originals on the glTF object for ownership and disposal. Only rigid,
// repeated pieces with identical material and geometry can share one draw.
export function batch(group: Group, shadows: boolean) {
  const sets = new Map<string,Mesh[]>()
  group.updateMatrixWorld(true)
  const inverse = group.matrixWorld.clone().invert()
  group.traverse(node => {
    if (!(node instanceof Mesh) || node instanceof SkinnedMesh) return
    node.castShadow = node.receiveShadow = shadows
    if (node.morphTargetInfluences || node.matrixWorld.determinant() < 0 ||
        Array.isArray(node.material) || node.material.transparent || node.children.length) return
    const key = node.geometry.uuid + node.material.uuid
    const matches = sets.get(key) ?? []
    matches.push(node)
    sets.set(key, matches)
  })
  for (const meshes of sets.values()) {
    if (meshes.length === 1) continue
    const original = meshes[0]
    const instances = new InstancedMesh(original.geometry, original.material, meshes.length)
    instances.name = original.name
    meshes.forEach((m,i) => {
      instances.setMatrixAt(i,m.matrixWorld.clone().premultiply(inverse))
      m.removeFromParent()
    })
    instances.instanceMatrix.needsUpdate = true
    instances.castShadow = instances.receiveShadow = shadows
    instances.computeBoundingSphere()
    group.add(instances)
  }
}

export function graphics(canvas: HTMLCanvasElement, low: boolean) {
  const renderer = new WebGLRenderer({canvas, antialias: !low, alpha:false, powerPreference:'high-performance'})
  renderer.toneMapping = ACESFilmicToneMapping
  renderer.toneMappingExposure = 1
  renderer.shadowMap.enabled = !low
  renderer.shadowMap.type = PCFShadowMap
  renderer.info.autoReset = false
  return renderer
}

export function studio(renderer: WebGLRenderer, scene: Scene) {
  // The studio reflection probe needs RGBA16F. The stage lights also work on
  // devices that can only draw into byte targets.
  if (!renderer.extensions.has('EXT_color_buffer_float')
      && !renderer.extensions.has('EXT_color_buffer_half_float')) return
  const generator = new PMREMGenerator(renderer)
  const room = new RoomEnvironment()
  const probe = generator.fromScene(room,.04)
  room.dispose()
  generator.dispose()
  scene.environment = probe.texture
  return probe
}

export async function openStage(canvas: HTMLCanvasElement, key: Key, signal: AbortSignal,
  options: { low: boolean, mobile: boolean, progress?: (ratio:number) => void, width?: number, height?: number }) {
  const { mobile, low, progress } = options
  const work = works[key]
  const total = work.asset.bytes + (work.environment?.bytes ?? 0)
  const scene = new Scene()
  const camera = new PerspectiveCamera(50,1,.04,1000)
  const renderer = graphics(canvas,low)
  renderer.setPixelRatio(options.width ? 1 : Math.min(devicePixelRatio, low ? 1 : mobile ? 1.4 : 1.8))
  const probe = key === 'tides' ? undefined : studio(renderer,scene)
  const child = new AbortController()
  const stop = () => child.abort()
  signal.addEventListener('abort', stop, {once:true})
  let observer: ResizeObserver | undefined, world: World | undefined
  function resize() {
    const w = options.width ?? canvas.clientWidth
    const h = options.height ?? canvas.clientHeight
    if (w <= 0 || h <= 0) return
    camera.aspect = w/h
    camera.updateProjectionMatrix()
    renderer.setSize(w,h,false)
  }
  function dispose() {
    signal.removeEventListener('abort', stop)
    child.abort()
    observer?.disconnect()
    world?.dispose()
    disposeTree(scene)
    probe?.dispose()
    renderer.dispose()
    renderer.forceContextLoss()
  }
  try {
    resize()
    signal.throwIfAborted()
    const loaded = [0, 0]
    async function attach(model: Model, i: number) {
      const result = await readModel(model, child.signal, bytes => {
        loaded[i] = bytes
        progress?.((loaded[0] + loaded[1]) / total)
      })
      if (child.signal.aborted) disposeTree(result.scene)
      child.signal.throwIfAborted()
      scene.add(result.scene)
      if (i || key === 'tides') batch(result.scene, !low)
      return result
    }
    const [asset, environment, create] = await Promise.all([
      attach(work.asset, 0),
      work.environment ? attach(work.environment, 1) : undefined,
      key === 'tides' ? import('./worlds/tides').then(m => m.tides) :
        key === 'aurelian' || !__FIGURE__ ? import('./worlds/flight').then(m => m.flight) :
          import('./worlds/actor').then(m => m.actor),
    ])
    const set = environment?.scene
    const stage: Stage = {renderer,scene,camera,mobile,low,asset,set}
    signal.throwIfAborted()
    resize()
    // Classify imported nodes before the world attaches runtime effects.
    const modelNodes = new WeakSet<Object3D>(), environmentNodes = new WeakSet<Object3D>()
    asset.scene.traverse(o => modelNodes.add(o))
    set?.traverse(o => environmentNodes.add(o))
    const live = world = create(stage)
    // Character stand-ins added under asset.scene belong to the model, not runtime effects.
    asset.scene.traverse(o => { if (o instanceof SkinnedMesh) modelNodes.add(o) })
    if (!options.width) {
      observer = new ResizeObserver(resize)
      observer.observe(canvas)
    }
    function draw() {
      renderer.info.reset()
      live.beforeRender?.()
      renderer.render(scene,camera)
      const {calls,triangles} = renderer.info.render
      return {calls,triangles}
    }
    // Sample only when Details opens. Count actual submissions after frustum
    // tests and instancing, including repeated submissions in other passes.
    function inspectDraws() {
      const zero = () => ({calls:0, triangles:0})
      const ownerCost = () => ({...zero(), camera:0, shadows:0, auxiliary:0})
      const owners = { model:ownerCost(), environment:ownerCost(), effects:ownerCost() }
      const passes = { camera:zero(), shadows:zero(), auxiliary:zero() }
      const direct = renderer.renderBufferDirect
      const info = renderer.info.render
      renderer.renderBufferDirect = function (eye, scene, geometry, material, object, group) {
        const { calls, triangles } = info
        direct.call(this, eye, scene, geometry, material, object, group)
        // Three sends null as the scene when rendering a shadow map.
        const kind = scene === null ? 'shadows' : eye === camera ? 'camera' : 'auxiliary'
        const pass = passes[kind]
        const owner = modelNodes.has(object) ? owners.model :
          environmentNodes.has(object) ? owners.environment : owners.effects
        owner[kind] += info.calls - calls
        for (const row of [pass, owner]) {
          row.calls += info.calls - calls
          row.triangles += info.triangles - triangles
        }
      }
      try {
        const total = draw()
        return { total, owners, passes }
      } finally {
        renderer.renderBufferDirect = direct
      }
    }
    return {stage, world: live, draw, inspectDraws, dispose}
  } catch (error) {
    dispose()
    throw error
  }
}

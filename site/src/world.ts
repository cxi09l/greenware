import type { Group, PerspectiveCamera, Scene, Vector3, WebGLRenderer } from 'three'
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'

export type Stage = {
  renderer: WebGLRenderer
  scene: Scene
  camera: PerspectiveCamera
  /** Greenware models already in the scene. Hall and static environments are instanced. */
  asset: GLTF
  set?: Group
  mobile: boolean
  /** Override for explicitly requested low graphics settings. */
  low: boolean
}

export type Controls = {
  /** Strafe (+ right), move (+ forward), and ascend (+ up), each in [-1, 1]. */
  right: number
  forward: number
  up: number
  /** This frame's angular travel in radians, positive to look right and down. */
  dx: number
  dy: number
  /** Signed wheel or pinch travel. Positive dollies out. */
  zoom: number
  /** KeyboardEvent.code names, including equivalent presses from touch controls. */
  held: ReadonlySet<string>
  pressed: ReadonlySet<string>
}

export type Shot = {
  name: string
  eye: Vector3
  target: Vector3
  vfov: number
  clip?: string
  min?: number
  max?: number
}

export type World = {
  /** In Three coordinates. The host owns OrbitControls in inspection mode. */
  shots: Shot[]
  /** Optional staging change before the host applies the camera and selected clip. */
  shot?: (shot: Shot) => void
  /** Heading into the play mode always begins at the starting position. */
  play: (active: boolean) => void
  /** The host supplies a maximum delta of 50 ms. Update camera only when playing. */
  update: (dt: number, input: Controls) => void
  /** Before the visible pass, for optional reflections or other dependent passes. */
  beforeRender?: () => void
  /** The host disposes all scene geometry, materials, textures, lights and renderer. */
  dispose: () => void
  /** Dropdown in inspect mode. The callback may also be called to replay a one-shot. */
  clip?: (name: string) => void
  /** Brief action label while playing. */
  status?: () => string
}

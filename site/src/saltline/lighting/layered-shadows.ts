/** Sun shadows in layers, so that still things are drawn once.
 *
 * Three nested maps around the viewer hold everything that stands still. Each
 * is redrawn only when the viewer nears its edge, and at most one is redrawn
 * per frame. Every figure has a small map of its own, fitted closely and
 * redrawn each frame. A surface is lit where both its still map and every
 * figure map say so.
 *
 *   const layers = new LayeredShadowNode(sun, toSun, figures)
 *   sun.shadow.shadowNode = layers
 *   layers.sort(scene)             // after loading, and when casters change
 *   layers.focus.copy(viewer)      // each frame
 */
import { Object3D, Scene, Vector2, Vector3, type DirectionalLight, type LightShadow, type OrthographicCamera } from 'three'
import { ShadowBaseNode, ShadowNode, type NodeBuilder, type NodeFrame } from 'three/webgpu'
import { BasicShadowFilter, Fn, If, abs, dot, float, max, min, positionWorld, smoothstep, uniform, vec2, vec3 } from 'three/tsl'

/** Camera layers. Layer 0 stays on so the main camera sees everything. */
const STILL = 8, ADRIFT = 9, FIGURE = 10

/** A moving body: its meshes, and the middle of it in the world. */
export type Figure = { root: Object3D; middle(out: Vector3): Vector3 }

type StillSize = { half: number; map: number; slack: number }

/** Half width in metres, map size, and how far the viewer moves before a redraw. */
const STILLS: StillSize[] = [
  { half: 14, map: 3072, slack: 3 },
  { half: 50, map: 2048, slack: 12 },
  { half: 190, map: 2048, slack: 45 },
]
/** Wide enough for a full kick or a spread jump. */
const FIGURE_HALF = 1.5, FIGURE_MAP = 1024
/** Part of a still map, from its edge inward, that blends into the next one. */
const BLEND_FROM = .88, BLEND_TO = .98

/** What the shadow node reads of a light: a place, a target and a shadow. */
class Lamp extends Object3D {
  readonly target = new Object3D()
  readonly shadow: LightShadow
  constructor(shadow: LightShadow) {
    super()
    this.castShadow = true
    this.shadow = shadow
  }
}

/** Draws one figure's map from its own meshes, not by searching the scene. */
class FigureShadowNode extends ShadowNode {
  private readonly stage = new Scene()
  constructor(lamp: Lamp, figure: Object3D) {
    super(lamp as unknown as DirectionalLight, lamp.shadow)
    // Listed, not added: the figure stays in the real scene.
    this.stage.children.push(figure)
    this.stage.matrixWorldAutoUpdate = false
  }
  renderShadow({ renderer, scene }: { renderer: { render(scene: Scene, camera: unknown): void }; scene: Scene }) {
    const { shadow, light } = this
    shadow.updateMatrices(light)
    this.stage.overrideMaterial = scene.overrideMaterial
    renderer.render(this.stage, shadow.camera)
  }
}

type Layer = {
  half: number
  texel: number
  reach: number
  lamp: Lamp
  node: ShadowNode
  centre: ReturnType<typeof uniform<'vec2', Vector2>>
  on: ReturnType<typeof uniform<'float', number>>
  drawn: number
}

export class LayeredShadowNode extends ShadowBaseNode {
  /** Where the still maps should be sharpest. */
  readonly focus = new Vector3()
  private readonly sunward: Vector3
  private readonly across: Vector3
  private readonly along: Vector3
  private readonly stills: (Layer & { slack: number; stale: boolean })[]
  private readonly figures: (Layer & { figure: Figure })[]
  private readonly at = new Vector2()

  constructor(sun: DirectionalLight, toSun: Vector3, figures: Figure[]) {
    super(sun)
    // The same axes a shadow camera gets from lookAt.
    this.sunward = toSun.clone().normalize()
    this.across = new Vector3(0, 1, 0).cross(this.sunward).normalize()
    this.along = new Vector3().crossVectors(this.sunward, this.across)
    this.stills = STILLS.map(({ half, map, slack }, i) => {
      const layer = this.layer(half, map, half * 2 + 60, lamp => new ShadowNode(lamp as unknown as DirectionalLight, lamp.shadow))
      layer.lamp.shadow.camera.layers.set(STILL)
      // The widest map covers ground too far off for soft edges to show. One
      // filtered read there instead of five.
      if (i === STILLS.length - 1) layer.lamp.shadow.filterNode = BasicShadowFilter as never
      // A boat barely shifts against the coarser maps, so its shadow can wait
      // for the next redraw there. The sharp map would show it standing still.
      if (i > 0) layer.lamp.shadow.camera.layers.enable(ADRIFT)
      return { ...layer, slack, stale: false }
    })
    this.figures = figures.map((figure, i) => {
      const layer = this.layer(FIGURE_HALF, FIGURE_MAP, 60, lamp => new FigureShadowNode(lamp, figure.root))
      layer.lamp.shadow.camera.layers.set(FIGURE + i)
      return { ...layer, figure }
    })
  }

  private layer(half: number, map: number, reach: number, node: (lamp: Lamp) => ShadowNode): Layer {
    const light = this.light as DirectionalLight
    const own = light.shadow.clone()
    const texel = 2 * half / map
    own.mapSize.set(map, map)
    own.autoUpdate = false
    own.bias = -.7 * texel / (2 * reach)
    own.normalBias = .8 * texel
    const camera = own.camera as OrthographicCamera
    Object.assign(camera, { left: -half, right: half, top: half, bottom: -half, near: 0, far: 2 * reach })
    camera.updateProjectionMatrix()
    const lamp = new Lamp(own)
    return {
      half, texel, reach, lamp, node: node(lamp),
      centre: uniform(new Vector2(Infinity, 0)), on: uniform(0), drawn: 0,
    }
  }

  /** Put every caster on the layer whose map draws it. */
  sort(scene: Object3D) {
    const visit = (o: Object3D, layer: number) => {
      const figure = this.figures.findIndex(f => f.figure.root === o)
      if (figure >= 0) layer = FIGURE + figure
      else if (o.userData.dynamic && !o.userData.staticShadow) layer = ADRIFT
      if (o.castShadow && !('isLight' in o)) o.layers.enable(layer)
      for (const child of o.children) visit(child, layer)
    }
    visit(scene, STILL)
    this.redraw()
  }

  /** Scenery changed how much detail it draws. Whatever stands within the sharp
   * map is always in full detail and the widest is too coarse to show it, so
   * only the middle map is drawn again, keeping its old picture until then. */
  refresh() {
    this.stills[1].stale = true
  }

  /** Drop the still maps and draw them all again, after scenery was added or removed. */
  redraw() {
    for (const s of this.stills) s.on.value = 0
  }

  /** Times each map has been drawn: still maps from sharp to wide, then figures. */
  get drawn() {
    return [...this.stills, ...this.figures].map(l => l.drawn)
  }

  private plane(point: Vector3) {
    return this.at.set(point.dot(this.across), point.dot(this.along))
  }

  /** Aim a map at a point, in whole texels so that edges do not crawl. */
  private place(layer: Layer, point: Vector3) {
    const { x, y } = this.plane(point)
    const centre = layer.centre.value.set(Math.round(x / layer.texel) * layer.texel, Math.round(y / layer.texel) * layer.texel)
    const { lamp } = layer
    lamp.target.position.copy(this.sunward).multiplyScalar(point.dot(this.sunward))
      .addScaledVector(this.across, centre.x).addScaledVector(this.along, centre.y)
    lamp.position.copy(lamp.target.position).addScaledVector(this.sunward, layer.reach)
    lamp.updateMatrixWorld()
    lamp.target.updateMatrixWorld()
    lamp.shadow.needsUpdate = true
    layer.on.value = 1
    layer.drawn++
  }

  build(builder: NodeBuilder, ...rest: unknown[]) {
    // Registered ahead of the maps, so updateBefore() aims them before they draw.
    ;(builder as unknown as { addSequentialNode(node: unknown): void }).addSequentialNode(this)
    return (super.build as (...args: unknown[]) => ReturnType<ShadowBaseNode['build']>).call(this, builder, ...rest)
  }

  updateBefore(_frame: NodeFrame) {
    const { x, y } = this.plane(this.focus)
    for (const s of this.stills) {
      const away = Math.max(Math.abs(s.centre.value.x - x), Math.abs(s.centre.value.y - y))
      if (s.on.value && away <= s.slack && !s.stale) continue
      const first = !s.on.value
      s.stale = false
      this.place(s, this.focus)
      if (!first) break
    }
    for (const f of this.figures) {
      if (!f.figure.root.visible) { f.on.value = 0; continue }
      this.place(f, f.figure.middle(middle))
    }
    return undefined
  }

  setup(_builder: NodeBuilder) {
    const { across, along } = this
    return Fn((builder: NodeBuilder) => {
      this.setupShadowPosition(builder)
      const p = vec2(
        dot(positionWorld, vec3(across.x, across.y, across.z)),
        dot(positionWorld, vec3(along.x, along.y, along.z))).toVar('shadowPlane')
      /** 0 at the middle of a map, 1 at its edge. */
      const out = (l: Layer) => {
        const q = abs(p.sub(l.centre))
        return max(q.x, q.y).div(l.half)
      }

      // Sharpest still map first; most pixels need only that one.
      const lit = float(0).toVar('stillLight')
      const left = float(1).toVar('stillLeft')
      for (const s of this.stills) {
        const edge = out(s).toVar()
        If(left.greaterThan(.001).and(edge.lessThan(BLEND_TO)), () => {
          const share = left.mul(float(1).sub(smoothstep(BLEND_FROM, BLEND_TO, edge))).toVar()
          lit.addAssign(share.mul(s.node as unknown as typeof lit))
          left.subAssign(share)
        })
      }
      lit.addAssign(left)

      // The darker of the two, so a figure's shadow does not show inside a building's.
      for (const f of this.figures) {
        If(f.on.greaterThan(.5).and(out(f).lessThan(1)), () => {
          lit.assign(min(lit, f.node as unknown as typeof lit))
        })
      }
      return lit
    })() as never
  }

  dispose() {
    for (const l of [...this.stills, ...this.figures]) l.node.dispose()
    super.dispose()
  }
}

const middle = new Vector3()

// The handful of materials the assembled town is drawn with. Greenware names a
// glTF material by role; roles that differ only in numbers share one shader
// here and carry their numbers per vertex, which keeps the draw count low.
import { AdditiveBlending, DataTexture, DoubleSide, LinearFilter, LinearMipmapLinearFilter, RepeatWrapping, type Material, type Texture } from 'three'
import { MeshBasicNodeMaterial, MeshLambertNodeMaterial, MeshStandardNodeMaterial } from 'three/webgpu'
import { attribute, cameraPosition, float, normalWorld, positionLocal, positionWorld, smoothstep, step, texture, uniform, uv, vec3, vec4 } from 'three/tsl'

/** Seconds, set by the level's update so a still picture stays still. */
export const clock = uniform(0)

export type Kind = 'solid' | 'double' | 'needles' | 'vines' | 'bloom' | 'glazing' | 'shade' | 'halo'

/** Which shared material a glTF material name is drawn with, and its glow and surface grain. */
export const roles: Record<string, { kind: Kind; glow?: number; grain?: number }> = {
  matte: { kind: 'solid' }, satin: { kind: 'solid' }, gloss: { kind: 'solid' }, iron: { kind: 'solid' },
  brass: { kind: 'solid' }, pane: { kind: 'solid' }, far: { kind: 'solid' },
  stone: { kind: 'solid', grain: .3 }, road: { kind: 'solid', grain: .5 }, bark: { kind: 'solid', grain: .34 },
  // A glow of one or more draws the colour unlit, like a lamp or a lit window.
  lit: { kind: 'solid', glow: 1 }, white: { kind: 'solid', glow: .22 },
  sail: { kind: 'double', grain: .2 }, canvas: { kind: 'double' },
  // Modelled needles, leaves and blooms let a little light through.
  leaf: { kind: 'double', glow: .13 }, petal: { kind: 'double', glow: .24 },
  needles: { kind: 'needles' }, vines: { kind: 'vines' }, bloom: { kind: 'bloom' },
  glazing: { kind: 'glazing' }, shade: { kind: 'shade' }, halo: { kind: 'halo' },
}

/** Vertex motion for moored boats; `bob` holds pivot x, pivot z, phase and height. */
export function rock() {
  const bob = attribute('bob', 'vec4')
  const phase = clock.mul(1.15).add(bob.z)
  const heel = positionLocal.z.sub(bob.y).mul(.006).add(positionLocal.x.sub(bob.x).mul(.0012))
  const lift = phase.sin().mul(bob.w).add(phase.mul(.73).cos().mul(heel).mul(bob.w.mul(14)))
  return positionLocal.add(vec3(0, lift, 0))
}

/** A small tiling field of mineral specks and broad stains. */
function mineral(size = 128) {
  const data = new Uint8Array(size * size * 4)
  let state = 0x2f6e2b1
  const random = () => {
    state ^= state << 13
    state ^= state >>> 17
    state ^= state << 5
    return (state >>> 0) / 4294967296
  }
  const lattice = (cells: number) => {
    const grid = Array.from({ length: cells * cells }, random)
    return (x: number, y: number) => {
      const u = x * cells / size, v = y * cells / size
      const i = Math.floor(u), j = Math.floor(v), s = u - i, t = v - j
      const at = (a: number, b: number) => grid[((b + cells) % cells) * cells + (a + cells) % cells]
      const top = at(i, j) * (1 - s) + at(i + 1, j) * s
      const bottom = at(i, j + 1) * (1 - s) + at(i + 1, j + 1) * s
      return top * (1 - t) + bottom * t
    }
  }
  const fine = lattice(64), broad = lattice(9)
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const k = (y * size + x) * 4
    data[k] = 255 * (fine(x, y) * .7 + random() * .3)
    data[k + 1] = 255 * broad(x, y)
    data[k + 3] = 255
  }
  const map = new DataTexture(data, size, size)
  map.wrapS = map.wrapT = RepeatWrapping
  map.magFilter = LinearFilter
  map.minFilter = LinearMipmapLinearFilter
  map.generateMipmaps = true
  map.needsUpdate = true
  return map
}

/** Opaque painted surfaces. `surf` is roughness, metalness, glow and grain. */
function painted(map: Texture, side?: typeof DoubleSide) {
  const material = new MeshStandardNodeMaterial()
  const surf = attribute('surf', 'vec4'), colour = attribute('color', 'vec3')
  const unlit = step(.99, surf.z)
  // Grain is projected from whichever way the face looks and fades with distance.
  const up = normalWorld.y.abs().greaterThan(.6)
  const across = normalWorld.x.abs().greaterThan(.6).select(positionWorld.zy, positionWorld.xy)
  const chart = up.select(positionWorld.xz, across)
  const near = float(1).sub(smoothstep(5, 34, positionWorld.distance(cameraPosition)))
  const specks = texture(map, chart.mul(1.37)).r.sub(.5).mul(near)
  const stains = texture(map, chart.mul(.23)).g.sub(.5)
  const grain = specks.add(stains.mul(.75)).mul(surf.w)
  material.colorNode = colour.mul(grain.add(1)).mul(float(1).sub(unlit))
  material.emissiveNode = colour.mul(surf.z)
  material.roughnessNode = surf.x.add(specks.mul(surf.w).mul(.3)).clamp(.05, 1)
  material.metalnessNode = surf.y
  if (side !== undefined) material.side = side
  return material
}

/** Cut-out foliage: lit from the front, glowing a little where the sun is behind it. */
function foliage(map: Texture, cutoff: number) {
  const material = new MeshLambertNodeMaterial({ side: DoubleSide })
  const sample = texture(map, uv())
  const tint = attribute('color', 'vec3')
  // Alpha stays in the colour node: the shadow pass reads it from there.
  material.colorNode = vec4(sample.rgb.mul(tint), sample.a)
  material.alphaTest = cutoff
  material.alphaToCoverage = true
  material.emissiveNode = sample.rgb.mul(tint).mul(vec3(.22, .21, .12))
  // The top of each spray moves most; the stems underneath hold still.
  const give = float(1).sub(uv().y)
  const phase = positionLocal.x.mul(1.9).add(positionLocal.z.mul(1.3)).add(clock.mul(1.55))
  material.positionNode = positionLocal.add(vec3(phase.sin().mul(.016), 0, phase.mul(.83).cos().mul(.009)).mul(give))
  material.castShadowPositionNode = positionLocal
  return material
}

export function materials(maps: Record<'needles' | 'vines' | 'bloom' | 'shade' | 'halo', Texture>): Record<Kind, Material> {
  const grain = mineral()
  for (const map of Object.values(maps)) map.anisotropy = 4

  const glazing = new MeshStandardNodeMaterial({ transparent: true, depthWrite: false, side: DoubleSide })
  glazing.colorNode = attribute('color', 'vec3')
  glazing.opacityNode = float(.19)
  glazing.roughness = .12
  glazing.metalness = .25

  const soft = (map: Texture, strength: number, additive: boolean) => {
    const material = new MeshBasicNodeMaterial({ transparent: true, depthWrite: false, side: DoubleSide })
    material.colorNode = attribute('color', 'vec3')
    material.opacityNode = texture(map, uv()).a.mul(strength)
    material.polygonOffset = true
    material.polygonOffsetFactor = -1
    material.polygonOffsetUnits = -4
    if (additive) material.blending = AdditiveBlending
    return material
  }

  return {
    solid: painted(grain), double: painted(grain, DoubleSide),
    needles: foliage(maps.needles, .36), vines: foliage(maps.vines, .42), bloom: foliage(maps.bloom, .42),
    glazing, shade: soft(maps.shade, .58, false), halo: soft(maps.halo, .34, true),
  }
}

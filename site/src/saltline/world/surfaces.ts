import { DataTexture, LinearFilter, LinearMipmapLinearFilter, MeshStandardMaterial, RepeatWrapping, RGBAFormat } from 'three'
import { MeshStandardNodeMaterial } from 'three/webgpu'
import { cameraPosition, float, materialColor, normalWorld, mix, positionWorld, smoothstep, texture, time, vec2, vec3 } from 'three/tsl'

let mineralTile: DataTexture | undefined

function mineralPattern() {
  if (mineralTile) return mineralTile
  const size = 128
  const pixels = new Uint8Array(size * size * 4)
  let seed = 10237
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
      const u = x * Math.PI * 2 / size, v = y * Math.PI * 2 / size
      const fleck = seed >>> 24
      const wash = Math.sin(3 * u + v) * Math.cos(2 * v - u) + .4 * Math.cos(u * 5 + v * 3)
      pixels.set([fleck, Math.round(128 + 64 * wash), 128, 255], 4 * (x + y * size))
    }
  }
  mineralTile = new DataTexture(pixels, size, size, RGBAFormat)
  mineralTile.wrapS = mineralTile.wrapT = RepeatWrapping
  mineralTile.minFilter = LinearMipmapLinearFilter
  mineralTile.magFilter = LinearFilter
  mineralTile.generateMipmaps = true
  mineralTile.needsUpdate = true
  return mineralTile
}

/** Add surface detail to the imported Greenware materials in both renderer backends. */
export function coastSurface(source: MeshStandardMaterial) {
  const name = source.name.split(/[.:]/).at(-1)
  if (name !== 'saltline_water' && name !== 'road' && name !== 'stone' && name !== 'bark' && name !== 'sail') return source

  const material = new MeshStandardNodeMaterial()
  material.name = source.name
  material.color.copy(source.color)
  material.side = source.side
  material.vertexColors = source.vertexColors
  material.roughness = source.roughness
  material.metalness = source.metalness
  const distance = positionWorld.distance(cameraPosition)
  if (name === 'saltline_water') {
    const world = positionWorld.xz
    const swell = world.dot(vec2(.11, .27)).add(time.mul(.46)).sin()
      .mul(world.dot(vec2(.062, -.19)).sub(time.mul(.33)).cos())
    const ripple = world.dot(vec2(1.12, 6.3)).add(time.mul(3.3)).sin()
      .mul(world.dot(vec2(.84, -1.73)).add(time.mul(.62)).cos())
    const wave = world.dot(vec2(.23, 2.75)).add(swell.mul(3.8)).add(time.mul(1.7)).sin()
    const crest = smoothstep(.69, .98, wave).mul(smoothstep(-.31, .42, ripple))
    const glint = crest.mul(float(1).sub(smoothstep(18, 385, distance)).mul(.29).add(.11))
    const grazing = float(1).sub(positionWorld.sub(cameraPosition).normalize().y.abs())
    material.colorNode = materialColor.rgb.mul(swell.mul(.46).add(wave.mul(.12)).add(.73))
      .add(vec3(.04, .096, .15).mul(grazing.pow(4)))
    material.emissiveNode = vec3(.20, .41, .57).mul(glint)
    material.roughnessNode = mix(float(.46), float(.12), crest)
  } else {
    const plane = normalWorld.y.abs().greaterThan(.67).select(positionWorld.xz, normalWorld.x.abs().greaterThan(.67).select(positionWorld.zy,positionWorld.xy))
    const chart = name === 'bark' ? plane.mul(vec2(2.5,.42)) : plane
    const close = float(1).sub(smoothstep(4, 30, distance))
    const fine = texture(mineralPattern(), chart.mul(name === 'road' ? 1.6 : 1.24))
    const grain = fine.r.sub(.5).mul(close)
    const stains = texture(mineralPattern(), chart.mul(.34)).g.sub(.5)
    const strength = name === 'road' ? .46 : .29
    material.colorNode = materialColor.rgb.mul(grain.mul(strength).add(stains.mul(.2)).add(1))
    material.roughnessNode = float(source.roughness).add(grain.mul(.13)).clamp(.20, 1)
  }
  return material
}

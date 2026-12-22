// The strait: moving colour from two readings of one noise sheet, sparkles where
// ripples line up, and soft broken reflections under hulls.
import { DataTexture, DoubleSide, InstancedMesh, LinearFilter, LinearMipmapLinearFilter, Matrix4, Mesh, PlaneGeometry, Quaternion, RepeatWrapping, Vector3 } from 'three'
import { MeshBasicNodeMaterial } from 'three/webgpu'
import { cameraPosition, float, mix, positionWorld, smoothstep, texture, uv, vec2, vec3, vec4 } from 'three/tsl'
import type { clock as Seconds } from './materials.ts'

type Clock = typeof Seconds

/** Still water in world height; matches SEA in examples/saltline/layout.py. */
export const SEA = -43.36

/** Smooth tiling noise, two independent octave mixes in red and green. */
function swellSheet(size = 256) {
  let seed = 41
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647
  const octave = (cells: number) => {
    const grid = Array.from({ length: cells * cells }, random)
    return (x: number, y: number) => {
      const u = x * cells / size, v = y * cells / size, i = u | 0, j = v | 0
      const s = (u - i) * (u - i) * (3 - 2 * (u - i)), t = (v - j) * (v - j) * (3 - 2 * (v - j))
      const at = (a: number, b: number) => grid[(b % cells) * cells + (a % cells)]
      return (at(i, j) * (1 - s) + at(i + 1, j) * s) * (1 - t) + (at(i, j + 1) * (1 - s) + at(i + 1, j + 1) * s) * t
    }
  }
  const layers = [[octave(16), octave(32), octave(64)], [octave(16), octave(32), octave(64)]]
  const data = new Uint8Array(size * size * 4)
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const k = (y * size + x) * 4
    layers.forEach(([a, b, c], channel) => data[k + channel] = 255 * (a(x, y) * .55 + b(x, y) * .3 + c(x, y) * .15))
    data[k + 3] = 255
  }
  const map = new DataTexture(data, size, size)
  map.wrapS = map.wrapT = RepeatWrapping
  map.magFilter = LinearFilter
  map.minFilter = LinearMipmapLinearFilter
  map.generateMipmaps = true
  map.anisotropy = 8
  map.needsUpdate = true
  return map
}

function ocean(map: DataTexture, clock: Clock) {
  const material = new MeshBasicNodeMaterial({ fog: false })
  const at = positionWorld.xz
  const toward = positionWorld.sub(cameraPosition)
  const distance = toward.length()
  const steep = toward.y.abs().div(distance)
  // Long bands stretched across the view, then a finer chop sliding the other way.
  const broad = texture(map, at.mul(vec2(.0021, .0092)).add(vec2(clock.mul(.0042), clock.mul(.0065)))).r
  const chop = texture(map, at.mul(vec2(.011, .047)).add(vec2(clock.mul(-.012), clock.mul(.021)))).g
  const fine = texture(map, at.mul(vec2(.047, .21)).add(vec2(clock.mul(.031), clock.mul(.05)))).r
  let colour = mix(vec3(.018, .225, .60), vec3(.045, .40, .86), smoothstep(.34, .66, broad.mul(.6).add(chop.mul(.4))))
  colour = mix(colour, vec3(.03, .45, .66), smoothstep(.13, .42, steep))
  colour = colour.add(vec3(.014, .07, .12).mul(smoothstep(.5, .78, fine).sub(smoothstep(.22, .5, float(1).sub(fine)).mul(.5))))
  // Far off the surface mirrors the pale sky.
  colour = mix(colour, vec3(.25, .55, .93), smoothstep(220, 2100, distance).mul(.82))
  colour = mix(colour, vec3(.52, .76, .98), smoothstep(1500, 4200, distance))
  // Short bright dashes lying across the view, as sun catches the small waves.
  const dash = texture(map, at.mul(vec2(.085, .62)).add(vec2(clock.mul(.05), clock.mul(.11)))).g
  const spark = smoothstep(.67, .73, dash.mul(.72).add(chop.mul(.28)))
  const crest = smoothstep(.74, .83, fine.add(broad.mul(.3)).sub(.12))
  colour = colour.add(vec3(.8, .93, 1).mul(spark.mul(.75).add(crest.mul(.35)).mul(float(1).sub(smoothstep(900, 2600, distance).mul(.7)))))
  material.colorNode = colour
  // Reaches behind the town for sideways views; drawn after it, so what the town hides is never shaded.
  const mesh = new Mesh(new PlaneGeometry(6200, 5200).rotateX(-Math.PI / 2), material)
  mesh.position.set(0, SEA, -1900)
  mesh.renderOrder = 5
  mesh.name = 'Strait'
  return mesh
}

export type Shadow = { x: number; z: number; length: number; width: number; yaw: number }

/** One instanced draw of rippled dark patches, pale at their torn edges. */
function reflections(map: DataTexture, clock: Clock, shadows: Shadow[]) {
  const material = new MeshBasicNodeMaterial({ transparent: true, depthWrite: false, side: DoubleSide, fog: false })
  const at = positionWorld.xz
  const ripple = texture(map, at.mul(vec2(.035, .16)).add(vec2(clock.mul(.028), clock.mul(.045)))).rg.sub(.5)
  const p = uv().sub(.5).add(ripple.mul(vec2(.07, .42)))
  // Each patch tapers to a point toward the bow.
  const side = float(.38).sub(smoothstep(.16, .48, p.x).mul(.3))
  const edge = p.y.abs().sub(side).max(p.x.abs().sub(.46))
  const body = float(1).sub(smoothstep(-.04, .03, edge))
  const rim = smoothstep(-.02, .05, edge).mul(float(1).sub(smoothstep(.05, .13, edge))).mul(smoothstep(.02, .2, ripple.x))
  const fade = float(1).sub(smoothstep(.4, .5, uv().x.sub(.5).abs().max(uv().y.sub(.5).abs())))
  material.colorNode = vec4(mix(vec3(.004, .045, .13), vec3(.78, .93, 1), rim), body.mul(.8).add(rim.mul(.7)).mul(fade))
  const geometry = new PlaneGeometry(1, 1).rotateX(-Math.PI / 2)
  const mesh = new InstancedMesh(geometry, material, shadows.length)
  const matrix = new Matrix4(), spin = new Quaternion(), up = new Vector3(0, 1, 0)
  shadows.forEach((s, i) => {
    spin.setFromAxisAngle(up, s.yaw)
    matrix.compose(new Vector3(s.x, SEA + .04, s.z), spin, new Vector3(s.length, 1, s.width))
    mesh.setMatrixAt(i, matrix)
  })
  mesh.computeBoundingSphere()
  mesh.name = 'Reflections'
  mesh.renderOrder = 1
  return mesh
}

export function water(clock: Clock, shadows: Shadow[]) {
  const map = swellSheet()
  return [ocean(map, clock), reflections(map, clock, shadows)]
}

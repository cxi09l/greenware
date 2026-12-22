// Mountains across the strait: two outlines of real geometry, so their edges
// stay crisp and cost no alpha testing, each painted by a small generated
// sheet. The nearer one carries the hill the skyline's towers stand against.
import { BufferAttribute, BufferGeometry, Color, DataTexture, LinearFilter, LinearMipmapLinearFilter, Mesh, SRGBColorSpace } from 'three'
import { MeshBasicNodeMaterial } from 'three/webgpu'
import { texture } from 'three/tsl'
import { SEA } from './water.ts'

const hash = (n: number) => {
  const s = Math.sin(n * 127.1) * 43758.5453
  return s - Math.floor(s)
}
const noise = (x: number) => {
  const i = Math.floor(x), f = x - i
  return hash(i) * (1 - f * f * (3 - 2 * f)) + hash(i + 1) * f * f * (3 - 2 * f)
}
/** Sharp-crested noise, for spurs and gullies. */
const crags = (x: number) => {
  let sum = 0, weight = .5
  for (let o = 0; o < 4; o++) {
    sum += weight * (1 - Math.abs(noise(x * 2 ** o + o * 19) * 2 - 1))
    weight *= .52
  }
  return sum
}
const bump = (x: number, at: number, wide: number) => Math.exp(-(((x - at) / wide) ** 2))
const mesa = (x: number, at: number, wide: number) => Math.exp(-(((x - at) / wide) ** 8))

type Ridge = { z: number; height: (x: number) => number; low: string; high: string; scar: string; haze: string; seed: number }

const REACH = 3600, STEP = 12

/** The slope's painting: across the whole wall, foot (row 0) to crest. */
function painting({ height, low, high, scar, haze, seed }: Ridge, width = 3072, rows = 64) {
  const data = new Uint8Array(width * rows * 4)
  const foot = new Color(low), crest = new Color(high), bare = new Color(scar), mist = new Color(haze), tone = new Color()
  const bytes = { r: 0, g: 0, b: 0 }
  for (let i = 0; i < width; i++) {
    const x = -REACH + (i + .5) * 2 * REACH / width
    const top = height(x)
    for (let j = 0; j < rows; j++) {
      const t = j / (rows - 1)
      // Spurs run down and to one side of each crest; finer gullies lie along them.
      const slant = x + (1 - t) * top * .85
      const fold = crags(slant / 96 + seed)
      const gully = crags(slant / 23 + seed * 3 + t * .8)
      tone.copy(foot).lerp(crest, Math.min(1, Math.max(0, .42 + (fold - .5) * 1.7 + (gully - .5) * .9)))
      const rock = Math.max(0, gully - .6) * Math.max(0, fold - .42) * 9
      tone.lerp(bare, Math.min(.85, rock * (t > .08 && t < .86 ? 1 : .25)))
      // Sea haze gathers low down.
      tone.lerp(mist, Math.max(0, .5 - t * 1.5))
      tone.getRGB(bytes, SRGBColorSpace)
      data.set([bytes.r * 255, bytes.g * 255, bytes.b * 255, 255], (j * width + i) * 4)
    }
  }
  const map = new DataTexture(data, width, rows)
  map.colorSpace = SRGBColorSpace
  map.magFilter = LinearFilter
  map.minFilter = LinearMipmapLinearFilter
  map.generateMipmaps = true
  map.anisotropy = 4
  map.needsUpdate = true
  return map
}

/** The outline as geometry, two vertices to a column; everything inside it is painted. */
function wall(ridge: Ridge) {
  const columns = Math.round(REACH * 2 / STEP) + 1
  const position = new Float32Array(columns * 6)
  const uvs = new Float32Array(columns * 4)
  const index: number[] = []
  for (let i = 0; i < columns; i++) {
    const x = -REACH + i * STEP
    position.set([x, SEA, ridge.z, x, SEA + ridge.height(x), ridge.z], i * 6)
    uvs.set([i / (columns - 1), 0, i / (columns - 1), 1], i * 4)
    if (i < columns - 1) index.push(i * 2, i * 2 + 2, i * 2 + 3, i * 2, i * 2 + 3, i * 2 + 1)
  }
  const geometry = new BufferGeometry()
  geometry.setIndex(index)
  geometry.setAttribute('position', new BufferAttribute(position, 3))
  geometry.setAttribute('uv', new BufferAttribute(uvs, 2))
  const material = new MeshBasicNodeMaterial({ fog: false })
  material.colorNode = texture(painting(ridge))
  return new Mesh(geometry, material)
}

export function ridges() {
  // Heights are metres above the water, keyed to what the town's views see.
  const inner = wall({
    z: -2580, seed: 3,
    height: x => 14
      + 108 * mesa(x, -1830, 270) * (.86 + .14 * noise(x / 70))
      + 82 * bump(x, -900, 250) + 56 * bump(x, -420, 210) + 34 * bump(x, -1300, 160)
      + 138 * bump(x, 215, 230) + 84 * bump(x, 900, 260) + 96 * bump(x, 1700, 420)
      + (crags(x / 150) - .5) * 50 + (crags(x / 37) - .5) * 12,
    low: '#2a6690', high: '#4b96ab', scar: '#b4cbe0', haze: '#7db4dc',
  })
  inner.name = 'Near ridge'
  const outer = wall({
    z: -3500, seed: 41,
    height: x => 34 + 84 * bump(x, -760, 420) + 66 * bump(x, 420, 380) + 70 * bump(x, 1500, 500) + 40 * bump(x, -2100, 420)
      + (crags(x / 270) - .5) * 80 + (crags(x / 60) - .5) * 14,
    low: '#6ba0d0', high: '#5489c0', scar: '#8ab8de', haze: '#9cc8ec',
  })
  outer.name = 'Far ridge'
  return [outer, inner]
}

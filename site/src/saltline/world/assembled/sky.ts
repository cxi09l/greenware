// The sky: a blue gradient, clouds painted once onto a canvas at load, and a
// soft glare high to the right. One texture read per sky pixel.
import { BackSide, CanvasTexture, LinearFilter, LinearMipmapLinearFilter, Mesh, RepeatWrapping, SphereGeometry, SRGBColorSpace } from 'three'
import { MeshBasicNodeMaterial } from 'three/webgpu'
import { float, mix, positionLocal, smoothstep, texture, vec2, vec3 } from 'three/tsl'
import type { clock as Seconds } from './materials.ts'

type Clock = typeof Seconds

const WIDTH = 4096, HEIGHT = 768
/** Elevations in degrees that the cloud sheet covers. It repeats every half turn. */
const LOW = -1, HIGH = 31
const SPAN = 180

type Brush = CanvasRenderingContext2D

function chance(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Canvas coordinates of an azimuth (degrees right of straight downhill) and elevation. */
const column = (azimuth: number) => ((azimuth / SPAN % 1) + 1) % 1 * WIDTH
const row = (elevation: number) => (HIGH - elevation) / (HIGH - LOW) * HEIGHT

const blob = (g: Brush, x: number, y: number, r: number, squash = 1) => {
  g.beginPath()
  g.ellipse(x, y, r, r * squash, 0, 0, Math.PI * 2)
  g.fill()
}

/** A heaped cloud: a flat base, domed crowns, lit from the upper right. */
function heap(g: Brush, random: () => number, azimuth: number, base: number, width: number, height: number) {
  const perDegree = WIDTH / SPAN, perRise = HEIGHT / (HIGH - LOW)
  const half = width * perDegree / 2, tall = height * perRise, floor = row(base), middle = column(azimuth)
  const sheet = document.createElement('canvas')
  sheet.width = Math.ceil(half * 2.4)
  sheet.height = Math.ceil(tall * 1.5)
  const s = sheet.getContext('2d')!
  const cx = sheet.width / 2, cy = sheet.height - 2
  type Puff = { x: number; y: number; r: number }
  const puffs: Puff[] = []
  // Two or three summits set the outline; puffs fill in under them.
  const summits = Array.from({ length: 2 + (random() < .5 ? 1 : 0) }, (_, i) => ({ at: -.55 + i * .5 + (random() - .5) * .3, high: .55 + random() * .45 }))
  const outline = (u: number) => Math.max(.16 * (1 - u * u), ...summits.map(m => m.high * Math.exp(-((u - m.at) ** 2) / .07)))
  const count = Math.round(width * 9 + height * 14)
  for (let i = 0; i < count; i++) {
    const u = -1 + 2 * (i + random()) / count
    const top = outline(u) * tall
    const r = (6 + random() * 13 + top * .11) * (1 - Math.abs(u) * .35)
    puffs.push({ x: cx + u * half, y: cy - Math.max(0, top - r) * Math.sqrt(random()), r })
    puffs.push({ x: cx + u * half, y: cy - Math.max(0, top - r), r: r * .8 })
  }
  s.fillStyle = '#a9c4f4'
  for (const p of puffs) blob(s, p.x, p.y, p.r)
  s.globalCompositeOperation = 'source-atop'
  s.fillStyle = '#e8f0ff'
  for (const p of puffs) blob(s, p.x + p.r * .2, p.y - p.r * .24, p.r * .86)
  s.fillStyle = '#ffffff'
  for (const p of puffs) if (random() < .6) blob(s, p.x + p.r * .34, p.y - p.r * .42, p.r * .55)
  // Hollows between the crowns.
  s.filter = 'blur(5px)'
  s.fillStyle = 'rgba(158,186,242,.3)'
  for (let i = 0; i < count / 4; i++) {
    const p = puffs[Math.floor(random() * puffs.length)]
    blob(s, p.x - p.r * .35, p.y + p.r * .35, p.r * (.4 + random() * .7), .45 + random() * .3)
  }
  s.filter = 'none'
  const shade = s.createLinearGradient(0, cy - tall * .45, 0, cy)
  shade.addColorStop(0, 'rgba(160,188,242,0)')
  shade.addColorStop(1, 'rgba(160,188,242,.85)')
  s.fillStyle = shade
  s.fillRect(0, 0, sheet.width, sheet.height)
  s.globalCompositeOperation = 'source-over'
  // Ragged crumbs round the crown.
  s.fillStyle = '#ffffff'
  for (let i = 0; i < count; i++) {
    const u = -1 + 2 * random()
    blob(s, cx + u * half, cy - outline(u) * tall - random() * 7 + 4, 1.5 + random() * 3.5)
  }
  for (const wrap of [-WIDTH, 0, WIDTH]) g.drawImage(sheet, 0, 0, sheet.width, sheet.height - 1, middle - cx + wrap, floor - cy, sheet.width, sheet.height - 1)
}

/** A scatter of small torn flecks, like high fair-weather cloud. */
function flecks(g: Brush, random: () => number, groups: number) {
  g.fillStyle = '#f4f8ff'
  for (let i = 0; i < groups; i++) {
    const azimuth = random() * SPAN, high = 5.5 + random() ** .95 * 24
    const x = column(azimuth), y = row(high)
    const size = 2.4 + random() ** 2.2 * 11
    g.globalAlpha = .72 + random() * .28
    const parts = 3 + Math.floor(random() * 9)
    for (let k = 0; k < parts; k++) {
      const dx = (random() - .5) * size * 7, dy = (random() - .5) * size * 1.3
      blob(g, x + dx, y + dy, size * (.4 + random() * .8), .42)
      if (random() < .5) blob(g, x + dx + size, y + dy - 2, size * .35, .6)
    }
  }
  g.globalAlpha = 1
}

function paint() {
  const canvas = document.createElement('canvas')
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const g = canvas.getContext('2d')!
  const random = chance(9137)
  flecks(g, random, 560)
  // (azimuth, base elevation, width, height), all in degrees. The first few
  // frame the harbour as seen from the top of the street.
  const banks = [
    [-13, .5, 11, 6.6], [-6, .3, 8, 2.8], [8.5, .4, 9, 5.4], [-28, .3, 9, 1.9], [-41, .2, 13, 2.6],
    [-55, .4, 8, 1.6], [22, .2, 12, 2.4], [-18, .1, 14, 1.1], [3, .1, 20, .9], [38, .3, 10, 3.4],
    [56, .2, 15, 2.2], [-74, .5, 16, 4.8], [80, .3, 12, 3.0],
  ]
  for (const [azimuth, base, width, height] of banks) heap(g, random, azimuth, base, width, height)
  const map = new CanvasTexture(canvas)
  map.colorSpace = SRGBColorSpace
  map.wrapS = RepeatWrapping
  map.magFilter = LinearFilter
  map.minFilter = LinearMipmapLinearFilter
  map.anisotropy = 4
  return map
}

export function sky(clock: Clock) {
  const material = new MeshBasicNodeMaterial({ side: BackSide, depthWrite: false, fog: false })
  const ray = positionLocal.normalize()
  const elevation = ray.y.asin().mul(180 / Math.PI)
  const azimuth = ray.x.atan(ray.z.negate()).mul(180 / Math.PI)
  const zenith = mix(vec3(.058, .266, .955), vec3(.022, .15, .73), smoothstep(16, 55, elevation))
  const middle = mix(vec3(.243, .515, .985), zenith, smoothstep(3.5, 16, elevation))
  const gradient = mix(vec3(.66, .84, 1), middle, smoothstep(-.6, 5.5, elevation))
  // The clouds drift slowly round the horizon.
  const u = azimuth.div(SPAN).add(clock.mul(.00012))
  const v = elevation.sub(LOW).div(HIGH - LOW)
  const clouds = texture(paint(), vec2(u, v.clamp(0, 1)))
  const present = clouds.a.mul(smoothstep(-.2, .35, elevation)).mul(float(1).sub(smoothstep(29, 31, elevation)))
  const clouded = mix(gradient, clouds.rgb.mul(1.04), present)
  // Glare: a warm core with a few faint spokes, placed where the picture wants it.
  const offset = vec2(azimuth.sub(13), elevation.sub(13.4))
  const away = offset.length()
  const spokes = offset.y.atan(offset.x).mul(9).sin().mul(.5).add(.5).pow(5)
  const fine = offset.y.atan(offset.x).mul(23).add(1.3).sin().mul(.5).add(.5).pow(9)
  const disc = float(1).sub(smoothstep(.42, .62, away))
  const glare = disc.add(away.mul(-.55).exp().mul(.55)).add(away.mul(-.13).exp().mul(spokes.mul(.16).add(fine.mul(.1))))
  material.colorNode = clouded.add(vec3(1, .9, .72).mul(glare))
  const dome = new Mesh(new SphereGeometry(4200, 48, 24), material)
  dome.name = 'Sky'
  dome.frustumCulled = false
  dome.renderOrder = 10
  return dome
}

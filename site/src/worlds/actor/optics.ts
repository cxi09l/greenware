import {
  Color, DataTexture, HalfFloatType, LinearFilter, LinearMipmapLinearFilter, Matrix4,
  PerspectiveCamera, Plane, RepeatWrapping, RGBAFormat, Texture, Vector3, Vector4, WebGLRenderTarget,
} from 'three'
import type { CharacterPasses } from '../../character-passes'
import type { Stage } from '../../world'

/** Four seamless noise channels. Store a signed surface gradient in red
 * and green, a longer swell and a fine stream-breakup field in blue and alpha. */
export function ripples() {
  const n = 256, size = n * n
  let state = 5039
  const random = () => ((state = Math.imul(16807, state) >>> 0) / 4294967296 - .5)
  function octave(scale: number, gain: number, field: Float32Array) {
    const m = n / scale
    const tile = Float32Array.from({ length: m * m }, random)
    const at = (x: number, y: number) => tile[(x % m) + (y % m) * m]
    for (let i = 0; i < size; i++) {
      const x = (i % n) / scale, y = Math.floor(i / n) / scale
      const x0 = Math.floor(x), y0 = Math.floor(y)
      let u = x - x0, v = y - y0
      u *= u * (3 - 2 * u)
      v *= v * (3 - 2 * v)
      field[i] += gain * ((1 - v) * ((1 - u) * at(x0, y0) + u * at(x0 + 1, y0))
        + v * ((1 - u) * at(x0, y0 + 1) + u * at(x0 + 1, y0 + 1)))
    }
  }
  const coarse = new Float32Array(size), fine = new Float32Array(size)
  for (const [k, a] of [[64, .61], [32, .46], [16, .27], [8, .16], [4, .09], [2, .05]]) octave(k, a, coarse)
  for (const [k, a] of [[16, .44], [8, .34], [4, .32], [2, .23], [1, .15]]) octave(k, a, fine)
  const pixels = new Uint8Array(4 * size)
  const sample = (x: number, y: number) => {
    const j = ((x + n) % n) + ((y + n) % n) * n
    return coarse[j] + .22 * fine[j]
  }
  const byte = (x: number) => Math.max(0, Math.min(255, Math.round(127.5 + 255 * x)))
  for (let i = 0; i < size; i++) {
    const x = i % n, y = Math.floor(i / n)
    pixels[4 * i] = byte(4.5 * (sample(x + 1, y) - sample(x - 1, y)))
    pixels[4 * i + 1] = byte(4.5 * (sample(x, y + 1) - sample(x, y - 1)))
    pixels[4 * i + 2] = byte(coarse[i])
    pixels[4 * i + 3] = byte(fine[i])
  }
  const map = new DataTexture(pixels, n, n, RGBAFormat)
  map.wrapS = map.wrapT = RepeatWrapping
  map.magFilter = LinearFilter
  map.minFilter = LinearMipmapLinearFilter
  map.generateMipmaps = true
  map.needsUpdate = true
  return map
}

/** Reflect the central causeway only. Raise an oblique near plane just
 * above the top stone so the reverse pass never sees under the floor. */
export function wetReflection(stage: Stage, noise: Texture, passes?: CharacterPasses) {
  const { renderer, camera, scene } = stage
  const active = !stage.low && !stage.mobile && renderer.extensions.has('EXT_color_buffer_float')
  const target = active ? new WebGLRenderTarget(640, 384, { type: HalfFloatType, depthBuffer: true }) : null
  const projection = new Matrix4()
  const texture = { value: noise }
  const weight = { value: 0 }
  const observer = new PerspectiveCamera()
  const plane = new Plane(), forward = new Vector3(), q = new Vector4(), p = new Vector4()
  const clear = new Color()
  function capture() {
    if (!target || camera.position.y <= .06) {
      weight.value = 0
      return
    }
    camera.updateMatrixWorld()
    observer.position.copy(camera.position)
    observer.position.y *= -1
    camera.getWorldDirection(forward)
    forward.y *= -1
    observer.up.set(0, 1, 0).applyQuaternion(camera.quaternion)
    observer.up.set(-observer.up.x, observer.up.y, -observer.up.z)
    observer.lookAt(forward.add(observer.position))
    observer.near = camera.near
    observer.far = camera.far
    observer.updateMatrixWorld()
    const matrix = observer.projectionMatrix.copy(camera.projectionMatrix)
    const e = matrix.elements
    plane.setComponents(0, 1, 0, -.005).applyMatrix4(observer.matrixWorldInverse)
    p.set(plane.normal.x, plane.normal.y, plane.normal.z, plane.constant)
    q.set((Math.sign(p.x) + e[8]) / e[0], (Math.sign(p.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14])
    const product = p.dot(q)
    if (product <= .001) { weight.value = 0; return }
    p.multiplyScalar(2 / product)
    e[2] = p.x; e[6] = p.y; e[10] = p.z + 1; e[14] = p.w
    observer.projectionMatrixInverse.copy(matrix).invert()
    projection.multiplyMatrices(matrix, observer.matrixWorldInverse)
    const oldTarget = renderer.getRenderTarget(), auto = renderer.shadowMap.autoUpdate
    const oldXR = renderer.xr.enabled, alpha = renderer.getClearAlpha()
    renderer.getClearColor(clear)
    texture.value = noise
    weight.value = 0
    try {
      renderer.xr.enabled = false
      renderer.shadowMap.autoUpdate = false
      renderer.setRenderTarget(target)
      renderer.clear()
      passes?.reflect(observer, camera)
      renderer.render(scene, observer)
    } finally {
      renderer.setRenderTarget(oldTarget)
      renderer.setClearColor(clear, alpha)
      renderer.shadowMap.autoUpdate = auto
      renderer.xr.enabled = oldXR
    }
    texture.value = target.texture
    weight.value = 1
  }
  return { texture, projection: { value: projection }, weight, capture, dispose: () => target?.dispose() }
}

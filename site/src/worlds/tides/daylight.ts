import { DirectionalLight, FogExp2, HemisphereLight, MathUtils, PointLight, UnsignedByteType, Vector3 } from 'three'
import type { Stage } from '../../world'
import { weather } from './clouds'

export const east = new Vector3(1, .521, .32).normalize()

export function daylight({ scene, renderer, camera, low, mobile }: Stage) {
  const preview = low || mobile
  const exposure = renderer.toneMappingExposure
  const dome = weather(renderer, east, preview)
  // PMREM needs a half-float render target. In the absence of one, keep
  // the visible sky and its reflection, with hemisphere fill on the stone.
  const limited = dome.texture.type === UnsignedByteType
  scene.background = dome.texture
  scene.environment = limited ? null : dome.texture
  scene.fog = new FogExp2(0xe8c6a0, .0037)
  const direct = new DirectionalLight(0xffe3ba, low ? 2.45 : 10.8)
  direct.position.copy(east).multiplyScalar(103)
  direct.castShadow = !low
  const resolution = mobile ? 1536 : 3072
  direct.shadow.mapSize.set(resolution, resolution)
  Object.assign(direct.shadow.camera, { left: -47, right: 47, bottom: -47, top: 47, near: 5, far: 192 })
  direct.shadow.bias = -.00008
  direct.shadow.normalBias = .022
  direct.shadow.radius = 2.3
  direct.shadow.camera.updateProjectionMatrix()
  direct.shadow.autoUpdate = false
  direct.shadow.needsUpdate = true
  const fill = limited ? new HemisphereLight(0xfff3ec, 0xd6c2b6, .79)
                       : new HemisphereLight(0xffdfc8, 0xf1bc89, .19)
  scene.add(direct, fill)
  if (limited) {
    const reflected = new DirectionalLight(0xc7ddff, .64)
    reflected.position.set(-1, .52, -.46)
    scene.add(reflected)
  }
  function bounce(x: number, y: number, z: number, colour: number, power: number, reach = 19) {
    const l = new PointLight(colour, power, reach, 2)
    l.position.set(x, y, z)
    scene.add(l)
  }
  bounce(1.7, 7.4, 11.12, 0xffdbb0, 51)
  bounce(-3.6, 8.5, -7.3, 0xffcf90, 115)
  if (!low) {
    bounce(10.47, 7.48, 2.35, 0xffcc88, 39)
    bounce(-9.71, 6.62, -3.4, 0xffeadc, 22)
    bounce(3.81, 11.52, -16.14, 0xffdec1, 67)
  }
  if (!preview) {
    bounce(-7.41, 6.38, 12.88, 0xffffff, 11)
    bounce(8.11, 7.71, 12.53, 0xffdaa4, 19)
    bounce(.26, 5.83, -6.22, 0xffcd83, 18, 11)
  }
  function update() {
    const p = camera.position
    const outside = Math.max(Math.abs(p.x) - 13.7, Math.abs(p.z) - 20.5, p.y - 14)
    const mix = MathUtils.smoothstep(outside, -1, 5.5)
    direct.intensity = low ? MathUtils.lerp(1.35, 3.4, mix) : MathUtils.lerp(15.2, 8.45, mix)
    renderer.toneMappingExposure = MathUtils.lerp(.951, low ? .93 : .757, mix)
    scene.backgroundIntensity = MathUtils.lerp(4.25, 1.07, mix) * (limited ? 2 : 1)
    if (limited) fill.intensity = MathUtils.lerp(.76, 1.15, mix)
    scene.environmentIntensity = MathUtils.lerp(low ? .247 : .205, .438, mix)
  }
  function dispose() {
    renderer.toneMappingExposure = exposure
    dome.texture.dispose()
    dome.dispose()
  }
  return { update, dispose }
}

import { Mesh, MeshStandardMaterial } from 'three'
import type { Stage } from '../../world'
import { mirrorShader, type Mirror } from './reflection'

// Integrate the parabolic density over the visible chord of a light shaft.
// Projecting the viewing segment back onto the window reduces a 3D cylinder
// intersection to a segment against an ellipse. The hit surface ends the ray.
const shafts = /* glsl */ `
float tideChord(vec2 p, vec2 ray, float dist, vec2 centre, vec2 radius) {
  vec2 a = (p - centre) / radius, b = ray / radius;
  float inv = 1. / max(dot(b,b), .0000001);
  float mid = -dot(a,b) * inv;
  vec2 offset = a + b * mid;
  float peak = max(0., 1. - dot(offset,offset));
  float span = sqrt(peak * inv);
  vec2 s = clamp((vec2(0., dist) - mid) / max(.00001, span), -1., 1.);
  return peak * span * (s.y - s.x) * (1. - (dot(s,s) + s.x*s.y) / 3.);
}

vec3 tideHaze(vec3 rgb, vec3 world) {
  vec3 ray = world - cameraPosition;
  float dist = max(.0001, length(ray));
  ray /= dist;
  vec3 safeRay = mix(max(ray, vec3(.00001)), min(ray, vec3(-.00001)), lessThan(ray, vec3(0.)));
  vec3 nearBox = (vec3(-13.7, .0, -21.) - cameraPosition) / safeRay;
  vec3 farBox = (vec3(14.34, 16.8, 21.) - cameraPosition) / safeRay;
  vec3 lo = min(nearBox, farBox), hi = max(nearBox, farBox);
  float start = max(0., max(lo.x, max(lo.y, lo.z)));
  float stop = min(dist, min(hi.x, min(hi.y, hi.z)));
  if (stop <= start) return rgb;
  float path = stop - start;
  vec3 origin = cameraPosition + start * ray;
  vec2 slope = vec2(.521, .32);
  vec2 p = origin.yz + (14.34 - origin.x) * slope;
  vec2 d = ray.yz - ray.x * slope;
  // Six east-facing clerestories. Nested shafts follow the open lights
  // between the bronze bars at the lion, compass, stair, griffin and drum.
  float beam = tideChord(p, d, path, vec2(8.76, 10.5), vec2(2.31, 1.92));
  beam += tideChord(p, d, path, vec2(8.82, 3.5), vec2(2.17, 1.95));
  beam += tideChord(p, d, path, vec2(9.06, -3.5), vec2(2.28, 1.91));
  beam += tideChord(p, d, path, vec2(8.9, -10.5), vec2(2.08, 1.8));
  #ifndef TIDE_MOBILE
    beam += tideChord(p, d, path, vec2(8.7, 17.5), vec2(2.21, 1.78));
    beam += tideChord(p, d, path, vec2(8.8, -17.5), vec2(2.21, 1.78));
    beam += .86 * tideChord(p, d, path, vec2(7.68, 10.77), vec2(.95, .43));
    beam += .83 * tideChord(p, d, path, vec2(8.685, 10.25), vec2(1.43, .39));
    beam += .92 * tideChord(p, d, path, vec2(7.83, -3.21), vec2(1.03, .4));
    beam += .86 * tideChord(p, d, path, vec2(10.477, -4.55), vec2(.75, .43));
    beam += .69 * tideChord(p, d, path, vec2(8.95, -9.654), vec2(1.22, .43));
  #endif
  float forward = max(0., dot(ray, normalize(vec3(1., slope))));
  float dust = 1. - exp(-.0025 * path);
  float glow = (1. - exp(-.014 * beam)) * (.52 + .86 * forward * forward);
  vec3 warm = vec3(1., .59, .326);
  return mix(rgb, warm * .304, dust) + warm * glow;
}`

const polish = /* glsl */ `
  vec3 N = (vec4(normal, 0.) * viewMatrix).xyz;
  float grazing = 1. - clamp(dot(normal, normalize(vViewPosition)), 0., 1.);
  float polish = (.043 + .284 * pow(grazing, 3.)) * (1. - .57 * roughnessFactor);
  outgoingLight = reflectGallery(outgoingLight, tidePoint, N.xz * .024, 1.5 + 5.9 * roughnessFactor, polish);
`

export function surfaces({ scene, renderer, mobile, low }: Stage, reflect: Mirror) {
  const handled = new Set<MeshStandardMaterial>()
  const anisotropy = Math.min(low ? 2 : mobile ? 4 : 8, renderer.capabilities.getMaxAnisotropy())
  scene.traverse(obj => {
    if (!(obj instanceof Mesh)) return
    obj.castShadow = obj.receiveShadow = !low
    for (const m of Array.isArray(obj.material) ? obj.material : [obj.material]) {
      if (!(m instanceof MeshStandardMaterial) || handled.has(m)) continue
      handled.add(m)
      for (const texture of [m.map, m.normalMap, m.roughnessMap, m.metalnessMap, m.aoMap]) {
        if (texture) texture.anisotropy = anisotropy
      }
      if (low) continue
      const floor = reflect.enabled && (m.name === 'paving' || m.name === 'mosaic')
      const key = m.customProgramCacheKey()
      const compile = m.onBeforeCompile
      m.customProgramCacheKey = () => key + '/tides/' + (floor ? 'polish' : mobile ? 'mobile' : 'haze')
      m.onBeforeCompile = function (shader, webgl) {
        compile.call(this, shader, webgl)
        if (floor) Object.assign(shader.uniforms, reflect.uniforms)
        shader.fragmentShader = shader.fragmentShader
          .replace('#include <common>', [
            '#include <common>', mobile ? '#define TIDE_MOBILE' : '', shafts, floor ? mirrorShader : '',
          ].join('\n'))
          .replace('#include <opaque_fragment>', [
            'vec3 tidePoint = cameraPosition - (vec4(vViewPosition, 0.) * viewMatrix).xyz;',
            floor ? polish : '',
            'outgoingLight = tideHaze(outgoingLight, tidePoint);',
            '#include <opaque_fragment>',
          ].join('\n'))
      }
      m.needsUpdate = true
    }
  })
}

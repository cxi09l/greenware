import { Mesh, PlaneGeometry, ShaderMaterial, Uniform, UniformsLib, UniformsUtils } from 'three'
import type { Stage } from '../../world'
import survey from '../../data/tides.json'
import { east } from './daylight'
import { mirrorShader, type Mirror } from './reflection'

// Each wave band carries height and its two spatial derivatives. The same
// long swells move the surface and turn the normal at the waterline.
const waves = /* glsl */ `
uniform float tideTime;
varying vec3 waterPoint;
vec3 kernel(vec2 cell, vec2 p) {
  vec3 h = fract(cell.xyx * vec3(.1031, .11369, .13787));
  h += dot(h, h.yzx + 13.83);
  float a = (h.x + h.y) * h.z;
  vec2 g = normalize(abs(fract(vec2(a, a + .25)) - .5) - .25);
  float f = max(0., .5 - dot(p, p));
  float k = dot(g, p);
  return (f * f * f) * vec3(f * k, f * g - 8. * k * p);
}
// Compact gradient kernels on a triangular lattice. There is no repeated
// normal tile and a single heading cannot produce parallel lines.
vec3 field(vec2 p) {
  vec2 i = floor(p + dot(p, vec2(.3660254)));
  vec2 q = p - i + dot(i, vec2(.2113249));
  vec2 side = q.x > q.y ? vec2(1., 0.) : vec2(0., 1.);
  return 82. * (kernel(i, q) + kernel(i + side, q - side + .2113249)
    + kernel(i + 1., q - .5773503));
}
vec3 band(vec2 p, vec2 wind, float stretch, float k, float speed, float height) {
  vec2 side = stretch * vec2(-wind.y, wind.x);
  vec2 pos = k * vec2(dot(p, wind), dot(p, side));
  vec3 f = field(pos + vec2(speed * tideTime, 7.18 * k));
  return height * vec3(f.x, k * (wind * f.y + side * f.z));
}
vec3 swell(vec2 p) {
  return band(p, vec2(.925, .38), .55, .086, .193, .103)
       + band(p, vec2(.47, -.883), .67, .153, .247, .067);
}
`

const vertexShader = /* glsl */ `
${waves}
#include <shadowmap_pars_vertex>
void main() {
  waterPoint = (modelMatrix * vec4(position, 1.)).xyz;
  #ifndef TIDE_LITE
    float radius = max(abs(waterPoint.x), abs(waterPoint.z));
    waterPoint.y += swell(waterPoint.xz).x * (1. - smoothstep(47., 86., radius));
  #endif
  #if defined(USE_SHADOWMAP) && NUM_DIR_LIGHT_SHADOWS > 0
    vDirectionalShadowCoord[0] = directionalShadowMatrix[0] * vec4(waterPoint, 1.);
  #endif
  gl_Position = projectionMatrix * viewMatrix * vec4(waterPoint, 1.);
}`

const fragmentShader = /* glsl */ `
${waves}
#include <common>
#include <shadowmap_pars_fragment>
uniform vec3 tideLight;
uniform sampler2D tideDome;
uniform float tideSky;
uniform float tideMean;
#ifdef TIDE_REFLECT
  ${mirrorShader}
#else
// Phones and machines without a floating-point mirror can still pick up
// stone and copper from the quay and hall. Intersect the reflected ray
// with their envelopes in plan, then shade by the height it struck.
vec2 nonzero(vec2 v) {
  return mix(vec2(-1.), vec2(1.), step(vec2(0.), v)) * max(abs(v), vec2(.0001));
}
vec4 masonry(vec2 p, vec3 ray, vec2 halfSize, float cut) {
  vec2 safe = nonzero(ray.xz);
  vec2 lo = (-halfSize - p) / safe;
  vec2 hi = (halfSize - p) / safe;
  vec2 entry = min(lo, hi);
  vec2 exitAt = max(lo, hi);
  float near = max(entry.x, entry.y);
  float far = min(exitAt.x, exitAt.y);
  // Clip the four corners in diagonal coordinates.
  if (cut > 0.) {
    vec2 d = nonzero(vec2(ray.x + ray.z, ray.x - ray.z));
    vec2 q = vec2(p.x + p.y, p.x - p.y);
    float edge = halfSize.x + halfSize.y - cut;
    lo = (-edge - q) / d;
    hi = (edge - q) / d;
    vec2 first = min(lo, hi), last = max(lo, hi);
    near = max(near, max(first.x, first.y));
    far = min(far, min(last.x, last.y));
  }
  float hit = smoothstep(.0, 2., far - max(near, 0.));
  float lit = entry.x > entry.y ? -sign(safe.x) : -.38 * sign(safe.y);
  vec2 strike = p + max(near, 0.) * ray.xz;
  float across = entry.x > entry.y ? strike.y : strike.x;
  if (near > max(entry.x, entry.y)) lit = dot(sign(strike), tideLight.xz) * .7071;
  return vec4(max(near, 0.) * max(.013, ray.y), hit, max(0., lit), across);
}
vec3 bank(vec3 colour, vec2 p, vec3 ray, float fresnel) {
  vec4 hall = masonry(p, ray, vec2(14.3, 22.3), 0.);
  vec4 quay = masonry(p, ray, vec2(24.31, 42.81), 5.5);
  float amount = .057 + .687 * sqrt(fresnel);
  vec3 stone = vec3(1.04, .86, .62);
  vec3 copper = vec3(.055, .127, .108);
  vec3 wall = mix(stone, copper, smoothstep(12.4, 14.2, hall.x));
  float bay = abs(fract(hall.w / 6.79 + .5) - .5);
  float window = (1. - smoothstep(.104, .216, bay)) * smoothstep(5., 6., hall.x)
    * (1. - smoothstep(9.7, 11.7, hall.x));
  wall *= (.15 + hall.z) * (.9 - .76 * window);
  colour = mix(colour, wall, amount * hall.y * (1. - smoothstep(16., 22., hall.x)));
  vec3 rim = mix(vec3(.081, .14, .135), stone, smoothstep(.49, 1.5, quay.x));
  float pier = abs(fract(quay.w / 6.79 + .5) - .5);
  float cap = smoothstep(.74, .97, quay.x) * (1. - smoothstep(1.15, 1.53, quay.x));
  rim *= (.13 + .79 * quay.z) * (.31 + .69 * smoothstep(.08, .171, pier)) * (1. + .65 * cap);
  return mix(colour, rim, amount * quay.y * (1. - smoothstep(1.32, 2.71, quay.x)));
}
#endif
vec3 dome(vec3 dir, float blur) {
  vec2 uv = vec2(atan(dir.z, dir.x) / 6.2831853, asin(clamp(dir.y, -1., 1.)) / 3.14159265) + .5;
  return textureLod(tideDome, uv, blur).rgb * tideSky;
}
// Filter wave bands by projected width. Unresolved highlights merge into
// a broad glint to keep the distant surface steady under camera motion.
float visible(float cycles) {
  return 1. - smoothstep(.107, .4, cycles);
}
vec2 ripple(vec2 p, vec2 wind, float stretch, float k, float speed, float height, float pixel) {
  float gain = visible(k * pixel);
  if (gain <= 0.) return vec2(0.);
  return gain * band(p, wind, stretch, k, speed, height).yz;
}
// Signed distance to the chamfered quay and the shoulders of its piers.
float coast(vec2 p) {
  vec2 q = abs(p);
  float rim = max(max(q.x - 24.31, q.y - 42.81), .707107 * (q.x + q.y - 61.62));
  float anchor = min(5., floor(q.y / 6.79 + .5)) * 6.79;
  vec2 edge = vec2(q.x - 24.741, abs(q.y - anchor) - .805);
  return min(rim, min(0., max(edge.x, edge.y)) + length(max(edge, vec2(0.))));
}
void main() {
  vec3 viewDir = normalize(cameraPosition - waterPoint);
  float dist = distance(cameraPosition, waterPoint);
  vec2 p = waterPoint.xz;
  vec2 dx = dFdx(p), dy = dFdy(p);
  float major = max(length(dx), length(dy));
  float area = sqrt(abs(dx.x * dy.y - dx.y * dy.x));
  float width = mix(area, major, .44);
  float shore = max(0., coast(p));
  float t = tideTime;
  vec3 sea = swell(p);
  vec3 gust = field(p * .028 + vec2(.037 * t, 3.19));
  vec2 drift = p + .86 * sea.yz + .047 * gust.yz;
  vec2 waves = ripple(drift, vec2(.998, .063), .375, .331, .372, .033, width)
    + ripple(drift, vec2(.714, .7), .57, .682, .527, .014, width)
    + ripple(drift, vec2(.966, -.258), .42, 1.39, .816, .0062, width);
  vec2 waveShape = waves;
  waves += ripple(drift, vec2(.51, .86), .655, 2.66, 1.03, .0029, width);
  #ifndef TIDE_LITE
    waves += ripple(drift, vec2(.913, -.408), .493, 5.68, 1.41, .00104, width)
      + ripple(drift, vec2(.883, .47), .61, 11.72, 1.89, .000395, width);
  #endif
  vec2 slope = sea.yz * visible(width * .12) + waves * (1.23 + .63 * gust.x);
  vec3 n = normalize(vec3(-slope.x, 1., -slope.y));
  vec3 R = reflect(-viewDir, n);
  float facing = clamp(dot(n, viewDir), 0., 1.);
  float fresnel = .025 + .963 * pow(1. - facing, 4.6);
  float light = 1.;
  #if defined(USE_SHADOWMAP) && NUM_DIR_LIGHT_SHADOWS > 0
    DirectionalLightShadow key = directionalLightShadows[0];
    light = getShadow(directionalShadowMap[0], key.shadowMapSize, key.shadowIntensity,
                      key.shadowBias, key.shadowRadius * 1.83, vDirectionalShadowCoord[0]);
  #elif !defined(TIDE_REFLECT)
    vec4 blocker = masonry(p, tideLight, vec2(14.3, 22.3), 0.);
    light -= blocker.y * (1. - smoothstep(15., 22., blocker.x));
  #endif

  // Shelf water over the submerged foot of the masonry. Light shafts
  // converge where the refracted wave fronts meet in the shallows.
  float shallows = exp(-.094 * shore);
  float seabed = field(.046 * p + slope * .37).x;
  vec3 body = mix(vec3(.006, .062, .121), vec3(.017, .231, .258),
                  clamp(.17 + .62 * shallows + .24 * seabed + .112 * gust.x, 0., 1.));
  body *= (.55 + .45 * light) * (1. + 1.54 * sea.x + .77 * slope.x);
  if (shore < 19. && width < .28) {
    vec2 ray = p + 1.22 * sea.yz + .91 * slope;
    float a = field(.69 * ray + vec2(.18 * t, .28)).x;
    float b = field(.83 * ray.yx + vec2(-1.82, -.107 * t)).x;
    float focus = 1. - smoothstep(.03, .28, min(abs(a), abs(b + .3 * a)));
    float reach = (1. - smoothstep(4., 19., shore)) * visible(1.62 * width);
    #ifdef TIDE_LITE
      reach *= .42;
    #endif
    body += vec3(.037, .097, .083) * light * reach * focus * focus * (.47 + .4 * b);
  }
  // Pool neighbouring sky directions at grazing angles. Reflected cirrus
  // should resolve as broad silver glints below the distant horizon.
  float radius = mix(.0063, .027, smoothstep(.024, .46, major));
  float mip = max(.0, log2(float(textureSize(tideDome, 0).x) * radius));
  vec3 env = dome(vec3(R.x, abs(R.y), R.z), mip);
  vec3 haze = mix(vec3(.8, .824, .858), vec3(.057, .215, .441), sqrt(abs(R.y)));
  float cloud = mix(.45, .14, smoothstep(.018, .39, major));
  vec3 sky = mix(haze, min(env, vec3(3.)), cloud);
  sky = mix(sky, min(sky, vec3(.55, .63, .7)), .68 * (1. - light));
  vec3 colour = mix(body, sky * .92, fresnel);
  #ifdef TIDE_REFLECT
    // The mirror is at mean sea level. Bend the reflected image in the
    // viewer's horizontal and depth directions as each crest passes.
    // Filter just the finest ripples in the mirror to limit flicker.
    vec2 shape = sea.yz * visible(width * .12) + (1.08 + .54 * gust.x) * mix(waveShape, waves, .45);
    vec2 bend = vec2(dot(shape, vec2(viewDir.z, -viewDir.x)), dot(shape, viewDir.xz));
    float blur = 1.11 + 1.2 * (1. - smoothstep(.09, .61, viewDir.y));
    vec3 anchor = vec3(p.x, tideMean, p.y);
    colour = reflectGallery(colour, anchor, bend * vec2(.163, .354),
      blur, .171 + .776 * sqrt(fresnel));
  #else
    vec3 ray = normalize(vec3(R.xz - .41 * slope, R.y).xzy);
    colour = bank(colour, p, ray, fresnel);
  #endif
  float bright = max(0., dot(R, tideLight));
  float sharpness = mix(830., 69., smoothstep(.017, .45, width));
  colour += vec3(1., .846, .63) * light * (.0064 * sharpness * pow(bright, sharpness) + .17 * pow(bright, 29.));
  colour *= .6 + .4 * smoothstep(.04, 1.29, shore);
  if (shore < 1.96) {
    // Water caught by each pier runs off in arcs. Thin, aerated edges
    // break apart further than the milky body of the wash.
    vec2 wet = p + .59 * sea.yz + vec2(.051, -.077) * t;
    float churn = field(wet * 1.71).x;
    float fleck = field(wet * 5.86 + .37 * churn).x * visible(width * 3.9);
    float spray = .58 * churn + .31 * fleck;
    #ifndef TIDE_LITE
      spray += .23 * field(wet * 18.4 + .37 * fleck).x * visible(width * 9.9);
    #endif
    float reach = .148 + 1.72 * sea.x + .28 * spray;
    float line = abs(shore - reach - .18 + .23 * fleck);
    float fringe = 1. - smoothstep(.0, .052 + .12 * max(0., churn), line);
    float froth = 1. - smoothstep(reach - .09, reach + .26, shore);
    float cover = smoothstep(-.32, .35, spray + .29 - shore * .88);
    float seafoam = cover * min(1., froth + .52 * fringe);
    vec3 bubbles = vec3(.7, .826, .836) * (.37 + .63 * light) * (.85 + .26 * fleck);
    colour = mix(colour, bubbles, seafoam * .9);
  }
  // The last ring of sea meets the very same dome texel as the background.
  float mist = 1. - exp(-dist * dist * .0000053);
  colour = mix(colour, vec3(.804, .847, .883), mist);
  gl_FragColor = vec4(mix(colour, dome(-viewDir, .0), smoothstep(410., 645., dist)), 1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`

function surface(lite: boolean) {
  if (lite) return new PlaneGeometry(1500, 1500)
  // Submetre cells beside the quay. The distant, level sea needs few vertices.
  const grid = new PlaneGeometry(1500, 1500, 210, 210)
  const points = grid.attributes.position
  const space = (v: number) => v * (.09 + .91 * (v / 750) ** 10)
  for (let i = 0; i < points.count; i++) points.setXY(i, space(points.getX(i)), space(points.getY(i)))
  return grid
}

export function sea({ scene, mobile, low }: Stage, reflection: Mirror) {
  const time = new Uniform(0)
  const brightness = new Uniform(1)
  const defines: Record<string, string> = {}
  if (reflection.enabled) defines.TIDE_REFLECT = '1'
  if (mobile || low) defines.TIDE_LITE = '1'
  const sheet = new Mesh(surface(mobile || low), new ShaderMaterial({
    uniforms: {
      ...UniformsUtils.clone(UniformsLib.lights),
      tideTime: time, tideLight: new Uniform(east), tideDome: new Uniform(scene.environment ?? scene.background),
      tideMean: new Uniform(survey.ocean), tideSky: brightness, ...reflection.uniforms,
    },
    lights: true, defines, vertexShader, fragmentShader,
  }))
  sheet.name = 'Tidal water'
  sheet.rotation.x = -Math.PI / 2
  sheet.position.y = survey.ocean
  sheet.renderOrder = 1
  sheet.receiveShadow = true
  sheet.onBeforeRender = () => { brightness.value = scene.backgroundIntensity }
  scene.add(sheet)
  return (dt: number) => { time.value += dt }
}

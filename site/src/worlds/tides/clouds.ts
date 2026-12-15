import {
  Data3DTexture, EquirectangularReflectionMapping, HalfFloatType, LinearFilter, LinearSRGBColorSpace,
  LinearMipmapLinearFilter, Mesh, NoBlending, OrthographicCamera, PlaneGeometry, RepeatWrapping,
  RGFormat, ShaderMaterial, UnsignedByteType, Vector3, WebGLRenderer, WebGLRenderTarget,
} from 'three'

// A periodic volume supplies both fine turbulence and larger rounded lobes.
// Scatter the nearby centres once so the sun and eye rays share the same field.
function plume() {
  const n = 64, mask = n - 1
  let seed = 796311
  function unit() {
    seed ^= seed << 13
    seed ^= seed >>> 17
    seed ^= seed << 5
    return (seed >>> 0) / 4294967296
  }
  const data = new Uint8Array(2 * n ** 3)
  for (let i = 0; i < data.length; i += 2) data[i] = unit() * 256
  for (let id = 0; id < 512; id++) {
    const x = 8 * ((id & 7) + unit())
    const y = 8 * (((id >> 3) & 7) + unit())
    const z = 8 * ((id >> 6) + unit())
    const scale = 255 / (5.7 + 2.15 * unit()) ** 2
    for (let k = Math.floor(z) - 7; k <= z + 8; k++) {
      for (let j = Math.floor(y) - 7; j <= y + 8; j++) {
        const d = 255 - scale * ((j-y) ** 2 + (k-z) ** 2)
        if (d <= 0) continue
        const row = n * ((j & mask) + n * (k & mask))
        for (let i = Math.floor(x) - 7; i <= x + 8; i++) {
          const a = (row + (i & mask)) * 2 + 1
          data[a] = Math.max(data[a], d - scale * (i-x) ** 2)
        }
      }
    }
  }
  const texture = new Data3DTexture(data, n, n, n)
  texture.format = RGFormat
  texture.wrapS = texture.wrapT = texture.wrapR = RepeatWrapping
  texture.minFilter = texture.magFilter = LinearFilter
  texture.needsUpdate = true
  return texture
}

const vertexShader = /* glsl */ `
varying vec2 skyUV;
void main() {
  skyUV = uv;
  gl_Position = vec4(position.xy, 0., 1.);
}`

const fragmentShader = /* glsl */ `
varying vec2 skyUV;
uniform highp sampler3D turbulence;
uniform vec3 sun;
const vec3 day = vec3(1., .88, .726);
const vec3 salt = vec3(.804, .847, .883);

float field(vec3 p) { return textureLod(turbulence, (p+.5)/64., 0.).r; }
float tuft(vec3 p) { return textureLod(turbulence, p/8., 0.).g; }
float bank(vec2 p) { return max(0., 1.-dot(p,p)); }

// Positions are kilometres above the sea. Moist air lifts along a broken
// front. The cool lower boundary is much flatter than the sunlit crowns.
float cloud(vec3 p, bool detail) {
  if (p.y < .52 || p.y > 2.78) return 0.;
  vec2 q = p.xz + vec2(.18,-.064) * (p.y - .7);
  float base = field(vec3(q*mat2(.191,.101,-.101,.191),12.48));
  float b = field(vec3(q*.45,27.23));
  q += .89 * (vec2(base,b)-.5);
  float lift = max(bank((q-vec2(1.89,-9.05))/vec2(2.69,2.01)),
               max(bank((q-vec2(7.81,-4.92))/vec2(2.76,1.93)),
                   bank((q-vec2(-3.81,-7.10))/vec2(2.65,1.93))));
  float cover = .64*base + .36*b + .28*lift;
  float range = length(q);
  cover *= smoothstep(2.03,4.85,range);
  if (cover < .39) return 0.;
  float floorKm = .565 + .22*b - .065*smoothstep(12.,24.,range);
  float ceiling = mix(.17,2.29,smoothstep(.355,1.04,cover));
  float h = (p.y-floorKm) / ceiling;
  if (h <= 0. || h > 1.) return 0.;
  vec3 w = vec3(q.x, p.y*1.08, q.y);
  w += .237 * (vec3(field(w*1.11),field(w*1.76+3.8),field(w*1.43-12.1))-.5);
  float roll = tuft(w * 1.21 + vec3(.51,.76,.1));
  float puff = tuft(w * 2.69 + 4.23);
  float erosion = .359*roll + .184*puff + .121*field(w*5.65);
  float profile = smoothstep(.0,.176,h) * (1.-smoothstep(.229,.987,h));
  float density = cover + erosion + .395*profile - 1.29 - .34*smoothstep(.71,1.,h);
  if (density < -.135) return 0.;
  if (detail) {
    density += .094*(tuft(w*7.27)-.61)+.08*(field(w*11.8)-.5);
    #ifndef SKY_LITE
      density += .077 * (field(w*29.55)-.5) + .033 * (field(w*72.81)-.5);
    #endif
  }
  return smoothstep(-.05,.125,density) * smoothstep(.0,.112,h);
}

// Integrate the sunward path at successively larger intervals. The second
// exponential approximates light scattered into a deeply shaded parcel.
vec3 scatter(vec3 p, float forward) {
  float thickness = .121 * cloud(p + .065 * sun, false)
                  + .24  * cloud(p + .236 * sun, false)
                  + .42  * cloud(p + .552 * sun, false);
  #ifndef SKY_LITE
    thickness += .78 * cloud(p + 1.14 * sun, false);
  #endif
  float sky = smoothstep(.68,2.03,p.y);
  vec3 ambient = mix(vec3(.151,.195,.262),vec3(.384,.483,.632),sky);
  float direct = exp(-8.1 * thickness);
  float diffuse = exp(-1.71 * thickness);
  return ambient + vec3(.275,.303,.336) * diffuse +
         day * direct * (1.06 + 3.5 * forward + 1.64 * sky);
}

float cirrus(vec3 ray) {
  // An upper, wind-sheared layer seen through the gaps in the cumulus.
  // Eddies bend the streaks in different directions before they thin out.
  vec2 q = ray.xz / (.185+ray.y);
  q *= mat2(.914,.406,-.406,.914);
  float wind = smoothstep(.34,.73,field(vec3(1.17*q,39.57)));
  q += .81 * vec2(field(vec3(.84*q,27.48)), field(vec3(1.19*q,5.24)));
  q += .133 * vec2(field(vec3(2.49*q,26.4)), field(vec3(2.93*q,41.29)));
  vec3 p = vec3(q*vec2(1.85,6.28),19.47);
  float f = .4*field(p) + .33*field(p*2.49) + .19*field(4.86*p) + .08*field(8.57*p);
  return smoothstep(.433,.797,f)*wind*smoothstep(.114,.323,ray.y)*.196;
}

vec3 radiance(vec3 ray) {
  float up = ray.y;
  if (up <= .0) return mix(salt,vec3(.056,.139,.17),smoothstep(.135,.41,-up));
  float cosine = max(0.,dot(ray,sun));
  float forward = pow(cosine, 13.);
  float mist = 1.-exp(-31.*up);
  vec3 clear = mix(vec3(.223,.505,.865),vec3(.05,.169,.422),sqrt(up));
  vec3 sky = mix(salt,clear,mist);
  sky += day * (.261*pow(cosine,7.) + .799*pow(cosine,93.)) * mist;
  sky = mix(sky, vec3(1.26,1.26,1.22), cirrus(ray));
  sky += day * (5.24*pow(cosine,430.) + 26.*pow(cosine,3850.)
                + 87.*smoothstep(.999971,.999995,cosine));

  if (up < .021 || up > .837) return sky;
  #ifdef SKY_LITE
    const float stepKm = .198;
    const int march = 118;
  #else
    const float stepKm = .102;
    const int march = 230;
  #endif
  // Use concentric shells at fixed distances from the viewer. Equal altitude
  // slices would form horizontal rows when seen at a grazing angle.
  float first = max(2., .52/up);
  first = floor(first/stepKm)*stepKm;
  float last = min(30.,2.78/up);
  float remaining = 1.;
  vec3 light = vec3(0.);
  for(int i=0; i<march; i++) {
    float d = first + (float(i)+.5)*stepKm;
    if (d >= last) break;
    vec3 p = ray*d;
    float fog = cloud(p, true);
    if (fog < .001) continue;
    float alpha = 1.-exp(-10.4*stepKm*fog);
    float air = exp(-.031*d) * smoothstep(.021,.049,up) * (1.-smoothstep(19.,30.,d));
    vec3 value = mix(sky,scatter(p,forward),air);
    light += remaining * alpha * value;
    remaining *= 1.-alpha;
    if (remaining < .008) break;
  }
  return light + remaining*sky;
}

void main() {
  float phi = (skyUV.x-.5)*6.283185307;
  float alt = (skyUV.y-.5)*3.141592654;
  vec3 ray = vec3(cos(phi)*cos(alt),sin(alt),sin(phi)*cos(alt));
  vec3 rgb = radiance(ray);
  #ifdef SKY_LDR
    // Reserve one stop for sunlit cloud tops. Static sub-texel dithering
    // limits colour bands before filtering the eight-bit map.
    float grain = fract(52.982 * fract(dot(gl_FragCoord.xy, vec2(.06711,.00584)))) - .5;
    rgb = rgb * .5 + grain * .48 / 255.;
  #endif
  gl_FragColor = vec4(rgb, 1.);
}`

// Bake once into the linear equirectangular texture used by the sky, the water
// shader and the specular probe. The animation loop only samples that map.
export function weather(renderer: WebGLRenderer, sun: Vector3, preview: boolean) {
  const hdr = renderer.extensions.has('EXT_color_buffer_float')
    || renderer.extensions.has('EXT_color_buffer_half_float')
  const lite = preview || !hdr
  const dome = new WebGLRenderTarget(lite ? 1024 : 1920, lite ? 512 : 960, {
    type: hdr ? HalfFloatType : UnsignedByteType, depthBuffer: false,
    colorSpace: LinearSRGBColorSpace, wrapS: RepeatWrapping,
    minFilter: LinearMipmapLinearFilter, magFilter: LinearFilter, generateMipmaps: true,
  })
  const noise = plume()
  const material = new ShaderMaterial({
    name: 'Estuary daylight',
    vertexShader, fragmentShader,
    defines: !hdr ? { SKY_LITE: 1, SKY_LDR: 1 } : lite ? { SKY_LITE: 1 } : {},
    uniforms: { turbulence: { value: noise }, sun: { value: sun } },
    depthWrite: false, depthTest: false, blending: NoBlending, toneMapped: false,
  })
  const quad = new Mesh(new PlaneGeometry(2, 2), material)
  quad.frustumCulled = false
  const saved = renderer.getRenderTarget()
  const face = renderer.getActiveCubeFace(), level = renderer.getActiveMipmapLevel()
  try {
    renderer.setRenderTarget(dome)
    renderer.render(quad, new OrthographicCamera())
  } finally {
    renderer.setRenderTarget(saved, face, level)
    noise.dispose()
    material.dispose()
    quad.geometry.dispose()
  }
  dome.texture.mapping = EquirectangularReflectionMapping
  return dome
}


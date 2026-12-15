import {
  BufferGeometry, DataTexture, Float32BufferAttribute, LinearFilter, LinearMipmapLinearFilter,
  Mesh, RepeatWrapping, ShaderMaterial, type Vector3,
} from 'three'
import type { Stage } from '../world'

// Four independent periodic noise fields. All surface colour, weather and starlight
// come from rays in world space, so neither the camera nor the viewport pins a pattern.
function turbulence() {
  const data = new Uint8Array(256 * 256 * 4)
  let n = 0xe38a939d
  for (let i = 0; i < data.length; ++i) {
    n ^= n << 13
    n ^= n >>> 17
    n ^= n << 5
    data[i] = n >>> 24
  }
  const texture = new DataTexture(data, 256, 256)
  texture.wrapS = texture.wrapT = RepeatWrapping
  texture.magFilter = LinearFilter
  texture.minFilter = LinearMipmapLinearFilter
  texture.generateMipmaps = true
  texture.needsUpdate = true
  return texture
}

const vertexShader = /* glsl */ `
  varying vec3 sightline;
  void main() {
    vec2 lens = vec2(projectionMatrix[0][0], projectionMatrix[1][1]);
    vec2 ray = (position.xy + projectionMatrix[2].xy) / lens;
    sightline = (vec4(ray, -1., 0.) * viewMatrix).xyz;
    gl_Position = vec4(position.xy, 1., 1.);
  }
`

const fragmentShader = /* glsl */ `
  varying vec3 sightline;
  uniform vec3 sun;
  uniform sampler2D dice;
  uniform float seconds;

  const mat2 turn = mat2(.8, -.6, .6, .8);
  const vec3 gold = vec3(1., .664, .384);

  vec4 noiseAt(vec2 p) {
    vec2 cell = floor(p), s = fract(p);
    return 2. * texture2D(dice, (cell + s*s*(3.-2.*s) + .5) / 256.) - 1.;
  }

  // Scatter points in 3-D cells. Filter at the footprint of the pixel to keep
  // the star field still as the pilot rolls and passes through cube diagonals.
  vec3 stars(vec3 p, float px) {
    uvec3 id = uvec3(floor(p) + 4096.);
    id = (id * 1664525u) + 1013904223u;
    id.x += id.y * id.z;
    id.y += id.z * id.x;
    id.z += id.x * id.y;
    id ^= id >> 16;
    id.x += id.y * id.z;
    id.y += id.z * id.x;
    id.z += id.x * id.y;
    vec3 rng = vec3(id) * (1. / 4294967296.);
    vec3 offset = fract(p) - .5 - .70 * (rng - .5);
    float d2 = dot(offset, offset);
    float strength = fract(12.8*rng.y + 38.*rng.x);
    float core = .011 + .009*strength;
    float size = core*core + .29*px*px;
    float sparkle = exp2(-1.45*d2/size)*core*core/size;
    sparkle += .0015*exp2(-.24*d2/size);
    vec3 tint = mix(vec3(.47,.74,1.), vec3(1.,.84,.68), rng.z);
    return tint * sparkle * (.28 + 11.8*pow(strength, 7.));
  }

  vec3 infinity(vec3 ray, float px, float towards) {
    vec3 colour = vec3(.0021, .0051, .0117);
    float belt = dot(ray, vec3(-.454, .828, .326)) - .124;
    float axis = dot(ray, vec3(.61, .02, .794));
    vec2 uv = vec2(axis*4.6, belt*12.);
    vec4 mist = noiseAt(uv);
    mist += .58 * noiseAt(turn*uv*3.1 + mist.xy);
    mist += .38 * noiseAt(uv*9.2);
    float milk = exp2(-101.*pow(abs(belt + .037*mist.x), 2.));
    colour += vec3(.006,.010,.019) * milk * (1.2+.72*mist.y);
    colour += stars(ray*75., px*75.);
    #ifndef SIMPLE
      colour += (.32+1.14*milk)*stars((ray.yzx+2.)*159., px*159.);
    #endif
    float separation = sqrt(max(0., 2.-2.*towards));
    float glow = .0025 / (.00003 + separation*separation);
    glow += .46*exp(-8.*separation) + .042*exp(-2.65*separation);
    glow += 26.*(1.-smoothstep(.007,.009+px,separation));
    vec3 pole = abs(sun.y) < .99 ? vec3(0.,1.,0.) : vec3(1.,0.,0.);
    vec3 tangential = normalize(cross(sun, pole));
    vec2 aim = vec2(dot(ray,tangential),dot(ray,cross(tangential,sun)));
    float az = atan(aim.y,aim.x+.0001);
    float rays = pow(abs(cos(4.*az)),66.) + .45*pow(abs(cos(8.*az+.6)),34.);
    return colour + vec3(1.,.562,.271)*glow*(1.+.54*rays*exp(-6.*separation));
  }

  // Turn the large structures in each weather front around a low-pressure
  // centre. Local turbulence breaks up the bands without filling in the eye.
  float cyclone(inout vec2 p, vec2 centre, float radius, float spin) {
    vec2 d = (p-centre)/radius;
    if (dot(d,d) > 1.905) return 0.;
    float r = length(d);
    float taper = 1.-smoothstep(.02, 1.38, r);
    float a = spin*taper/(.89+r);
    p = centre + mat2(cos(a), sin(a), -sin(a), cos(a))*d*radius;
    float bands = cos(2.*atan(d.y,d.x+.0001)-sign(spin)*12.*log(1.+1.68*r));
    return taper*(.31+.24*bands) - .61*(1.-smoothstep(.041,.141,r));
  }

  // Each field component has a different wind and wavelength in kilometres.
  vec2 wind(vec2 p) {
    vec4 front = noiseAt(.020*p);
    return p + front.xy*8. + 2.9*noiseAt(.079*turn*p+front.zw).xy
           + 1.18*noiseAt(.213*p+front.xy).yz;
  }

  vec2 clouds(vec2 pos) {
    pos += vec2(-.008,.0018) * seconds;
    vec2 p = wind(pos);
    float rain = cyclone(p, vec2(-62.,-95.), 19., 2.1);
    rain += cyclone(p, vec2(30.,120.), 20., -2.3);
    rain += cyclone(p, vec2(113.,-14.), 31., -1.7);
    rain += cyclone(p, vec2(-131.,-30.), 25., 2.4);
    vec2 uv = .084*p;
    vec4 swell = noiseAt(uv);
    vec4 billow = noiseAt(turn*uv*2.17 + .6*swell.xy);
    vec4 tuft = noiseAt(.386*pos+.48*billow.zw);
    vec4 cotton = noiseAt(turn*pos*1.24 + .51*tuft.zw);
    float cover = swell.x*.27 + billow.x*.24 + tuft.x*.20 + cotton.x*.145;
    cover += .087*noiseAt(pos*3.19+cotton.xy*.44).r;
    #ifndef SIMPLE
      cover += .072*noiseAt(turn*pos*11.4+cotton.zw*.65).g;
    #endif
    float density = smoothstep(.085,.401,cover+rain);
    float height = cover + rain + .059*tuft.z + .064*cotton.y;
    return vec2(density, height);
  }

  float stratus(vec2 pos) {
    pos += vec2(.007,-.019)*seconds;
    vec2 p = mix(pos,wind(pos),.75);
    vec2 q = (turn*p)*vec2(.053,.248);
    vec4 gauze = noiseAt(q);
    gauze += .64*noiseAt(q*2.43+.37*gauze.zw);
    gauze += .48*noiseAt(q*6.41+.25*gauze.zw);
    gauze += .41*noiseAt(.76*pos+.63*gauze.zw);
    gauze += .35*noiseAt(q*14.5+.41*gauze.zw);
    return smoothstep(.56,1.74,gauze.x)*(.19+.083*gauze.y);
  }

  vec3 water(vec2 p, vec3 ray, vec3 normal, float daylight) {
    vec2 uv = wind(p);
    vec4 bed = noiseAt(.031*uv);
    vec4 chop = noiseAt(turn*.18*uv);
    vec4 froth = noiseAt(uv*.92);
    vec4 ripple = noiseAt(turn*uv*4.75);
    float shelf = .51*bed.x+.28*chop.x+.11*froth.x+.06*ripple.x;
    float shallows = smoothstep(.26,.54,shelf)*(.64+.25*chop.z);
    float reef = smoothstep(.42,.55,shelf)*(1.-smoothstep(.56,.67,shelf));
    vec3 sea = vec3(.007,.038,.069) + vec3(.003,.017,.032)*(bed.w+.51*chop.y);
    sea += vec3(.001,.072,.101)*shallows + vec3(.004,.142,.138)*reef;
    vec3 halfway = normalize(sun-ray);
    float alignment = clamp(dot(halfway,normal),0.,1.);
    float spark = froth.w*.52 + ripple.z*.66 + chop.y*.29;
    spark += .34 * noiseAt(uv*7.4 + vec2(.06,-.034)*seconds).w;
    float glint = pow(alignment, 83. + 40.*chop.x) * (.55+.50*spark);
    glint += pow(alignment, 180.) * (.48 + 4.1*smoothstep(.16,.61,spark));
    return max(vec3(0.),sea*daylight + glint*gold);
  }

  // Ray/sphere chord. Use kilometres so the thin layers retain precision and
  // share one metric with the atmospheric falloff and shadows on the water.
  float chord(float radius, float miss) {
    return sqrt(max(0., (radius-miss)*(radius+miss)));
  }

  void main() {
    const float radius = 1590.;
    vec3 eye = vec3(0.,radius+59.,0.) + cameraPosition*.001;
    // A remote background, without collision geometry. Keep the camera above
    // the weather deck even after a prolonged dive below the departure lane.
    if (eye.y < radius+35.) {
      eye.y = radius+35. - 24.*tanh((radius+35.-eye.y)/24.);
    }
    vec3 ray = normalize(sightline);
    float px = length(dFdy(ray));
    float towards = dot(ray,sun);
    float closest = -dot(eye,ray);
    float miss = length(cross(eye,ray));
    float h = miss - radius;
    vec3 rgb = vec3(0.);
    if (closest <= 0. || h > 0.) {
      rgb = infinity(ray, px, towards);
    }
    if (closest > 0. && h < 40.) {
      vec3 normal = normalize(eye+ray*(closest-chord(radius, miss)));
      float facing = clamp(dot(normal,sun),0.,1.);
      float day = smoothstep(-.05,.51,facing);
      float sunset = pow(max(0.,towards), 5.);
      float rim = exp(-abs(h)*.46);
      vec3 ice = vec3(.006,.221,.361) + vec3(.038,.62,.68)*rim;
      ice *= .65+.66*day;
      ice += vec3(.74,.39,.24)*sunset;
      if (h > 0.) {
        float halo = exp(-h*.19);
        rgb *= 1.-halo;
        rgb += ice * (.65*rim + .35*halo);
      } else {
        vec3 point = eye + ray*(closest-chord(radius,miss));
        vec3 base = eye + ray*(closest-chord(radius+1.1,miss));
        float light = .47+.70*day;
        float mu = clamp(-dot(ray,normal),0.,1.);
        vec3 sea = water(point.xz,ray,normal,light);
        vec2 layer = clouds(base.xz);
        vec2 shadow = clouds(point.xz + 1.1*sun.xz/max(.17,facing));
        sea *= 1.-.39*shadow.x;
        float relief = .61*layer.y;
        rgb = sea;
        #ifndef SIMPLE
          // Looking obliquely into a bank reveals a shaded leading face. Sample
          // it separately from the crest, and test for light further upwind.
          vec2 flank = clouds(base.xz+.32*ray.xz/max(.15,mu));
          vec2 lit = clouds(base.xz+sun.xz*.53);
          relief = .31*layer.y+1.12*(layer.y-lit.y);
          rgb = mix(sea, vec3(.067,.115,.164)*light, .69*flank.x);
        #endif
        vec3 white = mix(vec3(.042,.084,.136), vec3(.972,.914,.84),
                         smoothstep(-.117,.685,relief));
        vec3 cloudsLit = white * (.22+.56*day);
        cloudsLit += .41*gold*sunset*smoothstep(.18,.51,relief);
        rgb = mix(rgb,cloudsLit,layer.x*.91);
        vec3 high = eye + ray*(closest-chord(radius+2.9,miss));
        float silk = stratus(high.xz);
        rgb = mix(rgb,vec3(.54,.68,.81)*light,silk);
        float haze = exp(-mu*5.92);
        rgb = mix(rgb, vec3(.035,.148,.254)*light + .28*gold*sunset, .90*haze);
        rgb = mix(rgb,ice,exp(-mu*28.));
      }
    }
    gl_FragColor = vec4(rgb,1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`

/** One distant sky pass. The scene and sun use Three.js axes, +Y up and +Z downrange. */
export function orbit(stage: Stage, sun: Vector3) {
  const field = turbulence()
  const seconds = { value: 0 }
  const material = new ShaderMaterial({
    name: 'Meridian atmosphere',
    depthWrite: false,
    defines: stage.low || stage.mobile ? { SIMPLE: 1 } : {},
    uniforms: { dice: { value: field }, seconds, sun: { value: sun.clone().normalize() } },
    vertexShader, fragmentShader,
  })
  // A single far-depth triangle leaves the scene and all shadow maps alone.
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute([-1,-1,0, 3,-1,0, -1,3,0], 3))
  const sky = new Mesh(geometry, material)
  sky.name = 'Sea and sky'
  sky.frustumCulled = false
  sky.renderOrder = 10000
  stage.scene.add(sky)
  return {
    update(dt: number) { seconds.value += dt },
    dispose() {
      sky.removeFromParent()
      geometry.dispose()
      material.dispose()
      field.dispose()
    },
  }
}

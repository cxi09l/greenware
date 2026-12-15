import {
  AdditiveBlending, BufferGeometry, DoubleSide, Float32BufferAttribute, Group, Mesh,
  PlaneGeometry, Points, ShaderMaterial, Vector3, type Texture,
} from 'three'
import { point, vault } from './navigation'

const waveVertex = /* glsl */ `
  varying vec2 tex;
  varying vec3 p;
  void main() {
    tex = uv;
    vec4 w = modelMatrix * vec4(position, 1.);
    p = w.xyz;
    gl_Position = projectionMatrix * viewMatrix * w;
  }`
const shade = /* glsl */ `
  uniform float seconds;
  uniform sampler2D field;
  varying vec2 tex;
  varying vec3 p;
  float haze() {
    vec3 d = cameraPosition - p;
    return 1.0 - exp(-.0021 * dot(d,d));
  }
  void color(vec3 light, float opacity) {
    gl_FragColor = vec4(mix(light, vec3(.016,.031,.043), haze()), opacity);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`

const channel = shade + /* glsl */ `
  uniform vec3 spills[6];
  void main() {
    float t = seconds;
    vec2 corner = p.xz;
    vec2 u = corner * vec2(.19,.13);
    vec4 a = texture2D(field, u + vec2(t*.019, -t*.053));
    vec4 b = texture2D(field, u.yx*vec2(1.94,2.9) + vec2(t*.083,t*.02) + .024*a.rg);
    vec2 n = (a.rg - .5)*.18 + (b.gr - .5)*.105;
    float foam = 0.;
    float wall = min(tex.x, 1. - tex.x);
    for(int i=0; i<6; i++) {
      vec2 dist = corner-spills[i].xy;
      float along = max(0.,abs(dist.y)-.34*spills[i].z);
      float r = length(vec2(dist.x*1.2, along));
      float spread = exp(-r*1.1);
      n += spread * normalize(dist + .001) * (.22 * sin(19.*r-t*6.+b.a*2.));
      foam += spread * smoothstep(.24, .84, b.a + a.b*.3 - r*.12);
    }
    n += (a.rg-.5) * exp(-wall*28.) * .25;
    vec3 normal = normalize(vec3(n.x, 1., n.y));
    vec3 viewDir = normalize(cameraPosition-p);
    vec3 ray = reflect(-viewDir, normal);
    float f = pow(clamp(1.-dot(normal,viewDir),0.,1.), 4.);
    vec3 light = mix(vec3(.004,.022,.026), vec3(.032,.077,.090), .22+.7*a.b);
    light += vec3(.085,.178,.229) * (f + .33*max(0.,ray.y));
    // A blurred image of the repeating caged lamps and grates in the channel.
    vec3 hit = p + ray * (2.93-p.y) / max(.05,ray.y);
    vec2 lamp = vec2(abs(hit.x)-3.614, mod(hit.z,6.)-3.);
    float reflection = exp(-dot(lamp,lamp)*1.2) + .24*exp(-dot(lamp,lamp)*.15);
    light += vec3(2.1,.67,.14) * reflection;
    hit = p + ray * (8.64-p.y) / max(.05,ray.y);
    vec2 aperture = abs(vec2(hit.x, mod(hit.z+6.,12.)-6.));
    light += vec3(.41,.70,.87) * (1.-smoothstep(.82, 2.42, max(aperture.x,aperture.y)));
    light += vec3(.41,.63,.61) * foam * (b.b + a.a);
    color(light*.39, 1.);
  }`

const cascade = shade + /* glsl */ `
  uniform float variant;
  void main() {
    float t = seconds + variant;
    float travel = 1. - tex.y;
    float u = tex.x + sin(11.*tex.y + t*4.)*.011*travel;
    float v = sqrt(.082+travel);
    vec4 a = texture2D(field,vec2(u*1.3, v - t*1.09));
    vec4 b = texture2D(field,vec2(u*2.3 + a.r*.026, v*.52 - t*.63));
    vec4 c = texture2D(field,vec2(u*3.9 + b.b*.009, v*1.6 - t*1.74));
    float together = smoothstep(.22, .74, a.b*.54+b.a*.56+.10-.17*travel);
    float strand = smoothstep(.26,.86,c.a*.48+b.b*.52);
    float edge = smoothstep(.085,.192, min(u,1.-u)+.12*(a.b-.43));
    float broken = mix(together,strand,.19+.46*travel);
    float alpha = edge * (.19 + .72*broken) * (1.-smoothstep(.76,1.,travel)*.30);
    vec3 tint = mix(vec3(.004,.016,.018),vec3(.31,.45,.51),
      smoothstep(.28,1.06,broken*(.72+.28*a.a)+c.r*.21+travel*.12));
    color(tint, alpha);
  }`

/** Animated optics occupy the surveyed channels and outlets only. */
export function liquid(group: Group, field: Texture, seconds: { value: number }, cheap: boolean) {
  const common = { field: { value: field }, seconds }
  const flows = [...vault.falls, ...vault.curtains]
  const spills = flows.slice(0, 6).map(f => new Vector3(f.bottom[0],-f.bottom[1],f.width))
  while (spills.length < 6) spills.push(new Vector3(500,500,0))
  const surface = new ShaderMaterial({
    uniforms: { ...common, spills: { value: spills } }, vertexShader: waveVertex, fragmentShader: channel,
  })
  for (const [x0, y0, x1, y1, h] of vault.water) {
    const sheet = new Mesh(new PlaneGeometry(x1 - x0, y1 - y0), surface)
    sheet.rotation.x = -Math.PI / 2
    sheet.position.set((x0 + x1) / 2, h, -(y0 + y1) / 2)
    group.add(sheet)
  }
  const seeds: number[] = [], origins: number[] = []
  for (const [i, fall] of flows.entries()) {
    const top = point(fall.top), bottom = point(fall.bottom)
    const wide = fall.width > 1.4
    const layers = cheap ? 1 : wide ? 3 : 2
    for (let layer = 0; layer < layers; layer++) {
      const strip = new PlaneGeometry(1, 1, wide ? 38 : 16, 20)
      const xyz = strip.getAttribute('position'), uv = strip.getAttribute('uv')
      for (let j = 0; j < xyz.count; j++) {
        const u = xyz.getX(j), s = .5 - xyz.getY(j)
        // More samples near the slot. The broad spill clears the rolled
        // copper sill before breaking up and accelerating into the channel.
        const v = wide ? s*s : s
        uv.setY(j,1-v)
        const free = (Math.sqrt(.045+v)-Math.sqrt(.045))/(Math.sqrt(1.045)-Math.sqrt(.045))
        const out = wide ? .72*free + .28*(1-Math.exp(-v*173)) : free
        const breakup = wide ? .10 + .9*Math.min(1,4*v) : 1
        const x = top.x + (bottom.x - top.x) * out
          + Math.sign(top.x) * breakup * ((layer - (layers-1)*.5) * fall.depth*.39
            + .18 * u * u + .051 * Math.cos(u * 28.4 + i)*(.34+v))
        const y = top.y * (1 - v) + bottom.y * v
        xyz.setXYZ(j, x, y, top.z + u * fall.width * (wide ? 1.21+.24*v : 1.31+.28*v))
      }
      const veil = new Mesh(strip, new ShaderMaterial({
        uniforms: { ...common, variant: { value: 1.43 * i + .39 * layer } },
        vertexShader: waveVertex, fragmentShader: cascade,
        transparent: true, side: DoubleSide, depthWrite: false, forceSinglePass: true,
      }))
      group.add(veil)
    }
    for (let j = 0; j < (cheap ? 68 : 340)*(wide ? 3 : 1); j++) {
      origins.push(bottom.x, bottom.y, bottom.z+((j*.87465)%1-.5)*fall.width)
      seeds.push((j * .6180339) % 1, (j * .374987) % 1, (j * .126761) % 1)
    }
  }
  if (!seeds.length) return
  const points = new BufferGeometry()
  points.setAttribute('position', new Float32BufferAttribute(origins, 3))
  points.setAttribute('seed', new Float32BufferAttribute(seeds, 3))
  const spray = new Points(points, new ShaderMaterial({
    uniforms: { seconds }, transparent: true, depthWrite: false, blending: AdditiveBlending,
    vertexShader: /* glsl */ `
      attribute vec3 seed;
      uniform float seconds;
      varying float strength;
      void main(){
        float t = fract(seconds/(.27+.42*seed.z) + seed.x);
        float a = seed.y*6.283185;
        vec3 p = position;
        p.xz += vec2(sin(a),cos(a)) * t * (.28 + seed.z*.84);
        p.y += t*(1.-t) * (.38+1.89*seed.z);
        vec4 v = modelViewMatrix * vec4(p,1.);
        strength = (.5+.5*seed.x)*(1.-t)*exp(-.053*length(v.xyz));
        gl_Position = projectionMatrix * v;
        gl_PointSize = clamp((5. + seed.y*17.) / max(.26,-v.z), 1., 9.);
      }`,
    fragmentShader: /* glsl */ `
      varying float strength;
      void main(){
        float light = 1. - smoothstep(.02,.49,length(gl_PointCoord-.5));
        gl_FragColor = vec4(.25,.40,.44,light*strength*.68);
      }`,
  }))
  group.add(spray)
}

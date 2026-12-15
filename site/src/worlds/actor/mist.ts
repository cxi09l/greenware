import {
  AdditiveBlending, BufferGeometry, DoubleSide, Float32BufferAttribute,
  Group, Mesh, PlaneGeometry, Points, ShaderMaterial, type Texture,
} from 'three'
import { point, vault } from './navigation'

/** Veiling light from the roof grates, wisps of vapor and lamp halation.
 * Depth-tested against the actual architecture and moving subject. */
export function mist(group: Group, field: Texture, seconds: { value: number }, cheap: boolean) {
  const sheet = new PlaneGeometry(1, 1)
  const vapor: number[] = []
  for (const [i, shaft] of vault.shafts.entries()) {
    const top = point(shaft.top), bottom = point(shaft.bottom)
    const rays = new Mesh(sheet, new ShaderMaterial({
      uniforms: {
        seconds, field: { value: field }, entry: { value: top }, exitAt: { value: bottom },
        width: { value: shaft.width }, variant: { value: i * .34 },
      },
      transparent: true, side: DoubleSide, forceSinglePass: true,
      depthWrite: false, blending: AdditiveBlending,
      vertexShader: /* glsl */ `
        uniform vec3 entry, exitAt;
        uniform float width;
        varying vec2 tex;
        varying float density;
        void main() {
          vec3 axis = normalize(entry-exitAt);
          vec3 eye = cameraPosition - mix(entry, exitAt, .5);
          vec3 lateral = cross(axis, eye);
          float d = length(lateral);
          vec3 p = mix(exitAt,entry,uv.y) + (uv.x-.5) * width * (1.67-.54*uv.y)
            * lateral / max(.001, d);
          tex = uv;
          density = smoothstep(.35,2.45,d) * exp(-.0014 * dot(eye,eye));
          gl_Position = projectionMatrix * viewMatrix * vec4(p,1.);
        }`,
      fragmentShader: /* glsl */ `
        uniform float seconds, variant;
        uniform sampler2D field;
        varying vec2 tex;
        varying float density;
        void main() {
          float r = abs(tex.x-.5)*2.;
          vec2 at = vec2(tex.x+variant, tex.y);
          float mist = texture2D(field, at*vec2(.66,.95)+vec2(.03,-.025)*seconds).b;
          float shaft = texture2D(field, vec2(at.x*.94,.014*at.y + variant)).a;
          float grate = .82+.18*smoothstep(-.84,.5,sin(tex.x*67.));
          float edge = 1.-smoothstep(.37,1., r+.12*(mist-.5));
          float height = smoothstep(0.,.31,tex.y) * (.40+1.21*tex.y);
          float amount = height*edge*density*(.16+.61*mist+.63*shaft)*grate;
          gl_FragColor = vec4(.57,.78,.91,.185*amount);
        }`,
    }))
    rays.frustumCulled = false
    group.add(rays)
    for (let j = 1; j <= (cheap ? 48 : 340); j++) {
      const t = (j * .723417) % 1
      const p = bottom.clone().lerp(top,t)
      vapor.push(p.x + ((j * .3819634) % 1 - .5) * 3.8, p.y, p.z + ((j * .5186735) % 1 - .5) * 4)
    }
  }
  const particles = new BufferGeometry()
  particles.setAttribute('position', new Float32BufferAttribute(vapor, 3))
  group.add(new Points(particles, new ShaderMaterial({
    uniforms: { seconds }, transparent: true, depthWrite: false, blending: AdditiveBlending,
    vertexShader: /* glsl */ `
      uniform float seconds;
      varying float brightness;
      void main() {
        vec3 p = position;
        float drift = seconds*.31 + position.x*3.64;
        p += vec3(.18*sin(drift), .26*cos(.8*drift+p.z),.18*sin(.94*drift));
        vec4 v = viewMatrix * vec4(p,1.);
        brightness = (.53+.44*sin(p.z*3.7+seconds*.41)) * exp(-.012*dot(v.xyz,v.xyz))
          * smoothstep(.82,2.5,-v.z);
        gl_PointSize = clamp((10.+4.*sin(drift))/max(.1,-v.z),1.,6.);
        gl_Position = projectionMatrix * v;
      }`,
    fragmentShader: /* glsl */ `
      varying float brightness;
      void main() {
        float r = length(gl_PointCoord-.5);
        gl_FragColor = vec4(.67,.81,.96,.54*brightness*(1.-smoothstep(.06,.5,r)));
      }`,
  })))
  const positions = vault.lamps.flatMap(p => point(p).toArray())
  const glow = new BufferGeometry()
  glow.setAttribute('position', new Float32BufferAttribute(positions,3))
  group.add(new Points(glow, new ShaderMaterial({
    uniforms: { seconds }, transparent: true, depthWrite: false, blending: AdditiveBlending,
    vertexShader: /* glsl */ `
      uniform float seconds;
      varying float intensity;
      void main() {
        vec4 v = modelViewMatrix*vec4(position,1.);
        intensity = (.98+.02*sin(seconds*5.+position.z))*exp(-.00097*dot(v.xyz,v.xyz));
        gl_Position = projectionMatrix * vec4(v.xyz-.19*normalize(v.xyz),1.);
        gl_PointSize = clamp(615. * projectionMatrix[1][1] / max(.01,-v.z), 7., 282.);
      }`,
    fragmentShader: /* glsl */ `
      varying float intensity;
      void main() {
        vec2 p = gl_PointCoord-.5;
        float r = dot(p,p);
        float flare = .16*exp(-r*21.) + .35*exp(-r*178.) + .59*exp(-r*783.);
        gl_FragColor = vec4(1.,.52,.17,intensity*flare);
      }`,
  })))
}

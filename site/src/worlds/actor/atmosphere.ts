import {
  Color, DirectionalLight, FogExp2, Group, HemisphereLight, Mesh,
  MeshStandardMaterial, PointLight, Vector3,
} from 'three'
import type { CharacterPasses } from '../../character-passes'
import type { Stage } from '../../world'
import { liquid } from './liquid'
import { mist } from './mist'
import { point, smooth, vault } from './navigation'
import { ripples, wetReflection } from './optics'

const vertex = /* glsl */ `
  #include <project_vertex>
  vec4 placed = vec4(transformed,1.);
  #ifdef USE_INSTANCING
    placed = instanceMatrix * placed;
  #endif
  room = (modelMatrix * placed).xyz;
  upRoom = (vec4(normalize(transformedNormal),0.) * viewMatrix).y;
`
const surface = /* glsl */ `
  #include <roughnessmap_fragment>
  float floorFacing = smoothstep(.87, .985, upRoom);
  float deck = floorFacing * (1. - smoothstep(.005,.065,abs(room.y)));
  vec4 stone = texture2D(field, room.xz*.232);
  vec4 stain = texture2D(field, room.zx*.081 + stone.rg*.016);
  float damp = smoothstep(.36,.615,.59*stone.b+.22*stone.a+.19*stain.b);
  float wet = floorFacing * (1. - smoothstep(.99,1.24,room.y)) * damp;
  diffuseColor.rgb *= 1. - .38 * wet;
  roughnessFactor = mix(roughnessFactor,.124,wet*.87);
`
const illumination = /* glsl */ `
  // Bounce from all twelve practical fixtures on the masonry. Near the
  // player real lights take over the specular response of brass and skin.
  vec3 lamp = vec3(abs(room.x)-3.46,room.y-2.93,mod(room.z,6.)-3.);
  float radius = dot(lamp,lamp);
  float wall = (1.-smoothstep(16.3,18.,abs(room.z))) / (.62+radius);
  // Steep falloff from the vault centre into the darker side aisles,
  // preserving a muted skylight wherever stone and metal face upward.
  float skylight = (.34+.66*floorFacing)*(1.-smoothstep(1.,8.,abs(room.x)));
  vec3 cool = mix(vec3(.077,.101,.121),vec3(.138,.202,.236),skylight);
  outgoingLight *= cool;
  vec3 bounce = mix(diffuseColor.rgb,vec3(dot(diffuseColor.rgb,vec3(.26,.63,.11))),.54);
  outgoingLight += bounce * vec3(1.49,.62,.255) * wall;
  // Airside galleries have no lanterns. The open crossing and moving
  // water supply a wider, cool wash and a broken sheen along the aisle.
  float wing = smoothstep(3.5,7.35,abs(room.x));
  float port = exp(-.12*pow(abs(mod(room.z+6.,12.)-6.),2.));
  float caustic = texture2D(field,room.zy*vec2(.30,.14) + vec2(seconds*.019,0.)).r;
  outgoingLight += wing*bounce*vec3(.076,.22,.31)
    * (.38+.51*port+.44*caustic)*(1.-smoothstep(2.4,4.73,room.y));
  float endwall = smoothstep(18.6,20.6,abs(room.z));
  outgoingLight += endwall*bounce*vec3(.095,.215,.31);
  vec2 sun = room.xz + vec2(1.92,1.26) * (1.-room.y/8.644);
  sun.y = mod(sun.y+6.,12.)-6.;
  float sunPatch = 1.-smoothstep(.78,1.63,max(abs(sun.x),abs(sun.y)*.91));
  float bars = .57+.43*smoothstep(-.84,.41,sin(sun.x*23.4));
  outgoingLight += diffuseColor.rgb*vec3(.37,.67,.91)*sunPatch*bars*floorFacing;
  float opening = smoothstep(6.2,8.8,room.y)*(1.-smoothstep(1.12,2.88,max(abs(sun.x),abs(sun.y))));
  outgoingLight += diffuseColor.rgb*vec3(.48,.7,.99)*opening;
  if (reflection > .5 && deck > .01) {
    vec4 projected = reflectedClip * vec4(room,1.);
    vec2 at = .5 + .5*projected.xy/max(.001,projected.w);
    vec2 edge = smoothstep(vec2(.002),vec2(.038),min(at,1.-at));
    vec3 eye = normalize(cameraPosition-room);
    float fresnel = .035+.69*pow(clamp(1.-eye.y,0.,1.),4.);
    vec2 jitter = (stone.rg-.5)*vec2(.007,.018) + (stain.gr-.5)*.006;
    vec3 image = texture2D(mirrorImage,at+jitter).rgb;
    float factor = deck*edge.x*edge.y*(.20+.74*damp)*fresnel;
    outgoingLight = mix(outgoingLight, min(image,vec3(2.35)),factor);
  }
  // Short-range occlusion under both moving boots. The joint positions
  // include the stair corrections. Fade as soon as the foot comes up.
  vec3 dl = (room - leftHeel) * vec3(6.1,6.,6.1);
  vec3 dr = (room - rightHeel) * vec3(6.1,6.,6.1);
  float shade = exp(-.75*dot(dl,dl)) + exp(-.75*dot(dr,dr));
  outgoingLight *= 1.-floorFacing*min(.91,.93*shade);
  #include <opaque_fragment>
`

export function atmosphere(stage: Stage, passes?: CharacterPasses) {
  const { scene, asset, set, camera } = stage
  const cheap = stage.low || stage.mobile
  const seconds = { value: 0 }, field = ripples(), reflection = wetReflection(stage,field,passes)
  const hero = asset.scene
  scene.environmentIntensity = .215
  scene.background = new Color(0xb3d6e7)
  scene.fog = new FogExp2(0x192b33,.042)
  const key = new DirectionalLight(0xc1e2ff, 4.58)
  key.castShadow = !stage.low
  key.shadow.mapSize.setScalar(cheap ? 1024 : 2048)
  Object.assign(key.shadow.camera,{ left: -3, right: 3, bottom: -3, top: 3, near: .35, far: 15 })
  key.shadow.camera.updateProjectionMatrix()
  key.shadow.bias = -.00014
  key.shadow.normalBias = .009
  key.shadow.radius = 3
  passes?.light(key)
  const fill = new DirectionalLight(0xffe0be, 1.19)
  const sky = new HemisphereLight(0xa2d7ed,0x81786e,.26)
  scene.add(key,key.target,fill,fill.target,sky)

  const lightSources = vault.lamps.map(point)
  const emitters = Array.from({ length: cheap ? 2 : 4 }, () => {
    const light = new PointLight(0xffaf60, 0, 7.8)
    scene.add(light)
    return light
  })
  const feet = ['left', 'right'].map(side => ({
    ankle: hero.getObjectByName(side+'_foot')!, toe: hero.getObjectByName(side+'_toes')!,
    value: new Vector3(),
  }))
  const toe = new Vector3()
  const uniforms = {
    field: { value: field }, seconds, reflectedClip: reflection.projection,
    mirrorImage: reflection.texture, reflection: reflection.weight, leftHeel: feet[0], rightHeel: feet[1],
  }
  const materials = new Set<MeshStandardMaterial>()
  set?.traverse(node => {
    if (!(node instanceof Mesh)) return
    node.castShadow = false
    node.receiveShadow = !stage.low
    for (const m of Array.isArray(node.material) ? node.material : [node.material]) {
      if (m instanceof MeshStandardMaterial && !m.name.includes('flame')) materials.add(m)
    }
  })
  for (const material of materials) {
    material.onBeforeCompile = shader => {
      Object.assign(shader.uniforms,uniforms)
      const common = 'varying vec3 room; varying float upRoom;\n'
      shader.vertexShader = common + shader.vertexShader.replace('#include <project_vertex>',vertex)
      shader.fragmentShader = common + /* glsl */ `
        uniform sampler2D field, mirrorImage;
        uniform float reflection, seconds;
        uniform mat4 reflectedClip;
        uniform vec3 leftHeel, rightHeel;
      ` + shader.fragmentShader
        .replace('#include <roughnessmap_fragment>',surface)
        .replace('#include <opaque_fragment>',illumination)
    }
    material.customProgramCacheKey = () => 'wet-vault'
    material.needsUpdate = true
  }
  const effects = new Group()
  effects.name = 'Water and light'
  scene.add(effects)
  liquid(effects,field,seconds,cheap)
  mist(effects,field,seconds,cheap)
  const direction = new Vector3(), offset = new Vector3()
  return {
    update(dt: number) {
      seconds.value += dt
      const p = hero.position
      key.target.position.copy(p)
      const aperture = Math.max(...vault.shafts.map(s => {
        const dx = p.x - s.bottom[0], dz = p.z + s.bottom[1]
        return Math.exp(-.058*(dx*dx + dz*dz))
      }))
      key.position.set(5.48,6.2,-4.95).add(p)
      key.intensity = 2.07 + 2.24 * aperture
      fill.intensity = .84 + .24 * aperture
      fill.target.position.copy(p)
      camera.getWorldDirection(direction)
      direction.y = 0
      direction.normalize()
      offset.set(direction.z * 4.87, 2.52, -direction.x * 4.87)
      fill.position.copy(p).addScaledVector(direction,-3.2).add(offset)
      lightSources.sort((a,b) => a.distanceToSquared(p)-b.distanceToSquared(p))
      emitters.forEach((light,i) => {
        const origin = lightSources[i]
        light.position.copy(origin)
        light.position.x *= .91
        const attenuation = 1-smooth(Math.abs(p.z-origin.z),cheap ? 1.4 : 3.7,cheap ? 3.2 : 6.25)
        light.intensity = (4.32+.15*Math.sin(origin.z+seconds.value*6.3))*attenuation
      })
      for (const f of feet) {
        f.ankle.getWorldPosition(f.value)
        f.value.lerp(f.toe.getWorldPosition(toe), .38)
        f.value.y -= .08
      }
    },
    beforeRender() {
      if (cheap) return
      effects.visible = false
      try { reflection.capture() } finally { effects.visible = true }
    },
    dispose() {
      reflection.dispose()
      field.dispose()
    },
  }
}

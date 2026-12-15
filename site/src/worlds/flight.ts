import {
  AdditiveBlending, BufferGeometry, DirectionalLight, DoubleSide, Euler,
  Float32BufferAttribute, Group, HemisphereLight, MathUtils, Mesh, Object3D,
  PlaneGeometry, Points, Quaternion, ShaderMaterial, Vector3,
} from 'three'
import type { Controls, Shot, Stage, World } from '../world'
import dock from '../data/dock.json'
import { orbit } from './orbit'

// Survey coordinates are Greenware metres, +Z up. In the viewer the bow
// points along +Z. The pilot's right is therefore negative world X at berth.
const world = ([x, y, z]: number[]) => new Vector3(x, z, -y)
const sun = world(dock.sun).normalize()
const gates = dock.gates.map(world)
const markers = dock.markers.map(world)
const relays = dock.relays.map(world)
const release = Math.max(-dock.dock.freeAt, dock.dock.stern + 1140)
const { clamp, damp, smoothstep } = MathUtils
const axis = new Vector3(0, 0, 1)
const up = new Vector3(0, 1, 0)

function angle(a: number) {
  return Math.atan2(Math.sin(a), Math.cos(a))
}

// Ten overlapping spheres cover the delivered hull, from the crown to the tip.
// Each [axial offset, radius] is in metres. The widest one includes the spire.
const hull = [
  [-900, 238], [-773, 247], [-626, 334], [-535, 271], [-308, 253],
  [-75, 227], [188, 216], [444, 175], [650, 149], [810, 110],
]

// Closest points on a solid annular gate, the two sections of the port,
// and the spherical bounds around navigation marks and tracking stations.
// The same field protects the camera, with a much smaller clearance.
function avoid(p: Vector3, radius: number, separation: Vector3) {
  const { x, y, z } = p
  let deepest = 0
  function reject(dx: number, dy: number, dz: number, range: number) {
    const d2 = dx*dx + dy*dy + dz*dz
    if (d2 >= range*range) return
    const distance = Math.sqrt(d2)
    if (range - distance <= deepest) return
    deepest = range - distance
    if (distance > .001) separation.set(dx, dy, dz).multiplyScalar(deepest / distance)
    else separation.set(0, deepest, 0)
  }

  if (Math.abs(z) < dock.dock.stern + radius) {
    reject(x - clamp(x, -592, 592), y - clamp(y, -509, 235),
           z - clamp(z, -dock.dock.stern, -dock.dock.bow), radius)
    reject(x - clamp(x, -994, -480), y - clamp(y, -447, 482),
           z - clamp(z, -608, -152), radius)
  }
  for (const g of gates) {
    const dz = z - g.z
    if (Math.abs(dz) >= radius + dock.gateHalfDepth) continue
    const dx = x - g.x, dy = y - g.y
    const r = Math.hypot(dx, dy)
    if (r <= dock.clearRadius - radius || r >= 1286 + radius) continue
    const radial = 1 - clamp(r, dock.clearRadius, 1286) / r
    reject(dx * radial, dy * radial,
           dz - clamp(dz, -dock.gateHalfDepth, dock.gateHalfDepth), radius)
  }
  for (const m of markers) {
    if (Math.abs(z - m.z) < radius + dock.markerRadius)
      reject(x - m.x, y - m.y, z - m.z, radius + dock.markerRadius)
  }
  for (const m of relays)
    reject(x - m.x, y - m.y, z - m.z, radius + dock.relayRadius)
  return deepest
}

const routeCentre = new Vector3(0, 0, 16000)
const range = new Vector3(19000, 11800, 30000)

class Pilot {
  readonly position = world(dock.spawn)
  readonly rotation = new Quaternion()
  readonly direction = axis.clone()
  readonly passed = new Set<number>()
  speed = 0
  heat = 0
  boost = 0
  yaw = 0
  pitch = 0
  bank = 0
  chase = true
  distance = 1
  pulse = 3
  elapsed = 0
  clearance = 0
  boundary = false
  private yawGoal = 0
  private pitchGoal = 0
  private manual = 0
  private free = false
  private readonly local = new Vector3()
  private readonly point = new Vector3()
  private readonly push = new Vector3()
  private readonly shift = new Vector3()
  private readonly angles = new Euler(0, 0, 0, 'YXZ')

  // The centre has to pass through the actual opening. A miss leaves
  // the marker lit so a pilot may turn back for it, even after the finish.
  get next() {
    const ahead = gates.findIndex((gate, i) => gate.z > this.position.z && !this.passed.has(i))
    return ahead >= 0 ? ahead : gates.findIndex((_, i) => !this.passed.has(i))
  }

  advance(dt: number, input: Controls) {
    if (input.pressed.has('KeyC')) this.chase = !this.chase
    if (input.pressed.has('Space') || (input.held.has('Space') && this.pulse > 1.68))
      this.pulse = 0
    this.distance = clamp(this.distance * Math.exp(input.zoom * .13), .79, 1.55)
    if (this.free) {
      if (input.dx || input.dy || input.right || input.up) this.manual = 1.42
      this.yawGoal += clamp(input.dx, -.63, .63)
      this.pitchGoal -= clamp(input.dy, -.53, .53)
    }
    // Limit the motion of any part of the ship between contact tests.
    const n = Math.max(1, Math.ceil(dt * 105))
    for (let i = 0; i < n; i++) this.step(dt/n, input)
  }

  private step(dt: number, input: Controls) {
    this.elapsed += dt
    this.pulse += dt
    this.manual = Math.max(0, this.manual - dt)
    this.clearance = Math.max(0, this.clearance - dt)
    const p = this.position
    const boosted = input.held.has('ShiftLeft') || input.held.has('ShiftRight')
    const throttle = input.forward < 0 ? 0 : boosted ? 1 : Math.max(0, input.forward)
    this.boost = damp(this.boost, boosted && throttle ? 1 : 0, 3.2, dt)
    this.heat = damp(this.heat, throttle, throttle ? 5 : 2.4, dt)
    const target = throttle * (1100 + 740*this.boost)
    this.speed = damp(this.speed, target, input.forward < 0 ? 2.3 : throttle ? .79 : .32, dt)
    if (this.speed < .3) this.speed = 0

    if (p.z > release) this.free = true
    if (this.free) {
      this.yawGoal += input.right * .63 * dt
      this.pitchGoal += input.up * .47 * dt
      this.local.subVectors(p, routeCentre).divide(range)
      const edge = Math.max(Math.abs(this.local.x), Math.abs(this.local.y), Math.abs(this.local.z))
      this.boundary = edge > .82
      if (this.boundary) {
        // A wide return arc at the outer perimeter. Leave full altitude and
        // steering control nearer the lane, including behind the dock.
        const rate = 1.5 + smoothstep(edge, .82, 1) * 7
        this.yawGoal += angle(Math.atan2(this.local.x, -this.local.z) - this.yawGoal)
                         * (1-Math.exp(-dt*rate))
        this.pitchGoal = damp(this.pitchGoal, -this.local.y*.58, rate, dt)
      } else if (this.manual <= 0) {
        // Hands-off guidance only picks up a gate in front and roughly in line.
        // Steering away from the course hands the controls back immediately.
        const g = gates[this.next]
        if (g) {
          const dx = g.x-p.x, dy = g.y-p.y, dz = g.z-p.z
          const bearing = -Math.atan2(dx, Math.max(dz, 330))
          const tilt = Math.atan2(dy, Math.max(330, Math.hypot(dx,dz)))
          const error = angle(bearing-this.yawGoal)
          if (dz > 0 && dz < 6400 && Math.hypot(dx,dy) < 2380 &&
              Math.abs(error) < .69 && Math.abs(tilt-this.pitchGoal) < .48) {
            this.yawGoal += error * (1-Math.exp(-dt * 4.1))
            this.pitchGoal = damp(this.pitchGoal, tilt, 4.1, dt)
          }
        }
      }
      this.pitchGoal = clamp(this.pitchGoal, -1.16, 1.16)
      const rate = clamp(angle(this.yawGoal - this.yaw) * 5.4, -1, 1)
      this.yaw += rate * dt
      this.pitch += clamp((this.pitchGoal-this.pitch) * 5.6, -.78, .78) * dt
      this.bank = damp(this.bank, rate * .73, 4.1, dt)
      this.rotation.setFromEuler(this.angles.set(-this.pitch, -this.yaw, this.bank))
      this.direction.copy(axis).applyQuaternion(this.rotation)
    }

    const x0 = p.x, y0 = p.y, z0 = p.z
    p.addScaledVector(this.direction, dt*this.speed)
    // Until the tail clears the berth the open slot is tighter than the
    // conservative hull envelope. The initial launch runs straight on its axis.
    if (this.free) this.protectHull(dt)
    p.x = clamp(p.x, -range.x, range.x)
    p.y = clamp(p.y, -range.y, range.y)
    p.z = clamp(p.z, routeCentre.z - range.z, routeCentre.z + range.z)
    for (let i = 0; i < gates.length; i++) {
      const g = gates[i]
      if (this.passed.has(i) || (z0 < g.z) === (p.z < g.z) || p.z === z0) continue
      const t = (g.z - z0) / (p.z - z0)
      if (Math.hypot(x0 + (p.x-x0)*t - g.x, y0 + (p.y-y0)*t - g.y) <= dock.markRadius) {
        this.passed.add(i)
        this.pulse = 0
      }
    }
  }

  private protectHull(dt: number) {
    for (let attempt = 0; attempt < 5; attempt++) {
      let deepest = 0
      for (const [z, radius] of hull) {
        this.point.copy(this.position).addScaledVector(this.direction, z)
        const depth = avoid(this.point, radius, this.push)
        if (depth > deepest) {
          deepest = depth
          this.shift.copy(this.push)
        }
      }
      if (deepest < .001) return
      this.position.add(this.shift)
      this.clearance = .64
      const impact = clamp(-this.shift.dot(this.direction) / deepest, 0, 1)
      this.speed *= Math.exp(-dt * 9 * impact)
    }
  }
}

// Light fields only. The engines, gates and illuminated edge trim are all
// already part of the Greenware models. These overlays emit no shadows.
const additive = {
  blending: AdditiveBlending,
  transparent: true,
  depthWrite: false,
  side: DoubleSide,
}

function lights(stage: Stage) {
  const ship = stage.asset.scene
  const rig = new Group()
  rig.name = 'Drive and survey light'
  ship.add(rig)

  // Seven luminous apertures, including the little pair beneath the city.
  // Project the length of each plume before shading its taper. The same
  // quads become soft circular glows when looking straight into the drives.
  const vents = [[0, 14, -876, 49], [82, 16, -854, 31], [141, -4, -846, 25], [41, 73, -827, 17]]
  const positions: number[] = [], corners: number[] = [], radii: number[] = []
  for (const [x, y, z, r] of vents) {
    for (const sign of x ? [-1, 1] : [1]) {
      for (const corner of [[0,-1],[1,-1],[1,1],[0,-1],[1,1],[0,1]]) {
        positions.push(x*sign, y, z-.68*r)
        corners.push(...corner)
        radii.push(r)
      }
    }
  }
  const clock = { value: 0 }, heat = { value: 0 }, boost = { value: 0 }
  const glow = new BufferGeometry()
  glow.setAttribute('position', new Float32BufferAttribute(positions, 3))
  glow.setAttribute('corner', new Float32BufferAttribute(corners, 2))
  glow.setAttribute('radius', new Float32BufferAttribute(radii, 1))
  const jets = new Mesh(glow, new ShaderMaterial({
    ...additive,
    uniforms: { clock, heat, boost },
    vertexShader: /* glsl */ `
      uniform float clock, heat, boost;
      attribute vec2 corner;
      attribute float radius;
      varying vec2 local;
      varying float reach, phase;
      void main() {
        phase = position.x*.081+position.y*.23;
        float wave = sin(8.1*clock+phase)*.36+sin(12.3*clock-phase)*.18;
        float plume = radius*(.58+heat*(4.5+wave)+boost*6.3);
        vec4 a = modelViewMatrix * vec4(position, 1.);
        vec4 b = modelViewMatrix * vec4(position-vec3(0.,0.,plume), 1.);
        vec2 delta = b.xy*(a.z/min(-1.,b.z))-a.xy;
        float span = length(delta);
        vec2 tangent = span > .003 ? delta/span : vec2(1.,0.);
        reach = span/radius;
        local = vec2(mix(-2.5, reach+2.5, corner.x), corner.y*2.5);
        vec2 p = a.xy + radius*(local.x*tangent + local.y*vec2(-tangent.y,tangent.x));
        gl_Position = projectionMatrix * vec4(p, a.z, 1.);
        if (a.z > -1.) gl_Position = vec4(2.,2.,2.,1.);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float clock, heat, boost;
      varying vec2 local;
      varying float reach, phase;
      void main() {
        float x = clamp(local.x,0.,reach);
        float t = x/max(.01,reach);
        float radius = length(local - vec2(x,0.));
        float shimmer = .84+.16*sin(17.*x-38.*clock+phase);
        float fade = 1.-smoothstep(.026,1.,t);
        float core = exp(-6.1*radius*radius/(1.02-.69*t));
        float aura = exp(-1.09*radius*radius);
        float glow = exp(-.69*dot(local,local));
        vec3 energy = mix(vec3(.018,.248,1.),vec3(.74,1.,1.),core);
        float intensity = (.64*core*shimmer+.35*aura)*fade + .44*glow;
        gl_FragColor = vec4(energy, intensity*(.67+.77*heat+.61*boost));
        #include <colorspace_fragment>
      }
    `,
  }))
  jets.name = 'Ion light'
  jets.frustumCulled = false
  jets.renderOrder = 3
  rig.add(jets)

  // A spreading survey ripple. It has no hit test or interaction with geometry.
  const age = { value: 3 }
  const pulse = new Mesh(new PlaneGeometry(2, 2), new ShaderMaterial({
    ...additive,
    uniforms: { age },
    vertexShader: /* glsl */ `
      varying vec2 p;
      void main() {
        p = position.xy;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec2 p;
      uniform float age;
      void main() {
        float r = length(p);
        float theta = atan(p.y,p.x+.00001);
        float wave = r - .83 + .015*sin(theta*7.+age*3.) + .013*sin(theta*4.-age*4.);
        float inner = exp(-abs(wave+.09)*71.);
        float crest = exp(-abs(wave)*179.);
        float glow = exp(-abs(wave)*18.);
        float rays = pow(max(0.,cos(theta*62.+age)),14.);
        float power = .91*crest+.31*inner+.26*glow+.105*rays*(1.-smoothstep(.47,.83,r));
        gl_FragColor = vec4(mix(vec3(.006,.34,.77),vec3(.54,1.,.97),crest),
          power*(1.-smoothstep(.39,1.52,age))*smoothstep(0.,.09,age));
        #include <colorspace_fragment>
      }
    `,
  }))
  pulse.name = 'Survey echo'
  pulse.position.z = 1060
  pulse.visible = false
  rig.add(pulse)

  const lamps = new BufferGeometry()
  const lampsAt = dock.signals.concat(dock.beacons.flat())
  lamps.setAttribute('position', new Float32BufferAttribute(lampsAt.flatMap(p => world(p).toArray()), 3))
  lamps.setAttribute('number', new Float32BufferAttribute(lampsAt.map((_,i) =>
    i < dock.signals.length ? -1 : Math.floor((i-dock.signals.length)/4)), 1))
  const active = { value: 0 }, pixels = { value: 780 }
  const guidance = new Points(lamps, new ShaderMaterial({
    ...additive,
    uniforms: { clock, nextGate: active, pixels },
    vertexShader: /* glsl */ `
      attribute float number;
      uniform float clock, nextGate, pixels;
      varying float power;
      varying vec3 tint;
      void main() {
        vec4 v = modelViewMatrix * vec4(position,1.);
        gl_Position = projectionMatrix*v;
        bool guiding = number==nextGate && number>=0.;
        float wink = pow(.5+.5*cos(clock*3.7+number*.48),5.);
        float size = number<0. ? 42. : guiding ? 515. : 139.;
        gl_PointSize = clamp(size * projectionMatrix[1][1]*pixels/max(1.,-v.z),3.,240.);
        power = (guiding ? .78+.54*wink : .21+.52*wink) * (1.-smoothstep(6600.,18900.,-v.z));
        tint = guiding ? vec3(.22,1.,.97) : vec3(1.,.58,.14);
      }
    `,
    fragmentShader: /* glsl */ `
      varying float power;
      varying vec3 tint;
      void main() {
        vec2 p = gl_PointCoord-.5;
        float d = length(p);
        float glow = .26*exp(-10.*d)+.91*exp(-110.*d);
        glow += .06*exp(-86.*abs(p.y)-6.1*abs(p.x));
        gl_FragColor = vec4(tint,glow*power);
        #include <colorspace_fragment>
      }
    `,
  }))
  guidance.name = 'Approach lights'
  stage.scene.add(guidance)

  return {
    update(t: number, power: number, overdrive: number, echo: number, next: number) {
      clock.value = t
      heat.value = power
      boost.value = overdrive
      age.value = echo
      pulse.visible = echo < 1.52
      pulse.scale.setScalar(78 + 1540*echo)
      active.value = next
      pixels.value = stage.renderer.domElement.height * .5
      guidance.visible = !!stage.set?.visible
    },
    dispose() {
      rig.removeFromParent()
      guidance.removeFromParent()
      for (const light of [jets, pulse, guidance]) {
        light.geometry.dispose()
        light.material.dispose()
      }
    },
  }
}

function photography(stage: Stage) {
  const aspect = Math.max(.38, stage.camera.aspect)
  const portrait = aspect < .90
  const tight = aspect < 1.57
  // Keep the horizontal field broad enough for each silhouette as the
  // viewport narrows. The portrait angles look farther down the keel.
  function view(name: string, eye: number[], target: number[], vertical: number, span = 0, min = 1170): Shot {
    const vfov = Math.max(vertical, 2 * MathUtils.radToDeg(Math.atan(span / aspect)))
    return { name, eye: new Vector3(...eye), target: new Vector3(...target), vfov, min, max: 7400 }
  }
  const bridge = dock.frames.bridge as [number[], number[], number]
  const shots = [
    portrait ? view('Aurelian', [853,1297,1990], [28,24,160], 34, .231)
      : tight ? view('Aurelian', [1430,855,1340], [0,0,58], 36, .470)
      : view('Aurelian', [1163,702,1239], [0,53,179], 32, .493),
    portrait ? view('Solar crossing', [668,1272,-1757], [-119,-30,-250], 45, .310)
      : view('Solar crossing', [1255,617,-495], [0,15,-165], 53, .8),
    portrait ? view('The crown', [447,313,-1770], [-39,12,-648], 42, .321, 410)
      : view('The crown', [638,268,-1368], [0,8,-592], 43, .53, 410),
    portrait ? view('In silhouette', [1341,-1264,-1833], [-165,28,-75], 35, .368)
      : view('In silhouette', [2200,-745,-757], [0,62,0], 37, .51),
    portrait ? view('Meridian Station', [-688,2018,2150], [-105,-53,17], 56, .403)
      : view('Meridian Station', [-1177,714,1679], [-43,-99,-12], 52, .76),
    portrait ? view('Departure lane', [0,783,-3040], [-85,-122,638], 52, .398)
      : view('Departure lane', [0,633,-2420], [0,-122,638], 54, .54),
    view('On the quay', world(bridge[0]).toArray(), world(bridge[1]).toArray(), 57, .485, 240),
  ]
  const atPort = new Set(shots.slice(4))
  return { shots, atPort }
}

/** A chase camera behind a ship facing +Z, and a viewpoint on the raised bridge. */
export function flight(stage: Stage): World {
  const { scene, camera, asset, set } = stage
  const ship = asset.scene
  const { shots, atPort } = photography(stage)
  const sky = orbit(stage, sun)
  const key = new DirectionalLight(0xffe6c3, 4.3)
  const rim = new DirectionalLight(0x8ed9ff, 1.31)
  const fill = new HemisphereLight(0x91abc9, 0x5d99cb, .38)
  rim.position.set(.74,-.48,-.28)
  key.castShadow = !stage.low
  key.shadow.mapSize.setScalar(stage.mobile ? 1024 : 3072)
  Object.assign(key.shadow.camera, {
    near: 310, far: 7300, left: -1490, right: 1490, top: 1490, bottom: -1490,
  })
  key.shadow.camera.updateProjectionMatrix()
  key.shadow.bias = -.00006
  key.shadow.normalBias = .38
  key.shadow.autoUpdate = false
  const previousIntensity = scene.environmentIntensity
  scene.environmentIntensity = .39
  scene.add(key, key.target, fill, rim)
  function shadows(object: Object3D) {
    if ((object as Mesh).isMesh)
      object.receiveShadow = object.castShadow = !stage.low
  }
  ship.traverse(shadows)
  set?.traverse(shadows)
  const fx = lights(stage)
  camera.near = 2
  camera.far = 100000
  camera.updateProjectionMatrix()

  let pilot = new Pilot()
  let playing = false
  let current = shots[0]
  let clock = 0
  let cameraYaw = 0, cameraPitch = 0, pull = 1
  const look = new Vector3(), correction = new Vector3()
  const orientation = new Quaternion()
  const angles = new Euler(0,0,0,'YXZ')

  function illuminate() {
    key.position.copy(ship.position).addScaledVector(sun, 3650)
    key.target.position.copy(ship.position)
    key.shadow.needsUpdate = true
  }

  function reset() {
    pilot = new Pilot()
    ship.position.copy(pilot.position)
    ship.quaternion.identity()
    cameraYaw = cameraPitch = 0
    pull = 1
    camera.up.copy(up)
    illuminate()
    fx.update(clock, 0, 0, 3, 0)
  }

  function inspect(shot: Shot) {
    current = shot
    if (set) set.visible = atPort.has(shot)
    reset()
  }

  function cockpit(dt: number) {
    const { position, rotation, yaw, pitch, bank, boost } = pilot
    const narrow = camera.aspect < .88
    cameraYaw += angle(yaw - cameraYaw) * (1-Math.exp(-dt*7.4))
    cameraPitch = damp(cameraPitch, pitch, 9., dt)
    pull = damp(pull, pilot.distance, 6., dt)
    if (pilot.chase) {
      orientation.setFromEuler(angles.set(-cameraPitch,-cameraYaw,bank*.22))
      const lift = narrow ? 750 : 654
      camera.position.set(0, lift, -2320*pull).applyQuaternion(orientation).add(position)
      look.set(0, 86, 386).applyQuaternion(rotation).add(position)
      camera.fov = (narrow ? 65 : 48) + 4*pilot.heat + 8*boost
      // The camera crosses a ring after the tail does. Ease around the inner
      // lip before the near plane reaches it, even during a climbing turn.
      for (const g of gates) {
        const dz = Math.abs(camera.position.z-g.z)
        if (dz > 640) continue
        const dx = camera.position.x-g.x, dy = camera.position.y-g.y
        const r = Math.hypot(dx,dy)
        if (r < 818 || r > 1470) continue
        const target = r < 1112 ? 818 : 1470
        const f = (1-smoothstep(dz,141,640))*(target/r-1)
        camera.position.x += dx*f
        camera.position.y += dy*f
      }
      for (let i=0; i<3 && avoid(camera.position, 64, correction) > 0; i++)
        camera.position.add(correction)
    } else {
      orientation.setFromEuler(angles.set(-pitch,-yaw,bank*.66))
      camera.position.set(0, 204, -414).applyQuaternion(rotation).add(position)
      look.set(0, 79, 1430).applyQuaternion(rotation).add(position)
      camera.fov = (narrow ? 79 : 62) + 8*boost
    }
    camera.up.copy(up).applyQuaternion(orientation)
    camera.lookAt(look)
    camera.updateProjectionMatrix()
  }

  inspect(current)
  return {
    shots,
    shot: inspect,
    play(active) {
      playing = active
      if (!active) {
        inspect(current)
        return
      }
      if (set) set.visible = true
      reset()
      cockpit(0)
    },
    update(dt, input) {
      clock += dt
      sky.update(dt)
      if (!playing) {
        fx.update(clock, 0, 0, 3, 0)
        return
      }
      if (input.pressed.has('KeyR')) reset()
      else pilot.advance(dt,input)
      ship.position.copy(pilot.position)
      ship.quaternion.copy(pilot.rotation)
      cockpit(dt)
      illuminate()
      fx.update(clock, pilot.heat, pilot.boost, pilot.pulse, pilot.next)
    },
    status() {
      const n = pilot.passed.size
      if (pilot.boundary) return 'Returning to the lane'
      if (pilot.clearance > 0) return 'Close clearance · Turn away'
      if (pilot.position.z < 1) return 'Moored · Thrust to depart'
      if (pilot.position.z <= release) return 'Leaving Meridian Station'
      if (n === gates.length) return 'All six gates crossed · Free flight'
      const speed = Math.round(pilot.speed)
      return `${n} / ${gates.length} gates · ${speed} m/s`
    },
    dispose() {
      fx.dispose()
      sky.dispose()
      key.shadow.dispose()
      scene.remove(key, key.target, rim, fill)
      scene.environmentIntensity = previousIntensity
      camera.up.copy(up)
    },
  }
}

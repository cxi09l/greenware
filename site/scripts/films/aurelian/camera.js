// The Aurelian. A single orbital pass in the moving frame of the ship.
// Geometry is the final compact Greenware vessel, with no mesh adjustments.
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js'
import {RenderPass} from 'three/addons/postprocessing/RenderPass.js'
import {UnrealBloomPass} from 'three/addons/postprocessing/UnrealBloomPass.js'
import {ShaderPass} from 'three/addons/postprocessing/ShaderPass.js'
import {OutputPass} from 'three/addons/postprocessing/OutputPass.js'
import {orbit} from '/sky.js'

const v = (...x) => new T.Vector3(...x)
const { degToRad: rad, clamp } = T.MathUtils
const track = []
let cfg, scene, camera, renderer, ship, sun, rim, polar, probes, canvas, ctx, composite, sky, skyMaterial
let rows
const speed = 3.42 // km/s along the circular orbit
const orbitRadius = 1649 // km from planet centre
const spin = speed/orbitRadius
const axis = v(1, 0, 0)
const epoch = 250 // Sun crosses the upper needle at this frame.
const horizontal = [
 // frame | azimuth aft to forward | radius | eye Y | look Z | look Y | lens | roll
    [  0, 131.218, 1586,  718,  155,  52,   32,    0],
    [ 34,   123.3, 1594,  673,  133,  51,   34, -1.5],
    [ 65,   110.4, 1611,  570,   75,  49,   38, -1.6],
    [ 87,     101, 1610,  494,    0,  44,   41, -1.1],
    [124,      94, 1580,  458,  -46,  48,   43,  -.5],
    [153,      89, 1550,  437,  -82,  49,   44,  -.1],
    [182,      84, 1562,  397, -138,  53,   44,   .4],
    [200,    79.5, 1558,  348, -176,  58,   44,   .6],
    [223,      69, 1440,  235, -245,  62,   43,  1.1],
    [250,    54.4, 1200,  123, -398,  58,   42,  1.7],
    [274,    41.8, 1070,  138, -571,  43, 41.5,  1.1],
    [299,      31,  938,  179, -715,  28,   41,  .35],
    [319,    23.5,  850,  203, -799,  27,   41,    0],
    [353,    15.2,  827,  249, -765,  31,   39,   -1],
    [390,    10.7,  871,  315, -697,  39,   36,  -.4],
    [431,     7.8,  958,  407, -614,  47,   33,    0],
]
// A distinct, banked camera move for the tall composition.
const vertical = [
    [  0,     151, 1518, 1318,  106,  64,   46,  -15],
    [ 34,     146, 1594, 1192,  106,  51,   48,  -24],
    [ 65,     125, 1800,  931,   65,  49,   53,  -45],
    [ 87,     105, 1930,  749,    0,  44,   57,  -58],
    [124,      94, 1980,  606,  -46,  48,   59,  -63],
    [153,      89, 1980,  468,  -82,  49,   59,  -66],
    [182,      84, 1982,  397, -138,  53,   59,  -68],
    [200,    79.5, 1978,  348, -176,  58,   58,  -68],
    [223,      69, 1850,  235, -245,  62,   58,  -68],
    [250,    54.4, 1692,  129, -405,  58,   57,  -68],
    [274,      38, 1550,  158, -571,  43,   57,  -58],
    [299,      21, 1280,  199, -715,  28,   58,  -31],
    [319,      13, 1010,  229, -799,  27,   58,  -14],
    [353,     8.2,  937,  249, -765,  31,   52,   -2],
    [390,     6.7,  856,  315, -697,  39,   39,    1],
    [431,     5.8,  958,  407, -614,  47,   35,    0],
]

// Constant coasting speed plus the double integral of a cubic throttle rise.
// Ship and camera share an orbit until ignition. The camera then coasts while
// the capital ship continues to accelerate in the positive axial direction.

function drift(frame) {
    const t = Math.max(0, (frame-cfg.beats.departure)/cfg.rate), duration = 1.10
    const u = t/duration
    const x = u<=1 ? (.25-.10*u)*u**4 : .5*u*u-.5*u+.15
    return 495*duration*duration*x
}

function settle(x, a, b) {
    const t = clamp((x-a)/(b-a), 0, 1)
    return t*t*(3-2*t)
}
let beams
const reactors = [], drives = []

function exhaust() {
  // Optical emission in seven finite gas volumes. Only integrate from the
  // camera up to the first visible surface. The occlusion comes from the
  // actual multisampled depth of the ship and its rear crown.
  const result = new ShaderPass({
    uniforms:{
      tDiffuse:{value: null}, zMap:{value: null}, basis:{value: new T.Matrix3()},
      eye:{value: v()}, lens:{value: new T.Vector2()}, heat:{value: 0}, flow:{value: 0}, seconds:{value: 0},
      ports:{value:[[0, 14, -876, 49], [82, 16, -854, 31], [-82, 16, -854, 31],
        [141,-4,-846,25],[-141,-4,-846,25],[41,73,-827,17],[-41,73,-827,17]].map(q=>new T.Vector4(...q))}
    },
    vertexShader:`
      varying vec2 uv0;
      void main(){uv0=uv;gl_Position=vec4(position.xy,0.,1.);}
    `,
    fragmentShader:`
      uniform sampler2D tDiffuse, zMap;
      uniform mat3 basis;
      uniform vec3 eye;
      uniform vec2 lens;
      uniform float heat, flow, seconds;
      uniform vec4 ports[7];
      varying vec2 uv0;
      // A projected ellipsoidal Gaussian integrated analytically along the ray.
      float beam(vec3 ray,vec3 p,vec3 extent,float d) {
        vec3 a=ray/extent;
        vec3 q=p/extent;
        float s=inversesqrt(dot(a,a));
        float closest=-dot(q,a)*s*s;
        vec3 nearPoint=q+a*closest;
        float power=dot(nearPoint,nearPoint);
        float entrance=smoothstep(-2.,2.,closest/s);
        float exit=smoothstep(-2.,2.,(d-closest)/s);
        return exp(-.5*power)*min(s/extent.x,2.6)*entrance*exit;
      }
      void main(){
        gl_FragColor=texture2D(tDiffuse,uv0);
        if(heat<.0004)return;
        vec3 sight=vec3(lens*(uv0*2.-1.),-1.);
        vec3 ray=basis*normalize(sight);
        float z=texture2D(zMap,uv0).x;
        float d=length(sight)*60000./(60000.-59999.*z);
        vec3 emission=vec3(0.);
        for(int i=0;i<7;i++) {
          vec4 port=ports[i];
          vec3 p=(eye-port.xyz)/port.w+vec3(0.,0.,.62);
          float phase=15.2*seconds+abs(port.x)*.12;
          float lengthening=(1.+.026*sin(phase)+.012*sin(2.27*phase))*flow;
          float reach=.17+lengthening*5.6;
          float front=d/port.w;
          vec3 flame=p+vec3(0.,0.,reach*.21);
          float core=beam(ray,flame,vec3(.248,.248,.16+reach*.217),front);
          float glow=beam(ray,flame,vec3(.45,.45,.31+reach*.37),front);
          float halo=beam(ray,p,vec3(.84,.84,.96),front);
          float plume=beam(ray,p+vec3(0.,0.,reach*.75),vec3(.249,.249,.2+reach*.39),front);
          float ion=beam(ray,p+vec3(0.,0.,reach*1.36),vec3(.39,.39,.28+reach*.43),front);
          emission+=vec3(.265,.94,2.21)*core+vec3(.018,.133,.38)*glow+vec3(.007,.032,.086)*halo;
          emission+=vec3(.025,.21,.64)*flow*plume+vec3(.002,.032,.17)*flow*ion;
        }
        gl_FragColor.rgb+=emission*heat;
      }
    `
  })
  result.material.depthWrite = false
  result.material.depthTest = false
  const render = result.render.bind(result)
  result.render = (r, dst, src, ...rest) => {
    result.uniforms.zMap.value = src.depthTexture
    render(r, dst, src, ...rest)
  }
  for (const sign of [-1, 1]) {
    const drive = new T.PointLight(0x66cdff, 0, 360, 2)
    drive.position.set(104*sign, 12, -1018)
    scene.add(drive)
    drives.push(drive)
  }
  return result
}

function illuminate(frame) {
    const heat = settle(frame, cfg.beats.charge, 307)
    const flow = settle(frame, cfg.beats.departure-3, 332)
    const flare = Math.exp(-(((frame-306)/6.4)**2))
    const u = beams.uniforms
    u.eye.value.copy(camera.position)
    u.basis.value.setFromMatrix4(camera.matrixWorld)
    u.lens.value.set(1/camera.projectionMatrix.elements[0], 1/camera.projectionMatrix.elements[5])
    u.seconds.value = frame/cfg.rate
    u.heat.value = heat*(.78+.49*flare)
    u.flow.value = flow
    beams.enabled = heat > .0001
    for (const [material, base] of reactors) {
        material.emissiveIntensity = base * (.75 + heat*.65 + flare*.52)
    }
    for (const drive of drives) drive.intensity = heat * (34000 + flare*18500)
}

// Cubic Hermite interpolation with monotone slopes at the keys. This avoids
// overshooting the close approach to the stern or the bank at broadside.
function curve(frame, k) {
    let i = 1
    while (i < rows.length-1 && rows[i][0] < frame) i++
    const j = i-1
    const span = rows[i][0]-rows[j][0]
    const u = (frame-rows[j][0])/span
    function slope(a, b) { return (rows[a][k]-rows[b][k]) / (rows[a][0]-rows[b][0]) }
    function tangent(n) {
        if (n === 0 || n === rows.length-1) return slope(i, j)
        const a = slope(n, n-1), b = slope(n+1, n)
        return a*b <= 0 ? 0 : 2*a*b/(a+b)
    }
    return rows[j][k]*(1+u*u*(2*u-3))+u*(u-1)**2*tangent(j)*span
          +rows[i][k]*u*u*(3-2*u)+(u-1)*u*u*tangent(i)*span
}

function rail(frame) {
    const [az, r, y, z, cy, fov, roll] = [1, 2, 3, 4, 5, 6, 7].map(k => curve(frame, k))
    const eye = v(r*Math.sin(rad(az)), y, z-r*Math.cos(rad(az)))
    const distance = drift(frame), end = settle(frame, 301, 431)
    eye.z -= distance
    return {eye, target: v(-distance*.024*end, cy-distance*.063*end, z), fov, roll}
}
// Exact solar alignment on the upper needle. Its peak sits 308 m over the keel.
let sunlight

function transform(frame) {
    const { eye, target, fov, roll } = rail(frame)
    camera.position.copy(eye)
    camera.up.set(0, 1, 0)
    camera.lookAt(target)
    camera.rotateZ(rad(roll))
    if (cfg.w < cfg.h) {
        // Pan and tilt on the rolled camera axes to follow the true centre of
        // the visible ship. This leaves the upper and lower deck tips in view.
        const px = .074 + .113*settle(frame, 26, 213) - .085*settle(frame, 220, 288) - .089*settle(frame, 320, 397)
        const py = -.111 + .094*settle(frame, 21, 93) - .038*settle(frame, 174, 253) + .055*settle(frame, 270, 334)
        const span = Math.tan(rad(fov / 2))
        camera.rotateY(-Math.atan(px*span*camera.aspect))
        camera.rotateX(Math.atan(py*span))
    }
    camera.fov = fov
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    const t = (frame-epoch)/cfg.rate
    const theta = t*spin+drift(frame)*.001/orbitRadius
    const orientation = new T.Matrix4().makeRotationX(theta)
    const uniforms = skyMaterial.uniforms
    uniforms.toPlanet.value.setFromMatrix4(orientation)
    uniforms.seconds.value = frame/cfg.rate
    sun.position.copy(sunlight).applyAxisAngle(axis, -theta).multiplyScalar(3640)
    sun.shadow.needsUpdate = true
    illuminate(frame)
}

function skyProbe() {
    // Only the planet, sky and sun enter the environment map. The polished hull
    // receives the same colour and horizon as the image behind it.
    const cube = new T.WebGLCubeRenderTarget(512, {type: T.HalfFloatType})
    const reflector = new T.CubeCamera(1, 60000, cube)
    reflector.update(renderer, scene)
    const pmrem = new T.PMREMGenerator(renderer)
    probes = pmrem.fromCubemap(cube.texture)
    scene.environment = probes.texture
    scene.environmentIntensity = .59
    cube.dispose()
    pmrem.dispose()
}

window.start = async setup => {
    cfg = setup
    rows = cfg.w < cfg.h ? vertical : horizontal
    sunlight = v(0, 285, -617).sub(rail(epoch).eye).normalize()
    scene = new T.Scene()
    camera = new T.PerspectiveCamera(40, cfg.w/cfg.h, 1, 60000)
    renderer = new T.WebGLRenderer({antialias: false, alpha: false, preserveDrawingBuffer: true, powerPreference:'high-performance'})
    const width = Math.round(cfg.w*cfg.ss), height = Math.round(cfg.h*cfg.ss)
    renderer.setSize(width, height, false)
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = T.PCFShadowMap
    renderer.toneMapping = T.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.02
    sky = orbit({scene, camera, renderer, mobile: false, low: false}, sunlight)
    // Rotate the planet relative to the moving camera. The shader still samples
    // the fixed solar vector and the same layered ocean and clouds as the site.
    skyMaterial = scene.getObjectByName('Sea and sky').material
    skyMaterial.uniforms.toPlanet = {value: new T.Matrix3().identity()}
    skyMaterial.fragmentShader = skyMaterial.fragmentShader
        .replace('uniform float seconds;', 'uniform float seconds; uniform mat3 toPlanet;')
        .replace('vec3 eye = vec3(0.,radius+59.,0.) + cameraPosition*.001;', 'vec3 eye = toPlanet * (vec3(0.,radius+59.,0.) + cameraPosition*.001);')
        .replace('vec3 ray = normalize(sightline);','vec3 ray = normalize(toPlanet * sightline);')
    if (!skyMaterial.fragmentShader.includes('normalize(toPlanet') ||
        !skyMaterial.fragmentShader.includes('eye = toPlanet *')) throw Error('Planet rotation unavailable')
    skyProbe()
    const importer = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
    ship = (await importer.loadAsync('/ship')).scene
    scene.add(ship)
    ship.traverse(o => {
        if (!o.isMesh) return
        o.castShadow = o.receiveShadow = true
        if (o.material.name === 'flux') o.material.emissive.multiply(new T.Color(.54, .67, 1))
        if (o.material.name === 'core') {
            o.material.emissive.multiply(new T.Color(.43, .68, .98))
            reactors.push([o.material, o.material.emissiveIntensity])
        }
        for (const map of [o.material.map, o.material.normalMap, o.material.metalnessMap]) if (map) map.anisotropy = 12
    })
    sun = new T.DirectionalLight(0xffe6b9, 4.6)
    sun.castShadow = true
    sun.shadow.mapSize.setScalar(Math.max(cfg.w, cfg.h) > 1200 ? 4096 : 3072)
    sun.shadow.normalBias = .23
    sun.shadow.bias = -.000042
    sun.shadow.radius = 2.04
    Object.assign(sun.shadow.camera, {near: 1840, far: 5320, left:-1045, right: 1045, top: 424, bottom:-424})
    sun.shadow.camera.updateProjectionMatrix()
    rim = new T.DirectionalLight(0x9fd7ff, 1.53)
    rim.position.set(.65, -.51, .15)
    polar = new T.DirectionalLight(0xe5f5ff, 1.22)
    polar.position.set(.41, .93, -.84)
    scene.add(sun, sun.target, rim, polar, new T.HemisphereLight(0xcee5ff, 0x679eca, .34))
    const rt = new T.WebGLRenderTarget(width, height, {type: T.HalfFloatType, samples: 4, depthBuffer: true})
    rt.depthTexture = new T.DepthTexture(width, height, T.UnsignedIntType)
    composite = new EffectComposer(renderer, rt)
    composite.addPass(new RenderPass(scene, camera))
    beams = exhaust()
    composite.addPass(beams)
    composite.addPass(new UnrealBloomPass(new T.Vector2(width, height), .066, .33, 1.47))
    // A soft shoulder ahead of the display transform preserves structure
    // even in the brightest gold glints and in the first row of engines.
    const output = new OutputPass()
    const sample = 'gl_FragColor = texture2D( tDiffuse, vUv );'
    if (!output.material.fragmentShader.includes(sample)) throw Error('Output transform changed')
    output.material.fragmentShader = output.material.fragmentShader.replace(sample,
        sample+' vec3 over=max(gl_FragColor.rgb - 2.3,vec3(0.)); gl_FragColor.rgb += over/(1.+over*.159) - over;')
    composite.addPass(output)
    canvas = document.createElement('canvas')
    canvas.width = cfg.w
    canvas.height = cfg.h
    ctx = canvas.getContext('2d', {alpha: false, colorSpace:'srgb'})
    ctx.imageSmoothingQuality = 'high'
    return 'Aurelian, departure '+cfg.w+'x'+cfg.h
}

window.record = frame => {
    transform(frame)
    track.push({frame, drift: drift(frame), eye: camera.position.toArray(), orientation: camera.quaternion.toArray(), fov: camera.fov})
    for (let i = 0; i < cfg.samples; i++) {
        const shutter = ((i+.5)/cfg.samples-.5)*.45
        transform(frame+shutter)
        composite.render(1/cfg.rate)
        ctx.globalAlpha = 1/(i+1)
        ctx.drawImage(renderer.domElement, 0, 0, cfg.w, cfg.h)
    }
    ctx.globalAlpha = 1
    return canvas.toDataURL(cfg.lossless ? 'image/png' : 'image/jpeg', .97).split(',')[1]
}

window.check = () => {
    const err = renderer.getContext().getError()
    if (err !== 0) throw Error('WebGL error '+err)
    sky.dispose()
    probes.dispose()
    composite.dispose()
    renderer.dispose()
    return track
}

window.ready = true

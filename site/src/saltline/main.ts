import './saltline.css'
import town from '../data/saltline.model.json'
import redline from '../data/redline.model.json'
import afterglow from '../data/afterglow.model.json'
import redlineMotion from './motion/redline.json?url'
import afterglowMotion from './motion/afterglow.json?url'
import { readBytes } from '../transfer'
import { heldKeys } from './world/input.ts'
import { touchControls } from './touch.ts'
import { createSecondary, type Secondary } from './sim/secondary.ts'
import { Pace, PHONE_SCALES, SCALES } from './pace.ts'
import { LayeredShadowNode } from './lighting/layered-shadows.ts'
import {
  NoToneMapping, PCFShadowMap, Color, DirectionalLight, FogExp2, HemisphereLight, PerspectiveCamera, Scene,
  SRGBColorSpace, Vector3,
} from 'three'
import { WebGPURenderer } from 'three/webgpu'
import {
  driveActor, loadActor, placeActor, requestMove, standActor, strikeTouch,
  type Actor, type CastName,
} from './world/actor.ts'
import { district, levels } from './world/assembled/index.ts'
import { shots } from './world/assembled/views.ts'
import { boomLimit, surface } from './world/navigation.ts'
import { clamp } from './world/reach.ts'
import type { Move } from './world/moves.ts'
import type { ClipData } from './world/clips.ts'

const canvas = document.querySelector('canvas')
if (!canvas) throw new Error('Missing canvas')
const hud = document.querySelector<HTMLElement>('#hud')
const fpsEl = document.querySelector<HTMLElement>('#fps')
const whoEl = document.querySelector('#who')
const statusEl = document.querySelector('#status')
const modes = [...document.querySelectorAll<HTMLButtonElement>('button[data-mode]')]
const outerwear = document.querySelector<HTMLButtonElement>('#outerwear')
const playControls = document.querySelector<HTMLElement>('#play-controls')
const flyControls = document.querySelector<HTMLElement>('#fly-controls')
if (!hud || !fpsEl || !whoEl || !statusEl || modes.length !== 3 || !outerwear || !playControls || !flyControls) {
  throw new Error('Missing HUD nodes')
}

const params=new URLSearchParams(location.search)
const shotMenu=document.querySelector<HTMLSelectElement>('#shot')!
const sensitivity=document.querySelector<HTMLInputElement>('#speed')!
for (const key of Object.keys(shots)) shotMenu.add(new Option(key[0].toUpperCase()+key.slice(1), key))
let preset = ''
let jump = false
let locked = false
/** Forget everything held. Releases are not delivered once focus is gone. */
function clearInput(why = 'reset'){
  input.clear(why)
  touch?.release()
  finger=null
  jump=false
}
function setShot(camera:PerspectiveCamera,key:string){
  if(!Object.hasOwn(shots,key))return
  selectView(2,camera)
  const shot=shots[key as keyof typeof shots]
  camera.position.fromArray(shot.position)
  camera.lookAt(new Vector3().fromArray(shot.target))
  camera.fov=shot.fov
  camera.updateProjectionMatrix()
  camera.getWorldDirection(forward)
  camPitch=-Math.asin(forward.y)
  camYaw=Math.atan2(-forward.x,-forward.z)
  preset=shotMenu.value=key
}
const input = heldKeys()
const keys = input.keys
const wish = { x: 0, z: 0 }
const forward = new Vector3()
const camTarget = new Vector3()
const camOffset = new Vector3()
const boomDir = new Vector3()
const lastBoomTarget = new Vector3(Infinity, 0, 0)
const lastBoomDirection = new Vector3()
let boomDistance = 4.2

let camYaw = 0
let camPitch = .18
/** The mouse button or finger that is turning the camera. */
let finger: number | null = null
let lastX = 0, lastY = 0
let playerIndex = 0
let freeCamera = false
let fps = 60
let fpsAge = 0
let frames = 0
let poseCost = 0
let renderCost = 0
let shadowUpdates = 0

const phone = matchMedia('(pointer: coarse)').matches
document.body.classList.toggle('touch', phone)
let touch: ReturnType<typeof touchControls> | undefined

function showError(error: unknown) {
  const message = error instanceof Error ? error.message : String(error)
  statusEl!.textContent = message
  console.error(error)
}

async function makeRenderer(view: HTMLCanvasElement) {
  const antialias = !new URLSearchParams(location.search).has('no-msaa')
  const gpu = 'gpu' in navigator && !!(navigator as Navigator & { gpu?: unknown }).gpu
  if (gpu&&!params.has("webgl")) {
    try {
      const renderer = new WebGPURenderer({ canvas: view, antialias })
      await renderer.init()
      return {renderer,webgpu:'isWebGPUBackend' in renderer.backend}
    } catch (error) {
      console.warn('WebGPU initialization failed, falling back to WebGL', error)
    }
  }
  const renderer = new WebGPURenderer({ canvas: view, antialias, forceWebGL: true })
  await renderer.init()
  return { renderer, webgpu: false as const }
}

function bindInput(camera: PerspectiveCamera) {
  window.addEventListener('keydown', event => {
    // Alt and the system key would otherwise move focus to a menu.
    if(event.key==='Alt'||event.key==='Meta')event.preventDefault()
    else if(event.target instanceof HTMLSelectElement || event.target instanceof HTMLInputElement)return
    if(event.code==='Space')event.preventDefault()
    if(!input.down(event))return
    if(event.code==='Space'){jump=!freeCamera;return}
    if(event.code==='KeyV'){hud!.hidden=!hud!.hidden;return}
    const mode = ['Digit1', 'Digit2', 'Digit3'].indexOf(event.code)
    if (mode !== -1) {
      selectView(mode, camera)
      return
    }
    if (freeCamera) return
    const player = cast[playerIndex]
    if (!player) return
    const moves: Record<string, [Move, number?]> = {
      KeyJ: ['jab'], KeyK: ['cross'], KeyH: ['hook'], KeyU: ['uppercut'],
      KeyF: ['front_kick'], KeyR: ['roundhouse'], KeyQ: ['slip', 1], KeyE: ['slip', -1],
    }
    const move = moves[event.code]
    if (move) requestMove(player, move[0], move[1] ?? 1)
  })
  window.addEventListener('keyup', event => {
    if(event.key==='Alt'||event.key==='Meta')event.preventDefault()
    input.up(event)
  })
  window.addEventListener('mousedown', event => input.checkShift(event.shiftKey))
  window.addEventListener('blur', ()=>clearInput('window blur'))
  window.addEventListener('pagehide',()=>clearInput('page hidden'))
  document.addEventListener('visibilitychange',()=>clearInput('visibility'))
  // A context menu takes the key releases with it.
  window.addEventListener('contextmenu',event=>{event.preventDefault();if(!phone)clearInput('context menu')})
  // So does a form control's popup; give focus back once it has been used.
  document.addEventListener('focusin',event=>{
    if(event.target instanceof HTMLSelectElement)clearInput('menu focus')
  })
  for(const control of document.querySelectorAll<HTMLElement>('#hud input, #hud button')){
    control.addEventListener(control instanceof HTMLInputElement?'change':'click',()=>control.blur())
  }
  document.addEventListener('pointerlockchange',()=>{
    locked=document.pointerLockElement===canvas
    if(!locked)clearInput('pointer lock lost')
  })
  shotMenu.onchange=()=>{if(shotMenu.value)setShot(camera,shotMenu.value);else selectView(playerIndex,camera);shotMenu.blur()}
  canvas!.addEventListener('click',event=>{
    // A tap has no pointer to lock.
    if((event as PointerEvent).pointerType==='touch')return
    if(!locked&&"requestPointerLock" in canvas!)canvas!.requestPointerLock()?.catch(()=>{finger=null})
  })
  canvas!.addEventListener('pointerdown', event => {
    if(locked||finger!==null)return
    finger = event.pointerId
    lastX = event.clientX
    lastY = event.clientY
    canvas!.setPointerCapture(event.pointerId)
  })
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'] as const) {
    canvas!.addEventListener(type, event => { if (event.pointerId === finger) finger = null })
  }
  canvas!.addEventListener('pointermove', event => {
    if (!locked && event.pointerId !== finger) return
    preset=shotMenu.value=""
    const scale=sensitivity.valueAsNumber*(event.pointerType==='touch'?1.7:1)
    camYaw -= (locked?event.movementX:event.clientX-lastX)*.003*scale
    camPitch = clamp(camPitch + (locked?event.movementY:event.clientY-lastY)*.003*scale, freeCamera ? -1.48 : -.15, freeCamera ? 1.48 : .7)
    lastX = event.clientX
    lastY = event.clientY
  })
  for (const button of modes) button.addEventListener('click', () => selectView(Number(button.dataset.mode), camera))
  outerwear!.addEventListener('click', () => {
    const actor = cast[playerIndex]
    const jacket = actor?.root.getObjectByName('jacket')
    const sleeves = actor?.root.getObjectByName('sleeves')
    if (!jacket) return
    jacket.visible = !jacket.visible
    if (sleeves) sleeves.visible = jacket.visible
    updateOutfitButton(actor)
  })
  touch = touchControls({
    move: (name, side) => { const player = cast[playerIndex]; if (player && !freeCamera) requestMove(player, name, side) },
    jump: () => { jump = !freeCamera },
    menu: open => { hud!.hidden = !open; if (open) clearInput('menu') },
  })
  touch.show(freeCamera)
}

const cast: Actor[] = []

function updateOutfitButton(actor: Actor) {
  const jacket = actor.root.getObjectByName('jacket')
  outerwear!.hidden = !jacket
  outerwear!.textContent = jacket?.visible ? 'Remove jacket' : 'Wear jacket'
}

function selectView(mode: number, camera: PerspectiveCamera) {
  if (cast.length < 2) return
  clearInput('view change')
  preset=shotMenu.value=""
  camera.fov=50
  camera.updateProjectionMatrix()
  if (mode === 2 && !freeCamera) {
    camera.getWorldDirection(forward)
    camYaw = Math.atan2(-forward.x, -forward.z)
    camPitch = -Math.asin(forward.y)
  }
  freeCamera = mode === 2
  touch?.show(freeCamera)
  for (const button of modes) button.setAttribute('aria-pressed', String(Number(button.dataset.mode) === mode))
  playControls!.hidden = freeCamera
  flyControls!.hidden = !freeCamera
  if (freeCamera) {
    whoEl!.textContent = 'Free camera'
    outerwear!.hidden = true
    return
  }
  for(const actor of cast)actor.root.visible=true
  playerIndex = mode
  const player = cast[playerIndex]
  camYaw = player.step.heading + Math.PI
  camPitch = .18
  whoEl!.textContent = player.name
  updateOutfitButton(player)
}

/** Share of the full width and height drawn. ?scale=1 fixes it. */
let drawnScale = Number(params.get('scale')) || (phone ? PHONE_SCALES[1] : 1)

function resize(renderer: WebGPURenderer, camera: PerspectiveCamera) {
  const width = window.innerWidth, height = window.innerHeight
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, phone ? 2 : 1.5) * drawnScale)
  renderer.setSize(width, height, false)
  camera.aspect = width / Math.max(1, height)
  camera.updateProjectionMatrix()
}

async function boot() {
  statusEl!.textContent = 'Loading…'
  const loading = new AbortController()
  const models = [town, redline, afterglow], got = models.map(() => 0), all = models.reduce((sum, m) => sum + m.bytes, 0)
  const files = Promise.all(models.map((model, i) => readBytes(model, loading.signal, n => {
    got[i] = n
    statusEl!.textContent = 'Loading ' + Math.round(100 * got.reduce((a, b) => a + b, 0) / all) + '%'
  })))
  const motions = Promise.all([redlineMotion, afterglowMotion].map(async url => {
    const response = await fetch(url)
    if (!response.ok) throw new Error('Missing motion data')
    return await response.json() as ClipData
  }))
  // Reported below. A failure before then must not count as unhandled.
  files.catch(() => {})
  motions.catch(() => {})
  const { renderer, webgpu } = await makeRenderer(canvas!)
  renderer.outputColorSpace = SRGBColorSpace
  renderer.toneMapping = NoToneMapping
  renderer.toneMappingExposure = 1.05
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type=PCFShadowMap

  const scene = new Scene()
  scene.background = new Color('#8eafc0')
  scene.fog = new FogExp2('#88c2ff', .00026)
  const camera = new PerspectiveCamera(50, 1, .075, 4500)
  const hemi = new HemisphereLight('#92baff', '#dec0cf', 1.54)
  const sun = new DirectionalLight('#ffedd2', 3.99)
  const sunOffset = new Vector3(.738,1,.365).normalize().multiplyScalar(39)
  const shadowFocus = new Vector3(Infinity, 0, 0)
  let lastShadow = -Infinity
  sun.position.copy(sunOffset)
  sun.castShadow = true
  sun.shadow.autoUpdate = false
  sun.shadow.mapSize.set(2048, 2048)
  sun.shadow.camera.near = 1
  sun.shadow.camera.far = 76
  sun.shadow.camera.left = -12
  sun.shadow.camera.right = 12
  sun.shadow.camera.top = 12
  sun.shadow.camera.bottom = -12
  sun.shadow.bias = -.00014
  sun.shadow.normalBias=.009
  const rim=new DirectionalLight(0x8ec8ff,.37)
  rim.position.set(-.86,.23,-1.41)
  scene.add(rim)
  scene.add(hemi, sun)

  const [townBytes, ...castBytes] = await files, clips = await motions
  const level = await district(townBytes)
  scene.add(level.group)
  const names: CastName[] = ['redline', 'afterglow']
  try {
    for (const [i, name] of names.entries()) {
      const actor = await loadActor(name, castBytes[i], clips[i])
      scene.add(actor.root)
      cast.push(actor)
    }
  } catch (error) {
    showError(error)
    throw error
  }

  // Still things keep cached shadows (lighting/layered-shadows.ts). WebGL draws the
  // several maps far slower than one, so it keeps the plain map, as does ?shadows=single.
  const layers = !webgpu || params.get('shadows') === 'single' ? null
    : new LayeredShadowNode(sun, sunOffset, cast.map(actor => ({ root: actor.root, middle: (out: Vector3) => out.copy(actor.rig.place[0]) })))
  if (layers) {
    sun.shadow.shadowNode = layers as never
    layers.sort(scene)
  }
  let shownLevels = levels.version

  const floor = surface()
  const plant = (actor: Actor, spawn: Vector3, heading: number) => {
    const y = level.navigation.ground(spawn.x, spawn.z, spawn.y + 2, floor) ? floor.height : spawn.y
    placeActor(actor, spawn.x, y, spawn.z, heading, level.navigation)
  }
  // Face downhill along the street, toward -Z.
  plant(cast[0], level.spawn[0], Math.PI)
  plant(cast[1], level.spawn[1], Math.PI)
  camYaw = cast[0].step.heading + Math.PI
  whoEl!.textContent = cast[0].name
  updateOutfitButton(cast[0])
  const slider=(id:string)=>document.querySelector<HTMLInputElement>('#'+id)!
  const fabric=slider('fabric'),soft=slider('soft'),muscle=slider('muscle'),damping=slider('damping')
  const physics=[fabric,soft,muscle,damping]
  for(const input of physics)input.disabled=true
  statusEl!.textContent = webgpu?'WebGPU':'WebGL | skeletal motion only'
  // Play starts at once; cloth and soft tissue join when they are ready.
  let secondary: Secondary | null = null
  const joined = webgpu && !params.has('nosim') ? createSecondary(renderer, cast, { profile: params.has('profile') }).then(async made => {
    if (!made) return
    await renderer.compileAsync(scene, camera)
    secondary = made
    if (params.has('profile')) Object.assign(window, { __secondary: made })
    for (const input of physics) input.disabled = false
    statusEl!.textContent = 'WebGPU | GPU cloth, soft tissue and muscle'
  }).catch(error => {
    console.error(error)
    statusEl!.textContent = 'WebGPU | skeletal motion only'
  }) : null
  if(params.has('profile'))Object.assign(window,{__scene:scene,__camera:camera,__renderer:renderer,__layers:layers,__cast:cast,__level:level})
  if(params.has('afterglow'))selectView(1,camera)
  bindInput(camera)
  if(params.has('shot'))setShot(camera,params.get('shot')!)
  if(phone||params.has('clean'))hud!.hidden=true
  if(params.has('clean'))document.body.classList.add('clean')
  if(params.has('empty'))for(const actor of cast)actor.root.visible=false
  resize(renderer, camera)
  window.addEventListener('resize', () => resize(renderer, camera))

  // Frames during loading say nothing about the graphics chip, so judge after it.
  let pace: Pace | null = null
  if (!params.has('scale')) void Promise.resolve(joined).then(() => { pace = phone ? new Pace(PHONE_SCALES, 1) : new Pace(SCALES) })
  let last = performance.now()
  const simulate = (dt: number, now: number) => {
    const player = cast[playerIndex]
    const partner = cast[1 - playerIndex]
    // Focus can leave without a blur event reaching the page.
    if(!document.hasFocus())clearInput('no focus')
    input.wish(camYaw, wish, touch?.stick)
    standActor(partner, dt, level.navigation, player)
    const shift = input.running() || !!touch?.running()
    if (freeCamera) {
      standActor(player, dt, level.navigation)
      const speed = (shift ? 42 : 10) * dt
            const lift = Number(keys.has('KeyE') || !!touch?.held.up) - Number(keys.has('KeyQ') || !!touch?.held.down)
      if(wish.x||wish.z||lift)preset=shotMenu.value=""
      camOffset.set(wish.x, lift, wish.z).clampLength(0, 1)
      camera.position.addScaledVector(camOffset, speed)
      camTarget.set(-Math.sin(camYaw) * Math.cos(camPitch), -Math.sin(camPitch), -Math.cos(camYaw) * Math.cos(camPitch))
      camera.lookAt(camTarget.add(camera.position))
    } else {
      driveActor(player, dt, { wishX: wish.x, wishZ: wish.z, blocking: keys.has('KeyB') || !!touch?.held.block,running:shift,jump,partner,facing:camYaw+Math.PI }, level.navigation)
      jump=false
      const hit = strikeTouch(player, partner)
      if (hit) {
        statusEl!.textContent = (hit.blocked ? 'Blocked ' : 'Hit ') + hit.move
        secondary?.impact(partner, hit)
      }

      camTarget.copy(player.step.position)
      camTarget.y += player.hipHeight * 1.06 + player.air*.74
      camOffset.set(Math.sin(camYaw) * Math.cos(camPitch), Math.sin(camPitch) + .14, Math.cos(camYaw) * Math.cos(camPitch))
      boomDir.copy(camOffset).normalize()
      if (boomDistance<4.74 || lastBoomTarget.distanceToSquared(camTarget) > .0001 || lastBoomDirection.distanceToSquared(boomDir) > .00001) {
        const limit=boomLimit(level.navigation,camTarget,boomDir,4.75)
        boomDistance=Math.min(limit,boomDistance+(limit-boomDistance)*(1-Math.exp(-12*dt)))
        lastBoomTarget.copy(camTarget)
        lastBoomDirection.copy(boomDir)
      }
      camera.position.copy(camTarget).addScaledVector(boomDir, boomDistance)
      camera.lookAt(camTarget)
    }
    level.update(params.has("still")?0:now/1000,camera)
    const focus = preset ? new Vector3().fromArray(shots[preset as keyof typeof shots].target) : freeCamera ? camera.position : player.step.position
    const animating = wish.x !== 0 || wish.z !== 0 || [player,partner].some(a =>
      a.speed > .02 || a.action || a.air || a.hurt || a.react.active || a.fade.active || a.stance === 'guard')
    layers?.focus.copy(focus)
    if (shownLevels !== levels.version) {
      shownLevels = levels.version
      layers?.refresh()
    }
    if (!layers && (now-lastShadow>280 || shadowFocus.distanceToSquared(focus) > .36 || (animating && now - lastShadow > 30))) {
      shadowFocus.copy(focus)
      const radius=({harbor:71,bay:57,rooftops:49,street:15} as Record<string,number>)[preset]??12
      Object.assign(sun.shadow.camera,{left:-radius,right:radius,top:radius,bottom:-radius,far:radius*4.7})
      sun.shadow.camera.updateProjectionMatrix()
      sunOffset.setLength(radius*2.6)
      sun.target.position.copy(focus)
      sun.position.copy(focus).add(sunOffset)
      sun.target.updateMatrixWorld()
      if (!sun.target.parent) scene.add(sun.target)
      sun.shadow.needsUpdate = true
      lastShadow = now
      shadowUpdates++
    }
    // The bodies moved by dt, so what hangs on them moves by the same.
    secondary?.step(dt, { fabric: fabric.valueAsNumber, soft: soft.valueAsNumber, muscle: muscle.valueAsNumber, damping: damping.valueAsNumber })
  }
  const tick = (now: number) => {
    const start = performance.now()
    const elapsed = (now - last) / 1000
    const scale = pace?.next(now - last) ?? null
    if (scale !== null) {
      drawnScale = scale
      resize(renderer, camera)
    }
    const dt = Math.min(.05, elapsed)
    last = now
    simulate(dt, now)
    const player = cast[playerIndex]
    const submit = performance.now()
    renderer.render(scene, camera)
    if(params.has('profile')){
      fpsEl!.dataset.motion=player.source
      fpsEl!.dataset.yaw=String(camYaw)
      fpsEl!.dataset.xyz=(freeCamera?camera.position:player.step.position).toArray().join(',')
      fpsEl!.dataset.air=String(player.air)
      fpsEl!.dataset.speed=String(player.step.velocity.length())
    }
    poseCost += submit - start
    renderCost += performance.now() - submit

    frames++
    fpsAge += elapsed
    if (fpsAge >= .25) {
      fps = frames / fpsAge
      fpsEl!.dataset.poseMs = String(poseCost / frames)
      fpsEl!.dataset.renderMs = String(renderCost / frames)
      fpsEl!.dataset.shadowUpdates = String(shadowUpdates)
      frames = 0
      fpsAge = 0
      poseCost = renderCost = shadowUpdates = 0
      fpsEl!.textContent = fps.toFixed(0) + ' fps'
      fpsEl!.dataset.draws = String(renderer.info.render.drawCalls)
      fpsEl!.dataset.triangles = String(renderer.info.render.triangles)
    }
  }
  renderer.setAnimationLoop(tick)
}

boot().catch(showError)

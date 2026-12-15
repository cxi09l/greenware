import { Box3, Color, type Group, DirectionalLight, HemisphereLight, PerspectiveCamera, Scene, Vector3 } from 'three'
import { disposeTree, graphics, readModel, studio } from './graphics'
import aurelian from './data/aurelian.model.json'
import sparse from './data/sparse.model.json'
import { pick } from './ui'

/** Two real builds, shown under one camera. Hold its angle across the change. */
export async function compareShip(firstSix: boolean) {
  const canvas = pick<HTMLCanvasElement>('#sample')
  const ctl = new AbortController()
  const renderer = graphics(canvas, true)
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.9))
  const scene = new Scene()
  scene.background = new Color(0x102433)
  const probe = studio(renderer, scene)
  scene.environmentIntensity = .56
  const sun = new DirectionalLight(0xffe3b7, 3.6)
  sun.position.set(4, 4.5, 2)
  const edge = new DirectionalLight(0x93ceff, 3.8)
  edge.position.set(-4, 3, -1)
  scene.add(new HemisphereLight(0xfbf8ff, 0x88b4ce, .76), sun, edge)
  const camera = new PerspectiveCamera(32, 1, 25, 15000)
  let frame = 0, last = 0, turning = false, visible = false, six = firstSix
  let az = 1.13, startX = 0, startAz = 0
  const center = new Vector3(), eye = new Vector3()
  const bounds = new Box3()
  const label = pick('#sample-label')
  const resize = new ResizeObserver(draw)
  const watch = new IntersectionObserver(([e]) => { visible = e.isIntersecting; run() })
  const dialogs = new MutationObserver(run)
  function dispose() {
    cancelAnimationFrame(frame)
    ctl.abort()
    resize.disconnect()
    dialogs.disconnect()
    watch.disconnect()
    disposeTree(scene)
    probe?.dispose()
    renderer.dispose()
  }
  const versions = new Map<boolean, Group>()
  const loading = new Map<boolean, Promise<Group>>()
  async function ensure(want: boolean) {
    const loaded = versions.get(want)
    if (loaded) return loaded
    const request = loading.get(want)
    if (request) return request
    const next = readModel(want ? aurelian : sparse, ctl.signal).then(({scene: hull}) => {
      hull.visible = false
      versions.set(want, hull)
      scene.add(hull)
      return hull
    }).finally(() => loading.delete(want))
    loading.set(want, next)
    return next
  }
  // Only fetch the second model when requested. The unchanged hull fixes both frames.
  const first = await ensure(firstSix).catch(e => { dispose(); throw e })
  bounds.expandByObject(first)
  bounds.getCenter(center)
  const radius = bounds.getSize(eye).length() * .5
  center.y *= .6
  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight
    if (!w || !h) return
    if (w/h !== camera.aspect || canvas.width !== Math.floor(w * renderer.getPixelRatio()) ||
        canvas.height !== Math.floor(h * renderer.getPixelRatio())) {
      renderer.setSize(w, h, false)
      camera.aspect = w/h
      camera.updateProjectionMatrix()
    }
    const distance = radius * Math.max(.66, 1/camera.aspect) * 3.9
    camera.position.copy(eye.set(Math.sin(az), .35, Math.cos(az)).normalize().multiplyScalar(distance).add(center))
    camera.up.set(0, 1, 0)
    camera.lookAt(center)
    camera.rotateZ(-.22)
    if (!versions.has(six)) return
    versions.forEach((model, which) => { model.visible = which === six })
    renderer.info.reset()
    renderer.render(scene, camera)
  }
  function step(t: number) {
    if (last) az += .00021 * Math.min(t - last, 50)
    last = t
    draw()
    frame = requestAnimationFrame(step)
  }
  function run() {
    cancelAnimationFrame(frame)
    last = 0
    if (visible && turning && !document.hidden && !document.querySelector('dialog[open]'))
      frame = requestAnimationFrame(step)
  }
  canvas.onpointerdown = e => {
    startX = e.clientX
    startAz = az
    canvas.setPointerCapture(e.pointerId)
  }
  canvas.onpointermove = e => {
    if (canvas.hasPointerCapture(e.pointerId)) {
      az = startAz - (e.clientX - startX) * .012
      draw()
    }
  }
  canvas.onkeydown = e => {
    if (['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.preventDefault()
      az += e.key === 'ArrowLeft' ? .14 : -.14
      draw()
    }
  }
  resize.observe(canvas)
  watch.observe(canvas)
  document.querySelectorAll('dialog').forEach(d => dialogs.observe(d, {attributes:true, attributeFilter:['open']}))
  document.addEventListener('visibilitychange', run, {signal:ctl.signal})
  function sync(newSix: boolean, play: boolean) {
    six = newSix
    turning = play
    const reveal = () => {
      if (ctl.signal.aborted || newSix !== six) return
      label.textContent = 'Aurelian  /  ' + (six ? '6' : '3') + ' arches  ·  Drag to turn'
      draw()
      run()
    }
    if (versions.has(six)) return reveal()
    cancelAnimationFrame(frame)
    label.textContent = 'Loading the other build…'
    void ensure(newSix).then(reveal).catch(() => {
      if (!ctl.signal.aborted && newSix === six)
        label.textContent = 'Build unavailable · Switch back and retry'
    })
  }
  return {sync, dispose}
}

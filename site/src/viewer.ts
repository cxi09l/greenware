import { MOUSE } from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { openStage } from './graphics'
import { controls } from './controls'
import { inspectionFlight } from './inspect'
import { downloads } from './files'
import { BANE_FANART_NOTICE, works, number, mb, shotURL, type Key } from './works'
import { pick } from './ui'
import { icon } from './icons'

declare const __FIGURE__: boolean

type Loaded = Awaited<ReturnType<typeof openStage>>
const button = (name: Parameters<typeof icon>[0], label: string) =>
  `<button class="lens" data-op="${name}" title="${label}" aria-label="${label}">${icon(name)}</button>`
const keyLabel = (code: string) => code.replace(/^Key/, '').replace('ShiftLeft', 'Shift')
const touch = matchMedia('(hover: none), (pointer: coarse)')
const compact = matchMedia('(max-width: 740px), (pointer: coarse)')

const sensitivityKey = 'greenware.mouseSensitivity'
function savedSensitivity() {
  try {
    const value = Number(localStorage.getItem(sensitivityKey))
    if (Number.isInteger(value) && value >= 10 && value <= 200) return value
  } catch { /* Storage is optional in private windows. */ }
  return 100
}

/** One live renderer at a time. Abort work immediately, even during a model download. */
export function open(dialog: HTMLDialogElement, key: Key, initial: boolean, requested: string, leave: () => void,
  playClick?: { event: MouseEvent, cancel: AbortController }) {
  const work = works[key]
  const total = work.asset.bytes + (work.environment?.bytes ?? 0)
  let ended = false, paused = false, playing = false, frame = 0, last = 0, ticks = 0
  let current = 0, overlay = '', files: HTMLDialogElement | undefined
  let stage: Loaded | undefined, orbit: OrbitControls | undefined
  let attempt: AbortController | undefined
  const life = new AbortController()
  const signal = life.signal
  const el = <T extends HTMLElement = HTMLElement>(name: string) => pick<T>(name,dialog)
  const op = (name: string) => el<HTMLButtonElement>(`[data-op="${name}"]`)
  const buttons = work.buttons
  const actorMoves = __FIGURE__ && key === 'bane'
  const shortcut = ([code, label]: readonly string[]) =>
    `<button type="button" data-key="${code}">${actorMoves ? `<kbd aria-hidden="true">${keyLabel(code)}</kbd>` : ''}${label}</button>`
  const mobile = compact.matches
  const a = work.asset
  const d = work.environment
  dialog.innerHTML = `
    <div class="glass">
      <header class="stage-head">
        ${button('close','Close viewer')}
        <div class="work-name"><span class="mono">${work.type}</span><h2 id="work-title">${work.title}</h2></div>
        <div class="tabs" role="group" aria-label="Viewer mode">
          <button data-op="inspect" aria-pressed="true">Inspect</button>
          <button data-op="play" aria-pressed="false">${work.action}</button>
        </div>
        <div class="lens-group">
          ${button('down','Download GLBs and find programs')}
          ${button('help','Controls')}
          ${button('expand','Toggle fullscreen')}
        </div>
      </header>
      <div class="portal" style="background-image:url(/stills/${key}-800.webp)">
        <canvas tabindex="0" aria-label="${work.title} interactive view"></canvas>
        ${__FIGURE__ && key === 'bane' ? '<button type="button" class="viewer-fanart" data-op="fanart" title="Fan art of a third-party character, excluded from CC0-1.0 and Apache-2.0" aria-label="Bane fan-art and license notice">Fan art · Not CC0</button>' : ''}
        <div class="buffer" role="status">
          <span class="mono meter">Preparing ${mb(total)}</span>
          <progress value="0" max="1"></progress>
          <div class="recovery" hidden><button class="button primary" data-op="retry">Retry in light mode</button></div>
        </div>
        <aside id="hud" hidden>
          <div class="view-side">
            <span class="framerate"></span>
            <output class="actor-status" hidden></output>
          </div>
          <div class="analog" hidden>
            <div class="stick" aria-label="Movement pad"><span></span></div>
            <div class="shortcuts${actorMoves ? ' move-bar' : ''}">${actorMoves ? `
              ${buttons.filter(([k]) => k === 'Space').map(shortcut).join('')}
              <button type="button" class="move-toggle" aria-controls="more-moves" aria-expanded="false">Moves</button>
              <div id="more-moves">${buttons.filter(([k]) => k !== 'Space').map(shortcut).join('')}</div>
            ` : buttons.map(shortcut).join('')}</div>
          </div>
        </aside>
        <div class="info-board" hidden tabindex="-1">
          <div class="board-title"><h3></h3><button aria-label="Close details">${icon('close')}</button></div>
          <div class="info-content"></div>
        </div>
      </div>
      <footer class="stage-foot">
        <div class="choices-panel">
          <label class="lens-select" id="angles"><span class="mono">View</span><select aria-label="Camera view"></select></label>
          <label class="lens-select" id="moves" hidden><span class="mono">Animation</span><select aria-label="Animation"></select></label>
          <span id="play-hint" role="status" hidden>${work.aim} · ${touch.matches ? 'Pad to move' : 'WASD'}</span>
        </div>
        <div class="tools">
          ${button('pause','Pause motion')}${button('reset','Reset view')}
        </div>
        <button class="live-stats" data-op="chart" aria-label="Show draw calls and triangle details">
          ${icon('chart')}<span class="metrics">Model details</span>
        </button>
      </footer>
    </div>`
  const portal = el('.portal')
  const buffer = el('.buffer')
  const meter = el('.meter')
  const progress = el<HTMLProgressElement>('progress')
  const hud = el('#hud')
  const status = el<HTMLOutputElement>('.actor-status')
  const angles = el<HTMLSelectElement>('#angles select')
  const moves = el<HTMLSelectElement>('#moves select')
  const board = el('.info-board')
  const inputButtons = el('.shortcuts')
  const toggle = inputButtons.querySelector<HTMLButtonElement>('.move-toggle')
  if (toggle) {
    toggle.onpointerdown = event => event.preventDefault()
    toggle.onclick = () => {
      toggle.setAttribute('aria-expanded', String(toggle.getAttribute('aria-expanded') !== 'true'))
      canvas.focus({ preventScroll: true })
    }
  }
  const metrics = el('.metrics')
  let canvas = el<HTMLCanvasElement>('canvas')
  let input: ReturnType<typeof controls> | undefined
  let flight: ReturnType<typeof inspectionFlight> | undefined
  let sensitivity = savedSensitivity()
  let lastStats = {calls:0, triangles:0}
  const hint = el('#play-hint')
  const lockSupported = typeof canvas.requestPointerLock === 'function'
  function lockChanged(locked: boolean, denied: boolean) {
    if (touch.matches) return
    hint.textContent = locked ? 'WASD · Esc to release mouse'
      : denied || !lockSupported ? work.aim + ' · WASD'
      : 'WASD · Click scene to lock mouse'
  }
  const configure = (ready: boolean) => {
    for (const name of ['play','inspect','pause','reset','chart','help']) op(name).disabled = !ready
    moves.disabled = angles.disabled = !ready
    if (dialog.requestFullscreen === undefined) op('expand').hidden = true
    hud.hidden = !ready
  }
  function sync() {
    const blocked = Boolean(overlay || files?.open || paused || document.hidden || !stage || ended)
    input?.active(!blocked && playing)
    flight?.active(!blocked && !playing)
    if (orbit) orbit.enabled = !playing && !overlay && !files?.open
    if (ended) return
    el('.analog').hidden = blocked || !playing
    status.hidden = !playing && (!flight || blocked || touch.matches)
    const pause = op('pause')
    const title = paused ? 'Resume motion' : 'Pause motion'
    pause.title = title
    pause.setAttribute('aria-label', title)
    pause.innerHTML = icon(paused ? 'play' : 'pause')
    last = 0
    requestFrame()
  }
  function requestFrame() {
    if (!frame && !ended && stage && !document.hidden && !overlay && !files?.open) frame = requestAnimationFrame(tick)
  }
  function tick(t: number) {
    frame = 0
    if (!stage || !input || ended || document.hidden || overlay || files?.open) return
    const dt = !last || paused ? 0 : Math.min(.05, (t-last)/1000)
    last = t
    try {
      if (!paused || !ticks) stage.world.update(dt, input.read(dt))
      flight?.update(dt)
      lastStats = stage.draw()
      if (!(ticks++ % 6) || paused) {
        metrics.textContent = `${number(lastStats.calls)} draws · ${number(lastStats.triangles)} tris`
        const message = flight && !playing
          ? 'WASD fly · E/Q up/down · Shift fast · Right-drag pan'
          : stage.world.status?.() ?? ''
        if (status.textContent !== message) status.textContent = message
      }
      if (!paused) requestFrame()
    } catch (err) {
      failure(err)
    }
  }
  function mode(play: boolean, index = current) {
    if (!stage || !orbit) return
    flight?.active(false)
    playing = play
    current = index
    ticks = 0
    overlay = ''
    board.hidden = true
    const {world, stage:{camera}} = stage
    world.play(play)
    toggle?.setAttribute('aria-expanded','false')
    const shot = world.shots[index]
    if (!play) {
      world.shot?.(shot)
      camera.up.set(0,1,0)
      camera.position.copy(shot.eye)
      camera.fov = shot.vfov
      camera.updateProjectionMatrix()
      orbit.target.copy(shot.target)
      orbit.minDistance = shot.min ?? camera.near*2
      orbit.maxDistance = shot.max ?? camera.far*.7
      orbit.update()
      angles.selectedIndex = index
      const action = shot.clip ?? a.clips[0]
      if (action) { moves.value = action; world.clip?.(action) }
    }
    op('inspect').setAttribute('aria-pressed', String(!play))
    op('play').setAttribute('aria-pressed', String(play))
    el('#angles').hidden = play
    el('#moves').hidden = play || !world.clip
    hint.hidden = !play
    paused = false
    op('reset').title = play ? 'Restart' : 'Reset view'
    op('reset').setAttribute('aria-label',op('reset').title)
    history.replaceState(history.state,'',shotURL(key,play ? 'play' : 'inspect', play ? '' : shot.name))
    sync()
    if (play || (flight && !touch.matches && document.activeElement !== angles)) canvas.focus({preventScroll:true})
  }
  function panel(name: string) {
    if (overlay === name) name = ''
    overlay = name
    board.hidden = !name
    if (name) {
      el('.board-title h3').textContent = name === 'help' ? 'Controls' : 'Model details'
      const draw = (term: string, value: string) => `<div><dt>${term}</dt><dd>${value}</dd></div>`
      const mesh = (term: string, m: typeof work.asset) => draw(term, `${mb(m.bytes)} · ${number(m.triangles)} tris<br>${number(m.primitives)} draws before batching`)
      const sample = name === 'chart' ? stage?.inspectDraws() : undefined
      const cost = (term: string, row: typeof lastStats) =>
        draw(term, `${number(row.calls)} draws · ${number(row.triangles)} tris`)
      const extraPass = actorMoves ? 'Floor reflection' : 'Other views'
      const objectCost = (term: string, row: NonNullable<typeof sample>['owners']['model']) =>
        `<div><dt>${term}</dt><dd>${number(row.calls)} draws · ${number(row.triangles)} tris</dd>
        <dd class="draw-split">Main view ${number(row.camera)} · Shadow map ${number(row.shadows)} · ${extraPass} ${number(row.auxiliary)}</dd></div>`
      if (sample) {
        lastStats = sample.total
        metrics.textContent = `${number(lastStats.calls)} draws · ${number(lastStats.triangles)} tris`
      }
      const onGlass = touch.matches
      const tip = onGlass && key === 'aurelian' ? 'Push the pad forward to clear the berth. Hold Boost through the rings. Tap Bridge to switch views.'
        : onGlass && __FIGURE__ && key === 'bane' ? 'Tap Moves for more actions. Hold Run while moving, or hold Guard while standing.'
        : work.tip
      const controlsList = onGlass
        ? draw('Left pad', work.axis) + draw('Scene', work.aim) +
          draw('Action buttons', buttons.map(([,v]) => v).join(' · '))
        : draw('W A S D', work.axis) + draw('Pointer', lockSupported ? work.aim + ' or click to lock' : work.aim) + buttons.map(([k,v])=>draw(keyLabel(k), v)).join('')
      const flyControls = flight && !onGlass
        ? draw('Right-drag', 'Pan the view') + draw('W A S D', 'Focus the view to fly through walls') +
          draw('E / Q', 'Rise / descend') + draw('Shift', 'Fly faster')
        : ''
      const slider = playing && !onGlass
        ? `<div><dt><label for="mouse-speed">Mouse sensitivity</label></dt>
            <dd><input id="mouse-speed" type="range" min="10" max="200" value="${sensitivity}" aria-valuetext="${sensitivity}%">
            <output for="mouse-speed">${sensitivity}%</output></dd></div>` : ''
      el('.info-content').innerHTML = name === 'help' ?
        `<p>${playing ? tip : 'Drag to orbit. Pinch or scroll to zoom. Select a view to return to its original framing.'}</p>
        <dl>${playing ? slider + controlsList : flyControls +
          draw(work.action, 'Take control in the scene') + (a.clips.length ? draw('Animation', 'Choose a move. Reset to replay.') : '')}
          ${onGlass ? draw('Pause','Freeze or resume motion') + draw('Close','Dismiss panel or viewer') : draw('P','Pause or resume') + draw('Esc',playing && lockSupported ? 'Release mouse or close panel or viewer' : 'Close panel or viewer')}</dl>` :
        `<h4>Current frame</h4><dl>${cost('Total', lastStats)}</dl>
        ${sample ? `<h4>Draws by object this frame</h4><dl data-stats="objects">${objectCost(work.title, sample.owners.model)}
          ${d ? objectCost(work.place, sample.owners.environment) : ''}
          ${objectCost('Effects', sample.owners.effects)}</dl>
        <h4>By render pass</h4><dl data-stats="passes">${cost('Main view',sample.passes.camera)}
          ${cost('Shadow map',sample.passes.shadows)}
          ${cost(extraPass,sample.passes.auxiliary)}</dl>` : ''}
        <p>Both breakdowns show the same frame. ${actorMoves
          ? 'The main view draws the scene in color. The shadow map draws depth from the light. The wet floor uses a second color view when reflections are enabled.'
          : 'Shadow maps and other views can draw the same surfaces again.'}</p>
        <details class="file-counts"><summary>GLB files · single pass estimate</summary>
        <p>Counts assume every placement is visible once, before batching. Sizes are after decompression.</p>
        <dl data-stats="files">${mesh(work.title,a)}
          ${d ? mesh(work.place,d) : ''}
          ${a.joints ? draw('Skeleton', number(a.joints)+' joints') : ''}
        </dl></details>
        <dl>${draw('Art license', __FIGURE__ && key === 'bane' ? 'Bane: Fan art (not CC0) · Vault: CC0-1.0' : 'CC0-1.0 Universal')}</dl>
        ${__FIGURE__ && key === 'bane' ? `<p>${BANE_FANART_NOTICE}</p>` : ''}`
      if (name === 'help' && slider) {
        const range = el<HTMLInputElement>('#mouse-speed')
        const value = el<HTMLOutputElement>('output[for="mouse-speed"]')
        range.oninput = () => {
          sensitivity = range.valueAsNumber
          value.value = sensitivity + '%'
          range.setAttribute('aria-valuetext', value.value)
          input?.sensitivity(sensitivity / 100)
          try { localStorage.setItem(sensitivityKey, String(sensitivity)) } catch { /* Keep this session's setting. */ }
        }
      }
      board.focus({preventScroll:true})
    }
    sync()
    if (!name) canvas.focus({preventScroll:true})
  }
  function release() {
    cancelAnimationFrame(frame)
    frame = 0
    attempt?.abort()
    orbit?.dispose()
    orbit = undefined
    flight = undefined
    const loaded = stage
    stage = undefined
    loaded?.dispose()
    input = undefined
  }
  function failure(e: unknown) {
    if (ended) return
    console.error(e)
    release()
    configure(false)
    buffer.hidden = progress.hidden = false
    progress.hidden = board.hidden = true
    el('.recovery').hidden = false
    meter.textContent = '3D unavailable. Check WebGL 2 or download the model.'
  }
  async function start(low: boolean) {
    configure(false)
    buffer.hidden = progress.hidden = false
    progress.value = 0
    meter.textContent = 'Loading ' + mb(total)
    el('.recovery').hidden = true
    const local = attempt = new AbortController()
    if (playClick) local.signal.addEventListener('abort', () => playClick?.cancel.abort(), { once: true })
    try {
      const ready = await openStage(canvas, key, local.signal, { low, mobile, progress(value) {
        progress.value = value
        meter.textContent = value >= 1 ? 'Preparing materials' : `Loading ${Math.floor(value*100)}% · ${mb(total)}`
      }})
      if (local.signal.aborted) { ready.dispose(); return }
      stage = ready
      input = controls(canvas,el('.stick'),inputButtons,local.signal,lockChanged)
      input.sensitivity(sensitivity / 100)
      lockChanged(false, false)
      orbit = new OrbitControls(stage.stage.camera,canvas)
      orbit.enablePan = false
      if (key === 'tides') {
        flight = inspectionFlight(canvas, stage.stage.camera, orbit.target, local.signal)
        // Three also applies enablePan to two-finger gestures. Keep pinch unchanged.
        canvas.addEventListener('pointerdown', e => {
          if (!orbit?.enabled) return
          orbit.enablePan = e.pointerType === 'mouse' && e.button === 2
          if (orbit.enablePan) canvas.focus({ preventScroll: true })
          // Shift accelerates flight. Compensate for Three swapping drag actions
          // with a modifier held so right still pans and left still orbits.
          const swap = e.shiftKey || e.ctrlKey || e.metaKey
          orbit.mouseButtons.LEFT = swap ? MOUSE.PAN : MOUSE.ROTATE
          orbit.mouseButtons.RIGHT = swap ? MOUSE.ROTATE : MOUSE.PAN
        }, { capture: true, signal: local.signal })
      }
      orbit.rotateSpeed = .76
      orbit.addEventListener('change', () => { if (paused) requestFrame() })
      const views = stage.world.shots
      angles.replaceChildren(...views.map(s => new Option(s.name,s.name)))
      moves.replaceChildren(...a.clips.map(c => new Option(c,c)))
      mode(initial, Math.max(0,views.findIndex(s=>s.name === requested)))
      configure(true)
      buffer.hidden = true
      if (playClick) {
        if (initial && !low && !playClick.cancel.signal.aborted && navigator.userActivation?.isActive && document.hasFocus())
          void input.capture(playClick.event)
        playClick.cancel.abort()
        playClick = undefined
      }
      canvas.addEventListener('webglcontextlost', e => {
        if (!local.signal.aborted) failure(e)
      }, {signal:local.signal})
    } catch (err) { if (!local.signal.aborted) failure(err) }
  }
  op('retry').onclick = () => {
    const next = canvas.cloneNode(false) as HTMLCanvasElement
    canvas.replaceWith(next)
    canvas = next
    void start(true)
  }
  op('close').onclick = leave
  op('help').onclick = () => panel('help')
  op('chart').onclick = () => panel('chart')
  const fanartBtn = dialog.querySelector<HTMLButtonElement>('[data-op="fanart"]')
  if (fanartBtn) fanartBtn.onclick = () => panel('chart')
  el('.board-title button').onclick = () => panel('')
  op('inspect').onclick = () => { if (playing) mode(false) }
  op('play').onclick = e => {
    if (!playing) mode(true)
    else canvas.focus()
    void input?.capture(e)
  }
  op('pause').onclick = () => { paused = !paused; sync(); if (playing || flight) canvas.focus() }
  op('reset').onclick = () => {
    const clip = moves.value
    mode(playing)
    if (stage && !playing && clip && clip !== moves.value) {
      moves.value = clip
      stage.world.clip?.(clip)
    }
  }
  op('down').onclick = () => {
    files = downloads(key, () => { files = undefined; if (!ended) sync() })
    sync()
  }
  angles.onchange = () => mode(false,angles.selectedIndex)
  moves.onchange = () => { stage?.world.clip?.(moves.value); paused = false; sync() }
  op('expand').onclick = () => {
    const action = document.fullscreenElement ? document.exitFullscreen() : el('.glass').requestFullscreen()
    action.catch(() => { op('expand').hidden = true })
  }
  dialog.addEventListener('cancel',e => {
    if (input?.releasingMouse()) {
      e.preventDefault()
      e.stopImmediatePropagation()
    } else if (overlay) { e.preventDefault(); e.stopImmediatePropagation(); panel('') }
  },{signal, capture:true})
  dialog.addEventListener('keydown', e => {
    if (e.code === 'KeyP' && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !overlay && !files?.open) {
      e.preventDefault()
      op('pause').click()
    }
  },{signal})
  document.addEventListener('visibilitychange', sync, {signal})
  const size = new ResizeObserver(() => { if (paused) requestFrame() })
  size.observe(portal)
  void start(false)
  return () => {
    ended = true
    life.abort()
    size.disconnect()
    files?.close()
    if (document.fullscreenElement === el('.glass')) void document.exitFullscreen().catch(()=>{})
    release()
    dialog.replaceChildren()
  }
}

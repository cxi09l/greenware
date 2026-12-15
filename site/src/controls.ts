import type { Controls } from './world'

const keys = new Set([
  'KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowLeft', 'ArrowDown', 'ArrowRight',
  'ShiftLeft', 'ShiftRight', 'KeyQ', 'KeyE', 'Space', 'KeyC', 'KeyR', 'KeyJ', 'KeyK', 'KeyG', 'KeyT',
])
const clamp = (x: number) => Math.max(-1, Math.min(1, x))
type Pointer = { owner: HTMLElement, x: number, y: number, key?: string }

/** Locked mouse reports are relative. A single cursor warp must not turn
 * the camera, and a backlog of small reports must not all land on one draw. */
export function lockedLook() {
  let pendingX = 0, pendingY = 0, carryX = 0, carryY = 0
  function clear() { pendingX = pendingY = carryX = carryY = 0 }
  function push(x: number, y: number, span: number, gain = 1) {
    const scale = 2 / Math.max(320, span)
    x *= scale
    y *= scale
    if (!Number.isFinite(x + y) || Math.hypot(x, y) > .55) return
    pendingX += x * gain
    pendingY += y * gain
  }
  function take(dt: number) {
    // Stop immediately on reversal. A carried turn can never carry again.
    const reverse = pendingX * carryX + pendingY * carryY < 0
    const x = pendingX + (reverse ? 0 : carryX)
    const y = pendingY + (reverse ? 0 : carryY)
    const length = Math.hypot(x, y)
    const fresh = pendingX !== 0 || pendingY !== 0
    clear()
    const limit = Math.min(.22, 10 * Math.max(1 / 144, dt))
    if (length <= limit) return { x, y }
    const fraction = limit / length
    if (fresh) {
      const carry = Math.min(fraction, 1 - fraction)
      carryX = x * carry
      carryY = y * carry
    }
    return { x: x * fraction, y: y * fraction }
  }
  return { push, take, clear }
}

/** Promise-based implementations can report a failed raw request through
 * both the promise and a later error event. Only legacy requests need that event. */
export async function requestMouse(
  request: (raw: boolean) => Promise<void> | void,
  current: () => boolean,
  legacy: () => void,
) {
  for (const raw of [true, false]) {
    if (!current()) return
    try {
      const result = request(raw)
      if (result === undefined) legacy()
      else await result
      return
    } catch (error) {
      if (!raw || !(error instanceof Error) || error.name !== 'NotSupportedError') throw error
    }
  }
}

/** Play mode owns the canvas only while active. Each finger owns its starting
 * surface until release, so moving a thumb across another control is safe. */
export function controls(canvas: HTMLCanvasElement, stick: HTMLElement, buttons: HTMLElement,
  signal: AbortSignal, lockChanged: (locked: boolean, denied: boolean) => void) {
  const knob = stick.querySelector('span')!
  const keyboard = new Set<string>()
  const pointers = new Map<number, Pointer>()
  const options = { signal }
  const idle: ReadonlySet<string> = new Set()
  let enabled = false
  let clickStart: { id: number, x: number, y: number } | undefined
  let wanted = false, locked = false, releasedAt = -Infinity
  let held = new Set<string>(), pressed = new Set<string>()
  let right = 0, forward = 0, dx = 0, dy = 0, zoom = 0
  let cx = 0, cy = 0, radius = 1

  // Releasing one source must not release a key still held on another.
  function sync() {
    const next = new Set(keyboard)
    for (const p of pointers.values()) if (p.key) next.add(p.key)
    for (const code of next) if (!held.has(code)) pressed.add(code)
    held = next
    for (const button of buttons.querySelectorAll<HTMLButtonElement>('button[data-key]'))
      button.classList.toggle('held', held.has(button.dataset.key!))
  }

  function blocked() {
    for (const modal of document.querySelectorAll('dialog[open], [aria-modal="true"]:not([hidden])'))
      if (!modal.contains(canvas)) return true
    return false
  }

  const mouse = lockedLook()
  let generation = 0, legacyRequest = false, gain = 1
  function sensitivity(value: number) {
    if (Number.isFinite(value)) gain = Math.max(.1, Math.min(2, value))
    mouse.clear()
  }
  const ownsMouse = () => document.pointerLockElement === canvas

  function releaseMouse() {
    generation++
    legacyRequest = wanted = false
    mouse.clear()
    if (ownsMouse()) document.exitPointerLock()
  }

  function denied() {
    if (!wanted || locked) return
    wanted = false
    lockChanged(false, true)
  }

  // Request only inside an explicit mouse click. A URL, touch, keyboard activation
  // or a delayed model load must never grab the cursor.
  async function capture(e: MouseEvent) {
    if (!enabled || signal.aborted || blocked() || wanted || document.pointerLockElement ||
        !canvas.requestPointerLock || !e.isTrusted || e.detail === 0 || e.button !== 0 ||
        e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return
    const type = (e as PointerEvent).pointerType
    if (type ? type !== 'mouse' : !matchMedia('(hover: hover) and (pointer: fine)').matches) return
    const id = ++generation
    wanted = true
    legacyRequest = false
    const current = () => generation === id && wanted && !signal.aborted && enabled && !document.hidden && !blocked()
    try {
      await requestMouse(raw => raw ? canvas.requestPointerLock({ unadjustedMovement: true })
        : canvas.requestPointerLock(), current, () => {
          legacyRequest = true
          // Old browsers return void. If the viewer closes before the event,
          // its normal listeners will be gone when permission is granted.
          const finish = () => {
            document.removeEventListener('pointerlockchange', finish)
            document.removeEventListener('pointerlockerror', finish)
            if (signal.aborted && ownsMouse()) document.exitPointerLock()
          }
          document.addEventListener('pointerlockchange', finish)
          document.addEventListener('pointerlockerror', finish)
        })
      if ((generation === id && !current()) || (ownsMouse() && !wanted)) releaseMouse()
    } catch { if (generation === id) denied() }
  }

  document.addEventListener('pointerlockerror', () => { if (legacyRequest) denied() }, options)
  document.addEventListener('pointerlockchange', () => {
    if (ownsMouse()) {
      if (!wanted || !enabled || blocked() || document.hidden) return releaseMouse()
      dx = dy = 0
      mouse.clear()
      locked = true
      lockChanged(true, false)
    } else if (locked) {
      locked = false
      releasedAt = performance.now()
      reset()
      lockChanged(false, false)
    }
  }, options)
  // Listen to one relative stream. Consuming both pointermove and mousemove
  // would double count movement in browsers that dispatch both during lock.
  document.addEventListener('mousemove', e => {
    if (!locked || !wanted || !enabled || !ownsMouse()) return
    mouse.push(e.movementX, e.movementY, Math.min(canvas.clientWidth, canvas.clientHeight), gain)
  }, options)
  canvas.addEventListener('click', e => {
    if (clickStart) void capture(e)
    clickStart = undefined
  }, options)

  // Some browsers also deliver the lock's Escape to the underlying dialog.
  function releasingMouse() {
    return locked || ownsMouse() || performance.now() - releasedAt < 150
  }

  window.addEventListener('keydown', e => {
    if (wanted && e.key === 'Escape') {
      e.preventDefault()
      releaseMouse()
      return
    }
    if (!enabled || !keys.has(e.code) || e.defaultPrevented || e.isComposing ||
        e.altKey || e.ctrlKey || e.metaKey || blocked()) return
    const focus = document.activeElement
    if (focus !== canvas && focus !== document.body) return
    e.preventDefault()
    if (e.repeat || keyboard.has(e.code)) return
    keyboard.add(e.code)
    sync()
  }, options)
  window.addEventListener('keyup', e => {
    if (keyboard.delete(e.code)) sync()
  }, options)

  function moveStick(x: number, y: number) {
    const distance = Math.max(.001, Math.hypot(x - cx, y - cy))
    const u = (x - cx) / distance, v = (y - cy) / distance
    const travel = Math.min(radius, distance)
    knob.style.translate = `${u * travel}px ${v * travel}px`
    const amount = Math.max(0, (travel / radius - .12) / .88)
    right = u * amount
    forward = -v * amount
  }

  function action(e: Event) {
    if (!(e.target instanceof Element)) return
    const b = e.target.closest<HTMLButtonElement>('button[data-key]')
    if (b && buttons.contains(b) && !b.disabled) return b
  }

  function start(e: PointerEvent) {
    if (!enabled || e.button !== 0 || pointers.has(e.pointerId) || blocked()) return
    const owner = e.currentTarget === buttons ? action(e) : e.currentTarget as HTMLElement
    if (!owner) return
    let count = 0
    for (const p of pointers.values()) if (p.owner === owner) count++
    if ((owner === stick && count) || (owner === canvas && count >= 2)) return
    if (owner === canvas && e.pointerType === 'mouse' && ownsMouse()) return
    e.preventDefault()
    canvas.focus({ preventScroll: true })
    if (owner === canvas && e.pointerType === 'mouse') {
      clickStart = { id: e.pointerId, x: e.clientX, y: e.clientY }
    }
    if (e.isTrusted) owner.setPointerCapture(e.pointerId)
    const key = e.currentTarget === buttons ? owner.dataset.key : undefined
    pointers.set(e.pointerId, { owner, x: e.clientX, y: e.clientY, key })
    if (owner === stick) {
      const box = stick.getBoundingClientRect()
      cx = box.left + box.width / 2
      cy = box.top + box.height / 2
      radius = Math.max(1, (Math.min(box.width, box.height) - knob.offsetWidth) / 2)
      stick.classList.add('held')
      moveStick(e.clientX, e.clientY)
    } else if (owner !== canvas) sync()
  }

  function move(e: PointerEvent) {
    if (e.pointerType === 'mouse' && ownsMouse()) return
    const p = pointers.get(e.pointerId)
    if (!p) return
    const x = e.clientX, y = e.clientY
    if (clickStart?.id === e.pointerId && Math.hypot(clickStart.x - x, clickStart.y - y) > 4)
      clickStart = undefined
    if (p.owner === stick) moveStick(x, y)
    if (p.owner !== canvas) return
    let other: Pointer | undefined
    for (const q of pointers.values()) if (q !== p && q.owner === canvas) other = q
    if (other) {
      // Keep both last positions current so lifting either finger returns to
      // dragging without a jump. Spreading fingers moves the camera closer.
      const distance = (a: number, b: number) => Math.max(12, Math.hypot(a - other.x, b - other.y))
      zoom += Math.log(distance(p.x, p.y) / distance(x, y))
    } else {
      const span = Math.max(320, Math.min(canvas.clientWidth, canvas.clientHeight))
      const radians = (e.pointerType === 'touch' ? 2.6 : 2) / span
      dx += (x - p.x) * radians
      dy += (y - p.y) * radians
    }
    p.x = x
    p.y = y
  }

  function center() {
    right = forward = 0
    knob.style.translate = ''
    stick.classList.remove('held')
  }

  function finish(e: PointerEvent) {
    const p = pointers.get(e.pointerId)
    if (!p || (e.type === 'lostpointercapture' && e.target !== p.owner)) return
    pointers.delete(e.pointerId)
    if (p.owner === stick) center()
    if (p.key) sync()
    if (e.type !== 'pointerup') {
      if (clickStart?.id === e.pointerId) clickStart = undefined
      if (p.key && !held.has(p.key)) pressed.delete(p.key)
      if (p.owner === canvas) dx = dy = zoom = 0
    }
  }

  for (const surface of [canvas, stick, buttons]) {
    surface.addEventListener('pointerdown', start, options)
    surface.addEventListener('pointermove', move, options)
    surface.addEventListener('pointerup', finish, options)
    surface.addEventListener('pointercancel', finish, options)
    surface.addEventListener('lostpointercapture', finish, options)
  }
  // Native activation by keyboard or assistive technology has no pointerdown.
  buttons.addEventListener('click', e => {
    if (!enabled || e.detail !== 0 || blocked()) return
    const key = action(e)?.dataset.key
    if (key) pressed.add(key)
  }, options)
  canvas.addEventListener('wheel', e => {
    if (!enabled || blocked() || e.metaKey || e.ctrlKey) return
    e.preventDefault()
    const pixels = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? canvas.clientHeight : 1
    zoom += .4 * clamp(e.deltaY * pixels / 250)
  }, { signal, passive: false })

  function reset() {
    clickStart = undefined
    releaseMouse()
    for (const [id, p] of pointers) if (p.owner.hasPointerCapture(id)) p.owner.releasePointerCapture(id)
    pointers.clear()
    keyboard.clear()
    pressed.clear()
    dx = dy = zoom = 0
    center()
    sync()
  }
  window.addEventListener('blur', reset, options)
  window.addEventListener('pagehide', reset, options)
  document.addEventListener('visibilitychange', reset, options)
  document.addEventListener('focusin', e => { if (enabled && e.target !== canvas) reset() }, options)
  signal.addEventListener('abort', () => active(false), { once: true })

  function active(on: boolean) {
    if (enabled === on || (on && signal.aborted)) return
    enabled = on
    reset()
    if (on && !blocked()) canvas.focus({ preventScroll: true })
  }

  function read(dt: number): Controls {
    if (!enabled || !locked || !wanted || !ownsMouse()) mouse.clear()
    const turn = mouse.take(dt)
    const down = (key: string, alt?: string) => held.has(key) || (alt && held.has(alt)) ? 1 : 0
    const frame = {
      right: clamp(right + down('KeyD', 'ArrowRight') - down('KeyA', 'ArrowLeft')),
      forward: clamp(forward + down('KeyW', 'ArrowUp') - down('KeyS', 'ArrowDown')),
      up: down('KeyE') - down('KeyQ'),
      dx: dx + turn.x, dy: dy + turn.y, zoom, held, pressed: pressed.size ? pressed : idle,
    }
    if (pressed.size) pressed = new Set()
    dx = dy = zoom = 0
    return frame
  }
  return { active, read, capture, releasingMouse, sensitivity }
}

/** A thumb stick that forms wherever the thumb lands in its zone. */
const REACH = 52
export const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))

/** Stick travel to an amount in each axis. A small rest area ignores a still thumb. */
export function stickValue(dx: number, dy: number, sideways = false) {
  if (sideways) {
    const x = clamp(dx / REACH, -1, 1), size = Math.max(0, (Math.abs(x) - .08) / .92)
    // Fine near the centre, full lock at the rim.
    return { x: Math.sign(x) * size ** 1.35, y: 0 }
  }
  const length = Math.hypot(dx, dy), size = clamp((length / REACH - .12) / .88, 0, 1)
  return length ? { x: dx / length * size, y: -dy / length * size } : { x: 0, y: 0 }
}

/** `zone` holds the ring in an `i` and the knob in a `b`. `sideways` says when only left and right count. */
export function thumbStick(zone: HTMLElement, state: { x: number, y: number }, sideways: () => boolean = () => false) {
  const ring = zone.querySelector('i')!, knob = zone.querySelector('b')!
  let thumb: number | null = null, from = [0, 0]
  function rest() {
    thumb = null
    state.x = state.y = 0
    zone.classList.remove('held')
    ring.style.translate = knob.style.translate = ''
  }
  function move(e: PointerEvent) {
    if (e.pointerId !== thumb) return
    const dx = e.clientX - from[0], dy = sideways() ? 0 : e.clientY - from[1]
    Object.assign(state, stickValue(dx, dy, sideways()))
    const far = Math.max(1, Math.hypot(dx, dy) / REACH)
    knob.style.translate = `${dx / far}px ${dy / far}px`
  }
  zone.onpointerdown = e => {
    if (thumb !== null) return
    thumb = e.pointerId
    zone.setPointerCapture(thumb)
    zone.classList.add('held')
    // Bring the ring under the thumb, kept inside the zone.
    const box = zone.getBoundingClientRect(), home = ring.getBoundingClientRect()
    from = [clamp(e.clientX, box.left + 64, box.right - 44), clamp(e.clientY, box.top + 64, box.bottom - 64)]
    ring.style.translate = `${from[0] - home.left - home.width / 2}px ${from[1] - home.top - home.height / 2}px`
    move(e)
  }
  zone.onpointermove = move
  zone.onpointerup = zone.onpointercancel = zone.onlostpointercapture = e => { if (e.pointerId === thumb) rest() }
  return rest
}

/** Call `press` with true while a finger is on the button. */
export function holdButton(button: HTMLElement, press: (on: boolean) => void) {
  const set = (on: boolean) => { button.classList.toggle('held', on); press(on) }
  button.onpointerdown = e => { button.setPointerCapture(e.pointerId); set(true) }
  button.onpointerup = button.onpointercancel = button.onlostpointercapture = () => {
    if (button.classList.contains('held')) set(false)
  }
}

/** A long press must not select text, zoom or open a menu over the controls. */
export function quietTouch(layer: HTMLElement) {
  layer.oncontextmenu = e => e.preventDefault()
  for (const type of ['gesturestart', 'dblclick']) document.addEventListener(type, e => e.preventDefault(), { passive: false })
}

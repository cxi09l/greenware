import { Vector3, type PerspectiveCamera } from 'three'

const flightKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyE', 'KeyQ', 'ShiftLeft', 'ShiftRight'])

/** Translate the inspection camera and its orbit centre together. No walking
 * constraints apply here. Forward follows the lens, E/Q follow world up. */
export function inspectionFlight(canvas: HTMLCanvasElement, camera: PerspectiveCamera,
  target: Vector3, signal: AbortSignal) {
  const held = new Set<string>()
  const offset = new Vector3()
  const doc = canvas.ownerDocument
  const clear = () => held.clear()
  let enabled = false

  canvas.addEventListener('keydown', e => {
    if (!enabled || doc.activeElement !== canvas || !flightKeys.has(e.code) || e.defaultPrevented ||
        e.isComposing || e.ctrlKey || e.altKey || e.metaKey) return
    if (!e.code.startsWith('Shift')) e.preventDefault()
    if (!e.repeat) held.add(e.code)
  }, { signal })
  canvas.addEventListener('keyup', e => held.delete(e.code), { signal })
  canvas.addEventListener('blur', clear, { signal })
  doc.defaultView?.addEventListener('blur', clear, { signal })
  doc.defaultView?.addEventListener('pagehide', clear, { signal })
  doc.addEventListener('visibilitychange', clear, { signal })
  signal.addEventListener('abort', clear, { once: true })

  function active(on: boolean) {
    enabled = on
    if (!on) clear()
  }

  const axis = (plus: string, minus: string) => Number(held.has(plus)) - Number(held.has(minus))
  function update(dt: number) {
    if (!enabled || !held.size || doc.activeElement !== canvas || doc.hidden || signal.aborted) return
    offset.set(axis('KeyD', 'KeyA'), 0, axis('KeyS', 'KeyW')).applyQuaternion(camera.quaternion)
    offset.y += axis('KeyE', 'KeyQ')
    const speed = held.has('ShiftLeft') || held.has('ShiftRight') ? 16 : 4
    offset.clampLength(0, 1).multiplyScalar(dt * speed)
    camera.position.add(offset)
    target.add(offset)
  }

  return { active, update }
}

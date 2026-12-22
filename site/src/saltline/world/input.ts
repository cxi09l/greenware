/** Which keys are held, and when to forget them.
 *
 * A browser stops delivering key releases when focus leaves the page, and
 * several things take focus without a clean release: Alt and the system key
 * open menus, a right click opens the context menu, a form control opens a
 * popup. A key left in the set walks the figure on for ever, so each of those
 * clears it; a key still physically held returns with its next auto-repeat. */

const movement = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'KeyB', 'ShiftLeft', 'ShiftRight'])

export type KeyInput = {
  code: string
  key: string
  repeat: boolean
  ctrlKey: boolean
  metaKey: boolean
  altKey: boolean
  shiftKey: boolean
}

export function heldKeys(note: (what: string) => void = () => {}) {
  const keys = new Set<string>()

  function clear(why: string) {
    if (keys.size) note('clear: ' + why + ' [' + [...keys].join(' ') + ']')
    keys.clear()
  }

  /** A lost release of Shift shows up as the next event without the modifier. */
  function checkShift(shiftKey: boolean) {
    if (shiftKey) return
    if (keys.delete('ShiftLeft')) note('clear: stale Shift')
    keys.delete('ShiftRight')
  }

  /** Take a key press; true when it is new and the caller should act on it. */
  function down(event: KeyInput) {
    note((event.repeat ? 'repeat ' : 'down   ') + event.code)
    if (event.key === 'Alt' || event.key === 'Meta') { clear(event.key); return false }
    // Browser shortcuts are not movement.
    if (event.ctrlKey || event.metaKey || event.altKey) return false
    if (event.repeat) {
      if (movement.has(event.code)) keys.add(event.code)
      return false
    }
    keys.add(event.code)
    return true
  }

  function up(event: KeyInput) {
    note('up     ' + event.code)
    keys.delete(event.code)
    if (event.key !== 'Shift') checkShift(event.shiftKey)
  }

  /** The move wanted on the ground for a camera looking along `yaw`, where zero
   * looks toward -Z. */
  function wish(yaw: number, out: { x: number; z: number }, stick = { x: 0, y: 0 }) {
    const ahead = Number(keys.has('KeyW')) - Number(keys.has('KeyS')) + stick.y
    const across = Number(keys.has('KeyD')) - Number(keys.has('KeyA')) + stick.x
    out.x = -Math.sin(yaw) * ahead + Math.cos(yaw) * across
    out.z = -Math.cos(yaw) * ahead - Math.sin(yaw) * across
    return out
  }

  const running = () => keys.has('ShiftLeft') || keys.has('ShiftRight')

  return { keys, clear, down, up, checkShift, wish, running }
}

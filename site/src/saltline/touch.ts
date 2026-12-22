/** Thumb controls. The left thumb walks, and runs at the rim. The right thumb fights and
 * jumps. Dragging anywhere else looks around. */
import { holdButton, quietTouch, thumbStick } from '../thumb-stick.ts'
import type { Move } from './world/moves.ts'

type Actions = { move(name: Move, side: number): void, jump(): void, menu(open: boolean): void }
/** Repeated taps throw the next one. A pause starts over. */
const punches: Move[] = ['jab', 'cross', 'hook', 'uppercut'], kicks: Move[] = ['front_kick', 'roundhouse']
const PAUSE = 1500

export function touchControls({ move, jump, menu }: Actions) {
  const pick = <T extends HTMLElement>(id: string) => document.getElementById(id) as T
  const layer = pick('touch'), toggle = pick<HTMLButtonElement>('menu')
  const stick = { x: 0, y: 0 }
  const held = { block: false, up: false, down: false }
  const rest = thumbStick(pick('stick'), stick)

  function combo(id: string, list: Move[]) {
    let next = 0, last = -Infinity
    pick(id).onpointerdown = event => {
      event.preventDefault()
      const now = performance.now()
      if (now - last > PAUSE) next = 0
      last = now
      move(list[next++ % list.length], 1)
    }
  }
  combo('punch', punches)
  combo('kick', kicks)
  pick('jump').onpointerdown = jump
  pick('dodge').onpointerdown = () => move('slip', stick.x > 0 ? -1 : 1)
  for (const key of ['block', 'up', 'down'] as const) holdButton(pick(key), on => { held[key] = on })
  quietTouch(layer)
  toggle.onclick = () => {
    const open = document.body.classList.toggle('menu')
    toggle.setAttribute('aria-expanded', String(open))
    toggle.textContent = open ? 'Close' : 'Menu'
    menu(open)
  }
  return {
    stick, held,
    running: () => Math.hypot(stick.x, stick.y) > .86,
    release() {
      rest()
      held.block = held.up = held.down = false
      for (const node of layer.querySelectorAll('.held')) node.classList.remove('held')
    },
    show(flying: boolean) { layer.dataset.mode = flying ? 'fly' : 'play' },
  }
}

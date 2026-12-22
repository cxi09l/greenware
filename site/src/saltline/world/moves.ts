/** Fighting moves. Each has anticipation (windup), a strike whose window can
 * land a hit, and recovery. The times match the keyed clips in scripts/saltline/motion. A press during a move is buffered and fires at
 * the cancel point, chaining into a combo that skips part of the next windup. */
export type Limb = 'left_hand' | 'right_hand' | 'left_foot' | 'right_foot'
export type Aim = 'head' | 'chin' | 'body' | 'ribs'
export type Spec = {
  label: string
  windup: number
  strike: number
  recover: number
  limb: Limb | null
  aim: Aim
  /** Impulse scale and hit stop for a clean landing, in N s and seconds. */
  power: number
  stop: number
}

export const moves = {
  jab:        { label: 'Jab', windup: .09, strike: .09, recover: .26, limb: 'left_hand', aim: 'head', power: 9, stop: .055 },
  cross:      { label: 'Cross', windup: .17, strike: .1, recover: .29, limb: 'right_hand', aim: 'head', power: 15, stop: .075 },
  hook:       { label: 'Hook', windup: .2, strike: .11, recover: .35, limb: 'left_hand', aim: 'head', power: 17, stop: .085 },
  uppercut:   { label: 'Uppercut', windup: .23, strike: .13, recover: .34, limb: 'right_hand', aim: 'chin', power: 17, stop: .085 },
  front_kick: { label: 'Front kick', windup: .34, strike: .08, recover: .44, limb: 'left_foot', aim: 'body', power: 24, stop: .1 },
  roundhouse: { label: 'Roundhouse', windup: .39, strike: .14, recover: .53, limb: 'right_foot', aim: 'ribs', power: 30, stop: .12 },
  slip:       { label: 'Slip', windup: .06, strike: .2, recover: .22, limb: null, aim: 'head', power: 0, stop: 0 },
} as const satisfies Record<string, Spec>
export type Move = keyof typeof moves
export const strikes = Object.keys(moves) as Move[]

/** Buffered presses expire after this long. */
export const buffer = .42
/** Fraction of the windup a chained move skips. */
export const chainSkip = .45

export const total = (s: Spec) => s.windup + s.strike + s.recover
/** Earliest time a buffered press may interrupt recovery. A landed hit frees it sooner. */
export const cancelAt = (s: Spec, landed = false) => s.windup + s.strike + s.recover * (landed ? .1 : .4)

export type Stage = { stage: 'windup' | 'strike' | 'recover'; u: number; active: boolean }
export function stage(s: Spec, time: number): Stage {
  if (time < s.windup) return { stage: 'windup', u: time / s.windup, active: false }
  if (time < s.windup + s.strike) return { stage: 'strike', u: (time - s.windup) / s.strike, active: true }
  return { stage: 'recover', u: Math.min(1, (time - s.windup - s.strike) / s.recover), active: false }
}

export type Playing = { name: Move; spec: Spec; time: number; chain: number; landed: boolean; side: number }

export function moveRunner() {
  let current: Playing | null = null
  let queued: { name: Move; age: number; side: number } | null = null
  let combo = 0

  function start(name: Move, chain: number, side: number) {
    const spec: Spec = moves[name]
    current = { name, spec, time: chain > 0 ? spec.windup * chainSkip : 0, chain, landed: false, side }
    combo = chain + 1
  }

  return {
    /** Ask for a move. `side` picks a slip direction (+1 left, -1 right). */
    request(name: Move, side = 1) {
      if (!current) start(name, 0, side)
      else queued = { name, age: 0, side }
    },
    update(dt: number) {
      if (queued && (queued.age += dt) > buffer) queued = null
      if (!current) return
      current.time += dt
      if (queued && current.time >= cancelAt(current.spec, current.landed)) {
        const next = queued
        queued = null
        start(next.name, current.chain + 1, next.side)
        return
      }
      if (current.time >= total(current.spec)) {
        current = null
        if (queued) {
          const next = queued
          queued = null
          start(next.name, 0, next.side)
        }
      }
    },
    /** A heavy hit or stagger drops the current move and any buffered press. */
    interrupt() { current = null; queued = null },
    get current() { return current },
    get queued() { return queued?.name ?? null },
    get combo() { return current ? combo : 0 },
  }
}
export type MoveRunner = ReturnType<typeof moveRunner>

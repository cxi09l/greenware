/** Envelopes of the current move, for anything that follows its effort such as
 * muscle tone. The motion itself comes from the keyed clips. */
import { type Playing, stage } from './moves.ts'
import { smooth } from './reach.ts'

export function performancePose(move: Playing | null) {
  if (!move) return { arc: 0, extend: 0 }
  const { spec, time } = move
  const recovery = stage(spec, time).stage === 'recover' ? stage(spec, time).u : 0
  return {
    /** Loading, held until the recovery. */
    arc: smooth(time, 0, spec.windup) * (1 - smooth(recovery, .03, .93)),
    /** The blow itself, peaking through the strike window. */
    extend: smooth(time, spec.windup - spec.strike * .5, spec.windup + spec.strike * .5) * (1 - smooth(recovery, 0, .8)),
  }
}

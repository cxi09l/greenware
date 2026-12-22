/** Picks how many pixels to draw, so that slower graphics chips keep 60 frames
 * a second. Judges by the time between frames, the one figure every browser
 * gives. `next` returns a new scale when it should change, otherwise null. */

/** Share of the full width and height drawn, best first. */
export const SCALES = [1, .85, .75, .65]
/** A phone starts at the second and may go lower. Its screen has far more pixels than its chip can fill. */
export const PHONE_SCALES = [.85, .7, .6, .5, .4]
/** Frames judged together. */
const WINDOW = 60
/** One frame at 60 a second. Quicker frames count as this, so that they cannot hide late ones. */
const GOAL = 1000 / 60
/** Mean milliseconds that count as late. */
const LATE = 17.6
/** A smaller picture has to shorten frames by this share, or pixels are not what is slow. */
const WORTH = .04
/** Seconds of steady frames before trying a larger picture; doubled each time that fails. */
const PATIENCE = 20
/** Anything longer is a stall or a hidden tab and says nothing about the graphics chip. */
const STALL = 120

export class Pace {
  private step: number
  private readonly scales: readonly number[]
  private sum = 0
  private count = 0
  private steady = 0
  private patience = PATIENCE
  /** Frames to ignore, while the new size settles. */
  private skip = 90
  /** Mean at the last size, while judging whether going smaller helped. */
  private before = 0
  private climbing = false
  private stuck = false

  constructor(scales: readonly number[] = SCALES, start = 0) {
    this.scales = scales
    this.step = start
  }

  get scale() { return this.scales[this.step] }

  next(milliseconds: number): number | null {
    if (this.skip > 0) { this.skip--; return null }
    if (milliseconds > STALL || this.stuck) return null
    this.sum += Math.max(GOAL, milliseconds)
    if (++this.count < WINDOW) return null
    const mean = this.sum / this.count
    this.sum = this.count = 0
    const late = mean > LATE

    if (this.before && late && mean > this.before * (1 - WORTH)) {
      // Something else is slow. Give the sharpness back and leave it alone.
      this.stuck = true
      return this.go(this.step - 1)
    }
    this.before = 0
    if (late) {
      this.steady = 0
      if (this.climbing) {
        this.climbing = false
        this.patience *= 2
        return this.go(this.step + 1)
      }
      if (this.step === this.scales.length - 1) return null
      this.before = mean
      return this.go(this.step + 1)
    }
    this.climbing = false
    this.steady += mean * WINDOW / 1000
    if (this.step === 0 || this.steady < this.patience) return null
    this.steady = 0
    this.climbing = true
    return this.go(this.step - 1)
  }

  private go(step: number) {
    this.step = step
    this.skip = 20
    return this.scale
  }
}

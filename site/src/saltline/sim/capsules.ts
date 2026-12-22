// Collision capsules in world space, one list per frame for every character
// (8 floats each: ax ay az ra bx by bz rb). The cloth world keeps the previous
// list to sweep fast limbs across substeps.


export const CAPSULE_FLOATS = 8;

export class CapsuleList {
  data: Float32Array;
  count = 0;
  constructor(capacity = 64) { this.data = new Float32Array(capacity * CAPSULE_FLOATS); }
  clear(): this { this.count = 0; return this; }
  add(ax: number, ay: number, az: number, ra: number, bx: number, by: number, bz: number, rb: number): this {
    if ((this.count + 1) * CAPSULE_FLOATS > this.data.length) {
      const grown = new Float32Array(this.data.length * 2);
      grown.set(this.data);
      this.data = grown;
    }
    this.data.set([ax, ay, az, ra, bx, by, bz, rb], this.count * CAPSULE_FLOATS);
    this.count++;
    return this;
  }
}

/** Capsule spec: from the head of `from` to the head of `to` (or along the bone's own axis by `length`). */
export interface CapsuleSpec { from: string; to?: string; length?: number; ra: number; rb: number }

/**
 * Default body capsules, sized for the Redline and Afterglow proportions and
 * kept inside the skin.
 */
export const BODY_CAPSULES: CapsuleSpec[] = [
  { from: 'left_upper_leg', to: 'right_upper_leg', ra: 0.1, rb: 0.1 },
  { from: 'spine', to: 'chest', ra: 0.11, rb: 0.115 },
  { from: 'chest', to: 'neck', ra: 0.115, rb: 0.08 },
  { from: 'neck', to: 'head', ra: 0.045, rb: 0.045 },
  { from: 'head', length: 0.16, ra: 0.085, rb: 0.09 },
  ...(['left', 'right'] as const).flatMap((s) => [
    { from: `${s}_upper_arm`, to: `${s}_lower_arm`, ra: 0.042, rb: 0.035 },
    { from: `${s}_lower_arm`, to: `${s}_hand`, ra: 0.034, rb: 0.026 },
    { from: `${s}_hand`, length: 0.09, ra: 0.03, rb: 0.025 },
    { from: `${s}_upper_leg`, to: `${s}_lower_leg`, ra: 0.07, rb: 0.05 },
    { from: `${s}_lower_leg`, to: `${s}_foot`, ra: 0.048, rb: 0.036 },
    { from: `${s}_foot`, to: `${s}_toes`, ra: 0.035, rb: 0.03 },
  ]),
];


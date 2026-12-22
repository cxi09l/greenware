// Packs every cage of every character into one set of GPU records and lays out
// the dispatches of a frame. The solver itself exists only in cloth.wgsl.ts.
//
// Per frame:  skin -> reference lengths -> substeps x (predict -> relax ->
// project) -> final relax -> smooth -> project -> close relax -> project ->
// normals and output. Only skin and normals visit every cage vertex; the rest
// visit the active ones, those that are simulated or border one.

import { BONE_COUNT } from './skeleton.ts';
import { CLOTH_FRAME, CLOTH_VERT, MAX_SUBSTEPS, Records, asUint, offsets } from './layout.ts';
import { CAPSULE_FLOATS, type CapsuleList } from './capsules.ts';
import type { Garment } from './garment.ts';

export interface ClothParams {
  /** Substeps per second; each frame takes round(dt * rate) of them, so the step size hardly depends on frame rate. */
  substepRate: number;
  gravity: [number, number, number];
  wind: [number, number, number];
  /** Air drag along the cloth normal, per second. */
  drag: number;
  /** Share of the body's own motion that the cloth feels as inertia (1 = fully world space). */
  inertia: number;
  maxSpeed: number;
  /** A target jump larger than this (metres per frame) snaps the cloth instead of whipping it. */
  teleport: number;
  /**
   * Jacobi relaxation passes (stretch, bend and strain limit together): in each
   * substep, after the last one, and between the two closing collision passes
   * (collision has the last word). All even.
   */
  stepPasses: number;
  finalPasses: number;
  closePasses: number;
  /** Passes that even out neighbouring offsets before the last collision. Even. */
  smoothPasses: number;
  /** Over-relaxation of the averaged stretch correction. */
  omega: number;
  /**
   * Chebyshev acceleration of consecutive relaxation passes: the estimated
   * spectral radius of one pass, 0 = none.
   */
  acceleration: number;
  /** How strongly an edge is held at its length per pass, on top of the strain limit. */
  stretch: number;
  /** Edge length the limit holds, as a fraction over the reference length. */
  maxStrain: number;
  /** Damping ratio of the pull back to the skinned fit. */
  shapeDamping: number;
  /** Capsules per character; each cage vertex collides with its own character only. 0 = all. */
  capsulesPerCharacter: number;
}

export const CLOTH_PARAMS: ClothParams = {
  substepRate: 240,
  gravity: [0, -9.81, 0],
  wind: [0, 0, 0],
  drag: 0.8,
  // A quarter of each move of the target is carried rigidly: fast punches and kicks
  // otherwise lag the sleeves and hems far enough to stretch them.
  inertia: 0.75,
  maxSpeed: 6,
  teleport: 0.5,
  stepPasses: 4,
  finalPasses: 12,
  closePasses: 4,
  smoothPasses: 2,
  omega: 1,
  stretch: 1,
  acceleration: 0.85,
  maxStrain: 0.01,
  shapeDamping: 0.16,
  capsulesPerCharacter: 0,
};

export interface ClothEntry {
  garment: Garment;
  character: number;
  /** Tissue control points (character-local ids) and weights, four per vertex. */
  link?: { ids: Uint32Array; weights: Float32Array };
  /** Per vertex: Hz of the pull back to the skinned fit. */
  shape?: Float32Array;
  /** Per vertex: gravity weight relative to the skinned fit. Defaults to 1. */
  gravity?: Float32Array;
}

export type Kernel = 'skin' | 'lengths' | 'predict' | 'relax' | 'project' | 'smooth_offsets' | 'normals';
/**
 * `slot` is the substep (predict, project) or the flags of a ping-pong pass (bit
 * 0 direction, bit 1 after the last substep). `weight` is the Chebyshev weight.
 */
export interface Dispatch { kernel: Kernel; slot: number; count: number; weight: number }

const V = offsets(CLOTH_VERT);
const F = offsets(CLOTH_FRAME);

export class ClothWorld {
  readonly entries: (ClothEntry & { offset: number })[];
  readonly count: number;
  readonly params: ClothParams;
  readonly vert: Records;
  /**
   * Neighbours: [start, count] per vertex, then neighbour id and bind length
   * (f32 bits, negative for a bend pair).
   */
  readonly nbr: Uint32Array;
  /** Vertices the solver passes visit. */
  readonly active: Uint32Array;
  /** Stretch edges and bend pairs in all. */
  readonly constraints: number;
  /** Normal gather: [start, count] per vertex, then vertex pairs. */
  readonly nadj: Uint32Array;
  readonly frame: Records;
  readonly bones: Float32Array;
  readonly caps: Float32Array;
  readonly capCapacity: number;
  capCount = 0;
  /** Live amounts: fabric (0 = skinned fit) and damping scale. */
  fabric = 1;
  dampingScale = 1;
  private resetPending = true;
  private havePrevCaps = false;
  private previousStep = 0;

  constructor(characters: number, entries: ClothEntry[], params: Partial<ClothParams> = {}, ctrlOffsets: number[] = [], capCapacity = 64) {
    this.params = { ...CLOTH_PARAMS, ...params };
    for (const passes of [this.params.stepPasses, this.params.finalPasses, this.params.closePasses, this.params.smoothPasses]) {
      if (passes % 2) throw new Error('ping-pong passes must be even');
    }
    let n = 0;
    this.entries = entries.map((e) => { const r = { ...e, offset: n }; n += e.garment.count; return r; });
    this.count = n;
    this.vert = new Records(CLOTH_VERT, n);
    const f = this.vert.f, u = this.vert.u, S = V.stride;
    for (const e of this.entries) {
      const g = e.garment, base = e.offset, boneBase = e.character * BONE_COUNT;
      for (let i = 0; i < g.count; i++) {
        const o = (base + i) * S;
        f.set([g.positions[3 * i], g.positions[3 * i + 1], g.positions[3 * i + 2], g.maxDistance[i]], o + V.p);
        f.set([g.normals[3 * i], g.normals[3 * i + 1], g.normals[3 * i + 2], g.backstop[i]], o + V.n);
        for (let k = 0; k < 4; k++) {
          u[o + V.j + k] = boneBase + g.joints[4 * i + k];
          f[o + V.w + k] = g.weights[4 * i + k];
          u[o + V.c + k] = e.link ? e.link.ids[4 * i + k] + (ctrlOffsets[e.character] ?? 0) : 0;
          f[o + V.cw + k] = e.link ? e.link.weights[4 * i + k] : 0;
        }
        u[o + V.o] = e.character;
        f.set([g.invMass[i], g.options.thickness, g.options.friction, 0], o + V.k);
        f.set([e.shape?.[i] ?? 0, e.gravity?.[i] ?? 1, g.options.bendStiffness, 0], o + V.s);
      }
    }

    const lists: number[][] = Array.from({ length: n }, () => []);
    let constraints = 0;
    for (const e of this.entries) {
      const g = e.garment, p = g.positions;
      const link = (pairs: Uint32Array, sign: number) => {
        for (let k = 0; k < pairs.length; k += 2) {
          const a = pairs[k], b = pairs[k + 1];
          if (g.invMass[a] + g.invMass[b] === 0) continue;
          const rest = asUint(sign * Math.max(1e-6, Math.hypot(p[3 * a] - p[3 * b], p[3 * a + 1] - p[3 * b + 1], p[3 * a + 2] - p[3 * b + 2])));
          lists[e.offset + a].push(e.offset + b, rest);
          lists[e.offset + b].push(e.offset + a, rest);
          constraints++;
        }
      };
      link(g.edges, 1);
      link(g.bends, -1);
    }
    this.constraints = constraints;
    this.nbr = new Uint32Array(2 * n + lists.reduce((sum, l) => sum + l.length, 0) + 2);
    let at = 2 * n;
    lists.forEach((l, v) => {
      this.nbr[2 * v] = at;
      this.nbr[2 * v + 1] = l.length / 2;
      this.nbr.set(l, at);
      at += l.length;
    });
    // A vertex with no neighbour list is pinned among pinned ones (or all alone):
    // skin places it and nothing else needs to.
    const active: number[] = [];
    for (const e of this.entries) {
      for (let i = 0; i < e.garment.count; i++) if (e.garment.invMass[i] > 0 || lists[e.offset + i].length) active.push(e.offset + i);
    }
    this.active = Uint32Array.from(active);

    let pairs = 0;
    for (const e of this.entries) pairs += e.garment.normalPairs.length / 2;
    this.nadj = new Uint32Array(2 * n + 2 * pairs + 2);
    let cursor = 2 * n;
    for (const e of this.entries) {
      const g = e.garment;
      for (let i = 0; i < g.count; i++) {
        const s = g.normalStart[i], c = g.normalStart[i + 1] - s;
        this.nadj[2 * (e.offset + i)] = cursor;
        this.nadj[2 * (e.offset + i) + 1] = c;
        for (let k = 0; k < c; k++) {
          this.nadj[cursor++] = e.offset + g.normalPairs[2 * (s + k)];
          this.nadj[cursor++] = e.offset + g.normalPairs[2 * (s + k) + 1];
        }
      }
    }

    this.frame = new Records(CLOTH_FRAME, 1);
    this.bones = new Float32Array(characters * BONE_COUNT * 16);
    this.capCapacity = capCapacity;
    this.caps = new Float32Array(2 * capCapacity * CAPSULE_FLOATS);
  }

  /** World space skin matrices of one character: bone world * inverse bind, BONE_COUNT * 16 floats. */
  setBones(character: number, skin: ArrayLike<number>): void {
    this.bones.set(skin as ArrayLike<number>, character * BONE_COUNT * 16);
  }

  /** All collision capsules of this frame; the previous set is kept to sweep fast limbs. */
  setCapsules(list: CapsuleList): void {
    if (list.count > this.capCapacity) throw new Error(`capsule capacity ${this.capCapacity} exceeded`);
    const cur = this.capCapacity * CAPSULE_FLOATS;
    if (this.havePrevCaps && !this.resetPending && list.count === this.capCount) this.caps.copyWithin(0, cur, cur + list.count * CAPSULE_FLOATS);
    else this.caps.set(list.data.subarray(0, list.count * CAPSULE_FLOATS), 0);
    this.caps.set(list.data.subarray(0, list.count * CAPSULE_FLOATS), cur);
    this.capCount = list.count;
    this.havePrevCaps = true;
  }

  reset(): void { this.resetPending = true; }

  substepsFor(dt: number): number {
    return Math.min(MAX_SUBSTEPS, Math.max(1, Math.round(dt * this.params.substepRate)));
  }

  /** Fill the frame constants and return the substep count. Call once per frame before the dispatches. */
  beginFrame(dt: number): number {
    const p = this.params, n = this.substepsFor(dt), h = dt / n;
    const f = this.frame.f, u = this.frame.u;
    u.set([this.count, this.capCount, n, this.resetPending ? 1 : 0], F.dims);
    f.set([h, this.resetPending || !this.previousStep ? h : this.previousStep, p.inertia, 0], F.step);
    f.set([...p.gravity, 0], F.gravity);
    f.set([...p.wind, p.drag], F.wind);
    f.set([p.maxSpeed, p.teleport, p.capsulesPerCharacter, this.capCapacity], F.coll);
    f.set([p.maxStrain, p.shapeDamping, p.omega, p.stretch], F.limit);
    f.set([this.fabric, this.dampingScale, 0, 0], F.amt);
    for (let s = 0; s < MAX_SUBSTEPS; s++) f.set([Math.min(1, s / n), Math.min(1, (s + 1) / n), 0, 0], F.alpha + 4 * s);
    this.previousStep = h;
    this.resetPending = false;
    return n;
  }

  /** Dispatches of a frame with n substeps, in order. */
  schedule(n: number): Dispatch[] {
    const p = this.params;
    const all = (kernel: Kernel): Dispatch => ({ kernel, slot: 0, count: this.count, weight: 1 });
    const some = (kernel: Kernel, slot = 0, weight = 1): Dispatch => ({ kernel, slot, count: this.active.length, weight });
    const out: Dispatch[] = [all('skin'), some('lengths')];
    // Ping-pong passes read one position buffer and write the other.
    const pingpong = (kernel: Kernel, passes: number, after = 0) => {
      const r2 = kernel === 'relax' ? p.acceleration * p.acceleration : 0;
      let weight = 1;
      for (let i = 0; i < passes; i++) {
        if (i === 1) weight = 2 / (2 - r2); else if (i > 1) weight = 4 / (4 - r2 * weight);
        out.push(some(kernel, (i % 2) + after, weight));
      }
    };
    for (let s = 0; s < n; s++) {
      out.push(some('predict', s));
      pingpong('relax', p.stepPasses);
      out.push(some('project', s));
    }
    pingpong('relax', p.finalPasses, 2);
    pingpong('smooth_offsets', p.smoothPasses);
    out.push(some('project', n - 1));
    if (p.closePasses) {
      pingpong('relax', p.closePasses, 2);
      out.push(some('project', n - 1));
    }
    out.push(all('normals'));
    return out;
  }
}

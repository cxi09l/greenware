// Soft tissue secondary motion: build from a surface, then pack per frame
// inputs. The kernels live only in tissue.wgsl.ts.
//
// Build (bind pose): weld the surface, cluster it on a coarse grid and split
// every cell by mesh connectivity, so nearby surfaces that are not joined
// (inner thighs, an arm resting on the side) never share a control point. Each
// control point keeps the two strongest skin bones of its own vertices.
//
// Run: control points are damped springs driven by the acceleration of their
// skinned anchor, with travel limits, local impulses and per region effort
// that stiffens the spring and swells the surface along its normal.

import { BONES, BONE_COUNT, adjacent, boneIndex, dominantBone } from './skeleton.ts';
import { MAX_HITS, MAX_SLOTS, Records, TISSUE_ANCHOR, TISSUE_CTRL, TISSUE_FRAME, TISSUE_STATE, asUint, offsets, words } from './layout.ts';
import { smoothstep } from './math.ts';

export const REGIONS = ['firm', 'chest', 'belly', 'glutes', 'thigh', 'calf', 'upper_arm', 'forearm', 'back'] as const;
export type Region = typeof REGIONS[number];
export const SIDES = ['center', 'left', 'right'] as const;
export type Side = typeof SIDES[number];
export const SLOTS_PER_CHARACTER = REGIONS.length * SIDES.length;
export const MAX_CHARACTERS = Math.floor(MAX_SLOTS / SLOTS_PER_CHARACTER);

export function slotOf(region: Region | number, side: Side | number): number {
  const r = typeof region === 'number' ? region : REGIONS.indexOf(region);
  const s = typeof side === 'number' ? side : SIDES.indexOf(side);
  return r * SIDES.length + s;
}

export interface RegionPreset {
  /** Natural frequency of the patch, Hz. */
  frequency: number;
  /** Damping ratio (1 = critical). */
  damping: number;
  /** Fraction of the anchor acceleration felt by the patch. */
  gain: number;
  /** Travel limit, metres. */
  travel: number;
  /** Patch mass for impulses, kg. */
  mass: number;
  /** Surface push along the normal at full effort, metres. */
  flex: number;
  /** Frequency multiplier at full effort is 1 + stiffen. */
  stiffen: number;
  /** Neighbour coupling, keeps the field smooth. */
  coupling: number;
  /** Effort rise and fall time constants, seconds. */
  attack: number;
  release: number;
}

/**
 * Full-strength response at gain 1, even over the whole body: low frequency and
 * little damping. The player runs it at a fraction of this. The large
 * regions sit below the running cadence (2.9 steps a second) so that steady
 * running does not resonate up to the travel limit. Travel
 * follows the size of the part; it is a soft limit. Head, hands, feet, elbows
 * and knees are firm (see classify). The gains differ so that the regions move
 * about equally: the trunk is flung further by the body than the legs, which are
 * also tensed while they carry it (gpu_check.py tissue checks the balance).
 */
export const REGION_PRESETS: Record<Region, RegionPreset> = {
  firm: { frequency: 8, damping: 1, gain: 0, travel: 0, mass: 1, flex: 0, stiffen: 0, coupling: 0, attack: 0.05, release: 0.2 },
  chest: { frequency: 2.25, damping: 0.131, gain: 0.57, travel: 0.064, mass: 1.2, flex: 0.004, stiffen: 0.8, coupling: 1.6, attack: 0.08, release: 0.3 },
  belly: { frequency: 2.2, damping: 0.131, gain: 0.68, travel: 0.072, mass: 1.5, flex: 0.009, stiffen: 1.2, coupling: 1.6, attack: 0.06, release: 0.25 },
  glutes: { frequency: 2.25, damping: 0.131, gain: 1.18, travel: 0.068, mass: 2, flex: 0.014, stiffen: 1, coupling: 1.6, attack: 0.06, release: 0.25 },
  thigh: { frequency: 2.35, damping: 0.131, gain: 1.37, travel: 0.068, mass: 2, flex: 0.022, stiffen: 1.2, coupling: 1.6, attack: 0.05, release: 0.25 },
  calf: { frequency: 2.55, damping: 0.139, gain: 1.41, travel: 0.054, mass: 1, flex: 0.02, stiffen: 1.2, coupling: 1.6, attack: 0.04, release: 0.2 },
  upper_arm: { frequency: 2.45, damping: 0.139, gain: 1.06, travel: 0.056, mass: 0.6, flex: 0.027, stiffen: 1.4, coupling: 1.6, attack: 0.04, release: 0.2 },
  forearm: { frequency: 3.6, damping: 0.164, gain: 0.8, travel: 0.03, mass: 0.4, flex: 0.013, stiffen: 1, coupling: 1.4, attack: 0.04, release: 0.2 },
  back: { frequency: 2.6, damping: 0.148, gain: 0.68, travel: 0.044, mass: 2, flex: 0.011, stiffen: 0.8, coupling: 1.6, attack: 0.06, release: 0.25 },
};

export interface BodySource {
  name: string;
  /** Render vertex positions in the bind frame (T-pose). */
  positions: Float32Array;
  normals?: Float32Array;
  indices: ArrayLike<number>;
  /** Canonical bone indices, four per vertex. */
  joints: ArrayLike<number>;
  weights: ArrayLike<number>;
  /** Bone world matrices in the bind pose (inverse of the inverse bind matrices), BONE_COUNT * 16. */
  bindWorld: Float32Array;
  /** `_TISSUE_REGION`: index into REGIONS per vertex. */
  region?: ArrayLike<number>;
  /** `_TISSUE_FIRM`: 0 soft .. 1 rigid. */
  firm?: ArrayLike<number>;
  /** `_TISSUE_MUSCLE`: effort group per vertex, slotOf(region, side); negative = no effort response. */
  group?: ArrayLike<number>;
}

export interface TissueOptions { cell?: number; presets?: Partial<Record<Region, Partial<RegionPreset>>> }

export interface TissueBody {
  name: string;
  count: number;
  pos: Float32Array;
  normal: Float32Array;
  bone0: Uint32Array;
  bone1: Uint32Array;
  w0: Float32Array;
  region: Uint8Array;
  side: Uint8Array;
  slot: Int32Array;
  firm: Float32Array;
  edgeStart: Uint32Array;
  edges: Uint32Array;
  presets: Record<Region, RegionPreset>;
  /** Render vertices. */
  vertexCount: number;
  positions: Float32Array;
  normals: Float32Array;
  joints: Uint32Array;
  weights: Float32Array;
  ctrlIds: Uint32Array;
  ctrlWeights: Float32Array;
  /** Render vertex -> control point of its own cluster. */
  cluster: Uint32Array;
}

const heads = (bind: Float32Array, b: string): [number, number, number] => {
  const o = boneIndex(b) * 16;
  return [bind[o + 12], bind[o + 13], bind[o + 14]];
};
const dist3 = (a: ArrayLike<number>, b: ArrayLike<number>) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/**
 * Procedural region and firmness for one bind-pose point when the GLB has no
 * painted `_TISSUE_REGION` / `_TISSUE_FIRM`. Firm areas sit right over bone:
 * head, neck, hands, feet, collarbones, elbows, knees, shins.
 */
export function classify(bind: Float32Array, bone: number, p: ArrayLike<number>): { region: Region; firm: number; side: number } {
  const name = BONES[bone];
  const side = p[0] > 0.02 ? 1 : p[0] < -0.02 ? 2 : 0;
  const pre = name.startsWith('left_') ? 'left_' : name.startsWith('right_') ? 'right_' : '';
  const H = (b: string) => heads(bind, b);
  const near = (b: string, r0: number, r1: number) => 1 - smoothstep(r0, r1, dist3(p, H(b)));
  if (/head|neck|hand|foot|toes/.test(name)) return { region: 'firm', firm: 1, side };
  if (name.endsWith('shoulder')) {
    const top = smoothstep(-0.01, 0.03, p[1] - H(name)[1]);
    return { region: top > 0.5 ? 'firm' : 'upper_arm', firm: top, side };
  }
  if (name.endsWith('upper_arm')) {
    return { region: 'upper_arm', firm: near(`${pre}lower_arm`, 0.035, 0.07), side };
  }
  if (name.endsWith('lower_arm')) {
    return { region: 'forearm', firm: Math.max(near(`${pre}lower_arm`, 0.03, 0.06), near(`${pre}hand`, 0.03, 0.07)), side };
  }
  if (name.endsWith('upper_leg')) {
    const hips = H('hips');
    const back = p[2] < hips[2] - 0.01 && p[1] > hips[1] - 0.14;
    return { region: back ? 'glutes' : 'thigh', firm: near(`${pre}lower_leg`, 0.05, 0.09), side };
  }
  if (name.endsWith('lower_leg')) {
    const k = H(`${pre}lower_leg`), f = H(`${pre}foot`);
    const t = Math.min(1, Math.max(0, (k[1] - p[1]) / (k[1] - f[1])));
    const axisZ = k[2] + (f[2] - k[2]) * t;
    const shin = smoothstep(-0.01, 0.015, p[2] - axisZ);
    const firm = Math.max(shin, near(`${pre}lower_leg`, 0.05, 0.08), 1 - smoothstep(0.06, 0.12, p[1] - f[1]));
    return { region: shin > 0.5 ? 'firm' : 'calf', firm, side };
  }
  if (name === 'chest') {
    const c = H('chest'), neck = H('neck');
    const front = p[2] > c[2] + 0.02;
    const collar = smoothstep(neck[1] - 0.1, neck[1] - 0.04, p[1]);
    if (front && Math.abs(p[0]) > 0.03) return { region: 'chest', firm: collar, side };
    return { region: front ? 'chest' : 'back', firm: Math.max(collar, front ? 1 - smoothstep(0.01, 0.03, Math.abs(p[0])) : 0), side };
  }
  if (name === 'spine') return { region: p[2] > H('spine')[2] ? 'belly' : 'back', firm: 0, side };
  if (name === 'hips') {
    const h = H('hips');
    if (p[2] < h[2] - 0.02) return { region: 'glutes', firm: 0, side };
    return { region: p[2] > h[2] + 0.02 ? 'belly' : 'firm', firm: p[2] > h[2] + 0.02 ? smoothstep(0.03, -0.06, p[1] - h[1]) : 0.6, side };
  }
  return { region: 'firm', firm: 1, side };
}

export function buildTissue(src: BodySource, opts: TissueOptions = {}): TissueBody {
  const cell = opts.cell ?? 0.035;
  const presets = Object.fromEntries(REGIONS.map((r) => [r, { ...REGION_PRESETS[r], ...(opts.presets?.[r] ?? {}) }])) as Record<Region, RegionPreset>;
  const nv = src.positions.length / 3;
  const joints = Uint32Array.from(src.joints as ArrayLike<number>);
  const weights = Float32Array.from(src.weights as ArrayLike<number>);
  for (let i = 0; i < joints.length; i++) if (joints[i] >= BONE_COUNT) throw new Error(`${src.name}: joint ${joints[i]} is not canonical`);

  // Weld render seams so clusters follow the real surface.
  const weldMap = new Uint32Array(nv);
  const keys = new Map<string, number>();
  const first: number[] = [];
  for (let i = 0; i < nv; i++) {
    const p = src.positions;
    const key = `${Math.round(p[3 * i] * 1e5)},${Math.round(p[3 * i + 1] * 1e5)},${Math.round(p[3 * i + 2] * 1e5)}`;
    let s = keys.get(key);
    if (s === undefined) { s = first.length; keys.set(key, s); first.push(i); }
    weldMap[i] = s;
  }
  const n = first.length;
  const P = (s: number) => src.positions.subarray(3 * first[s], 3 * first[s] + 3);
  const bone = Uint32Array.from(first, (r) => dominantBone(joints, weights, r));
  const cellKey = Float64Array.from(first, (r) => {
    const p = src.positions;
    return Math.floor(p[3 * r] / cell) * 1e8 + Math.floor(p[3 * r + 1] / cell) * 1e4 + Math.floor(p[3 * r + 2] / cell);
  });

  // Union within a cell only across real mesh edges between chain-adjacent bones.
  const parent = new Int32Array(n).map((_, i) => i);
  const root = (i: number): number => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const tri: number[] = [];
  for (let t = 0; t < src.indices.length; t += 3) {
    const a = weldMap[src.indices[t]], b = weldMap[src.indices[t + 1]], c = weldMap[src.indices[t + 2]];
    tri.push(a, b, c);
    for (const [x, y] of [[a, b], [b, c], [c, a]]) {
      if (cellKey[x] === cellKey[y] && adjacent(bone[x], bone[y])) {
        const rx = root(x), ry = root(y);
        if (rx !== ry) parent[rx] = ry;
      }
    }
  }
  const clusterOf = new Int32Array(n).fill(-1);
  let count = 0;
  for (let s = 0; s < n; s++) { const r = root(s); if (clusterOf[r] < 0) clusterOf[r] = count++; clusterOf[s] = clusterOf[r]; }

  // Per vertex classification.
  const vRegion = new Uint8Array(n), vSide = new Uint8Array(n), vFirm = new Float32Array(n), vGroup = new Int32Array(n);
  for (let s = 0; s < n; s++) {
    const r = first[s];
    const c = classify(src.bindWorld, bone[s], P(s));
    vRegion[s] = src.region ? Math.round(src.region[r]) : REGIONS.indexOf(c.region);
    vFirm[s] = src.firm ? src.firm[r] : c.firm;
    vSide[s] = c.side;
    vGroup[s] = src.group ? Math.round(src.group[r]) : slotOf(vRegion[s], c.side);
  }

  // Control points.
  const pos = new Float32Array(3 * count), normal = new Float32Array(3 * count), size = new Float32Array(count);
  const firm = new Float32Array(count);
  const votes = new Float32Array(count * BONE_COUNT);
  const regionVotes = new Float32Array(count * REGIONS.length);
  const groupVotes = new Map<number, Map<number, number>>();
  const sideVotes = new Float32Array(count * 3);
  const vn = src.normals;
  for (let s = 0; s < n; s++) {
    const c = clusterOf[s], r = first[s], p = P(s);
    pos[3 * c] += p[0]; pos[3 * c + 1] += p[1]; pos[3 * c + 2] += p[2];
    if (vn) { normal[3 * c] += vn[3 * r]; normal[3 * c + 1] += vn[3 * r + 1]; normal[3 * c + 2] += vn[3 * r + 2]; }
    size[c]++;
    firm[c] += vFirm[s];
    for (let k = 0; k < 4; k++) votes[c * BONE_COUNT + joints[4 * r + k]] += weights[4 * r + k];
    regionVotes[c * REGIONS.length + vRegion[s]]++;
    sideVotes[c * 3 + vSide[s]]++;
    let g = groupVotes.get(c);
    if (!g) { g = new Map(); groupVotes.set(c, g); }
    g.set(vGroup[s], (g.get(vGroup[s]) ?? 0) + 1);
  }
  if (!vn) {
    for (let t = 0; t < tri.length; t += 3) {
      const a = P(tri[t]), b = P(tri[t + 1]), c = P(tri[t + 2]);
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], wx = c[0] - a[0], wy = c[1] - a[1], wz = c[2] - a[2];
      const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx;
      for (const s of [tri[t], tri[t + 1], tri[t + 2]]) { const q = clusterOf[s]; normal[3 * q] += nx; normal[3 * q + 1] += ny; normal[3 * q + 2] += nz; }
    }
  }
  const bone0 = new Uint32Array(count), bone1 = new Uint32Array(count), w0 = new Float32Array(count);
  const region = new Uint8Array(count), side = new Uint8Array(count), slot = new Int32Array(count);
  for (let c = 0; c < count; c++) {
    for (let k = 0; k < 3; k++) pos[3 * c + k] /= size[c];
    const l = Math.hypot(normal[3 * c], normal[3 * c + 1], normal[3 * c + 2]) || 1;
    for (let k = 0; k < 3; k++) normal[3 * c + k] /= l;
    firm[c] /= size[c];
    let b0 = 0, b1 = -1;
    for (let b = 1; b < BONE_COUNT; b++) if (votes[c * BONE_COUNT + b] > votes[c * BONE_COUNT + b0]) b0 = b;
    for (let b = 0; b < BONE_COUNT; b++) if (b !== b0 && adjacent(b0, b) && (b1 < 0 || votes[c * BONE_COUNT + b] > votes[c * BONE_COUNT + b1])) b1 = b;
    const v0 = votes[c * BONE_COUNT + b0], v1 = b1 >= 0 ? votes[c * BONE_COUNT + b1] : 0;
    bone0[c] = b0; bone1[c] = b1 >= 0 ? b1 : b0; w0[c] = v0 / Math.max(1e-8, v0 + v1);
    let rg = 0;
    for (let r = 1; r < REGIONS.length; r++) if (regionVotes[c * REGIONS.length + r] > regionVotes[c * REGIONS.length + rg]) rg = r;
    region[c] = rg;
    let sd = 0;
    for (let k = 1; k < 3; k++) if (sideVotes[c * 3 + k] > sideVotes[c * 3 + sd]) sd = k;
    side[c] = sd;
    let best = -1, bestN = -1;
    for (const [g, k] of groupVotes.get(c)!) if (k > bestN) { best = g; bestN = k; }
    slot[c] = best;
  }

  // Control graph from mesh edges between clusters.
  const nbr: Set<number>[] = Array.from({ length: count }, () => new Set());
  for (let t = 0; t < tri.length; t += 3) {
    for (const [x, y] of [[tri[t], tri[t + 1]], [tri[t + 1], tri[t + 2]], [tri[t + 2], tri[t]]]) {
      const a = clusterOf[x], b = clusterOf[y];
      if (a !== b && adjacent(bone0[a], bone0[b])) { nbr[a].add(b); nbr[b].add(a); }
    }
  }
  const edgeStart = new Uint32Array(count + 1);
  for (let c = 0; c < count; c++) edgeStart[c + 1] = edgeStart[c] + nbr[c].size;
  const edges = new Uint32Array(edgeStart[count]);
  for (let c = 0; c < count; c++) edges.set([...nbr[c]].sort((a, b) => a - b), edgeStart[c]);

  // Render vertices bind to their own cluster and its two-ring on adjacent bones.
  const ctrlIds = new Uint32Array(4 * nv), ctrlWeights = new Float32Array(4 * nv), cluster = new Uint32Array(nv);
  const sigma = 0.8 * cell;
  for (let i = 0; i < nv; i++) {
    const s = weldMap[i], c = clusterOf[s], vb = bone[s];
    cluster[i] = c;
    const cand = new Set<number>([c]);
    for (const a of nbr[c]) { cand.add(a); for (const b of nbr[a]) cand.add(b); }
    const p = src.positions.subarray(3 * i, 3 * i + 3);
    const scored: [number, number][] = [];
    for (const q of cand) {
      if (!adjacent(vb, bone0[q])) continue;
      const d = dist3(p, pos.subarray(3 * q, 3 * q + 3));
      if (d > 2.5 * cell) continue;
      scored.push([Math.exp(-((d / sigma) ** 2)), q]);
    }
    scored.sort((a, b) => b[0] - a[0]);
    let sum = 0;
    for (let k = 0; k < Math.min(4, scored.length); k++) sum += scored[k][0];
    const soft = 1 - Math.min(1, Math.max(0, vFirm[s]));
    for (let k = 0; k < 4; k++) {
      const e = scored[k];
      ctrlIds[4 * i + k] = e ? e[1] : c;
      ctrlWeights[4 * i + k] = e && sum > 0 ? (e[0] / sum) * soft : 0;
    }
  }

  const normals = new Float32Array(3 * nv);
  if (vn) normals.set(vn.subarray(0, 3 * nv));
  else for (let i = 0; i < nv; i++) normals.set(normal.subarray(3 * cluster[i], 3 * cluster[i] + 3), 3 * i);

  return {
    name: src.name, count, pos, normal, bone0, bone1, w0, region, side, slot, firm, edgeStart, edges, presets,
    vertexCount: nv, positions: Float32Array.from(src.positions), normals, joints, weights, ctrlIds, ctrlWeights, cluster,
  };
}

// ---------------------------------------------------------------- world

export const C = offsets(TISSUE_CTRL);
const TF = offsets(TISSUE_FRAME);

export interface TissueParams {
  /** Integration rate, substeps per second (rounded to an even count per frame). */
  rate: number;
  /** Soft ceiling on the estimated anchor acceleration, m/s^2. */
  maxAcceleration: number;
}

export const TISSUE_PARAMS: TissueParams = { rate: 120, maxAcceleration: 24 };
const MAX_TISSUE_SUBSTEPS = 30;

export class TissueWorld {
  readonly bodies: { body: TissueBody; character: number; ctrlOffset: number }[];
  readonly count: number;
  readonly params: TissueParams;
  readonly ctrl: Records;
  readonly cedges: Uint32Array;
  readonly frame: Records;
  readonly anchorBytes: number;
  readonly stateBytes: number;
  /** Integration substeps of the frame last begun. */
  substeps = 2;
  /** Live scales of the damping ratio and travel limit. */
  dampingScale = 1;
  travelScale = 1;
  private resetPending = true;
  private dtPrev = 1 / 60;
  private hits: number[] = [];
  private effort: { target: number; value: number }[];
  private gainScale: Float32Array;

  constructor(characters: number, bodies: { body: TissueBody; character: number }[], params: Partial<TissueParams> = {}) {
    if (characters > MAX_CHARACTERS) throw new Error(`at most ${MAX_CHARACTERS} characters`);
    this.params = { ...TISSUE_PARAMS, ...params };
    let nc = 0, ne = 0;
    this.bodies = bodies.map((b) => { const r = { ...b, ctrlOffset: nc }; nc += b.body.count; ne += b.body.edges.length; return r; });
    this.count = nc;
    this.ctrl = new Records(TISSUE_CTRL, nc);
    this.cedges = new Uint32Array(Math.max(1, ne));
    let eo = 0;
    for (const e of this.bodies) {
      const t = e.body, bb = e.character * BONE_COUNT, f = this.ctrl.f, u = this.ctrl.u;
      for (let c = 0; c < t.count; c++) {
        const o = (e.ctrlOffset + c) * C.stride;
        const pr = t.presets[REGIONS[t.region[c]]];
        const soft = 1 - Math.min(1, t.firm[c]);
        const gain = t.region[c] === 0 || soft < 0.05 ? 0 : pr.gain * soft;
        f.set([t.pos[3 * c], t.pos[3 * c + 1], t.pos[3 * c + 2], gain], o + C.p);
        f.set([t.normal[3 * c], t.normal[3 * c + 1], t.normal[3 * c + 2], pr.travel * soft], o + C.n);
        u.set([bb + t.bone0[c], bb + t.bone1[c], eo + t.edgeStart[c], t.edgeStart[c + 1] - t.edgeStart[c]], o + C.b);
        const slot = e.character * SLOTS_PER_CHARACTER + (t.slot[c] >= 0 && t.slot[c] < SLOTS_PER_CHARACTER ? t.slot[c] : 0);
        // Toward the firm ends a patch rings faster, so motion ripples across a region instead of shifting it whole.
        f.set([t.w0[c], 2 * Math.PI * pr.frequency * (1 + 0.5 * Math.min(1, t.firm[c])), pr.damping, slot], o + C.k);
        f.set([pr.mass, pr.coupling, t.slot[c] >= 0 ? soft : 0, 0], o + C.e);
      }
      for (let k = 0; k < t.edges.length; k++) this.cedges[eo + k] = e.ctrlOffset + t.edges[k];
      eo += t.edges.length;
    }
    this.frame = new Records(TISSUE_FRAME, 1);
    this.anchorBytes = Math.max(1, nc) * words(TISSUE_ANCHOR) * 4;
    this.stateBytes = Math.max(1, nc) * words(TISSUE_STATE) * 4;
    this.effort = Array.from({ length: MAX_SLOTS }, () => ({ target: 0, value: 0 }));
    this.gainScale = new Float32Array(MAX_SLOTS).fill(1);
  }

  reset(): void { this.resetPending = true; }

  /** Push the surface around `point` (world) on `bone` with `impulse` (N*s, world). Only that bone and its chain neighbours respond. */
  impact(character: number, bone: string, point: ArrayLike<number>, impulse: ArrayLike<number>, radius = 0.09): void {
    if (this.hits.length >= MAX_HITS * 8) this.hits.splice(0, 8);
    this.hits.push(point[0], point[1], point[2], radius, impulse[0], impulse[1], impulse[2], character * BONE_COUNT + boneIndex(bone));
  }

  /** Sustained effort 0..1 for a region (e.g. the punching arm during a strike). */
  setEffort(character: number, region: Region, side: Side, value: number): void {
    this.effort[character * SLOTS_PER_CHARACTER + slotOf(region, side)].target = Math.min(1, Math.max(0, value));
  }

  /** Scale the inertial response of a region (all sides) for one character. */
  setGain(character: number, region: Region, gain: number): void {
    for (let s = 0; s < SIDES.length; s++) this.gainScale[character * SLOTS_PER_CHARACTER + slotOf(region, s)] = gain;
  }

  effortValue(character: number, region: Region, side: Side): number {
    return this.effort[character * SLOTS_PER_CHARACTER + slotOf(region, side)].value;
  }

  /** Ease effort toward its targets and fill the frame constants. */
  beginFrame(dt: number): void {
    dt = Math.min(Math.max(dt, 1e-4), 0.12);
    const n = Math.min(MAX_TISSUE_SUBSTEPS, Math.max(2, 2 * Math.ceil((dt * this.params.rate) / 2)));
    this.substeps = n;
    const f = this.frame.f, u = this.frame.u;
    u.set([this.count, 0, n, this.resetPending ? 1 : 0], TF.dims);
    f.set([dt / n, dt, this.resetPending ? dt : this.dtPrev, this.params.maxAcceleration], TF.step);
    const hits = Math.min(MAX_HITS, this.hits.length / 8);
    u.set([hits, asUint(this.dampingScale), asUint(this.travelScale), 0], TF.misc);
    f.fill(0, TF.hits, TF.hits + MAX_HITS * 8);
    f.set(this.hits.slice(0, hits * 8), TF.hits);
    this.hits = [];
    for (const entry of this.bodies) {
      const base = entry.character * SLOTS_PER_CHARACTER;
      for (let local = 0; local < SLOTS_PER_CHARACTER; local++) {
        const s = base + local, e = this.effort[s];
        const pr = entry.body.presets[REGIONS[Math.floor(local / SIDES.length)]];
        const tau = e.target > e.value ? pr.attack : pr.release;
        e.value += (e.target - e.value) * (1 - Math.exp(-dt / Math.max(1e-3, tau)));
        if (e.value < 1e-4 && e.target === 0) e.value = 0;
        f.set([e.value, this.gainScale[s], pr.flex, pr.stiffen], TF.slots + 4 * s);
      }
    }
    this.dtPrev = dt;
    this.resetPending = false;
  }
}

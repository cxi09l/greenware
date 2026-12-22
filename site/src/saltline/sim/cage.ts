// Load-time preparation of the simulation meshes ("cages"), from whatever
// character is loaded. Nothing here depends on vertex indices of a particular
// build: parts are grouped by slot name, everything else comes from geometry.
//
//   parts -> weld -> main shell surfaces -> Poisson samples -> cage mesh
//         -> attachment / max distance / backstop / looseness per cage vertex
//         -> binding of every detailed render vertex to a cage triangle, then
//            averaged over the surface so neighbours cannot tear apart
//
// Hanging parts (straps) get a regular two-wide ladder instead of samples.
//
// All positions are in the bind frame (T-pose world space of the loaded GLB).

import { BONES, BONE_COUNT, adjacent, boneIndex, cleanSkin, dominantBone, limbOf } from './skeleton.ts';
import { buildGarment, geodesic, type Garment, type GarmentOptions } from './garment.ts';
import { classify } from './tissue.ts';
import { segmentParam, smoothstep } from './math.ts';
import { BODY_CAPSULES, type CapsuleSpec } from './capsules.ts';

/** One render primitive in the bind frame. */
export interface PartSource {
  /** Slot node name: jacket, trousers, ..., or 'skin' for bare body parts. */
  slot: string;
  name: string;
  positions: Float32Array;
  normals: Float32Array;
  indices: ArrayLike<number>;
  /** Canonical bone indices, four per vertex. */
  joints: Uint32Array;
  weights: Float32Array;
}

export interface CharacterSource {
  name: string;
  /** Parts that deform (garments and bare skin). */
  parts: PartSource[];
  /** Rigid accessories: never simulated, and nothing next to them may move. */
  rigid: PartSource[];
  /** Bone world matrices in the bind pose, BONE_COUNT * 16. */
  bindWorld: Float32Array;
}

export interface SlotStyle {
  /** Sample radius of the cage, metres. */
  spacing: number;
  /** Largest distance from the skinned fit at fabric = 1, metres. */
  cap: number;
  /** Growth of that distance per metre away from an attachment. */
  slope: number;
  /** Share of it kept where the cloth sits right on the body (0 = skin tight does not move). */
  tight: number;
  /**
   * A thin hanging part: its cage is a ladder pinned at the top, it swings
   * about its skinned shape, and cap, slope and tight do not apply to it.
   */
  loose: boolean;
  thickness: number;
}

export const SLOT_STYLES: Record<string, SlotStyle> = {
  jacket: { spacing: 0.022, cap: 0.065, slope: 0.5, tight: 0.35, loose: false, thickness: 0.004 },
  sleeves: { spacing: 0.02, cap: 0.04, slope: 0.45, tight: 0.35, loose: false, thickness: 0.004 },
  trousers: { spacing: 0.024, cap: 0.06, slope: 0.45, tight: 0.3, loose: false, thickness: 0.004 },
  straps: { spacing: 0.025, cap: 0, slope: 0, tight: 0, loose: true, thickness: 0.006 },
  // Skin tight: it would move a centimetre at most, so it is not simulated and follows skin and soft tissue.
  base_layer: { spacing: 0.028, cap: 0, slope: 0, tight: 0, loose: false, thickness: 0 },
  skin: { spacing: 0.024, cap: 0, slope: 0, tight: 0, loose: false, thickness: 0.003 },
};
export const DEFAULT_STYLE: SlotStyle = { spacing: 0.022, cap: 0.035, slope: 0.35, tight: 0.2, loose: false, thickness: 0.004 };

export interface Cage {
  slot: string;
  style: SlotStyle;
  garment: Garment;
  /** Body normal at each cage vertex (mean of the welded source normals). */
  clearance: Float32Array;
  /** Hz of the pull back to the skinned fit. */
  shape: Float32Array;
  /** Weight of gravity on top of the skinned fit, which already includes it (0 for garments). */
  gravity: Float32Array;
  /** 0 soft .. 1 rigid for secondary body motion. */
  firm: Float32Array;
  /** Muscle bulge profile 0..1. */
  muscle: Float32Array;
}

/** One render part bound to the cages of its character. */
export interface PartBinding {
  /** Cage vertex ids (character-local, across cages), 4 per render vertex. */
  ids: Uint32Array;
  weights: Float32Array;
}

export interface CharacterCage {
  name: string;
  cages: Cage[];
  /** Start of each cage in the character-local vertex numbering. */
  offsets: number[];
  count: number;
  bindings: PartBinding[];
  /** Collision capsules fitted to this build. */
  capsules: CapsuleSpec[];
}

// ---------------------------------------------------------------- helpers

class PointGrid {
  readonly cell: number;
  private map = new Map<number, number[]>();
  constructor(cell: number) { this.cell = cell; }
  private key(i: number, j: number, k: number): number { return ((i + 512) * 1024 + (j + 512)) * 1024 + (k + 512); }
  add(id: number, x: number, y: number, z: number): void {
    const k = this.key(Math.floor(x / this.cell), Math.floor(y / this.cell), Math.floor(z / this.cell));
    const list = this.map.get(k);
    if (list) list.push(id); else this.map.set(k, [id]);
  }
  addBox(id: number, lo: number[], hi: number[]): void {
    const c = this.cell;
    for (let i = Math.floor(lo[0] / c); i <= Math.floor(hi[0] / c); i++)
      for (let j = Math.floor(lo[1] / c); j <= Math.floor(hi[1] / c); j++)
        for (let k = Math.floor(lo[2] / c); k <= Math.floor(hi[2] / c); k++) {
          const key = this.key(i, j, k);
          const list = this.map.get(key);
          if (list) list.push(id); else this.map.set(key, [id]);
        }
  }
  /** Visit ids in cells within `reach` cells of the point. */
  near(x: number, y: number, z: number, reach: number, visit: (id: number) => void): void {
    const i = Math.floor(x / this.cell), j = Math.floor(y / this.cell), k = Math.floor(z / this.cell);
    for (let a = -reach; a <= reach; a++) for (let b = -reach; b <= reach; b++) for (let c = -reach; c <= reach; c++) {
      const list = this.map.get(this.key(i + a, j + b, k + c));
      if (list) for (const id of list) visit(id);
    }
  }
}

const dist = (p: Float32Array, i: number, q: Float32Array, j: number) =>
  Math.hypot(p[3 * i] - q[3 * j], p[3 * i + 1] - q[3 * j + 1], p[3 * i + 2] - q[3 * j + 2]);

/** True when two vertices may influence each other: same or chain-adjacent bones, never left against right. */
export const compatible = (a: number, b: number): boolean => COMPATIBLE[a * BONE_COUNT + b] === 1;

function chained(a: number, b: number): boolean {
  if (adjacent(a, b)) return true;
  const la = limbOf(a), lb = limbOf(b);
  // Within one limb, or trunk against trunk, allow one extra link (a sparse sleeve can skip a bone).
  if (la !== lb) return false;
  for (let m = 0; m < BONE_COUNT; m++) if (adjacent(a, m) && adjacent(m, b) && limbOf(m) === la) return true;
  return false;
}

const COMPATIBLE = Uint8Array.from({ length: BONE_COUNT * BONE_COUNT }, (_, i) => Number(chained(Math.floor(i / BONE_COUNT), i % BONE_COUNT)));

interface Welded {
  count: number;
  positions: Float32Array;
  normals: Float32Array;
  joints: Uint32Array;
  weights: Float32Array;
  bone: Uint32Array;
  triangles: number[];
}

function weldParts(parts: PartSource[]): Welded {
  const seen = new Map<string, number>();
  const pos: number[] = [], nrm: number[] = [], joints: number[] = [], weights: number[] = [], tris: number[] = [];
  for (const part of parts) {
    const n = part.positions.length / 3;
    const map = new Uint32Array(n);
    for (let i = 0; i < n; i++) {
      const x = part.positions[3 * i], y = part.positions[3 * i + 1], z = part.positions[3 * i + 2];
      const key = `${Math.round(x * 2e4)},${Math.round(y * 2e4)},${Math.round(z * 2e4)}`;
      let s = seen.get(key);
      if (s === undefined) {
        s = pos.length / 3;
        seen.set(key, s);
        pos.push(x, y, z);
        nrm.push(0, 0, 0);
        for (let k = 0; k < 4; k++) { joints.push(part.joints[4 * i + k]); weights.push(part.weights[4 * i + k]); }
      }
      map[i] = s;
      nrm[3 * s] += part.normals[3 * i]; nrm[3 * s + 1] += part.normals[3 * i + 1]; nrm[3 * s + 2] += part.normals[3 * i + 2];
    }
    for (let t = 0; t < part.indices.length; t += 3) {
      const a = map[part.indices[t]], b = map[part.indices[t + 1]], c = map[part.indices[t + 2]];
      if (a !== b && b !== c && c !== a) tris.push(a, b, c);
    }
  }
  const count = pos.length / 3;
  const normals = Float32Array.from(nrm);
  for (let v = 0; v < count; v++) {
    const l = Math.hypot(normals[3 * v], normals[3 * v + 1], normals[3 * v + 2]) || 1;
    normals[3 * v] /= l; normals[3 * v + 1] /= l; normals[3 * v + 2] /= l;
  }
  const j = Uint32Array.from(joints), w = Float32Array.from(weights);
  cleanSkin(j, w);
  const bone = new Uint32Array(count);
  for (let v = 0; v < count; v++) bone[v] = dominantBone(j, w, v);
  return { count, positions: Float32Array.from(pos), normals, joints: j, weights: w, bone, triangles: tris };
}

function triArea(p: Float32Array, a: number, b: number, c: number): number {
  const ux = p[3 * b] - p[3 * a], uy = p[3 * b + 1] - p[3 * a + 1], uz = p[3 * b + 2] - p[3 * a + 2];
  const vx = p[3 * c] - p[3 * a], vy = p[3 * c + 1] - p[3 * a + 1], vz = p[3 * c + 2] - p[3 * a + 2];
  return 0.5 * Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx);
}

/** Mark the vertices of the main surfaces: large components not already covered by a larger one. */
function shellVertices(m: Welded): Uint8Array {
  const parent = new Int32Array(m.count).map((_, i) => i);
  const root = (i: number): number => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  for (let t = 0; t < m.triangles.length; t += 3) {
    parent[root(m.triangles[t])] = root(m.triangles[t + 1]);
    parent[root(m.triangles[t + 1])] = root(m.triangles[t + 2]);
  }
  const comps = new Map<number, { verts: number[]; area: number }>();
  for (let v = 0; v < m.count; v++) {
    const r = root(v);
    let c = comps.get(r);
    if (!c) comps.set(r, c = { verts: [], area: 0 });
    c.verts.push(v);
  }
  for (let t = 0; t < m.triangles.length; t += 3) {
    comps.get(root(m.triangles[t]))!.area += triArea(m.positions, m.triangles[t], m.triangles[t + 1], m.triangles[t + 2]);
  }
  const order = [...comps.values()].sort((a, b) => b.area - a.area);
  const grid = new PointGrid(0.024);
  const shell = new Uint8Array(m.count);
  const p = m.positions;
  for (const comp of order) {
    if (comp.area < 0.0015) continue;
    let covered = 0;
    for (const v of comp.verts) {
      let hit = false;
      grid.near(p[3 * v], p[3 * v + 1], p[3 * v + 2], 1, (o) => {
        if (!hit && compatible(m.bone[v], m.bone[o]) && dist(p, v, p, o) < 0.022) hit = true;
      });
      if (hit) covered++;
    }
    if (covered > 0.65 * comp.verts.length) continue;
    for (const v of comp.verts) { shell[v] = 1; grid.add(v, p[3 * v], p[3 * v + 1], p[3 * v + 2]); }
  }
  return shell;
}

// ---------------------------------------------------------------- capsules

interface BoneCapsule { from: string; to?: string; length?: number; carriers: string[] }

const CAPSULE_LAYOUT: BoneCapsule[] = [
  { from: 'left_upper_leg', to: 'right_upper_leg', carriers: ['hips'] },
  { from: 'spine', to: 'chest', carriers: ['spine'] },
  { from: 'chest', to: 'neck', carriers: ['chest'] },
  { from: 'neck', to: 'head', carriers: ['neck'] },
  { from: 'head', length: 0.16, carriers: ['head'] },
  ...(['left', 'right'] as const).flatMap((s): BoneCapsule[] => [
    { from: `${s}_upper_arm`, to: `${s}_lower_arm`, carriers: [`${s}_upper_arm`] },
    { from: `${s}_lower_arm`, to: `${s}_hand`, carriers: [`${s}_lower_arm`] },
    { from: `${s}_hand`, length: 0.09, carriers: [`${s}_hand`] },
    { from: `${s}_upper_leg`, to: `${s}_lower_leg`, carriers: [`${s}_upper_leg`] },
    { from: `${s}_lower_leg`, to: `${s}_foot`, carriers: [`${s}_lower_leg`] },
    { from: `${s}_foot`, to: `${s}_toes`, carriers: [`${s}_foot`] },
  ]),
];

export interface CapsuleShape {
  /** Bone whose skin matrix moves the capsule. */
  bone: number;
  a: [number, number, number];
  b: [number, number, number];
  ra: number;
  rb: number;
}

const headOf = (bind: Float32Array, name: string): [number, number, number] => {
  const o = boneIndex(name) * 16;
  return [bind[o + 12], bind[o + 13], bind[o + 14]];
};

/** Bind-frame end points of a capsule spec. */
export function capsuleShape(bind: Float32Array, spec: CapsuleSpec): CapsuleShape {
  const a = headOf(bind, spec.from);
  let b: [number, number, number];
  if (spec.to) b = headOf(bind, spec.to);
  else {
    // Along the chain: the head points up, hands and feet continue the limb.
    const l = spec.length ?? 0.1;
    const side = spec.from.startsWith('right_') ? -1 : 1;
    b = spec.from === 'head' ? [a[0], a[1] + l, a[2]] : spec.from.endsWith('hand') ? [a[0] + side * l, a[1], a[2]] : [a[0], a[1], a[2] + l];
  }
  const bone = spec.from === 'left_upper_leg' && spec.to === 'right_upper_leg' ? boneIndex('hips') : boneIndex(spec.from);
  return { bone, a, b, ra: spec.ra, rb: spec.rb };
}

/**
 * Fit collision capsules to a loaded build: end radii are a low percentile of
 * how far the vertices each bone carries stand from its segment, so cloth meets the surface rather than the air.
 */
export function fitCapsuleSpecs(source: CharacterSource, percentile = 12, inset = 0.004): CapsuleSpec[] {
  const byBone: number[][] = Array.from({ length: BONE_COUNT }, () => []);
  for (const part of [...source.parts, ...source.rigid]) {
    for (let v = 0; v < part.positions.length / 3; v++) {
      byBone[dominantBone(part.joints, part.weights, v)].push(part.positions[3 * v], part.positions[3 * v + 1], part.positions[3 * v + 2]);
    }
  }
  return CAPSULE_LAYOUT.map((layout) => {
    const spec: CapsuleSpec = layout.to ? { from: layout.from, to: layout.to, ra: 0, rb: 0 } : { from: layout.from, length: layout.length, ra: 0, rb: 0 };
    const fallback = BODY_CAPSULES.find((c) => c.from === layout.from && c.to === layout.to)!;
    const shape = capsuleShape(source.bindWorld, spec);
    const bones = layout.carriers.map(boneIndex);
    if (layout.to && layout.to !== 'right_upper_leg') bones.push(boneIndex(layout.to));
    const t: number[] = [], d: number[] = [];
    const [ax, ay, az] = shape.a, abx = shape.b[0] - ax, aby = shape.b[1] - ay, abz = shape.b[2] - az;
    const l2 = Math.max(1e-9, abx * abx + aby * aby + abz * abz);
    for (const b of bones) {
      const q = byBone[b];
      for (let i = 0; i < q.length; i += 3) {
        const u = ((q[i] - ax) * abx + (q[i + 1] - ay) * aby + (q[i + 2] - az) * abz) / l2;
        const c = Math.min(1, Math.max(0, u));
        t.push(u);
        d.push(Math.hypot(q[i] - ax - abx * c, q[i + 1] - ay - aby * c, q[i + 2] - az - abz * c));
      }
    }
    const radius = (lo: number, hi: number): number | null => {
      const near: number[] = [];
      for (let i = 0; i < t.length; i++) if (t[i] >= lo && t[i] <= hi) near.push(d[i]);
      if (near.length <= 8) return null;
      near.sort((x, y) => x - y);
      return Math.max(near[Math.floor((near.length - 1) * percentile / 100)] - inset, 0.01);
    };
    let ra = radius(0.05, 0.3), rb = radius(0.7, 0.95);
    ra = ra ?? rb ?? fallback.ra;
    rb = rb ?? ra;
    // Sparse clothing can stand far off the bone; never exceed a plausible body.
    spec.ra = Math.min(ra, fallback.ra * 1.5);
    spec.rb = Math.min(rb, fallback.rb * 1.5);
    return spec;
  });
}

// ---------------------------------------------------------------- cage mesh

interface CageMesh {
  positions: Float32Array;
  normals: Float32Array;
  joints: Uint32Array;
  weights: Float32Array;
  bone: Uint32Array;
  triangles: number[];
  links: number[];
  count: number;
}

function sampleCage(m: Welded, spacing: number): CageMesh {
  const shell = shellVertices(m);
  const p = m.positions, n = m.normals;
  const adjacency: number[][] = Array.from({ length: m.count }, () => []);
  for (let t = 0; t < m.triangles.length; t += 3) {
    for (let e = 0; e < 3; e++) {
      const a = m.triangles[t + e], b = m.triangles[t + (e + 1) % 3];
      if (shell[a] && shell[b]) { adjacency[a].push(b); adjacency[b].push(a); }
    }
  }
  const adjStart = new Uint32Array(m.count + 1);
  for (let v = 0; v < m.count; v++) adjStart[v + 1] = adjStart[v] + adjacency[v].length;
  const adj = new Uint32Array(adjStart[m.count]);
  for (let v = 0; v < m.count; v++) adj.set(adjacency[v], adjStart[v]);

  // Poisson disk samples of the shell surface, deterministic in vertex order.
  const grid = new PointGrid(spacing);
  const seeds: number[] = [];
  const facing = (a: number, b: number) => n[3 * a] * n[3 * b] + n[3 * a + 1] * n[3 * b + 1] + n[3 * a + 2] * n[3 * b + 2];
  const trySeed = (v: number) => {
    let free = true;
    grid.near(p[3 * v], p[3 * v + 1], p[3 * v + 2], 1, (s) => {
      if (free && dist(p, v, p, s) < spacing && compatible(m.bone[v], m.bone[s]) && facing(v, s) > -0.2) free = false;
    });
    if (free) { seeds.push(v); grid.add(v, p[3 * v], p[3 * v + 1], p[3 * v + 2]); }
  };
  // Boundary vertices first, so hems and cuffs keep their outline.
  const edgeUse = new Map<number, number>();
  for (let t = 0; t < m.triangles.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = m.triangles[t + e], b = m.triangles[t + (e + 1) % 3];
    const key = Math.min(a, b) * m.count + Math.max(a, b);
    edgeUse.set(key, (edgeUse.get(key) ?? 0) + 1);
  }
  const boundary = new Uint8Array(m.count);
  for (const [key, use] of edgeUse) if (use === 1) { boundary[Math.floor(key / m.count)] = 1; boundary[key % m.count] = 1; }
  for (let v = 0; v < m.count; v++) if (shell[v] && boundary[v]) trySeed(v);
  for (let v = 0; v < m.count; v++) if (shell[v]) trySeed(v);

  const { from } = geodesic(m.count, adjStart, adj, p, seeds);
  const id = new Map<number, number>(seeds.map((s, i) => [s, i]));
  const label = new Int32Array(m.count).fill(-1);
  for (let v = 0; v < m.count; v++) if (shell[v] && from[v] !== 0xffffffff) label[v] = id.get(from[v])!;

  const count = seeds.length;
  const out: CageMesh = {
    count,
    positions: new Float32Array(3 * count), normals: new Float32Array(3 * count),
    joints: new Uint32Array(4 * count), weights: new Float32Array(4 * count),
    bone: new Uint32Array(count), triangles: [], links: [],
  };
  seeds.forEach((s, i) => {
    out.positions.set(p.subarray(3 * s, 3 * s + 3), 3 * i);
    out.joints.set(m.joints.subarray(4 * s, 4 * s + 4), 4 * i);
    out.weights.set(m.weights.subarray(4 * s, 4 * s + 4), 4 * i);
    out.bone[i] = m.bone[s];
  });
  for (let v = 0; v < m.count; v++) if (label[v] >= 0) for (let k = 0; k < 3; k++) out.normals[3 * label[v] + k] += n[3 * v + k];
  for (let i = 0; i < count; i++) {
    const l = Math.hypot(out.normals[3 * i], out.normals[3 * i + 1], out.normals[3 * i + 2]) || 1;
    for (let k = 0; k < 3; k++) out.normals[3 * i + k] /= l;
  }

  // Dual triangles of the geodesic cells, and every cell adjacency as a link.
  const triSeen = new Set<string>(), linkSeen = new Set<number>(), triEdge = new Set<number>();
  const key = (a: number, b: number) => Math.min(a, b) * count + Math.max(a, b);
  for (let t = 0; t < m.triangles.length; t += 3) {
    const a = label[m.triangles[t]], b = label[m.triangles[t + 1]], c = label[m.triangles[t + 2]];
    if (a < 0 || b < 0 || c < 0) continue;
    if (a !== b && b !== c && c !== a) {
      const k = [a, b, c].sort((x, y) => x - y).join(',');
      if (!triSeen.has(k)) {
        triSeen.add(k);
        out.triangles.push(a, b, c);
        for (const [x, y] of [[a, b], [b, c], [c, a]]) triEdge.add(key(x, y));
      }
    }
    for (const [x, y] of [[a, b], [b, c], [c, a]]) if (x !== y) linkSeen.add(key(x, y));
  }
  // Stitch neighbouring samples of separate shells (abutting panels) together.
  const near = new PointGrid(spacing * 1.8);
  for (let i = 0; i < count; i++) near.add(i, out.positions[3 * i], out.positions[3 * i + 1], out.positions[3 * i + 2]);
  const comp = new Int32Array(count).map((_, i) => i);
  const root = (i: number): number => { while (comp[i] !== i) { comp[i] = comp[comp[i]]; i = comp[i]; } return i; };
  for (const k of linkSeen) comp[root(Math.floor(k / count))] = root(k % count);
  const shellOf = Array.from({ length: count }, (_, i) => root(i));
  for (let i = 0; i < count; i++) {
    near.near(out.positions[3 * i], out.positions[3 * i + 1], out.positions[3 * i + 2], 1, (j) => {
      if (j <= i || shellOf[i] === shellOf[j]) return;
      if (dist(out.positions, i, out.positions, j) < spacing * 1.7 && compatible(out.bone[i], out.bone[j])) linkSeen.add(key(i, j));
    });
  }
  for (const k of linkSeen) if (!triEdge.has(k)) out.links.push(Math.floor(k / count), k % count);
  return out;
}

/** Principal direction of a symmetric 3x3 covariance (power iteration). */
function principal(c: number[], seed: [number, number, number]): [number, number, number] {
  let [x, y, z] = seed;
  for (let i = 0; i < 24; i++) {
    const a = c[0] * x + c[1] * y + c[2] * z, b = c[1] * x + c[3] * y + c[4] * z, d = c[2] * x + c[4] * y + c[5] * z;
    const l = Math.hypot(a, b, d) || 1;
    x = a / l; y = b / l; z = d / l;
  }
  return [x, y, z];
}

/**
 * Cage of a free hanging part: each connected piece (buckles and stitching
 * included) becomes a ladder, two points across the width at regular stations
 * along its long axis. A regular ladder has no folds of its own, so the strap
 * it carries stays smooth, which samples scattered over both faces of a thin
 * ribbon do not.
 */
function ribbonCage(m: Welded, spacing: number): CageMesh {
  const p = m.positions;
  const parent = new Int32Array(m.count).map((_, i) => i);
  const root = (i: number): number => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const join = (a: number, b: number) => { parent[root(a)] = root(b); };
  for (let t = 0; t < m.triangles.length; t += 3) { join(m.triangles[t], m.triangles[t + 1]); join(m.triangles[t + 1], m.triangles[t + 2]); }
  const grid = new PointGrid(0.012);
  for (let v = 0; v < m.count; v++) {
    grid.near(p[3 * v], p[3 * v + 1], p[3 * v + 2], 1, (o) => { if (dist(p, v, p, o) < 0.012) join(v, o); });
    grid.add(v, p[3 * v], p[3 * v + 1], p[3 * v + 2]);
  }
  const pieces = new Map<number, number[]>();
  for (let v = 0; v < m.count; v++) {
    const r = root(v);
    let piece = pieces.get(r);
    if (!piece) pieces.set(r, piece = []);
    piece.push(v);
  }
  const positions: number[] = [], normals: number[] = [], joints: number[] = [], weights: number[] = [];
  const triangles: number[] = [], links: number[] = [];
  for (const piece of pieces.values()) {
    const centre = [0, 0, 0];
    for (const v of piece) for (let k = 0; k < 3; k++) centre[k] += p[3 * v + k] / piece.length;
    const c = [0, 0, 0, 0, 0, 0];
    for (const v of piece) {
      const x = p[3 * v] - centre[0], y = p[3 * v + 1] - centre[1], z = p[3 * v + 2] - centre[2];
      c[0] += x * x; c[1] += x * y; c[2] += x * z; c[3] += y * y; c[4] += y * z; c[5] += z * z;
    }
    const long = principal(c, [0.01, 1, 0.01]);
    if (long[1] < 0) for (let k = 0; k < 3; k++) long[k] = -long[k];
    const along = (v: number) => (p[3 * v] - centre[0]) * long[0] + (p[3 * v + 1] - centre[1]) * long[1] + (p[3 * v + 2] - centre[2]) * long[2];
    let low = Infinity, high = -Infinity;
    for (const v of piece) { low = Math.min(low, along(v)); high = Math.max(high, along(v)); }
    if (high - low < 2 * spacing) continue; // a lone trinket stays with its skinning
    // Width: the main direction left after removing the long one.
    const lambda = long[0] * (c[0] * long[0] + c[1] * long[1] + c[2] * long[2]) + long[1] * (c[1] * long[0] + c[3] * long[1] + c[4] * long[2]) + long[2] * (c[2] * long[0] + c[4] * long[1] + c[5] * long[2]);
    const rest = [c[0] - lambda * long[0] * long[0], c[1] - lambda * long[0] * long[1], c[2] - lambda * long[0] * long[2],
      c[3] - lambda * long[1] * long[1], c[4] - lambda * long[1] * long[2], c[5] - lambda * long[2] * long[2]];
    const across = principal(rest, [1, 0.01, 0.01]);
    // The face that looks away from the body's vertical axis is the front.
    let normal: [number, number, number] = [
      across[1] * long[2] - across[2] * long[1], across[2] * long[0] - across[0] * long[2], across[0] * long[1] - across[1] * long[0]];
    if (normal[0] * centre[0] + normal[2] * centre[2] < 0) {
      for (let k = 0; k < 3; k++) across[k] = -across[k];
      normal = [-normal[0], -normal[1], -normal[2]];
    }
    const stations = Math.round((high - low) / spacing) + 1, step = (high - low) / (stations - 1);
    const first = positions.length / 3;
    let previous: { centre: number[]; half: number } | null = null;
    for (let s = 0; s < stations; s++) {
      const at = low + s * step;
      const near = piece.filter((v) => Math.abs(along(v) - at) <= step * 0.6);
      const mid = [0, 0, 0];
      let half: number = previous?.half ?? 0.01;
      if (near.length >= 3) {
        let left = Infinity, right = -Infinity, depth = 0;
        const side = (v: number) => (p[3 * v] - centre[0]) * across[0] + (p[3 * v + 1] - centre[1]) * across[1] + (p[3 * v + 2] - centre[2]) * across[2];
        for (const v of near) {
          left = Math.min(left, side(v)); right = Math.max(right, side(v));
          depth += ((p[3 * v] - centre[0]) * normal[0] + (p[3 * v + 1] - centre[1]) * normal[1] + (p[3 * v + 2] - centre[2]) * normal[2]) / near.length;
        }
        for (let k = 0; k < 3; k++) mid[k] = centre[k] + long[k] * at + across[k] * (left + right) / 2 + normal[k] * depth;
        half = Math.max(0.008, (right - left) / 2);
      } else {
        for (let k = 0; k < 3; k++) mid[k] = previous ? previous.centre[k] + long[k] * step : centre[k] + long[k] * at;
      }
      previous = { centre: mid, half };
      for (const sign of [-1, 1]) {
        const q = [0, 1, 2].map((k) => mid[k] + sign * half * across[k]);
        let best = piece[0], nearest = Infinity;
        for (const v of near.length ? near : piece) {
          const d = Math.hypot(p[3 * v] - q[0], p[3 * v + 1] - q[1], p[3 * v + 2] - q[2]);
          if (d < nearest) { nearest = d; best = v; }
        }
        positions.push(...q);
        normals.push(...normal);
        joints.push(...m.joints.subarray(4 * best, 4 * best + 4));
        weights.push(...m.weights.subarray(4 * best, 4 * best + 4));
      }
    }
    for (let s = 0; s + 1 < stations; s++) {
      const a = first + 2 * s, b = a + 1, d = a + 2, e = a + 3;
      triangles.push(a, b, d, b, e, d);
      links.push(a, e);
    }
  }
  const count = positions.length / 3;
  const j = Uint32Array.from(joints), w = Float32Array.from(weights);
  return {
    count, positions: Float32Array.from(positions), normals: Float32Array.from(normals), joints: j, weights: w,
    // Which limb a hanging part is skinned to says nothing about what it may touch.
    bone: new Uint32Array(count).fill(boneIndex('hips')), triangles, links,
  };
}

// ---------------------------------------------------------------- attributes

function muscleProfile(bind: Float32Array, bone: number, p: ArrayLike<number>, n: ArrayLike<number>): number {
  const name = BONES[bone];
  const region = classify(bind, bone, p).region;
  const along = (from: string, to: string) => {
    const a = headOf(bind, from), b = headOf(bind, to);
    return segmentParam(a[0], a[1], a[2], b[0], b[1], b[2], p[0], p[1], p[2]);
  };
  const bell = (t: number, centre: number, width: number) => Math.exp(-(((t - centre) / width) ** 2));
  const front = smoothstep(-0.6, 0.8, n[2]), back = smoothstep(-0.6, 0.8, -n[2]);
  const side = name.startsWith('right_') ? 'right_' : 'left_';
  switch (region) {
    case 'upper_arm': {
      if (name.endsWith('shoulder')) return 0.45;
      const t = along(`${side}upper_arm`, `${side}lower_arm`);
      // Shoulder cap, then a swell front and back of the upper arm.
      return Math.min(1, 0.7 * bell(t, 0.08, 0.2) + bell(t, 0.55, 0.24) * (0.45 + 0.55 * Math.max(front, 0.8 * back)));
    }
    case 'forearm': return bell(along(`${side}lower_arm`, `${side}hand`), 0.26, 0.24);
    case 'thigh': return bell(along(`${side}upper_leg`, `${side}lower_leg`), 0.45, 0.3) * (0.45 + 0.55 * front);
    case 'calf': return bell(along(`${side}lower_leg`, `${side}foot`), 0.27, 0.2) * (0.25 + 0.75 * back);
    case 'glutes': return 0.8 * back;
    case 'belly': return 0.7 * front * bell(p[1], (headOf(bind, 'spine')[1] + headOf(bind, 'chest')[1]) / 2, 0.11);
    case 'back': return 0.7 * back;
    case 'chest': return 0.35 * front;
    default: return 0;
  }
}

/** Furthest a hanging part swings from its skinned shape, metres, at fabric 1. */
const SWAY_REACH = 0.13;

function attributes(source: CharacterSource, slot: string, style: SlotStyle, mesh: CageMesh, capsules: CapsuleShape[], rigid: PointGrid, rigidPoints: Float32Array) {
  const n = mesh.count, p = mesh.positions;
  const bind = source.bindWorld;
  // Distance outside the inner body: nearest capsule of a compatible bone,
  // against the larger of the fitted and the default body radius.
  const clearance = new Float32Array(n);
  for (let v = 0; v < n; v++) {
    let best = Infinity;
    for (const c of capsules) {
      if (!compatible(mesh.bone[v], c.bone)) continue;
      const t = segmentParam(c.a[0], c.a[1], c.a[2], c.b[0], c.b[1], c.b[2], p[3 * v], p[3 * v + 1], p[3 * v + 2]);
      const d = Math.hypot(p[3 * v] - c.a[0] - (c.b[0] - c.a[0]) * t, p[3 * v + 1] - c.a[1] - (c.b[1] - c.a[1]) * t, p[3 * v + 2] - c.a[2] - (c.b[2] - c.a[2]) * t)
        - (c.ra + (c.rb - c.ra) * t);
      best = Math.min(best, d);
    }
    clearance[v] = Number.isFinite(best) ? Math.max(0, best) : 0;
  }
  const rigidDistance = new Float32Array(n).fill(1);
  for (let v = 0; v < n; v++) {
    rigid.near(p[3 * v], p[3 * v + 1], p[3 * v + 2], 2, (o) => {
      rigidDistance[v] = Math.min(rigidDistance[v], dist(p, v, rigidPoints, o));
    });
  }

  // Attachments: where the cloth is held by the body or an accessory.
  const adjacency: Set<number>[] = Array.from({ length: n }, () => new Set());
  const link = (a: number, b: number) => { adjacency[a].add(b); adjacency[b].add(a); };
  for (let t = 0; t < mesh.triangles.length; t += 3) for (let e = 0; e < 3; e++) link(mesh.triangles[t + e], mesh.triangles[t + (e + 1) % 3]);
  for (let i = 0; i < mesh.links.length; i += 2) link(mesh.links[i], mesh.links[i + 1]);
  const adjStart = new Uint32Array(n + 1);
  for (let v = 0; v < n; v++) adjStart[v + 1] = adjStart[v] + adjacency[v].size;
  const adj = new Uint32Array(adjStart[n]);
  for (let v = 0; v < n; v++) adj.set([...adjacency[v]].sort((a, b) => a - b), adjStart[v]);

  const comp = new Int32Array(n).map((_, i) => i);
  const root = (i: number): number => { while (comp[i] !== i) { comp[i] = comp[comp[i]]; i = comp[i]; } return i; };
  for (let v = 0; v < n; v++) for (const w of adjacency[v]) comp[root(v)] = root(w);
  const top = new Map<number, number>();
  for (let v = 0; v < n; v++) top.set(root(v), Math.max(top.get(root(v)) ?? -Infinity, p[3 * v + 1]));

  // How far out each arm of this garment reaches (the bind pose is a T).
  const cuff = { left_: 0, right_: 0 };
  for (let v = 0; v < n; v++) {
    const arm = /^(left_|right_)(upper_arm|lower_arm|hand)/.exec(BONES[mesh.bone[v]]);
    if (arm) cuff[arm[1] as keyof typeof cuff] = Math.max(cuff[arm[1] as keyof typeof cuff], Math.abs(p[3 * v]));
  }

  const neck = headOf(bind, 'neck');
  const pinned = new Uint8Array(n);
  for (let v = 0; v < n; v++) {
    const bone = BONES[mesh.bone[v]];
    const y = p[3 * v + 1];
    if (style.loose) {
      if (y > top.get(root(v))! - 0.05 || rigidDistance[v] < 0.02 && y > top.get(root(v))! - 0.14) pinned[v] = 1;
      continue;
    }
    if (rigidDistance[v] < 0.016) pinned[v] = 1;
    // Resting on top of the shoulders and round the base of the neck.
    if (/chest|shoulder|neck/.test(bone) && mesh.normals[3 * v + 1] > 0.6) pinned[v] = 1;
    if (Math.hypot(p[3 * v] - neck[0], p[3 * v + 2] - neck[2]) < 0.09 && y > neck[1] - 0.04 && y < neck[1] + 0.02) pinned[v] = 1;
    // The waist of trousers is held by the belt line.
    if (slot === 'trousers' && y > top.get(root(v))! - 0.05) pinned[v] = 1;
    // Sleeve seams at the shoulder.
    const side = bone.startsWith('right_') ? 'right_' : 'left_';
    if (slot === 'sleeves' && /arm|shoulder/.test(bone)) {
      if (Math.abs(p[3 * v]) < Math.abs(headOf(bind, `${side}upper_arm`)[0]) + 0.02) pinned[v] = 1;
    }
    // A cuff is gathered tight on the arm, wherever the sleeve ends: left free,
    // the arm shows through it.
    if ((slot === 'sleeves' || slot === 'jacket') && /arm|hand/.test(bone) && Math.abs(p[3 * v]) > cuff[side as keyof typeof cuff] - 0.05) pinned[v] = 1;
    // Ankle cuffs.
    if (/lower_leg|foot/.test(bone) && y < headOf(bind, `${side}foot`)[1] + 0.07) pinned[v] = 1;
  }
  let sources: number[] = [];
  for (let v = 0; v < n; v++) if (pinned[v]) sources.push(v);
  // A component with no support at all hangs from its highest vertices.
  const held = new Set(sources.map(root));
  for (let v = 0; v < n; v++) if (!held.has(root(v)) && p[3 * v + 1] > top.get(root(v))! - 0.02) { pinned[v] = 1; sources.push(v); }
  const geo = geodesic(n, adjStart, adj, p, sources).dist;

  const maxDistance = new Float32Array(n), backstop = new Float32Array(n), shape = new Float32Array(n), gravity = new Float32Array(n);
  const firm = new Float32Array(n), muscle = new Float32Array(n);
  for (let v = 0; v < n; v++) {
    firm[v] = 1 - smoothstep(0.015, 0.085, rigidDistance[v]);
    const q = p.subarray(3 * v, 3 * v + 3);
    muscle[v] = muscleProfile(bind, mesh.bone[v], q, mesh.normals.subarray(3 * v, 3 * v + 3)) * (1 - firm[v]);
    if (style.loose) {
      // A hanging part keeps to its skinned shape and swings about it. The room
      // grows down the strap but stays bounded, and it may hardly sink toward
      // the body, so it cannot get behind the legs it hangs in front of.
      maxDistance[v] = pinned[v] ? 0 : Math.min(SWAY_REACH, 0.015 + 0.4 * (Number.isFinite(geo[v]) ? geo[v] : SWAY_REACH));
      backstop[v] = 0.008;
      shape[v] = 1.6;
      gravity[v] = 0.15;
      continue;
    }
    const loose = smoothstep(0.006, 0.03, clearance[v]);
    const reach = Number.isFinite(geo[v]) ? Math.max(0, geo[v] - 0.015) : style.cap / Math.max(1e-6, style.slope);
    const tight = style.tight + (1 - style.tight) * loose;
    let md = pinned[v] ? 0 : Math.min(style.cap, style.slope * reach) * tight;
    if (md < 0.0015) md = 0;
    maxDistance[v] = md;
    backstop[v] = Math.min(0.006, 0.001 + 0.6 * clearance[v], 0.001 + 0.15 * md);
    shape[v] = 3.6 - 2.2 * smoothstep(0.004, 0.04, md);
    gravity[v] = 0;
  }
  return { clearance, maxDistance, backstop, shape, gravity, firm, muscle };
}

// ---------------------------------------------------------------- binding

/** Barycentric coordinates of the point on triangle abc closest to p. */
function closestOnTriangle(P: Float32Array, a: number, b: number, c: number, px: number, py: number, pz: number, out: number[]): number {
  const ax = P[3 * a], ay = P[3 * a + 1], az = P[3 * a + 2];
  const abx = P[3 * b] - ax, aby = P[3 * b + 1] - ay, abz = P[3 * b + 2] - az;
  const acx = P[3 * c] - ax, acy = P[3 * c + 1] - ay, acz = P[3 * c + 2] - az;
  const apx = px - ax, apy = py - ay, apz = pz - az;
  const d1 = abx * apx + aby * apy + abz * apz, d2 = acx * apx + acy * apy + acz * apz;
  let v = 0, w = 0;
  const bpx = apx - abx, bpy = apy - aby, bpz = apz - abz;
  const d3 = abx * bpx + aby * bpy + abz * bpz, d4 = acx * bpx + acy * bpy + acz * bpz;
  const cpx = apx - acx, cpy = apy - acy, cpz = apz - acz;
  const d5 = abx * cpx + aby * cpy + abz * cpz, d6 = acx * cpx + acy * cpy + acz * cpz;
  const va = d3 * d6 - d5 * d4, vb = d5 * d2 - d1 * d6, vc = d1 * d4 - d3 * d2;
  if (d1 <= 0 && d2 <= 0) { v = 0; w = 0; }
  else if (d3 >= 0 && d4 <= d3) { v = 1; w = 0; }
  else if (d6 >= 0 && d5 <= d6) { v = 0; w = 1; }
  else if (vc <= 0 && d1 >= 0 && d3 <= 0) { v = d1 / (d1 - d3); }
  else if (vb <= 0 && d2 >= 0 && d6 <= 0) { w = d2 / (d2 - d6); }
  else if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) { w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); v = 1 - w; }
  else { const den = 1 / (va + vb + vc); v = vb * den; w = vc * den; }
  out[0] = 1 - v - w; out[1] = v; out[2] = w;
  return Math.hypot(px - ax - abx * v - acx * w, py - ay - aby * v - acy * w, pz - az - abz * v - acz * w);
}

interface Target {
  positions: Float32Array;
  normals: Float32Array;
  bone: Uint32Array;
  triangles: number[];
  offset: number;
  grid: PointGrid;
  points: PointGrid;
}

function makeTarget(mesh: CageMesh, offset: number): Target {
  const grid = new PointGrid(0.04), points = new PointGrid(0.04);
  const p = mesh.positions;
  for (let t = 0; t < mesh.triangles.length; t += 3) {
    const ids = [mesh.triangles[t], mesh.triangles[t + 1], mesh.triangles[t + 2]];
    grid.addBox(t, [0, 1, 2].map((k) => Math.min(...ids.map((i) => p[3 * i + k]))), [0, 1, 2].map((k) => Math.max(...ids.map((i) => p[3 * i + k]))));
  }
  for (let i = 0; i < mesh.count; i++) points.add(i, p[3 * i], p[3 * i + 1], p[3 * i + 2]);
  return { positions: p, normals: mesh.normals, bone: mesh.bone, triangles: mesh.triangles, offset, grid, points };
}

/** Bind each point to the nearest compatible cage triangle. */
function bindPoints(positions: Float32Array, joints: Uint32Array, skin: Float32Array, target: Target, anyBone: boolean): PartBinding {
  const n = positions.length / 3;
  const ids = new Uint32Array(4 * n), weights = new Float32Array(4 * n);
  const P = target.positions, T = target.triangles;
  const bary = [0, 0, 0], best = [0, 0, 0];
  for (let v = 0; v < n; v++) {
    const bone = dominantBone(joints, skin, v);
    const x = positions[3 * v], y = positions[3 * v + 1], z = positions[3 * v + 2];
    let score = Infinity, distance = Infinity, hit = -1;
    target.grid.near(x, y, z, 1, (t) => {
      const a = T[t], b = T[t + 1], c = T[t + 2];
      if (!anyBone && (!compatible(bone, target.bone[a]) || !compatible(bone, target.bone[b]) || !compatible(bone, target.bone[c]))) return;
      const d = closestOnTriangle(P, a, b, c, x, y, z, bary);
      if (d < score) { score = d; distance = d; hit = t; best[0] = bary[0]; best[1] = bary[1]; best[2] = bary[2]; }
    });
    if (hit >= 0) {
      for (let k = 0; k < 3; k++) { ids[4 * v + k] = target.offset + T[hit + k]; weights[4 * v + k] = best[k]; }
    }
    // Thin ribbons and isolated samples have no triangle near: use the nearest sample.
    let nearest = -1, nd = Infinity;
    target.points.near(x, y, z, 2, (i) => {
      if (!anyBone && !compatible(bone, target.bone[i])) return;
      const d = Math.hypot(x - P[3 * i], y - P[3 * i + 1], z - P[3 * i + 2]);
      if (d < nd) { nd = d; nearest = i; }
    });
    if (nearest >= 0 && (hit < 0 || nd < distance * 0.6)) {
      ids.set([target.offset + nearest, target.offset + nearest, target.offset + nearest], 4 * v);
      weights.set([1, 0, 0], 4 * v);
      distance = nd;
    }
    // Parts far from any cage stay rigid.
    const fade = Number.isFinite(distance) ? 1 - smoothstep(0.06, 0.1, distance) : 0;
    for (let k = 0; k < 3; k++) weights[4 * v + k] *= fade;
  }
  return { ids, weights };
}

/** Copies of one point (seams, flat shading, neighbouring parts) share an index. */
function weldPoints(parts: PartSource[]): { maps: Uint32Array[]; count: number } {
  const seen = new Map<string, number>();
  const maps = parts.map((part) => {
    const map = new Uint32Array(part.positions.length / 3);
    for (let v = 0; v < map.length; v++) {
      const key = `${Math.round(part.positions[3 * v] * 2e4)},${Math.round(part.positions[3 * v + 1] * 2e4)},${Math.round(part.positions[3 * v + 2] * 2e4)}`;
      let s = seen.get(key);
      if (s === undefined) seen.set(key, s = seen.size);
      map[v] = s;
    }
    return map;
  });
  return { maps, count: seen.size };
}

/**
 * Bind the parts of one slot. Each point picks its cage triangle on its own, so
 * two neighbours can follow cage regions that move apart, which tears the mesh:
 * on a fitted garment the weights are then averaged over mesh neighbours. No
 * point takes on a cage vertex of another limb. A free hanging part has a
 * regular cage, binds by distance alone and is left as it is.
 */
function bindSlot(parts: PartSource[], target: Target, cageBone: Uint32Array, hangs: boolean): PartBinding[] {
  const { maps, count } = weldPoints(parts);
  // One bind per point.
  const owner = new Int32Array(count).fill(-1), source = new Uint32Array(count);
  parts.forEach((_, p) => maps[p].forEach((at, v) => { if (owner[at] < 0) { owner[at] = p; source[at] = v; } }));
  const points = new Float32Array(3 * count), bones = new Uint32Array(4 * count), skin = new Float32Array(4 * count);
  for (let at = 0; at < count; at++) {
    const part = parts[owner[at]], v = source[at];
    points.set(part.positions.subarray(3 * v, 3 * v + 3), 3 * at);
    bones.set(part.joints.subarray(4 * v, 4 * v + 4), 4 * at);
    skin.set(part.weights.subarray(4 * v, 4 * v + 4), 4 * at);
  }
  const bound = bindPoints(points, bones, skin, target, hangs);
  if (!hangs) smoothBinding(parts, maps, bones, skin, bound, cageBone);
  return parts.map((_, p) => {
    const ids = new Uint32Array(4 * maps[p].length), weights = new Float32Array(4 * maps[p].length);
    maps[p].forEach((at, v) => { for (let k = 0; k < 4; k++) { ids[4 * v + k] = bound.ids[4 * at + k]; weights[4 * v + k] = bound.weights[4 * at + k]; } });
    return { ids, weights };
  });
}

/** Rounds of averaging, and influences kept while doing it. */
const PASSES = 6, KEPT = 8;

function smoothBinding(parts: PartSource[], maps: Uint32Array[], bones: Uint32Array, skin: Float32Array, bound: PartBinding, cageBone: Uint32Array): void {
  const count = bones.length / 4;
  // Mesh neighbours (CSR; an edge shared by two triangles counts twice, which only weights it).
  const start = new Uint32Array(count + 1);
  const each = (visit: (a: number, b: number) => void) => parts.forEach((part, p) => {
    const map = maps[p];
    for (let t = 0; t < part.indices.length; t += 3) {
      for (let e = 0; e < 3; e++) {
        const a = map[part.indices[t + e]], b = map[part.indices[t + (e + 1) % 3]];
        if (a !== b) visit(a, b);
      }
    }
  });
  each((a, b) => { start[a + 1]++; start[b + 1]++; });
  for (let v = 0; v < count; v++) start[v + 1] += start[v];
  const fill = start.slice(0, count), links = new Uint32Array(start[count]);
  each((a, b) => { links[fill[a]++] = b; links[fill[b]++] = a; });

  let ids = new Uint32Array(KEPT * count), weights = new Float32Array(KEPT * count);
  for (let v = 0; v < count; v++) for (let k = 0; k < 4; k++) { ids[KEPT * v + k] = bound.ids[4 * v + k]; weights[KEPT * v + k] = bound.weights[4 * v + k]; }
  let nextIds = new Uint32Array(KEPT * count), nextWeights = new Float32Array(KEPT * count);
  // Scratch for one point's weighted union of cage vertices.
  const sum = new Float64Array(cageBone.length), used = new Uint32Array(cageBone.length);
  let n = 0;
  const bone = new Uint32Array(count);
  for (let v = 0; v < count; v++) bone[v] = dominantBone(bones, skin, v);
  const add = (from: number, scale: number, own: number) => {
    for (let k = KEPT * from; k < KEPT * from + KEPT; k++) {
      const w = weights[k] * scale, id = ids[k];
      if (w <= 0 || !compatible(own, cageBone[id])) continue;
      if (sum[id] === 0) used[n++] = id;
      sum[id] += w;
    }
  };
  for (let pass = 0; pass < PASSES; pass++) {
    nextIds.fill(0);
    nextWeights.fill(0);
    for (let v = 0; v < count; v++) {
      n = 0;
      const degree = start[v + 1] - start[v];
      add(v, degree ? 0.5 : 1, bone[v]);
      for (let k = start[v]; k < start[v + 1]; k++) add(links[k], 0.5 / degree, bone[v]);
      let total = 0;
      for (let i = 0; i < n; i++) total += sum[used[i]];
      // Keep the strongest, at the same total.
      let kept = 0;
      for (let k = 0; k < KEPT && k < n; k++) {
        let best = k;
        for (let i = k + 1; i < n; i++) if (sum[used[i]] > sum[used[best]]) best = i;
        const id = used[best];
        used[best] = used[k];
        used[k] = id;
        nextIds[KEPT * v + k] = id;
        nextWeights[KEPT * v + k] = sum[id];
        kept += sum[id];
      }
      for (let k = 0; k < KEPT && kept > 0; k++) nextWeights[KEPT * v + k] *= total / kept;
      for (let i = 0; i < n; i++) sum[used[i]] = 0;
    }
    [ids, nextIds] = [nextIds, ids];
    [weights, nextWeights] = [nextWeights, weights];
  }
  for (let v = 0; v < count; v++) {
    // Four influences go to the GPU: the strongest four, at the same total.
    let all = 0, four = 0;
    for (let k = 0; k < KEPT; k++) { all += weights[KEPT * v + k]; if (k < 4) four += weights[KEPT * v + k]; }
    for (let k = 0; k < 4; k++) { bound.ids[4 * v + k] = ids[KEPT * v + k]; bound.weights[4 * v + k] = four > 0 ? weights[KEPT * v + k] * all / four : 0; }
  }
}

// ---------------------------------------------------------------- character

/** How far cloth under another garment may leave its fitted shape, metres at fabric 1. */
const COVERED_REACH = 0.003;

export function buildCharacterCage(source: CharacterSource): CharacterCage {
  const capsules = fitCapsuleSpecs(source);
  // Body prior for looseness: the default proportions, or the fit where it is wider.
  const shapes = capsules.map((spec) => {
    const fallback = BODY_CAPSULES.find((c) => c.from === spec.from && c.to === spec.to)!;
    const leg = /upper_leg|lower_leg|arm/.test(spec.from) && spec.to !== 'right_upper_leg';
    // Limbs inside baggy clothing fit wide, so the body prior wins there.
    return capsuleShape(source.bindWorld, leg
      ? { ...spec, ra: fallback.ra, rb: fallback.rb }
      : { ...spec, ra: Math.min(spec.ra, fallback.ra), rb: Math.min(spec.rb, fallback.rb) });
  });

  const rigidPoints: number[] = [];
  for (const part of source.rigid) for (const x of part.positions) rigidPoints.push(x);
  const rigidArray = Float32Array.from(rigidPoints);
  const rigid = new PointGrid(0.03);
  for (let i = 0; i < rigidArray.length / 3; i++) rigid.add(i, rigidArray[3 * i], rigidArray[3 * i + 1], rigidArray[3 * i + 2]);

  const slots = [...new Set(source.parts.map((p) => p.slot))];
  const cages: Cage[] = [], offsets: number[] = [], meshes: CageMesh[] = [];
  let count = 0;
  for (const slot of slots) {
    const style = SLOT_STYLES[slot] ?? DEFAULT_STYLE;
    const welded = weldParts(source.parts.filter((p) => p.slot === slot));
    const mesh = style.loose ? ribbonCage(welded, style.spacing) : sampleCage(welded, style.spacing);
    const a = attributes(source, slot, style, mesh, shapes, rigid, rigidArray);
    const options: GarmentOptions = {
      bendStiffness: style.loose ? 0.05 : 0.2,
      density: 0.25, thickness: style.thickness, friction: 0.3,
    };
    const garment = buildGarment({
      name: `${source.name}/${slot}`, positions: mesh.positions, normals: mesh.normals, indices: mesh.triangles,
      joints: mesh.joints, weights: mesh.weights, maxDistance: a.maxDistance, backstop: a.backstop, links: mesh.links,
    }, options);
    cages.push({ slot, style, garment, clearance: a.clearance, shape: a.shape, gravity: a.gravity, firm: a.firm, muscle: a.muscle });
    meshes.push(mesh);
    offsets.push(count);
    count += mesh.count;
  }

  // Outer layers must not sink into the layer they cover: cap the backstop by
  // the gap, and keep the covered cloth from rising much under it.
  const layerOrder = ['skin', 'base_layer', 'trousers', 'sleeves', 'jacket'];
  cages.forEach((outer, i) => {
    const rank = layerOrder.indexOf(outer.slot);
    if (rank < 2) return;
    cages.forEach((inner, j) => {
      const innerRank = layerOrder.indexOf(inner.slot);
      if (innerRank < 0 || innerRank >= rank) return;
      const grid = new PointGrid(0.03);
      const q = inner.garment.positions;
      for (let v = 0; v < inner.garment.count; v++) grid.add(v, q[3 * v], q[3 * v + 1], q[3 * v + 2]);
      const p = outer.garment.positions, nrm = outer.garment.normals;
      for (let v = 0; v < outer.garment.count; v++) {
        let gap = Infinity;
        grid.near(p[3 * v], p[3 * v + 1], p[3 * v + 2], 1, (o) => {
          if (!compatible(meshes[i].bone[v], meshes[j].bone[o])) return;
          const dx = p[3 * v] - q[3 * o], dy = p[3 * v + 1] - q[3 * o + 1], dz = p[3 * v + 2] - q[3 * o + 2];
          const along = dx * nrm[3 * v] + dy * nrm[3 * v + 1] + dz * nrm[3 * v + 2];
          const across = Math.sqrt(Math.max(0, dx * dx + dy * dy + dz * dz - along * along));
          if (across >= 0.022 || along <= -0.008) return;
          gap = Math.min(gap, along);
          inner.garment.maxDistance[o] = Math.min(inner.garment.maxDistance[o], COVERED_REACH);
        });
        // Skinning closes the bind gap in some poses, so only a wide one leaves room to sink.
        if (Number.isFinite(gap)) outer.garment.backstop[v] = Math.min(outer.garment.backstop[v], Math.max(0, gap - 0.012));
      }
    });
  });

  const cageBone = new Uint32Array(count);
  meshes.forEach((m, i) => cageBone.set(m.bone, offsets[i]));
  const bindings: PartBinding[] = new Array(source.parts.length);
  slots.forEach((slot, i) => {
    const own = source.parts.flatMap((part, p) => (part.slot === slot ? [p] : []));
    const bound = bindSlot(own.map((p) => source.parts[p]), makeTarget(meshes[i], offsets[i]), cageBone, cages[i].style.loose);
    own.forEach((p, k) => { bindings[p] = bound[k]; });
  });
  return { name: source.name, cages, offsets, count, bindings, capsules };
}

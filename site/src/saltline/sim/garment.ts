// Turns a sampled cage (already welded, bind frame) into solver data: stretch
// edges, bend pairs, lumped masses and the normal gather lists.

import { BONE_COUNT } from './skeleton.ts';
import { Heap } from './math.ts';

export interface GarmentSource {
  name: string;
  /** Cage vertex positions and normals in the bind frame, metres. */
  positions: Float32Array;
  normals: Float32Array;
  /** Cage triangles. */
  indices: ArrayLike<number>;
  /** Extra stretch links (vertex pairs) not covered by a triangle edge. */
  links: readonly number[] | Uint32Array;
  /** Four canonical bone indices and weights per vertex. */
  joints: Uint32Array;
  weights: Float32Array;
  /** Metres the vertex may travel from its skinned position; 0 pins it. */
  maxDistance: Float32Array;
  /** Metres the vertex may sink below its skinned position along the normal; negative disables. */
  backstop: Float32Array;
}

export interface GarmentOptions {
  /** How strongly a bend pair is held at its length, 0..1 per relaxation pass. */
  bendStiffness: number;
  /** Fabric weight, kg per square metre. */
  density: number;
  /** Collision thickness in metres. */
  thickness: number;
  friction: number;
}

export interface Garment {
  name: string;
  options: GarmentOptions;
  count: number;
  positions: Float32Array;
  normals: Float32Array;
  joints: Uint32Array;
  weights: Float32Array;
  maxDistance: Float32Array;
  backstop: Float32Array;
  invMass: Float32Array;
  triangles: Uint32Array;
  /** Stretch edges, two vertex ids each. */
  edges: Uint32Array;
  /** Vertex pairs across each interior edge, two ids each. */
  bends: Uint32Array;
  /** Per vertex: start/count into `normalPairs`. */
  normalStart: Uint32Array;
  normalPairs: Uint32Array;
}

const NONE = 0xffffffff;

/** Multi-source Dijkstra over mesh edges. Returns distance and the source that reached each vertex. */
export function geodesic(count: number, adjStart: Uint32Array, adj: Uint32Array, pos: Float32Array, sources: number[]): { dist: Float32Array; from: Uint32Array } {
  const dist = new Float32Array(count).fill(Infinity);
  const from = new Uint32Array(count).fill(NONE);
  const heap = new Heap();
  for (const s of sources) { dist[s] = 0; from[s] = s; heap.push(0, s); }
  while (heap.size) {
    const [d, v] = heap.pop();
    if (d > dist[v]) continue;
    for (let k = adjStart[v]; k < adjStart[v + 1]; k++) {
      const w = adj[k];
      const nd = d + Math.hypot(pos[3 * w] - pos[3 * v], pos[3 * w + 1] - pos[3 * v + 1], pos[3 * w + 2] - pos[3 * v + 2]);
      if (nd < dist[w]) { dist[w] = nd; from[w] = from[v]; heap.push(nd, w); }
    }
  }
  return { dist, from };
}

export function buildGarment(src: GarmentSource, options: GarmentOptions): Garment {
  const { positions: pos, normals, joints, weights, maxDistance, backstop } = src;
  const n = pos.length / 3;
  for (let i = 0; i < joints.length; i++) if (joints[i] >= BONE_COUNT) throw new Error(`${src.name}: joint ${joints[i]} is not a canonical bone`);
  const triangles = Uint32Array.from(src.indices);

  // Edge table: key -> [a, b, opposite0, opposite1]. Links have no opposites.
  const edgeMap = new Map<number, number[]>();
  const edge = (a: number, b: number) => {
    const lo = Math.min(a, b), hi = Math.max(a, b), key = lo * n + hi;
    let record = edgeMap.get(key);
    if (!record) edgeMap.set(key, record = [lo, hi]);
    return record;
  };
  for (let t = 0; t < triangles.length; t += 3) {
    for (let e = 0; e < 3; e++) edge(triangles[t + e], triangles[t + (e + 1) % 3]).push(triangles[t + (e + 2) % 3]);
  }
  for (let i = 0; i + 1 < src.links.length; i += 2) if (src.links[i] !== src.links[i + 1]) edge(src.links[i], src.links[i + 1]);
  const edges = Uint32Array.from([...edgeMap.values()].flatMap((r) => [r[0], r[1]]));

  // Lumped mass from triangle area.
  const mass = new Float32Array(n);
  for (let t = 0; t < triangles.length; t += 3) {
    const a = triangles[t], b = triangles[t + 1], c = triangles[t + 2];
    const area = 0.5 * crossLen(pos, a, b, c);
    for (const v of [a, b, c]) mass[v] += options.density * area / 3;
  }
  // Samples of thin ribbons can have links but no triangle: give them the mean mass.
  let total = 0, used = 0;
  for (const m of mass) if (m > 0) { total += m; used++; }
  for (const v of src.links) if (mass[v] <= 0) mass[v] = used ? total / used : options.density * 1e-3;
  const invMass = Float32Array.from(mass, (m, v) => (maxDistance[v] <= 1e-5 || m <= 0 ? 0 : 1 / m));

  const bends = Uint32Array.from([...edgeMap.values()].filter((r) => r.length === 4 && r[2] !== r[3]).flatMap((r) => [r[2], r[3]]));

  // Normal gather lists: for each triangle corner, the other two corners in winding order.
  const ncount = new Uint32Array(n);
  for (let i = 0; i < triangles.length; i++) ncount[triangles[i]]++;
  const normalStart = new Uint32Array(n + 1);
  for (let v = 0; v < n; v++) normalStart[v + 1] = normalStart[v] + ncount[v];
  const normalPairs = new Uint32Array(2 * triangles.length);
  const cursor = normalStart.slice(0, n);
  for (let t = 0; t < triangles.length; t += 3) {
    for (let e = 0; e < 3; e++) {
      const v = triangles[t + e], k = cursor[v]++;
      normalPairs[2 * k] = triangles[t + (e + 1) % 3];
      normalPairs[2 * k + 1] = triangles[t + (e + 2) % 3];
    }
  }

  return {
    name: src.name, options, count: n, positions: pos, normals, joints, weights, maxDistance, backstop, invMass,
    triangles, edges, bends, normalStart, normalPairs,
  };
}

function crossLen(p: Float32Array, a: number, b: number, c: number): number {
  const ux = p[3 * b] - p[3 * a], uy = p[3 * b + 1] - p[3 * a + 1], uz = p[3 * b + 2] - p[3 * a + 2];
  const vx = p[3 * c] - p[3 * a], vy = p[3 * c + 1] - p[3 * a + 1], vz = p[3 * c + 2] - p[3 * a + 2];
  return Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx);
}

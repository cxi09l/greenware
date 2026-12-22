// Everything derived from a character's meshes at load time: cages, render
// bindings, capsules and soft tissue control points. Pure data in and out, so
// it runs in a worker (and in the node tests).

import { buildCharacterCage, compatible, type CharacterCage, type CharacterSource } from './cage.ts';
import { dominantBone } from './skeleton.ts';
import { buildTissue, type TissueBody } from './tissue.ts';

export interface Prepared {
  cage: CharacterCage;
  body: TissueBody;
  /** Muscle bulge share per tissue control point. */
  profile: Float32Array;
}

/** Tissue bodies are built from the cage surfaces, with coincident layers joined. */
function tissueBody(source: CharacterSource, cage: CharacterCage): { body: TissueBody; profile: Float32Array } {
  const n = cage.count;
  const positions = new Float32Array(3 * n), normals = new Float32Array(3 * n);
  const joints = new Uint32Array(4 * n), weights = new Float32Array(4 * n);
  const firm = new Float32Array(n), muscle = new Float32Array(n), bone = new Uint32Array(n);
  const indices: number[] = [];
  cage.cages.forEach((c, k) => {
    const g = c.garment, o = cage.offsets[k];
    positions.set(g.positions, 3 * o);
    normals.set(g.normals, 3 * o);
    joints.set(g.joints, 4 * o);
    weights.set(g.weights, 4 * o);
    firm.set(c.firm, o);
    muscle.set(c.muscle, o);
    for (const t of g.triangles) indices.push(o + t);
  });
  for (let v = 0; v < n; v++) bone[v] = dominantBone(joints, weights, v);
  // Stitch layers that lie on top of each other, so both ride the same controls.
  const cell = 0.02, grid = new Map<string, number[]>();
  const layer = new Uint32Array(n);
  cage.cages.forEach((c, k) => layer.fill(k, cage.offsets[k], cage.offsets[k] + c.garment.count));
  for (let v = 0; v < n; v++) {
    const i = Math.floor(positions[3 * v] / cell), j = Math.floor(positions[3 * v + 1] / cell), k = Math.floor(positions[3 * v + 2] / cell);
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (let c = -1; c <= 1; c++) {
      for (const w of grid.get(`${i + a},${j + b},${k + c}`) ?? []) {
        if (layer[w] === layer[v] || !compatible(bone[v], bone[w])) continue;
        if (Math.hypot(positions[3 * v] - positions[3 * w], positions[3 * v + 1] - positions[3 * w + 1], positions[3 * v + 2] - positions[3 * w + 2]) < cell) indices.push(v, w, w);
      }
    }
    const key = `${i},${j},${k}`;
    if (!grid.has(key)) grid.set(key, []);
    grid.get(key)!.push(v);
  }
  const body = buildTissue({
    name: cage.name, positions, normals, indices, joints, weights, firm, bindWorld: source.bindWorld,
  }, { cell: 0.05 });
  const profile = new Float32Array(body.count), size = new Float32Array(body.count);
  for (let v = 0; v < n; v++) { profile[body.cluster[v]] += muscle[v]; size[body.cluster[v]]++; }
  for (let c = 0; c < body.count; c++) profile[c] /= Math.max(1, size[c]);
  return { body, profile };
}

export function prepare(source: CharacterSource): Prepared {
  const cage = buildCharacterCage(source);
  return { cage, ...tissueBody(source, cage) };
}

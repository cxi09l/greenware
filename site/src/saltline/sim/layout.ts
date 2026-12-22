// The one definition of every record the CPU writes and the shaders read. The
// WGSL structs are generated from these, so the two cannot drift apart. Every
// field is a 16 byte vec4, which lays out the same in storage and uniform
// buffers.

export type FieldType = 'vec4f' | 'vec4u';
export interface StructDef {
  name: string;
  fields: readonly (readonly [string, FieldType] | readonly [string, FieldType, number])[];
}

export const MAX_SUBSTEPS = 12;
export const MAX_SLOTS = 128;
export const MAX_HITS = 8;
export const WORKGROUP = 64;

/** Per cage vertex, static after build. */
export const CLOTH_VERT = {
  name: 'ClothVert',
  fields: [
    ['p', 'vec4f'],   // bind position, w = max distance from the skinned target (0 = pinned)
    ['n', 'vec4f'],   // bind normal, w = backstop: how far the vertex may sink below its target
    ['j', 'vec4u'],   // skin bones (global index: character * BONE_COUNT + bone)
    ['w', 'vec4f'],   // skin weights
    ['c', 'vec4u'],   // tissue control points that move this vertex's target
    ['cw', 'vec4f'],  // their weights (sum <= 1)
    ['o', 'vec4u'],   // x character
    ['k', 'vec4f'],   // x inverse mass, y collision thickness, z friction
    ['s', 'vec4f'],   // x Hz of the pull back to the skinned fit, y gravity weight, z bend stiffness
  ],
} as const satisfies StructDef;

/** Per cage vertex, rewritten every frame by the skin pass. */
export const CLOTH_TARGET = {
  name: 'ClothTarget',
  fields: [
    ['p0', 'vec4f'],  // target (skin + tissue) at the start of the frame
    ['p1', 'vec4f'],  // target at the end of the frame
    ['n1', 'vec4f'],  // skinned normal at the end of the frame
    ['s', 'vec4f'],   // skinned position without any soft tissue or muscle motion
  ],
} as const satisfies StructDef;

/** Collision capsule, world space, tapered. The buffer holds the previous frame then the current frame. */
export const CAPSULE = {
  name: 'Capsule',
  fields: [
    ['a', 'vec4f'],   // end a, w = radius at a
    ['b', 'vec4f'],   // end b, w = radius at b
  ],
} as const satisfies StructDef;

export const CLOTH_FRAME = {
  name: 'ClothFrame',
  fields: [
    ['dims', 'vec4u'],     // vertex count, capsule count, substeps, reset flag
    ['step', 'vec4f'],     // substep h, previous frame's h, inertia
    ['gravity', 'vec4f'],  // xyz
    ['wind', 'vec4f'],     // xyz air velocity, w = drag
    ['coll', 'vec4f'],     // x max speed, y teleport distance, z capsules per character, w capsule capacity
    ['limit', 'vec4f'],    // x max edge strain, y shape damping ratio, z over-relaxation, w stretch stiffness
    ['amt', 'vec4f'],      // x fabric amount (0 = skinned fit), y damping scale
    ['alpha', 'vec4f', MAX_SUBSTEPS], // per substep: x start fraction, y end fraction
  ],
} as const satisfies StructDef;

/** Per dispatch constant: x substep or pass flags, y unused, z element count, w Chebyshev weight. */
export const SLOT = {
  name: 'Slot',
  fields: [['s', 'vec4u']],
} as const satisfies StructDef;

/** Soft tissue control point, static after build. */
export const TISSUE_CTRL = {
  name: 'TissueCtrl',
  fields: [
    ['p', 'vec4f'],   // bind position, w = inertia gain (0 = firm, never moves)
    ['n', 'vec4f'],   // bind normal, w = travel limit in metres
    ['b', 'vec4u'],   // bone 0, bone 1 (global), first edge, edge count
    ['k', 'vec4f'],   // weight of bone 0, angular frequency, damping ratio, activation slot
    ['e', 'vec4f'],   // patch mass (kg), neighbour coupling, muscle profile
  ],
} as const satisfies StructDef;

export const TISSUE_ANCHOR = {
  name: 'TissueAnchor',
  fields: [
    ['p', 'vec4f'],   // anchor this frame, w = number of valid history samples
    ['q', 'vec4f'],   // previous frame
    ['r', 'vec4f'],   // two frames back
    ['acc', 'vec4f'], // estimated acceleration
    ['nrm', 'vec4f'], // world normal
  ],
} as const satisfies StructDef;

export const TISSUE_STATE = {
  name: 'TissueState',
  fields: [
    ['u', 'vec4f'],   // displacement from the anchor, world space
    ['v', 'vec4f'],   // velocity
  ],
} as const satisfies StructDef;

export const TISSUE_FRAME = {
  name: 'TissueFrame',
  fields: [
    ['dims', 'vec4u'],     // control count, unused, substeps, reset flag
    ['step', 'vec4f'],     // substep h, frame dt, previous frame dt, max acceleration
    ['misc', 'vec4u'],     // hit count, damping scale (f32 bits), travel scale (f32 bits)
    ['slots', 'vec4f', MAX_SLOTS], // activation, gain scale, flex metres, stiffen factor
    ['hits', 'vec4f', MAX_HITS * 2], // world point + radius, impulse + bone
  ],
} as const satisfies StructDef;

export function words(def: StructDef): number {
  let n = 0;
  for (const f of def.fields) n += 4 * (f[2] ?? 1);
  return n;
}

/** Word offset of each field. */
export function offsets<D extends StructDef>(def: D): Record<D['fields'][number][0], number> & { stride: number } {
  const out: Record<string, number> = {};
  let n = 0;
  for (const f of def.fields) { out[f[0]] = n; n += 4 * (f[2] ?? 1); }
  out.stride = n;
  return out as Record<D['fields'][number][0], number> & { stride: number };
}

export function wgslStruct(def: StructDef): string {
  const body = def.fields.map((f) => `  ${f[0]}: ${f[2] ? `array<${f[1]}, ${f[2]}>` : f[1]},`).join('\n');
  return `struct ${def.name} {\n${body}\n}`;
}

/** A record buffer with float and uint views over the same memory. */
export class Records {
  readonly f: Float32Array;
  readonly u: Uint32Array;
  constructor(def: StructDef, count: number) {
    const buffer = new ArrayBuffer(Math.max(16, words(def) * 4 * count));
    this.f = new Float32Array(buffer);
    this.u = new Uint32Array(buffer);
  }
  get bytes(): ArrayBuffer { return this.f.buffer as ArrayBuffer; }
}

const BIT_F = new Float32Array(1);
const BIT_U = new Uint32Array(BIT_F.buffer);

export function asUint(f: number): number {
  BIT_F[0] = f;
  return BIT_U[0];
}

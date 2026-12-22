// Canonical humanoid skeleton shared by every character and clothing slot.
// Meshes are read by joint name, so their own joint order does not matter.

export const BONES = [
  'hips', 'spine', 'chest', 'neck', 'head',
  'left_shoulder', 'left_upper_arm', 'left_lower_arm', 'left_hand',
  'left_upper_leg', 'left_lower_leg', 'left_foot', 'left_toes',
  'right_shoulder', 'right_upper_arm', 'right_lower_arm', 'right_hand',
  'right_upper_leg', 'right_lower_leg', 'right_foot', 'right_toes',
] as const;

export type BoneName = typeof BONES[number];
export const BONE_COUNT = BONES.length;

const PARENT_NAME: Record<BoneName, BoneName | null> = {
  hips: null, spine: 'hips', chest: 'spine', neck: 'chest', head: 'neck',
  left_shoulder: 'chest', left_upper_arm: 'left_shoulder', left_lower_arm: 'left_upper_arm', left_hand: 'left_lower_arm',
  left_upper_leg: 'hips', left_lower_leg: 'left_upper_leg', left_foot: 'left_lower_leg', left_toes: 'left_foot',
  right_shoulder: 'chest', right_upper_arm: 'right_shoulder', right_lower_arm: 'right_upper_arm', right_hand: 'right_lower_arm',
  right_upper_leg: 'hips', right_lower_leg: 'right_upper_leg', right_foot: 'right_lower_leg', right_toes: 'right_foot',
};

export const PARENT: Int32Array = Int32Array.from(BONES, (b) => {
  const p = PARENT_NAME[b];
  return p ? BONES.indexOf(p) : -1;
});

export function boneIndex(name: string): number {
  const i = (BONES as readonly string[]).indexOf(name);
  if (i < 0) throw new Error(`unknown bone ${name}`);
  return i;
}

/** Which chain a bone belongs to: 0 trunk, 1 left arm, 2 right arm, 3 left leg, 4 right leg. */
export function limbOf(bone: number): number {
  const n = BONES[bone];
  if (n.startsWith('left_')) return /arm|hand|shoulder/.test(n) ? 1 : 3;
  if (n.startsWith('right_')) return /arm|hand|shoulder/.test(n) ? 2 : 4;
  return 0;
}

/**
 * True when two bones are the same or directly linked in the chain (parent
 * or child). This is the only relation allowed between a garment vertex and
 * a body control point, and between the bones of one cleaned skin vertex.
 * Hips connect to both thighs, but a left chain never reaches a right chain.
 */
export function adjacent(a: number, b: number): boolean {
  return a === b || PARENT[a] === b || PARENT[b] === a;
}

/** Bitmask of the bones adjacent to `bone` (bit i set when allowed). */
export const ADJACENT_MASK: Uint32Array = Uint32Array.from(BONES, (_, a) => {
  let m = 0;
  for (let b = 0; b < BONE_COUNT; b++) if (adjacent(a, b)) m |= 1 << b;
  return m >>> 0;
});

/**
 * Keep only the skin influences that sit next to the dominant bone in the
 * chain and renormalize. Automatic weight transfer from the body can leave
 * stray leg weights on a sleeve; this removes them.
 */
export function cleanSkin(joints: Uint32Array, weights: Float32Array): number {
  let removed = 0;
  for (let v = 0; v < joints.length / 4; v++) {
    let best = 0;
    for (let k = 1; k < 4; k++) if (weights[4 * v + k] > weights[4 * v + best]) best = k;
    const main = joints[4 * v + best];
    let sum = 0;
    for (let k = 0; k < 4; k++) {
      const w = weights[4 * v + k];
      if (w > 0 && !adjacent(main, joints[4 * v + k])) { weights[4 * v + k] = 0; joints[4 * v + k] = main; removed++; }
      sum += weights[4 * v + k];
    }
    if (sum <= 0) { weights[4 * v + best] = 1; sum = 1; }
    for (let k = 0; k < 4; k++) weights[4 * v + k] /= sum;
  }
  return removed;
}

export function dominantBone(joints: ArrayLike<number>, weights: ArrayLike<number>, v: number): number {
  let best = 0;
  for (let k = 1; k < 4; k++) if (weights[4 * v + k] > weights[4 * v + best]) best = k;
  return joints[4 * v + best];
}

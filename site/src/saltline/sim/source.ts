// Read a loaded character into the neutral form the cage builder takes. Slots
// are found by node name, so a rebuilt GLB with other meshes or vertex counts
// needs no change here.

import { Matrix4, Matrix3, Vector3, type Material, type Object3D, type SkinnedMesh } from 'three';
import { BONES, BONE_COUNT, boneIndex } from './skeleton.ts';
import type { CharacterSource, PartSource } from './cage.ts';

/** Accessory slots that stay rigid; cloth next to them is held. */
export const RIGID_SLOTS = new Set(['belt', 'boots', 'gloves']);
/** Materials of bare body surface that carry soft tissue and muscle. */
export const SKIN_MATERIALS = new Set(['body_skin']);
/** Hand lining sits inside the gloves and counts as rigid. */
const RIGID_MATERIALS = new Set(['hand_lining']);

export interface LoadedCharacter {
  source: CharacterSource;
  /** Render meshes in the order of `source.parts`. */
  meshes: SkinnedMesh[];
  /** Skin matrix inputs in canonical bone order: bone object and inverse bind matrix. */
  bones: Object3D[];
  inverses: Matrix4[];
}

const materialOf = (mesh: SkinnedMesh): Material => (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material);

function partOf(mesh: SkinnedMesh, slot: string): PartSource {
  const g = mesh.geometry;
  const position = g.getAttribute('position'), normal = g.getAttribute('normal');
  const skinIndex = g.getAttribute('skinIndex'), skinWeight = g.getAttribute('skinWeight');
  const n = position.count;
  const positions = new Float32Array(3 * n), normals = new Float32Array(3 * n);
  const joints = new Uint32Array(4 * n), weights = new Float32Array(4 * n);
  const map = mesh.skeleton.bones.map((b) => boneIndex(b.name));
  const turn = new Matrix3().getNormalMatrix(mesh.bindMatrix);
  const v = new Vector3();
  for (let i = 0; i < n; i++) {
    v.fromBufferAttribute(position, i).applyMatrix4(mesh.bindMatrix).toArray(positions, 3 * i);
    v.fromBufferAttribute(normal, i).applyMatrix3(turn).normalize().toArray(normals, 3 * i);
    let sum = 0;
    for (let k = 0; k < 4; k++) {
      const w = skinWeight.getComponent(i, k);
      joints[4 * i + k] = map[skinIndex.getComponent(i, k)];
      weights[4 * i + k] = w;
      sum += w;
    }
    if (sum > 0) for (let k = 0; k < 4; k++) weights[4 * i + k] /= sum;
  }
  const indices = g.index ? Uint32Array.from(g.index.array) : Uint32Array.from({ length: n }, (_, i) => i);
  return { slot, name: mesh.name, positions, normals, indices, joints, weights };
}

export function readCharacter(name: string, root: Object3D): LoadedCharacter {
  const all: SkinnedMesh[] = [];
  root.traverse((o) => { if ((o as SkinnedMesh).isSkinnedMesh) all.push(o as SkinnedMesh); });
  if (!all.length) throw new Error(`${name}: no skinned meshes`);
  const skeleton = all[0].skeleton;
  const bones: Object3D[] = [], inverses: Matrix4[] = [];
  const bindWorld = new Float32Array(BONE_COUNT * 16);
  BONES.forEach((bone, j) => {
    const at = skeleton.bones.findIndex((b) => b.name === bone);
    if (at < 0) throw new Error(`${name}: missing joint ${bone}`);
    bones.push(skeleton.bones[at]);
    inverses.push(skeleton.boneInverses[at].clone());
    new Matrix4().copy(skeleton.boneInverses[at]).invert().toArray(bindWorld, 16 * j);
  });

  // A group holding face or body skin is the body itself, not a garment.
  const slotName = (mesh: SkinnedMesh) => {
    const parent = mesh.parent!;
    const grouped = parent !== root && !(parent as { isBone?: boolean }).isBone && parent.children.filter((c) => (c as SkinnedMesh).isSkinnedMesh).length > 1;
    return grouped || RIGID_SLOTS.has(parent.name) ? parent.name : mesh.name;
  };
  const body = new Set(all.filter((m) => /skin/.test(materialOf(m).name)).map((m) => m.parent));

  const parts: PartSource[] = [], rigid: PartSource[] = [], meshes: SkinnedMesh[] = [];
  for (const mesh of all) {
    const material = materialOf(mesh).name;
    const slot = slotName(mesh);
    if (RIGID_MATERIALS.has(material) || RIGID_SLOTS.has(slot)) rigid.push(partOf(mesh, slot));
    else if (SKIN_MATERIALS.has(material)) { parts.push(partOf(mesh, 'skin')); meshes.push(mesh); }
    else if (!body.has(mesh.parent)) { parts.push(partOf(mesh, slot)); meshes.push(mesh); }
  }
  return { source: { name, parts, rigid, bindWorld }, meshes, bones, inverses };
}

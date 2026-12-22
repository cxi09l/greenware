// Cage building and render binding on the real wardrobe builds. Skipped when
// the ignored build output is not present.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { readCharacter } from '../../../src/saltline/sim/source.ts';
import { buildCharacterCage } from '../../../src/saltline/sim/cage.ts';
import { modelFile } from './skeleton.ts';
import { dominantBone, limbOf } from '../../../src/saltline/sim/skeleton.ts';

(globalThis as { self?: unknown }).self ??= globalThis;
const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);

for (const name of ['redline', 'afterglow']) {
  const path = fileURLToPath(modelFile(name));
  test(`${name}: every garment gets a cage and no render vertex binds across limbs`, { skip: !existsSync(path) }, async () => {
    const file = readFileSync(path);
    const gltf = await loader.parseAsync(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength) as ArrayBuffer, '');
    gltf.scene.name = name;
    gltf.scene.updateMatrixWorld(true);
    const { source } = readCharacter(name, gltf.scene);
    const cage = buildCharacterCage(source);
    const bone: number[] = [];
    for (const c of cage.cages) {
      assert.ok(c.garment.count > 20, `${c.slot} has no cage`);
      for (let v = 0; v < c.garment.count; v++) bone.push(dominantBone(c.garment.joints, c.garment.weights, v));
    }
    let crossed = 0, bound = 0, total = 0;
    source.parts.forEach((part, p) => {
      const { ids, weights } = cage.bindings[p];
      for (let v = 0; v < part.positions.length / 3; v++) {
        const own = limbOf(dominantBone(part.joints, part.weights, v));
        total++;
        if (weights[4 * v] + weights[4 * v + 1] + weights[4 * v + 2] + weights[4 * v + 3] > 0.5) bound++;
        for (let k = 0; k < 4; k++) {
          if (weights[4 * v + k] <= 0) continue;
          const other = limbOf(bone[ids[4 * v + k]]);
          if (own !== other && own !== 0 && other !== 0) crossed++;
        }
      }
    });
    assert.equal(crossed, 0, 'render vertices bound to another limb');
    assert.ok(bound / total > 0.97, `only ${((100 * bound) / total).toFixed(1)}% of deforming vertices follow a cage`);
    console.log(name, cage.cages.map((c) => `${c.slot}:${c.garment.count}/${c.garment.invMass.filter((w) => w > 0).length} free`).join(' '),
      'bound', ((100 * bound) / total).toFixed(2) + '%');
  });
}

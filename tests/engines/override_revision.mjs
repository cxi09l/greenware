import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {join} from "node:path";
import {MeshStandardMaterial, ObjectLoader} from "three";
import {bindRoles, loadBundleBytes} from "../../importers/greenware-three/index.js";

const [first, absent, wider] = process.argv.slice(2);
const load = (path, previous, roles) =>
  loadBundleBytes(name => readFile(join(path, name)), "stand.gw.json", {previous, roles});
const sign = (root, level) => {
  let found;
  root.levels[level].object.traverse(o => {
    if (o.userData.greenwareSlot?.slot === "sign") found = o;
  });
  return found;
};
const start = await load(first);
sign(start, 1).material = new MeshStandardMaterial({color: 0x2549ff, name: "Store"});
const old = new ObjectLoader().parse(start.toJSON());
const far = sign(old, 1), paint = far.material;
assert.equal(paint.name, "Store");
assert.equal(sign(await load(absent), 1), undefined); // valid standalone revision
await assert.rejects(load(absent, old), /sign.*separate/i);
const duplicate = far.clone();
far.parent.add(duplicate);
await assert.rejects(load(wider, old), /sign.*separate/i);
duplicate.removeFromParent();
assert.equal(sign(old, 1).material, paint);
const replacement = await load(wider, old);
assert.equal(sign(replacement, 1).material, paint);
assert.notEqual(sign(replacement, 0).material, paint);
assert.equal(sign(old, 1), far);
// If the shared oak role temporarily matches the store's choice, a later change must not erase that choice.
const matching = await load(wider, old, {oak: paint});
assert.equal(sign(matching, 0).material, paint);
await assert.rejects(load(absent, matching), /sign.*separate/i);
const wood = new MeshStandardMaterial();
bindRoles(matching, {oak: wood});
assert.equal(sign(matching, 0).material, wood);
assert.equal(sign(matching, 1).material, paint);
sign(matching, 1).material = undefined;
bindRoles(matching, {oak: wood});
assert.equal(sign(matching, 1).material, wood);
assert.equal(sign(await load(absent, matching), 1), undefined);
console.log("revised");

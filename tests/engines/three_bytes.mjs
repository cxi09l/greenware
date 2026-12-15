import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {Box3, MeshStandardMaterial, Vector3} from "three";
import {loadBundleBytes} from "../../importers/greenware-three/index.js";

// A consumer which only supplies its approved bytes, including subranges of pooled buffers.
const [initial, updated] = process.argv.slice(2);
const name = "potted.gw.json";
const json = (doc) => Buffer.from(JSON.stringify(doc));
const hash = (data) => createHash("sha256").update(data).digest("hex");
let requests = 0;
globalThis.fetch = () => { requests++; throw new Error("No URL requests"); };
async function store(base) {
  const raw = await readFile(join(base, name));
  const side = JSON.parse(raw);
  const files = new Map([[name, raw], [side.files, await readFile(join(base, side.files))]]);
  for (const level of side.levels) files.set(level.file, await readFile(join(base, level.file)));
  return { files, side };
}
const {files, side} = await store(initial);
const latest = (await store(updated)).files;
const read = (file) => files.get(file);
const result = await loadBundleBytes(async (file) => read(file), name);
assert.ok(result.isLOD && result.levels.length === side.levels.length && side.levels.length >= 2);
assert.ok(result.getObjectByName("socket_rim"));
assert.ok(new Box3().setFromObject(result).getSize(new Vector3()).y > .45);
for (const {file, bytes, sha256} of result.userData.greenwareLoaded) {
  assert.equal(bytes, files.get(file).length);
  assert.equal(sha256, hash(files.get(file)));
}
let pot;
result.traverse((o) => {if (o.userData.greenwareSlot?.slot === "stone" && !pot) pot = o;});
assert.ok(pot);
const chosen = new MeshStandardMaterial({color: 0x008080});
pot.material = chosen;
result.position.set(1, 2, 3);
const withFile = (which, value) => (key) => key === which ? value : files.get(key);
const fail = (fn, code=/BAD_BUNDLE/) => assert.rejects(loadBundleBytes(fn, name, {previous: result}), code);
await fail(withFile(name, json({...side, failed:[{target:"triangles", message:"over budget"}]})), /FAILED_BUNDLE/);
await fail(withFile(name, json({...side, failed:[]})));
await fail(withFile(name, latest.get(name)));
await fail(withFile(side.levels[0].file, latest.get(side.levels[0].file)));
await fail(withFile(side.levels.at(-1).file, undefined));
const unsafe = structuredClone(side);
unsafe.levels[0].file = "../elsewhere.glb";
const asked = [];
await fail((file) => {asked.push(file);return json(unsafe);});
assert.deepEqual(asked, [name]);
const file = side.levels[0].file;
const original = files.get(file);
function tamper(bytes) {
  const inventory = JSON.parse(read(side.files));
  inventory.files[file] = hash(bytes);
  return (key) => key === side.files ? json(inventory) : key === file ? bytes : read(key);
}
await fail(tamper(latest.get(file)));
await fail(tamper(new Uint8Array(6)));
const chunk = original.readUInt32LE(12);
const doc = JSON.parse(original.subarray(20, 20+chunk));
doc.buffers[0].uri = "https://example.invalid/mesh.bin";
const text = json(doc);
const padding = Buffer.alloc((4 - text.length % 4) % 4, 32);
const changed = Buffer.concat([original.subarray(0, 20), text, padding, original.subarray(20+chunk)]);
changed.writeUInt32LE(text.length + padding.length, 12);
changed.writeUInt32LE(changed.length, 8);
await fail(tamper(changed), /self-contained/);
const extraChunk = Buffer.concat([original, original.subarray(12, 20+chunk)]);
extraChunk.writeUInt32LE(extraChunk.length, 8);
await fail(tamper(extraChunk), /one JSON chunk/);
const short = original.subarray(0, 20+chunk).slice();
const truncated = Buffer.from(short);
truncated.writeUInt32LE(truncated.length, 8);
await fail(tamper(truncated), /one JSON chunk/);
assert.deepEqual(result.position.toArray(), [1,2,3]);
assert.equal(pot.material, chosen);
const fresh = await loadBundleBytes((key) => {
  const b = latest.get(key);
  return b.buffer.slice(b.byteOffset, b.byteOffset+b.length);
}, name, {previous:result});
assert.notEqual(fresh.userData.greenware.fingerprint, side.fingerprint);
let restored = 0;
fresh.traverse((o) => { if (o.material===chosen) restored++; });
assert.equal(restored, 1);
assert.equal(requests, 0);
console.log(JSON.stringify({files:[...files.keys()], levels:result.levels.length, requests, restored}));

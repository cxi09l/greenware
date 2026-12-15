// Read an asset from the game's own content store. Files never become request URLs.
import { LoadingManager } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

function damaged(message) {
  throw new Error(`BAD_BUNDLE: ${message}. Supply the sidecar, inventory and level GLBs from one successful build.`);
}

async function digest(bytes) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(hash, (b) => b.toString(16).padStart(2, "0")).join("");
}

function decode(bytes) {
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    damaged("invalid JSON");
  }
}

const MESHOPT = "EXT_meshopt_compression";

export async function setupCompression(loader, side) {
  if (!("compression" in side)) return;
  if (side.compression !== "meshopt" || side.runtime !== "runtime-1") damaged("unknown game compression");
  if (!loader.meshoptDecoder?.supported) {
    const { MeshoptDecoder } = await import("three/addons/libs/meshopt_decoder.module.js").catch(() => ({}));
    if (!MeshoptDecoder?.supported || !loader.setMeshoptDecoder) {
      throw new Error("This web copy needs MeshoptDecoder. Export again without compress for an ordinary GLB.");
    }
    loader.setMeshoptDecoder(MeshoptDecoder);
  }
}

function checkCompressed(doc) {
  const [source, fallback] = doc.buffers;
  const limit = 256 * 1024 * 1024;
  if (doc.extensionsRequired?.length !== 1 || doc.extensionsRequired[0] !== MESHOPT ||
      !doc.extensionsUsed?.includes(MESHOPT) || fallback?.extensions?.[MESHOPT]?.fallback !== true ||
      "uri" in fallback || !Array.isArray(doc.bufferViews)) damaged("invalid meshopt fallback");
  let used = 0, target = 0, expanded = 0;
  for (const v of doc.bufferViews) {
    const block = v.extensions?.[MESHOPT] ?? v;
    used += (4 - used % 4) % 4;
    if (block.buffer !== 0 || !Number.isSafeInteger(block.byteLength) || block.byteLength < 1 ||
        (block.byteOffset ?? 0) !== used || (used += block.byteLength) > source.byteLength ||
        !Number.isSafeInteger(v.byteLength) || v.byteLength < 1 || (expanded += v.byteLength) > limit)
      damaged("invalid meshopt buffer range");
    if (block === v) continue;
    const stride = block.byteStride;
    target += (4 - target % 4) % 4;
    if (v.buffer !== 1 || (v.byteOffset ?? 0) !== target || !Number.isSafeInteger(stride) ||
        !Number.isSafeInteger(block.count) || block.count < 1 || stride * block.count !== v.byteLength ||
        (block.filter ?? "NONE") !== "NONE" || !["ATTRIBUTES", "INDICES", "TRIANGLES"].includes(block.mode) ||
        (block.mode === "ATTRIBUTES" ? stride < 4 || stride > 256 || stride % 4 : ![2,4].includes(stride)) ||
        (block.mode === "TRIANGLES" && block.count % 3)) damaged("invalid meshopt view");
    target += v.byteLength;
  }
  if (!target || target !== fallback.byteLength || used !== source.byteLength) damaged("incomplete meshopt table");
}

export function checkEmbedded(bytes, sideName, pin, compression) {
  const view = new DataView(bytes);
  const u32 = (at) => view.getUint32(at, true);
  if (view.byteLength < 20 || u32(0) !== 0x46546c67 || u32(4) !== 2 || u32(8) !== view.byteLength ||
      u32(16) !== 0x4e4f534a || u32(12) > view.byteLength - 20) damaged("invalid GLB header");
  const second = 20 + u32(12);
  if (second % 4 || second + 8 > bytes.byteLength || u32(second + 4) !== 0x004e4942 ||
      u32(second) % 4 || second + 8 + u32(second) !== bytes.byteLength) {
    damaged("expected one JSON chunk followed by one binary chunk");
  }
  const doc = decode(new Uint8Array(bytes, 20, u32(12)));
  const pointer = doc?.asset?.extras?.greenware;
  if (pointer?.sidecar !== sideName || pointer.sha256 !== pin) damaged("the GLB belongs to another revision");
  const packed = compression === "meshopt";
  if ((!packed && doc.extensionsRequired?.length) || !Array.isArray(doc.buffers) || doc.buffers.length !== (packed ? 2 : 1) ||
      !doc.buffers[0] || typeof doc.buffers[0] !== "object" || "uri" in doc.buffers[0] ||
      !Number.isInteger(doc.buffers[0].byteLength) || doc.buffers[0].byteLength <= 0 ||
      doc.buffers[0].byteLength > u32(second) || doc.buffers[0].byteLength + 3 < u32(second) ||
      !Array.isArray(doc.images ?? []) || (doc.images ?? []).some((image) => !image || typeof image !== "object" ||
        "uri" in image || !Number.isInteger(image.bufferView) || !doc.bufferViews?.[image.bufferView])) {
    damaged("expected a self-contained GLB with no required extensions");
  }
  if (packed) checkCompressed(doc);
}

export async function embeddedAsset(read, sideName, check, projectLoader) {
  if (!globalThis.crypto?.subtle) throw new Error("Use localhost or HTTPS to verify the bundle bytes.");
  const match = typeof sideName === "string" && /^([A-Za-z][A-Za-z0-9_-]{0,63})\.gw\.json$/.exec(sideName);
  if (!match) damaged("expected an asset sidecar name such as bench.gw.json");
  const asset = match[1];
  async function copy(file) {
    const data = await read(file);
    // Snapshot before the first hash. A game's pooled byte view may be reused on the next read.
    if (data instanceof ArrayBuffer) return data.slice(0);
    if (ArrayBuffer.isView(data)) return new Uint8Array(data.buffer, data.byteOffset, data.byteLength).slice().buffer;
    damaged(`no bytes for ${file}`);
  }
  const raw = await copy(sideName);
  const side = decode(raw);
  if (!side || typeof side !== "object") damaged("missing sidecar");
  check(side);
  if (side.greenware !== "sidecar-1" || side.asset !== asset || side.files !== `${asset}.files.json` ||
      !Array.isArray(side.levels) || !side.levels.length ||
      side.levels.some((level, i) => level?.file !== (i ? `${asset}.${i}.glb` : `${asset}.glb`))) {
    damaged("unexpected asset or level names");
  }
  const pin = await digest(raw);
  const inventory = decode(await copy(side.files));
  if (inventory?.greenware !== "files-1" || inventory.asset !== asset || inventory.files?.[sideName] !== pin) {
    damaged("the sidecar differs from the file inventory");
  }
  const manager = new LoadingManager();
  manager.setURLModifier((url) => {
    if (!url.startsWith("blob:")) damaged("an embedded asset cannot request another file");
    return url;
  });
  const loader = projectLoader ?? new GLTFLoader(manager);
  await setupCompression(loader, side);
  async function load(file) {
    const data = await copy(file);
    const sha256 = await digest(data);
    if (inventory.files[file] !== sha256) damaged(`${file} differs from the file inventory`);
    checkEmbedded(data, sideName, pin, side.compression);
    const gltf = await loader.parseAsync(data, "");
    return { gltf, loaded: { file, sha256, bytes: data.byteLength } };
  }
  return { sidecar: side, load };
}

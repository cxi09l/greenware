import { gzipSync, gunzipSync } from 'node:zlib'

/** Generate a static sibling for a staged GLB, preserving the download itself. */
export function gzipModel(buffer) {
  if (!Buffer.isBuffer(buffer) || buffer.length < 20 || buffer.readUInt32LE(0) !== 0x46546c67 ||
      buffer.readUInt32LE(4) !== 2 || buffer.readUInt32LE(8) !== buffer.length)
    throw new Error('Expected a complete GLB 2.0 file')
  const packed = gzipSync(buffer, {level: 9})
  if (!gunzipSync(packed).equals(buffer)) throw new Error('Model compression changed the file')
  return packed
}

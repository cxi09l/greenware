import { Mesh, Vector3 } from 'three'

type Triangle = {
  x: number; y: number; z: number
  bx: number; by: number; bz: number
  cx: number; cy: number; cz: number
  inverse: number; normal: Vector3
}

type Hit = { height: number; normal: Vector3 }
const CELL = 4

/** Static triangle bins for the vertical probes used by navigation and foot IK. */
export function columns(meshes: readonly Mesh[]) {
  const bins = new Map<string, Triangle[]>()
  const vertices = [new Vector3(), new Vector3(), new Vector3()]
  for (const mesh of meshes) {
    const geometry = mesh.geometry
    const points = geometry.getAttribute('position')
    if (!points) continue
    const index = geometry.index
    const end = Math.min(index?.count ?? points.count, geometry.drawRange.start + geometry.drawRange.count)
    for (let i = geometry.drawRange.start; i + 2 < end; i += 3) {
      for (let corner = 0; corner < 3; corner++) {
        vertices[corner].fromBufferAttribute(points, index ? index.getX(i + corner) : i + corner)
          .applyMatrix4(mesh.matrixWorld)
      }
      const [a, b, c] = vertices
      const bx = b.x - a.x, by = b.y - a.y, bz = b.z - a.z
      const cx = c.x - a.x, cy = c.y - a.y, cz = c.z - a.z
      const det = bx * cz - bz * cx
      if (Math.abs(det) < 1e-10) continue
      const normal = new Vector3(by * cz - bz * cy, -det, bx * cy - by * cx).normalize()
      const triangle = { x: a.x, y: a.y, z: a.z, bx, by, bz, cx, cy, cz, inverse: 1 / det, normal }
      const x0 = Math.floor(Math.min(a.x, b.x, c.x) / CELL), x1 = Math.floor(Math.max(a.x, b.x, c.x) / CELL)
      const z0 = Math.floor(Math.min(a.z, b.z, c.z) / CELL), z1 = Math.floor(Math.max(a.z, b.z, c.z) / CELL)
      for (let x = x0; x <= x1; x++) for (let z = z0; z <= z1; z++) {
        const key = `${x},${z}`
        const bin = bins.get(key)
        if (bin) bin.push(triangle)
        else bins.set(key, [triangle])
      }
    }
  }

  const hits: Hit[] = []
  return (x: number, z: number, top: number, depth: number) => {
    hits.length = 0
    const bin = bins.get(`${Math.floor(x / CELL)},${Math.floor(z / CELL)}`)
    if (!bin) return hits
    for (const face of bin) {
      const dx = x - face.x, dz = z - face.z
      const u = (dx * face.cz - dz * face.cx) * face.inverse
      const v = (face.bx * dz - face.bz * dx) * face.inverse
      if (u < -1e-8 || v < -1e-8 || u + v > 1 + 1e-8) continue
      const height = face.y + u * face.by + v * face.cy
      if (height <= top && height >= top - depth) hits.push({ height, normal: face.normal })
    }
    return hits.sort((a, b) => b.height - a.height)
  }
}

import {
  HalfFloatType, LinearMipmapLinearFilter, Matrix4, PerspectiveCamera, Plane,
  Uniform, Vector2, Vector3, Vector4, WebGLRenderTarget, type Texture,
} from 'three'
import type { Stage } from '../../world'
import survey from '../../data/tides.json'

export const mirrorShader = /* glsl */ `
uniform sampler2D tideMirror;
uniform mat4 tideProjection;
uniform float tideLevel;
vec3 reflectGallery(vec3 colour, vec3 p, vec2 distortion, float lod, float amount) {
  if (abs(p.y - tideLevel) > .052) return colour;
  vec4 clip = tideProjection * vec4(p, 1.);
  if (clip.w < .001) return colour;
  vec2 uv = .5 + .5 * clip.xy / clip.w + distortion;
  vec2 edge = min(uv, 1. - uv);
  float width = smoothstep(.0, .08, min(edge.x, edge.y));
  vec4 image = textureLod(tideMirror, uv, lod);
  return colour + amount * width * (image.rgb - image.a * colour);
}`

const vertical = new Vector3(0, 1, 0)
const invisible = -100

// Only one level is reflected at a time. The lower pavement, raised clock
// gallery and open water never need three simultaneous scene renders.
export function reflection({ renderer, scene, camera, mobile, low }: Stage) {
  const projector = new Matrix4()
  const uniforms = {
    tideProjection: new Uniform(projector),
    tideMirror: new Uniform<Texture | null>(null),
    tideLevel: new Uniform(invisible),
  }
  const enabled = !mobile && !low && renderer.extensions.has('EXT_color_buffer_float')
  const target = enabled ? new WebGLRenderTarget(1, 1, {
    type: HalfFloatType, generateMipmaps: true, minFilter: LinearMipmapLinearFilter,
  }) : undefined
  const image = new PerspectiveCamera()
  const last = new Matrix4(), current = new Matrix4()
  const aim = new Vector3(), up = new Vector3()
  const plane = new Plane(), clip = new Vector4(), corner = new Vector4(), size = new Vector2()

  function update() {
    if (!target) return
    camera.updateMatrixWorld()
    const eye = camera.position
    const outdoors = Math.abs(eye.x) > 16.25 || Math.abs(eye.z) > 23
    const h = outdoors ? survey.ocean : eye.z < -6.25 ? 1.4 : 0
    camera.getWorldDirection(aim)
    const floorInView = aim.y < Math.sin(camera.getEffectiveFOV() * Math.PI / 360 + .04)
    if (eye.y <= h + .03 || !floorInView) {
      uniforms.tideLevel.value = invisible
      return
    }
    renderer.getDrawingBufferSize(size)
    const factor = Math.min(.615, 912 / Math.max(size.x, size.y))
    const w = Math.max(1, Math.round(size.x * factor)), height = Math.max(1, Math.round(size.y * factor))
    current.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    if (last.equals(current) && uniforms.tideLevel.value === h && target.width === w && target.height === height) return
    target.setSize(w, height)
    last.copy(current)

    image.position.copy(eye)
    image.position.y = 2 * h - eye.y
    aim.y *= -1
    up.set(0, 1, 0).applyQuaternion(camera.quaternion)
    up.y *= -1
    image.up.copy(up)
    image.lookAt(aim.add(image.position))
    image.updateMatrixWorld()
    image.projectionMatrix.copy(camera.projectionMatrix)
    image.layers.mask = camera.layers.mask
    // Replace the virtual camera near plane with the reflecting plane. This
    // prevents silhouettes underneath the steps or keel bleeding into the image.
    plane.set(vertical, -h - .016).applyMatrix4(image.matrixWorldInverse)
    clip.set(plane.normal.x, plane.normal.y, plane.normal.z, plane.constant)
    corner.set(Math.sign(clip.x), Math.sign(clip.y), 1, 1).applyMatrix4(camera.projectionMatrixInverse)
    clip.multiplyScalar(2 / clip.dot(corner))
    const e = image.projectionMatrix.elements
    e[2] = clip.x - e[3]
    e[6] = clip.y - e[7]
    e[10] = clip.z - e[11]
    e[14] = clip.w - e[15]
    image.projectionMatrixInverse.copy(image.projectionMatrix).invert()
    projector.multiplyMatrices(image.projectionMatrix, image.matrixWorldInverse)

    // Even a disabled branch may bind a sampler. Unbind the target everywhere
    // during this pass, including sea fragments below a raised gallery.
    uniforms.tideLevel.value = invisible
    uniforms.tideMirror.value = null
    const previous = renderer.getRenderTarget()
    const sky = scene.background, alpha = renderer.getClearAlpha()
    try {
      // Use only the gallery silhouette out at sea. The water shader supplies
      // a continuous horizon and sky even beyond the edge of the reflection.
      if (outdoors) {
        scene.background = null
        renderer.setClearAlpha(0)
      }
      renderer.setRenderTarget(target)
      renderer.render(scene, image)
    } finally {
      renderer.setRenderTarget(previous)
      scene.background = sky
      renderer.setClearAlpha(alpha)
      uniforms.tideMirror.value = target.texture
      uniforms.tideLevel.value = h
    }
  }
  return { enabled, uniforms, update, dispose: () => target?.dispose() }
}

export type Mirror = ReturnType<typeof reflection>

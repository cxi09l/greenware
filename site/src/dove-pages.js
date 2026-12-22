import * as T from 'three'

// Four physical pages back the whole road. The orthographic projection shears
// along the sunlight onto the road plane. Renderer and lookup use the same
// transform. Neighbouring sections cast across the wrap and hardware PCF
// filters across it too. Only the moving motorcycle needs a live shadow map.
export const period = 160
export function pageCamera(direction) {
  const eye = new T.OrthographicCamera(-80,80,20,-20,.1,64)
  eye.up.set(0,0,-1)
  eye.position.set(60,32,0)
  eye.lookAt(60,0,0)
  eye.updateMatrixWorld()
  const sx = direction.x / direction.y, sz = direction.z / direction.y
  const shear = new T.Matrix4().set(
    1,-sx,0,2.67*sx,
    0,1,0,0,
    0,-sz,1,2.67*sz,
    0,0,0,1)
  eye.projectionMatrix.multiply(eye.matrixWorldInverse).multiply(shear).multiply(eye.matrixWorld)
  eye.projectionMatrixInverse.copy(eye.projectionMatrix).invert()
  return eye
}

export function roadShadows(renderer) {
  const width = Math.min(renderer.capabilities.maxTextureSize, Math.min(innerWidth,innerHeight)<700 ? 4096 : 8192)
  const height = width/4
  const depth = new T.DepthTexture(width,height,T.UnsignedIntType)
  depth.compareFunction = T.LessEqualCompare
  depth.wrapS = T.RepeatWrapping
  depth.minFilter = depth.magFilter = T.LinearFilter
  const target = new T.WebGLRenderTarget(width,height,{depthTexture:depth})
  const uniforms = {
    washDepth:{value:depth}, washSpace:{value:new T.Matrix4()},
    washPixel:{value:new T.Vector2(1/width,1/height)}
  }
  const seen = new WeakSet()
  function bind(mat) {
    if (seen.has(mat) || !mat.isMeshStandardMaterial) return
    seen.add(mat)
    const modify = mat.onBeforeCompile, key = mat.customProgramCacheKey()
    mat.customProgramCacheKey = () => key + '-wash'
    mat.onBeforeCompile = function(shader,renderer) {
      modify.call(this,shader,renderer)
      Object.assign(shader.uniforms,uniforms)
      shader.vertexShader = 'varying vec3 washClip; uniform mat4 washSpace;\n'+shader.vertexShader.replace(
        '#include <project_vertex>',`#include <project_vertex>
        vec4 washP = vec4(transformed,1.);
        #ifdef USE_INSTANCING
          washP = instanceMatrix * washP;
        #endif
        vec3 washN = transformDirectionByInverseViewMatrix(transformedNormal,viewMatrix);
        washClip = (washSpace * vec4((modelMatrix*washP).xyz + .013*washN,1.)).xyz;`)
      const chunk = T.ShaderChunk.lights_fragment_begin.replace(
        'getDirectionalLightInfo( directionalLight, directLight );',
        'getDirectionalLightInfo( directionalLight, directLight );\ndirectLight.color *= washShade();')
      shader.fragmentShader = `
        varying vec3 washClip;
        uniform highp sampler2DShadow washDepth;
        uniform vec2 washPixel;
        float washShade(){
          vec3 uv = .5 + .5*washClip;
          uv.z -= .00019;
          vec3 t = vec3(.55*washPixel,0.);
          float lit = .25*(texture(washDepth,uv+t)+texture(washDepth,uv-t)
            +texture(washDepth,uv+vec3(t.x,-t.y,0.))+texture(washDepth,uv+vec3(-t.x,t.y,0.)));
          return mix(lit,1.,smoothstep(.84,1.,abs(washClip.y)));
        }
      `+shader.fragmentShader.replace('#include <lights_fragment_begin>',chunk)
    }
    mat.needsUpdate = true
  }
  const scratch = new T.Scene()
  scratch.overrideMaterial = new T.MeshDepthMaterial({side:T.DoubleSide,colorWrite:false})
  let last, heading
  function bake(land,posts,direction) {
    if (last === land && heading?.equals(direction)) return false
    const eye = pageCamera(direction)
    const {group,prepare} = land.userData.instances
    prepare(eye,true)
    const home = posts.parent, old = renderer.getRenderTarget()
    scratch.add(group,posts)
    try {
      renderer.setRenderTarget(target)
      renderer.render(scratch,eye)
      uniforms.washSpace.value.multiplyMatrices(eye.projectionMatrix,eye.matrixWorldInverse)
      last = land
      heading = direction.clone()
    } finally {
      renderer.setRenderTarget(old)
      land.add(group)
      home.add(posts)
    }
    return true
  }
  return {bind,bake}
}

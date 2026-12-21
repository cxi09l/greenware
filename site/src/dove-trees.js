import * as T from 'three'

// Complementary coverage on both sides of a 16 m transition. Interleaved
// pixel noise is stable in screen space and works with depth writes.
const blend=`
  float distanceToTree=length(vViewPosition);
  float handoff=smoothstep(151.,167.,distanceToTree);
  float threshold=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.00584))));
`
const configured=new WeakSet()
function coverage(mat,card){
  if(configured.has(mat))return
  configured.add(mat)
  const prev=mat.onBeforeCompile, key=mat.customProgramCacheKey()
  mat.customProgramCacheKey=()=>key+(card?'-card':'-tree')
  mat.onBeforeCompile=function(shader,renderer){
    prev.call(this,shader,renderer)
    // View-space position is already available in the physical shader.
    if(card){
      shader.vertexShader='varying vec3 washEye;\n'+shader.vertexShader.replace(
        '#include <project_vertex>', '#include <project_vertex>\nwashEye=-mvPosition.xyz;')
      shader.fragmentShader='varying vec3 washEye;\n'+shader.fragmentShader
    }
    const test=card?'if(threshold>=handoff)discard;':'if(threshold<handoff)discard;'
    shader.fragmentShader=shader.fragmentShader.replace('#include <color_fragment>',
      '#include <color_fragment>\n'+(card?blend.replace('vViewPosition','washEye'):blend)+test)
  }
}

// A road has two viewing directions. Project each of the twelve repeated
// tree placements along the road once. The same cutout reads from either end.
export function treeCards(renderer,stations){
  stations.updateMatrixWorld(true)
  const p=[],uv=[],tri=[],variants=new Map()
  const side=7, size=160
  const atlas=new T.WebGLRenderTarget(size*4,size*3,{depthBuffer:true})
  const camera=new T.OrthographicCamera(-side/2,side/2,side/2,-side/2,.1,24)
  camera.position.x=-10
  camera.lookAt(0,0,0)
  const world=new T.Scene(),color=new T.Color()
  const old=renderer.getRenderTarget(), alpha=renderer.getClearAlpha(),auto=renderer.autoClear
  renderer.getClearColor(color)
  try{
    renderer.setClearColor(0,0)
    renderer.setRenderTarget(atlas)
    renderer.clear()
    renderer.autoClear=false
    for(const tile of stations.children) for(const node of tile.children){
      if(!node.name.startsWith('joshua'))continue
      const key=[((tile.position.x/40)%4+4)%4,node.name].join('-')
      const center=new T.Box3().setFromObject(node).getCenter(new T.Vector3())
      if(!variants.has(key)){
        const k=variants.size
        const x=k%4,y=Math.floor(k/4)
        variants.set(key,{x,y})
        const copy=node.clone()
        node.matrixWorld.decompose(copy.position,copy.quaternion,copy.scale)
        copy.position.sub(center)
        copy.traverse(o=>{
          if(!o.isMesh)return
          const m=o.material
          o.material=new T.MeshBasicMaterial({map:m.map,color:m.color,vertexColors:m.vertexColors,side:T.DoubleSide})
          o.material.color.multiplyScalar(.66)
          o.castShadow=false
        })
        world.add(copy)
        atlas.viewport.set(x*size,y*size,size,size)
        renderer.setRenderTarget(atlas)
        renderer.render(world,camera)
        world.remove(copy)
        copy.traverse(o=>{if(o.isMesh)o.material.dispose()})
      }
      const {x,y}=variants.get(key),base=p.length/3
      for(const [a,b] of [[0,0],[1,0],[1,1],[0,1]]){
        p.push(center.x,center.y+(b-.5)*side,center.z+(a-.5)*side)
        uv.push((x+a)/4,(y+b)/3)
      }
      tri.push(base,base+1,base+2,base,base+2,base+3)
      node.traverse(o=>{if(o.isMesh)coverage(o.material,false)})
    }
  }finally{
    renderer.autoClear=auto
    renderer.setClearColor(color,alpha)
    renderer.setRenderTarget(old)
  }
  const g=new T.BufferGeometry()
  g.setAttribute('position',new T.Float32BufferAttribute(p,3))
  g.setAttribute('uv',new T.Float32BufferAttribute(uv,2))
  g.setIndex(tri)
  const mat=new T.MeshBasicMaterial({map:atlas.texture,side:T.DoubleSide,alphaTest:.25})
  coverage(mat,true)
  const cards=new T.Mesh(g,mat)
  cards.name='Joshua silhouettes'
  return cards
}

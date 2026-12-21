import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

// A low-frequency desert environment for the metal and clear coat. The moving
// highlights come from the sun. No extra scene render or per-frame cube map.
function desertLight() {
  const w=256,h=128,data=new Uint16Array(w*h*4)
  for(let y=0;y<h;y++) for(let x=0;x<w;x++) {
    const a=x/w*2*Math.PI, altitude=Math.sin((y/h-.5)*Math.PI)
    const ridge=.045+.024*Math.sin(7*a)+.009*Math.sin(23*a)
    const sky=altitude>ridge
    const gain=sky?Math.exp(-3*altitude):.12*Math.sin(6*a)
    const rgb=sky?[.15+.96*gain,.38+.68*gain,.84+.18*gain]
      :altitude>-.04?[.17,.115,.09]:[.48+gain,.29+gain,.15+gain]
    data.set([...rgb,1].map(T.DataUtils.toHalfFloat),4*(x+w*y))
  }
  const env=new T.DataTexture(data,w,h,T.RGBAFormat,T.HalfFloatType)
  env.mapping=T.EquirectangularReflectionMapping
  env.needsUpdate=true
  return env
}

// The first workshop export used two straight spars running through the foam.
// Fit bent subframe tubes on that export only. The revised GLB has its own pan.
function lowerSpars(frame) {
  const tube=frame.children.find(o=>o.material?.name==='frame')
  if(!tube || frame.children.some(o=>o.material?.name==='silvered'))return
  const g=tube.geometry, p=g.attributes.position, ix=g.index.array
  const v=new T.Vector3(), q=new T.Vector3()
  const shapes=[]
  const remove=new Set()
  for(const side of [-1,1]){
    const axis=new T.Line3(new T.Vector3(-.64,.81,side*.097),new T.Vector3(.408,.928,side*.087))
    for(let i=0;i<p.count;i++){
      v.fromBufferAttribute(p,i)
      if(Math.abs(axis.closestPointToPoint(v,true,q).distanceTo(v)-.024)<.00001)remove.add(i)
    }
    const path=new T.CatmullRomCurve3([[-.67,.784,.084],[-.52,.744,.103],[-.36,.704,.098],[-.17,.702,.082],[.08,.73,.079],[.37,.877,.05]].map(([x,y,z])=>new T.Vector3(x,y,side*z)))
    shapes.push(new T.TubeGeometry(path,24,.018,10,false))
  }
  const keep=[]
  for(let i=0;i<ix.length;i+=3){
    if(!remove.has(ix[i]) || !remove.has(ix[i+1]) || !remove.has(ix[i+2]))keep.push(ix[i],ix[i+1],ix[i+2])
  }
  if(ix.length-keep.length!==264)return
  g.setIndex(keep)
  frame.add(new T.Mesh(mergeGeometries(shapes),tube.material))
}

export function finishBike(bike) {
  const mat=new T.MeshPhysicalMaterial({
    name:'Kestrel finishes',vertexColors:true,envMap:desertLight(),envMapIntensity:.74,
    metalness:1,roughness:1,clearcoat:1,clearcoatRoughness:.25
  })
  mat.onBeforeCompile=shader=>{
    shader.vertexShader='attribute vec3 finish; varying vec3 coat,localPoint;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\ncoat=finish;localPoint=position;')
    shader.fragmentShader=`varying vec3 coat,localPoint;
      float surfaceGrain(vec3 cell){
        vec3 v=fract(cell*.1031);
        v+=dot(v,v.yzx+33.33);
        return fract((v.x+v.y)*v.z)-.5;
      }
      float mottling(vec3 p){
        vec3 a=floor(p), t=fract(p); t=t*t*(3.-2.*t);
        vec3 u=vec3(1.,0.,0.);
        return mix(mix(mix(surfaceGrain(a),surfaceGrain(a+u),t.x),
          mix(surfaceGrain(a+u.yxz),surfaceGrain(a+u+u.yxz),t.x),t.y),
          mix(mix(surfaceGrain(a+u.zyx),surfaceGrain(a+u+u.zyx),t.x),
          mix(surfaceGrain(a+u.yzx+u.yxz),surfaceGrain(a+1.),t.x),t.y),t.z);
      }
    `+shader.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
      float paint=1.-step(.4,abs(coat.z-1.));
      float leather=1.-step(.4,abs(coat.z-2.));
      float lens=step(2.5,coat.z);
      vec3 grid=localPoint*mix(vec3(850.),vec3(420.,950.,1050.),leather);
      float grain=surfaceGrain(floor(grid))*(1.-smoothstep(.5,2.,length(fwidth(grid))));
      float dirt=mottling(localPoint*17.)*.65+mottling(localPoint*57.)*.35;
      float wear=mottling(localPoint*vec3(93.,10.,38.));
      float brushed=mottling(localPoint*vec3(66.,620.,54.))*(1.-smoothstep(.0006,.003,length(fwidth(localPoint))));
      float dust=clamp(.42-.47*localPoint.y+.38*dirt+.12*wear,.02,.5)*(1.-lens);
      float rib=leather*pow(.5+.5*cos(localPoint.x*189.),12.)*smoothstep(.14,.23,-localPoint.x);
      diffuseColor.rgb*=1.+grain*(.13+paint*.16+leather*.47)+dirt*.24+brushed*.22*coat.y+wear*.11-rib*.37;
      diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.24,.124,.058),dust*.54);
      diffuseColor.rgb+=vec3(.08,.047,.028)*leather*(.42+wear)*smoothstep(.77,.86,localPoint.y);
      diffuseColor.rgb+=paint*.05*smoothstep(.28,.4,wear)*(.5+grain);

      totalEmissiveRadiance+=lens*diffuseColor.rgb*.6;
    `).replace('#include <roughnessmap_fragment>',`#include <roughnessmap_fragment>
      roughnessFactor=clamp(coat.x+dust*.48+wear*.135+dirt*.16+grain*(.11+leather*.32)+brushed*.24+rib*.18,.045,1.);
    `).replace('#include <metalnessmap_fragment>',`#include <metalnessmap_fragment>
      metalnessFactor=coat.y*(1.-dust*.86);
    `).replace('#include <lights_physical_fragment>',`#include <lights_physical_fragment>
      material.clearcoat *= (.67*paint+.4*lens)*(1.-dust);
    `)
  }
  // Merge by rigid frame only. A wheel keeps its own origin and hinge.
  const front=bike.getObjectByName('roll_front'), rear=bike.getObjectByName('roll_rear')
  lowerSpars(front.parent)
  for(const node of [front.parent,front,rear]) {
    const parts=node.children.filter(o=>o.isMesh)
    if (!parts.length) continue
    const pieces=parts.map(o=>{
      const g=o.geometry.clone(),m=o.material
      o.updateMatrix()
      g.applyMatrix4(o.matrix)
      for(const attr of Object.keys(g.attributes))if(!['position','normal'].includes(attr))g.deleteAttribute(attr)
      const count=g.attributes.position.count
      const tint=new T.BufferAttribute(new Float32Array(3*count),3)
      const finish=new T.BufferAttribute(new Float32Array(3*count),3)
      const type=({tank:1,saddle:2,stop:3,lens:3})[m.name]||0
      for(let i=0;i<count;i++) {
        tint.setXYZ(i,m.color.r,m.color.g,m.color.b)
        finish.setXYZ(i,m.roughness,m.metalness,type)
      }
      g.setAttribute('color',tint)
      g.setAttribute('finish',finish)
      return g
    })
    const mesh=new T.Mesh(mergeGeometries(pieces),mat)
    mesh.name='Motorcycle'
    mesh.castShadow=mesh.receiveShadow=true
    node.remove(...parts)
    node.add(mesh)
  }
}

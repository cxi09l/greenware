import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

// The screen cannot supply what is behind the camera. Both pieces of glass
// sample overlapping fields of a single rear camera with reversed handedness.
export function mirrorUV(side,u,v) {
  return [.5+.202*side-.26*u,.5+.46*v]
}

export function mirrors(bike, phone=false) {
  const eye=new T.PerspectiveCamera(39,2,.12,660)
  // See the 500 m sky dome. The batch filter limits rear geometry to 77 m.
  eye.userData.rear=true
  const target=new T.WebGLRenderTarget(phone?256:512,phone?128:256,{type:T.HalfFloatType})
  const faces=[]
  const chrome=[]
  const cameraPos=new T.Vector3(), aim=new T.Vector3()
  const frame=bike.getObjectByName('roll_front').parent
  const legacy=!frame.children.some(o=>o.material?.name==='silvered')
  for (const s of [-1,1]) {
    const center=legacy?new T.Vector3(.362,1.26,-.362*s):new T.Vector3(.345,1.261,-.389*s)
    const normal=legacy?new T.Vector3(-1,0,0):new T.Vector3(-1,.095,.18*s).normalize()
    const radius=legacy ? .054 : .0585
    const rot=new T.Quaternion().setFromUnitVectors(new T.Vector3(0,0,1),normal)
    const face=new T.CircleGeometry(radius,48)
    const uv=face.attributes.uv
    // Local X points towards the bike's right after rotating +Z onto -X.
    for(let i=0;i<uv.count;i++) uv.setXY(i,...mirrorUV(s,uv.getX(i)*2-1,uv.getY(i)*2-1))
    const origin=center.clone().addScaledVector(normal,legacy ? .001 : .006)
    faces.push(face.applyQuaternion(rot).translate(...origin.toArray()))
    chrome.push(new T.TorusGeometry(radius+.001,.00165,6,48).applyQuaternion(rot).translate(...origin.toArray()))
    if(legacy) {
      // The original GLB has stays crossing the reflective surface. Replace
      // only triangles belonging to each stay, leaving the bar and cap intact.
      const a=new T.Vector3(.324,1.113,-.232*s),b=new T.Vector3(.374,1.256,-.364*s)
      const line=new T.Line3(a,b),v=new T.Vector3(),q=new T.Vector3()
      for(const mesh of frame.children.filter(o=>o.material?.name==='gunmetal')) {
        const g=mesh.geometry, idx=g.index.array, keep=[]
        const stay=i=>{
          v.fromBufferAttribute(g.attributes.position,i)
          return line.closestPointToPoint(v,true,q).distanceTo(v)<.0071
        }
        for(let j=0;j<idx.length;j+=3) {
          if(!(stay(idx[j]) && stay(idx[j+1]) && stay(idx[j+2])))keep.push(idx[j],idx[j+1],idx[j+2])
        }
        g.setIndex(keep)
      }
      const path=new T.CatmullRomCurve3([a,new T.Vector3(.386,1.166,-.26*s),new T.Vector3(.412,1.22,-.314*s),new T.Vector3(.392,1.26,-.362*s)])
      chrome.push(new T.TubeGeometry(path,16,.006,8,false))
    }
  }
  const metal=new T.Mesh(mergeGeometries(chrome),new T.MeshStandardMaterial({color:0xd2d6db,metalness:.86,roughness:.16,name:'rim'}))
  frame.add(metal)
  const glass=new T.Mesh(mergeGeometries(faces),new T.MeshBasicMaterial({map:target.texture,color:0xe4f5ff}))
  glass.name='Mirrors'
  // Parent above the rigid mesh groups so the camera feed stays independent.
  bike.add(glass)
  const last=new T.Vector3(Infinity,0,0)
  let rotation,previous,lit,turn=0
  // An upright phone rarely has either mirror on screen.
  const at=new T.Vector3()
  function inView(camera) {
    camera.updateMatrixWorld()
    return [-1,1].some(side=>{
      at.set(.35,1.26,-.38*side).applyMatrix4(bike.matrixWorld).project(camera)
      return Math.abs(at.x)<1.2 && Math.abs(at.y)<1.2 && at.z<1
    })
  }
  return function update(renderer,scene,road,camera,dome,sun) {
    const direction=dome.material.uniforms.s.value
    bike.updateMatrixWorld()
    cameraPos.copy(camera.position)
    bike.worldToLocal(cameraPos)
    // A phone shows each mirror a few millimetres wide: skip them from behind and refresh every third frame.
    if(cameraPos.x>.62 || cameraPos.length()>(phone ? 3.7 : 9)) return
    if(phone && (!inView(camera) || previous===road && turn++%3)) return
    if (previous===road && last.distanceToSquared(bike.position)<.0025 &&
        rotation===bike.rotation.y && lit===direction.x) return
    last.copy(bike.position)
    rotation=bike.rotation.y
    previous=road
    lit=direction.x
    eye.position.set(.34,1.28,0).applyMatrix4(bike.matrixWorld)
    eye.lookAt(aim.set(-10,.54,0).applyMatrix4(bike.matrixWorld))
    const old=renderer.getRenderTarget(), auto=renderer.shadowMap.autoUpdate
    const domeX=dome.position.x
    const intensity=sun?.shadow.intensity
    if(sun)sun.shadow.intensity=0
    bike.visible=false
    try {
      dome.position.x=eye.position.x
      road.userData.instances.prepare(eye,false,true)
      renderer.shadowMap.autoUpdate=false
      renderer.setRenderTarget(target)
      renderer.render(scene,eye)
    } finally {
      renderer.setRenderTarget(old)
      renderer.shadowMap.autoUpdate=auto
      if(sun)sun.shadow.intensity=intensity
      bike.visible=true
      dome.position.x=domeX
    }
  }
}

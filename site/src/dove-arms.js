import * as T from 'three'

export const cockpitView={back:.105,height:1.555,down:.335,fov:76}

// Use the same skinned vertices, bones, textures and grip targets in both
// views. Keep the avatar and shadow intact. In the cockpit only, sweep
// the upper arms back below the eye so their open ends can't frame the road.
export function cockpitArms(scene) {
  const parts=[]
  scene.traverse(mesh=>{
    if(!mesh.isSkinnedMesh)return
    const all=mesh.geometry
    const {skinIndex,skinWeight,position}=all.attributes
    const limb=mesh.skeleton.bones.map(b=>/arm|elbow|hand|thumb|index|middle|ring|little/.test(b.name))
    const belongs=new Uint8Array(position.count)
    for(let i=0;i<position.count;i++){
      let weight=0
      for(let j=0;j<4;j++){
        if(limb[skinIndex.getComponent(i,j)])weight+=skinWeight.getComponent(i,j)
      }
      belongs[i]=Number(weight>.42)
    }
    const indices=[]
    const source=all.index?.array
    for(let j=0;j<(source?.length??position.count);j+=3){
      const a=source?.[j]??j,b=source?.[j+1]??j+1,c=source?.[j+2]??j+2
      if(belongs[a]+belongs[b]+belongs[c]>=2)indices.push(a,b,c)
    }
    const arms=new T.BufferGeometry()
    for(const [key,attribute] of Object.entries(all.attributes))arms.setAttribute(key,attribute)
    arms.setIndex(indices)
    const full=mesh.material
    const first=indices.length ? full.clone() : full
    if(first!==full){
      const compile=full.onBeforeCompile, key=full.customProgramCacheKey()
      first.customProgramCacheKey=()=>key+'-cockpit'
      first.onBeforeCompile=function(shader,renderer){
        compile.call(this,shader,renderer)
        // Rest X runs along the arms. After skinning +Z faces forward. The
        // grips, fingers and guard retain their exact third-person pose.
        shader.vertexShader=shader.vertexShader.replace('#include <skinning_vertex>',`
          #include <skinning_vertex>
          float shoulder=1.-smoothstep(.285,.635,abs(position.x));
          transformed.yz-=vec2(.19,.30)*shoulder;
        `)
      }
    }
    parts.push({mesh,arms,all,full,view:first})
  })
  return first=>{
    for(const {mesh,arms,all,full,view} of parts){
      mesh.material=first?view:full
      mesh.geometry=first?arms:all
      mesh.visible=!first||arms.index.count!==0
    }
  }
}

export function facing(angle,dx,dz,dt){
  if(Math.hypot(dx,dz)<1e-6)return angle
  const difference=Math.atan2(dz,dx)-angle
  return angle+Math.atan2(Math.sin(difference),Math.cos(difference))*(1-Math.exp(-15*dt))
}
// Approach from a wheel end by walking around it, then along the side.
// Keep the subject centred through the transfer from root to rig motion.
export function approachBike(start,side){
  const stop=new T.Vector3(-.37,0,.55*side)
  const via=start.z*side<.5 ? new T.Vector3(start.x,0,stop.z) : start
  const turn=start.distanceTo(via),length=turn+via.distanceTo(stop)
  const walk=length>.04?length/1.74:0
  function step(root,progress){
    const d=progress*length
    const first=d<turn
    const from=first?start:via,to=first?via:stop
    root.position.lerpVectors(from,to,first?d/turn:(d-turn)/(length-turn))
    const facing=stop.x<via.x && side<0 && stop.z===via.z ? -Math.PI : Math.atan2(stop.z-via.z,stop.x-via.x)
    const around=Math.atan2(via.z-start.z,via.x-start.x)
    const yaw=turn?T.MathUtils.lerp(around,facing,T.MathUtils.smoothstep(d,turn-.15,turn+.15)):facing
    root.rotation.set(0,-yaw*(1-T.MathUtils.smoothstep(progress,.68,1)),0)
  }
  return {walk,length,stop,step}
}

import * as T from 'three'

// The supplied GLB looks along +Z. Work in that coordinate system, independently
// of the host's current parent, bank, heading and floating origin.
const V=T.Vector3, Q=T.Quaternion
const {clamp}=T.MathUtils
const up=new V(0,1,0)
const unit=x=>clamp(x,0,1)

function poseTracks(gltf) {
  const clips=['Stand','Walk','Run','Guard'].map(name=>{
    const clip=gltf.animations.find(c=>c.name===name)
    if(!clip)throw Error('Missing figure clip '+name)
    return {duration:clip.duration,tracks:new Map(clip.tracks.map(t=>[t.name,t.createInterpolant()]))}
  })
  const rows=[]
  for(const name of new Set(clips.flatMap(c=>[...c.tracks.keys()]))){
    const [id,channel]=name.split('.')
    const bone=gltf.scene.getObjectByName(id)
    const value=bone[channel],rest=value.clone()
    const [stand,walk,run,guard]=clips.map(({duration,tracks})=>{
      const track=tracks.get(name),temp=rest.clone()
      return track?t=>temp.fromArray(track.evaluate(t*duration)):()=>rest
    })
    const mix=channel==='position'?'lerp':'slerp'
    const grip=/(thumb|index|middle|ring|little)/.test(id)
    const seated=stand(0).clone()
    if(grip)seated[mix](guard(0),.79)
    rows.push({id,grip,value,stand,walk,run,mix,seated})
  }
  return {
    seat(){for(const row of rows)row.value.copy(row.seated)},
    grasp(t,sign){
      for(const row of rows)if(row.grip){
        const near=row.id.includes(sign>0?'left':'right')
        row.value.slerp(row.seated,ease(t,near ? .16 : .28,near ? .245 : .37))
      }
    },
    step(t,blend,run){
      for(const row of rows){
        const {value,stand,walk,run:sprint,mix}=row
        value.copy(walk(t))
        if(run>0)value[mix](sprint(t),run)
        if(blend<1)value[mix](stand(t),1-blend)
      }
    }
  }
}

// Scratch poses live in the figure's frame. Reading Object3D.matrixWorld here
// would also include the motorcycle and the host camera's world origin.
function skeleton(scene){
  const frames=new Map()
  const identity={q:new Q(),p:new V()}
  function frame(bone){
    if(bone===scene)return identity
    if(frames.has(bone))return frames.get(bone)
    const parent=frame(bone.parent), p=new V(), q=new Q()
    const f={bone,parent,p,q,local:bone.quaternion.clone(),
      update(){
        p.copy(bone.position).applyQuaternion(parent.q).add(parent.p)
        q.multiplyQuaternions(parent.q,bone.quaternion)
      },
      aim(target){
        bone.quaternion.copy(parent.q).invert().multiply(target)
        this.update()
      }
    }
    f.update()
    f.rest=q.clone()
    frames.set(bone,f)
    return f
  }
  return name=>{
    const joint=scene.getObjectByName(name)
    if(!joint)throw Error('Missing rider joint '+name)
    return frame(joint)
  }
}

function chain(upper,lower,tip,proximal,distal,isArm){
  const a=lower.bone.position.length(),b=tip.bone.position.length()
  const axis=new V(),normal=new V(),joint=new V(),goal=new V()
  const x=new V(),y=new V(),z=new V(),basis=new T.Matrix4()
  const rotation=new Q(),partial=new Q(),twist=new Q()
  const proximalRest=upper.local.clone().invert(),distalRest=lower.local.clone().invert()
  function helper(target,driver,inv){
    // Share half the local rotation change with the adjacent corrective bone.
    rotation.multiplyQuaternions(driver.bone.quaternion,inv)
    target.bone.quaternion.identity().slerp(rotation,.5).multiply(target.local)
  }
  function segment(link,child,reference){
    y.subVectors(child,link.p).normalize()
    x.crossVectors(y,reference).normalize()
    z.crossVectors(x,y)
    return rotation.setFromRotationMatrix(basis.makeBasis(x,y,z))
  }
  return (anchor,contact,orientation,pole)=>{
    // Convert the desired grip/sole contact into a wrist/ankle goal before IK.
    goal.copy(contact).applyQuaternion(orientation).negate().add(anchor)
    upper.update()
    const range=axis.subVectors(goal,upper.p).length()
    axis.normalize()
    const d=clamp(range,Math.abs(a-b)+1e-6,a+b-1e-6)
    const k=(a*a-b*b+d*d)/(2*d)
    normal.copy(pole).addScaledVector(axis,-axis.dot(pole)).normalize()
    joint.copy(upper.p).addScaledVector(axis,k)
      .addScaledVector(normal,Math.sqrt(Math.max(0,a*a-k*k)))
    if(isArm){
      // Aim the inside of the elbow along the bend, sharing pronation with the wrist.
      normal.subVectors(joint,goal)
      upper.aim(segment(upper,joint,normal))
      lower.update()
      normal.subVectors(upper.p,joint)
      partial.copy(segment(lower,goal,normal)).multiply(twist.setFromAxisAngle(up,Math.PI))
      normal.set(0,0,1).applyQuaternion(orientation)
      lower.aim(partial.slerp(segment(lower,goal,normal),.67))
    }else{
      // Transport the original boot and trouser axes without a knee-axis flip.
      y.copy(up).applyQuaternion(upper.rest)
      upper.aim(rotation.setFromUnitVectors(y,normal.subVectors(joint,upper.p).normalize()).multiply(upper.rest))
      lower.update()
      y.copy(up).applyQuaternion(lower.rest)
      lower.aim(rotation.setFromUnitVectors(y,normal.subVectors(goal,lower.p).normalize()).multiply(lower.rest))
    }
    tip.aim(orientation)
    helper(proximal,upper,proximalRest)
    helper(distal,lower,distalRest)
  }
}

// The mount is a pure function of progression, so reversing the same curve
// dismounts without carrying state from the previous clip. Positions in the
// following paths are lateral distance on approach side, elevation and forward.
function ease(t,a,b){
  const f=unit((t-a)/(b-a))
  return f*f*(3-2*f)
}

function track(t,keys){
  if(t<=keys[0][0])return keys[0].slice(1)
  if(t>=keys.at(-1)[0])return keys.at(-1).slice(1)
  const i=keys.findIndex(row=>t<row[0])-1
  const a=keys[i],b=keys[i+1],prev=keys[i-1]||a,next=keys[i+2]||b
  const h=b[0]-a[0],u=(t-a[0])/h,v=1-u
  return a.slice(1).map((value,j)=>{
    const k=j+1
    const m=prev===a?0:h*(b[k]-prev[k])/(b[0]-prev[0])
    const n=next===b?0:h*(next[k]-a[k])/(next[0]-a[0])
    return value*v*v*(1+2*u)+b[k]*u*u*(1+2*v)+u*v*(v*m-u*n)
  })
}

// Time, sole contact in the bike frame, toe-down angle, knee pole direction.
const crossing=[
  [0,   .43,0,-.52,0,  .08,-.15,1],
  [.16, .43,0,-.52,0,  .56,-.15,1],
  [.35, .43,0,-.52,0,  .79,-.15,1],
  [.41, .43,.17,-.55,.20, .06,-.15,.97],
  [.47, .605,.62,-.982,.58, -.55,-.30,.95],
  [.54, .39,1.06,-1.147,.70, -1,-.31,.82],
  [.62, 0,1.09,-1.12,.49, -1,-.12,.45],
  [.71,-.42,.94,-.94,.39,-1,-.13,.48],
  [.78,-.48,.66,-.65,.22,-.86,.06,.64],
  [.87,-.32,.46,-.29,.045,-.6,-.10,.94],
  [.922,-.22,.401,-.174,0,-.545,-.15,1]
]

// Time, hip position, pelvic yaw, chest inclination, lean toward centre.
const transfer=[
  [0,.55,.98,-.319,0,0,0],
  [.034,.55,.98,-.319,0,.15,.06],
  [.134,.524,.897,-.355,-.25,.57,.29],
  [.238,.421,.92,-.266,-.55,.885,.47],
  [.344,.34,.916,-.26,-.69,.99,.56],
  [.461,.237,1.121,-.251,-.86,1.11,.44],
  [.599,.118,1.206,-.277,-.99,1.23,.24],
  [.702,.043,1.192,-.261,-.64,1.15,.08],
  [.83,.009,1.127,-.275,-.15,.892,0],
  [.938,0,1.032,-.315,0,.52,0],
  [1,0,1.028,-.31,0,.43,0]
]

function rigSide(joint,name,s){
  const bone=part=>joint(name+'_'+part)
  const shoulder=bone('shoulder'),foot=bone('foot')
  const solveArm=chain(bone('upper_arm'),bone('lower_arm'),bone('hand'),
    joint('cap_roll_'+name),joint('elbow_roll_'+name),true)
  const solveLeg=chain(bone('upper_leg'),bone('lower_leg'),foot,
    joint('hip_roll_'+name),joint('knee_roll_'+name),false)
  // Grip follows the swept bar. Local hand +Y points along the palm, and
  // opposite X axes on the two hands close the fingers below the knuckles.
  const grip=new V(.32*s,1.11,.30)
  const gripOffset=new V(-.038*s,.102,.004)
  const palm=new Q().setFromEuler(new T.Euler(.09,.25*s,0,'YXZ'))
    .multiply(new Q().setFromRotationMatrix(new T.Matrix4().makeBasis(
      new V(0,s,0),new V(0,0,1),new V(s,0,0))))
  const peg=new V(.22*s,.401,-.174)
  const sole=new V(-.012*s,-.113,.084).applyQuaternion(foot.rest.clone().invert())
  const boot=new Q().setFromAxisAngle(new V(1,0,0),.09).multiply(foot.rest)
  const knee=new V(.545*s,-.15,1),elbow=new V()
  const hand=bone('hand'),arm=bone('upper_arm'),forearm=bone('lower_arm')
  const hip=bone('upper_leg'),shin=bone('lower_leg')
  const q=new Q(),toeTarget=new V(),shoe=new Q(),bend=new V(),handTarget=new V()
  const idle=[shoulder,arm,forearm,hand,joint('cap_roll_'+name),joint('elbow_roll_'+name),
    hip,shin,foot,joint('hip_roll_'+name),joint('knee_roll_'+name)]
  for(const f of idle)f.idle=f.bone.quaternion.clone()
  const idleFoot=new V(),idleRotation=new Q(),idleHand=new V(),initialPalm=new Q()
  const empty=new V(),targetWrist=gripOffset.clone().applyQuaternion(palm).negate().add(grip)
  const shift=new V(),swingAxis=new V(1,0,0)
  function capture(){
    for(const f of idle){
      f.update()
      f.idle.copy(f.bone.quaternion)
    }
    idleFoot.copy(sole).applyQuaternion(foot.q).add(foot.p)
    idleRotation.copy(foot.q)
    idleHand.copy(hand.p)
    initialPalm.copy(hand.q)
  }
  function mount(t,nearSign){
    const near=s===nearSign
    const reach=near?ease(t,0,.259):ease(t,0,.365)
    const support=ease(t,0,.014)
    const settle=ease(t,.75,1)
    const push=ease(t,.19,.43)*(1-settle)
    shoulder.bone.rotation.set(.025,-s*(.295+.24*push),-s*(.055+.135*push))
    shoulder.bone.quaternion.multiply(shoulder.local)
    shoulder.bone.quaternion.slerp(shoulder.idle,1-reach)
    shoulder.update()
    const reachMix=ease(t,0,.082)
    elbow.set(s*1.05*reach,-1.11*reach,-1+.31*reach)
    handTarget.copy(idleHand).add(shift.set(.55*nearSign,0,-.37)).lerp(targetWrist,reach)
    handTarget.y+=(near ? .13 : .235)*Math.sin(Math.PI*reach)
    q.copy(initialPalm).slerp(palm,ease(t,0,near ? .215 : .255))
    solveArm(handTarget,empty,q,elbow)
    for(let i=1;i<=5;i++)idle[i].bone.quaternion.slerp(idle[i].idle,1-reachMix)

    // Support-side sole travels forward around the other shin. The opposite
    // boot first draws back, clears the rear cowl, then lands on its own peg.
    shift.set(.55*nearSign,0,-.37)
    toeTarget.copy(idleFoot).add(shift)
    shoe.copy(idleRotation)
    if(near){
      const step=ease(t,.135,.326)
      const lift=Math.sin(Math.PI*step)
      toeTarget.lerp(peg,step)
      shoe.slerp(boot,step)
      toeTarget.y+=.18*lift
      toeTarget.z+=.204*lift
      bend.set(nearSign*(.05+.495*step),-.15,1)
    }else{
      const [sideways,height,behind,pitch,sidePole,upPole,frontPole]=track(t,crossing)
      const plant=ease(t,.026,.135)
      toeTarget.lerp(shift.set(.43*nearSign,0,-.52),plant)
      toeTarget.y+=.056*Math.sin(Math.PI*plant)
      const start=ease(t,.343,.428)
      const finish=ease(t,.774,.922)
      toeTarget.lerp(shift.set(sideways*nearSign,height,behind),start).lerp(peg,finish)
      shoe.slerp(boot,start).premultiply(q.setFromAxisAngle(swingAxis,pitch*start))
      bend.set(nearSign*sidePole,upPole,frontPole)
    }
    solveLeg(toeTarget,sole,shoe,bend)
    for(let i=6;i<idle.length;i++)idle[i].bone.quaternion.slerp(idle[i].idle,1-support)
  }
  function ride(roll,tuck,brake){
    shoulder.bone.rotation.set(.025,-s*(.295+.15*brake+.095*tuck),-s*(.055+.048*brake))
    shoulder.bone.quaternion.multiply(shoulder.local)
    shoulder.update()
    solveLeg(peg,sole,boot,knee)
    elbow.set(s*(1.05+.21*tuck)+roll*.25,-1.11,-.69)
    solveArm(grip,gripOffset,palm,elbow)
  }
  return {ride,capture,mount}
}

export function createFigureRider(gltf){
  const scene=gltf.scene, root=new T.Group()
  const joint=skeleton(scene)
  const motion=joint('motion')
  const trunk=['hips','spine','chest','upper_chest','neck','head'].map(joint)
  const pose=poseTracks(gltf)
  const sides=[rigSide(joint,'left',1),rigSide(joint,'right',-1)]
  root.name='Mounted figure'
  scene.rotation.y=Math.PI/2
  root.add(scene)
  scene.traverse(o=>{
    if(!o.isSkinnedMesh)return
    o.castShadow=o.receiveShadow=true
    // A cached first-pose sphere would cull parts of later poses.
    o.boundingSphere=new T.Sphere(new V(0,1,0),1.35)
  })
  const angles=new T.Euler(0,0,0,'YXZ')
  const rotation=new Q()
  function poseRide({roll=0,speed=0,brake=0}={}){
    pose.seat()
    const load=unit(brake),tuck=unit(Math.abs(speed)/34),bank=clamp(roll,-.4,.4)
    const pitch=.43+.235*tuck+.04*load
    motion.bone.position.set(0,0,0)
    motion.bone.quaternion.identity()
    motion.update()
    trunk[0].bone.position.set(-.068*bank,1.028-.003*tuck,-.31+.006*load)
    function angle(i,lean,turn,side){
      trunk[i].aim(rotation.setFromEuler(angles.set(lean,turn,side)))
    }
    angle(0,.134,-.087*bank,.087*bank)
    angle(1,pitch*.62,-.15*bank,.14*bank)
    angle(2,pitch*.89,-.2*bank,.20*bank)
    angle(3,pitch,-.25*bank,.25*bank)
    angle(4,pitch*.56,-.35*bank,-.015*bank)
    angle(5,.03+.06*tuck,-.5*bank,-.45*bank)
    for(const side of sides)side.ride(bank,tuck,load)
  }
  const hipRest=trunk[0].bone.position.clone()
  // Phase is radians. Advance by 2π per 1.21 m walking or 2.04 m running.
  function poseWalk({phase=0,blend=1,run=0}={}){
    trunk[0].bone.position.copy(hipRest)
    const turns=phase/(2*Math.PI)
    pose.step(turns-Math.floor(turns),unit(blend),unit(run))
  }
  // Record the exact clip's neutral transforms, including its asymmetric feet.
  poseWalk({phase:0,blend:0})
  motion.update()
  const neutral=trunk.map(link=>{link.update();return link.q.clone()})
  const neutralHip=trunk[0].p.clone()
  for(const side of sides)side.capture()
  function poseMount({t=0,side=-1}={}){
    if(t>=1)return poseRide()
    const sign=side<0?1:-1
    poseWalk({phase:0,blend:0})
    motion.bone.position.x+=.55*sign
    motion.bone.position.z-=.37
    if(t<=0)return
    pose.grasp(t,sign)
    const [across,height,forward,yaw,pitch,bank]=track(t,transfer)
    const lift=ease(t,0,.088)
    const move=ease(t,.18,.49)*(1-ease(t,.73,1))
    motion.bone.position.multiplyScalar(1-ease(t,0,.72))
    motion.update()
    trunk[0].bone.position.set(sign*across,height,forward).sub(motion.p)
    trunk[0].bone.position.x+=neutralHip.x*(1-lift)
    trunk[0].bone.position.y+=(neutralHip.y-.98)*(1-lift)
    trunk[0].bone.position.z+=(neutralHip.z-.051)*(1-lift)
    function bend(i,lean,turn,tilt){
      rotation.setFromEuler(angles.set(lean,turn*sign,tilt*sign))
      trunk[i].aim(rotation.slerp(neutral[i],1-lift))
    }
    bend(0,.134+.46*move,yaw,bank*.12)
    bend(1,pitch*.62,yaw*.4,bank*.58)
    bend(2,pitch*.89,yaw*.12,bank*.90)
    bend(3,pitch,0,bank)
    bend(4,pitch*.56,-.16*move,bank*.48)
    bend(5,.03+.29*move,-.31*move,0)
    for(const limb of sides)limb.mount(t,sign)
  }
  poseRide()
  return {root,poseRide,poseWalk,poseMount}
}

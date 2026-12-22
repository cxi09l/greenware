import {test} from 'node:test'
import assert from 'node:assert/strict'
import * as T from 'three'
import {batches,levelsReady,tierFor} from '../src/dove-batches.js'
import {period,pageCamera} from '../src/dove-pages.js'
import {finishBike} from '../src/dove-bike.js'

test('The same shadow texel follows the light ray and repeats every fourth section',()=>{
  for(const dir of [new T.Vector3(-43,26,32),new T.Vector3(44,47,22)]) {
    const eye=pageCamera(dir)
    for(const x of [-480,-20.01,-20,-19.99,140,480]) {
      const p=new T.Vector3(x,2.67,3)
      const base=p.clone().project(eye)
      const along=p.clone().addScaledVector(dir,.15).project(eye)
      const next=p.clone().add(new T.Vector3(period,0,0)).project(eye)
      assert.ok(Math.abs(along.x-base.x)<1e-6 && Math.abs(along.y-base.y)<1e-6)
      assert.ok(along.z<base.z)
      assert.ok(Math.abs(next.x-base.x-2)<1e-6)
    }
  }
})

test('Identical shrubs share draws while reflections preserve winding and culling',async()=>{
  await levelsReady
  const tiles=new T.Group()
  const mat=new T.MeshStandardMaterial({name:'resin'})
  const g=new T.SphereGeometry(.35,60,48)
  for(const x of [-1,0,1,2,100]) {
    const tile=new T.Group(), scrub=new T.Group()
    tile.position.x=x
    tile.scale.x=x%2 ? -1 : 1
    scrub.name='scrub0'
    scrub.add(new T.Mesh(g,mat))
    tile.add(scrub)
    tiles.add(tile)
  }
  const {group,prepare}=batches(tiles)
  const eye=new T.OrthographicCamera(-4,4,2,-2,.1,100)
  for(const z of [5,12,35]) {
    eye.position.z=z
    prepare(eye)
    const draws=group.children.filter(o=>o.visible)
    assert.equal(draws.length,2)
    for(const o of draws) {
      assert.equal(o.count,2)
      const m=new T.Matrix4()
      o.getMatrixAt(0,m)
      assert.ok(m.determinant()>0)
      if(tierFor('Scrub',z))assert.ok(o.geometry.index.count<g.index.count)
      else assert.equal(o.geometry,g)
    }
  }
})

test('A scene named like the bike still merges into three rigid PBR draws',()=>{
  const root=new T.Group(), body=new T.Group()
  root.name='kestrel'
  root.add(body)
  body.name='kestrel_1'
  for (const name of ['body','roll_front','roll_rear']){
    const node=name==='body'?body:new T.Group()
    if(node!==body){node.name=name;body.add(node)}
    for(const material of ['tank','saddle','steel'])node.add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial({name:material})))
  }
  finishBike(root)
  const parts=[]
  root.traverse(o=>{if(o.isMesh)parts.push(o)})
  assert.equal(parts.length,3)
  assert.equal(new Set(parts.map(o=>o.material)).size,1)
  for(const mesh of parts) {
    assert.equal(mesh.geometry.index.count,108)
    assert.equal(mesh.geometry.getAttribute('finish').getZ(0),1)
    assert.equal(mesh.geometry.getAttribute('finish').getZ(24),2)
    assert.equal(mesh.geometry.getAttribute('finish').getZ(48),0)
    assert.ok(mesh.material.isMeshPhysicalMaterial)
  }
})
import {mirrorUV,mirrors} from '../src/dove-mirrors.js'
test('The two mirrors share a rear view with reversed horizontal direction and a level horizon',()=>{
  for(const side of [-1,1]){
    const [left,y]=mirrorUV(side,-1,0), [right]=mirrorUV(side,1,0)
    assert.ok(left>right && right>0 && left<1)
    assert.equal(y,.5)
    assert.ok((mirrorUV(side,0,0)[0]-.5)*side>0)
  }
})

test('The mirror camera includes the sky at both ends, while rear batches stay limited',()=>{
  const bike=new T.Group(),frame=new T.Group(),wheel=new T.Group()
  wheel.name='roll_front'
  frame.add(wheel)
  bike.add(frame)
  const scene=new T.Scene(),camera=new T.PerspectiveCamera()
  const dome={position:new T.Vector3(),material:{uniforms:{s:{value:new T.Vector3(-43,26,32)}}}}
  let limited=false,seen=0
  const road={userData:{instances:{prepare(eye,bake,rear){limited=rear&&!bake}}}}
  const renderer={
    shadowMap:{autoUpdate:true},getRenderTarget(){return null},setRenderTarget(){},
    render(world,eye){
      assert.equal(bike.visible,false)
      assert.ok(limited && !this.shadowMap.autoUpdate)
      eye.updateMatrixWorld()
      const zenith=new T.Vector3(0,.23,-1).normalize().applyQuaternion(eye.quaternion)
      const point=eye.position.clone().addScaledVector(zenith,500).project(eye)
      assert.ok(Math.abs(point.z)<1 && Math.abs(point.y)<1)
      seen++
    }
  }
  const draw=mirrors(bike)
  for(const sign of [1,-1]){
    bike.position.x=sign*480
    bike.rotation.y=sign===1?0:Math.PI
    camera.position.x=bike.position.x-.3*sign
    draw(renderer,scene,road,camera,dome)
    assert.ok(bike.visible && renderer.shadowMap.autoUpdate)
  }
  assert.equal(seen,2)
})

import {advance,fresh,roadOrigin} from '../src/dove-drive.js'
test('Road coordinates stay local across repeated forward and reverse trips',()=>{
  for(const sign of [-1,1]) {
    const v=fresh()
    let x=-10
    for(let j=0;j<1500;j++) {
      const step=advance(v,.1,1,0,0)
      x+=sign*step.dx
      assert.ok(Math.abs(x-roadOrigin(x))<=80)
      assert.equal(roadOrigin(x)/160,Math.round(x/160))
    }
    assert.ok(Math.abs(x)>6000)
    assert.equal(v.gear,5)
    assert.ok(v.speed*3.6>176 && Math.abs(v.accel)<.01)
    advance(v,10,-1,0,0)
    assert.equal(v.speed,0)
  }
})
test('The bike banks into the turn, recovers and stays inside barriers',()=>{
  const v=fresh()
  advance(v,5,1,0,0)
  let z=advance(v,.21,1,1,0).z
  assert.ok(v.roll>0 && v.yaw>0 && z>0)
  z=advance(v,3,1,1,z).z
  assert.ok(z<=2.09)
  advance(v,3,1,0,z)
  assert.ok(Math.abs(v.roll)<.01 && Math.abs(v.yaw)<.01)
})

test('Steering taps and releases cannot kick the bike into the opposite bank',()=>{
  for(const speed of [3,12,28,52]) for(const sign of [-1,1]) for(const held of [.06,.2,.6]){
    const v=fresh()
    v.speed=speed
    const {z}=advance(v,held,0,sign,0)
    assert.ok(v.roll*sign>0 && Math.abs(v.roll)<(held<.1?.066:.236))
    let position=z
    for(let i=0;i<100;i++){
      const old=v.roll
      position=advance(v,1/60,0,0,position).z
      assert.ok(sign*v.roll>=0 && Math.abs(v.roll)<=Math.abs(old))
    }
    assert.ok(Math.abs(v.roll)<.001)
  }
})

test('Holding a steering key sustains the bank through the heading and verge limits',()=>{
  for(const sign of [-1,1]) {
    const v=fresh()
    v.speed=30
    let z=0
    for(let j=0;j<240;j++){
      const prev=v.roll
      z=advance(v,1/60,1,sign,z).z
      assert.ok(sign*(v.roll-prev)>=0)
    }
    assert.ok(sign*v.roll>.19 && sign*z>2 && sign*z<=2.09)
    advance(v,.7,1,0,z)
    assert.ok(sign*v.roll>=0 && sign*v.roll<.001)
  }
})

test('Joshua hero meshes keep all their leaves until the fog handoff',()=>{
  for (const metres of [0,7,14,18,54,100,150,167]) assert.equal(tierFor('Joshua',metres),0)
})

test('Rocks and ground keep the same indices across former distance breaks and in mirrors',async()=>{
  await levelsReady
  const tiles=new T.Group(),tile=new T.Group(),fans=new T.Group()
  tiles.add(tile)
  tile.add(fans)
  fans.name='fans'
  for(const name of ['quartz','grit']){
    fans.add(new T.Mesh(new T.SphereGeometry(1,80,64),new T.MeshStandardMaterial({name})))
  }
  const {group,prepare}=batches(tiles)
  const eye=new T.PerspectiveCamera(72,2,.04,660)
  const near=group.children.map(o=>o.geometry.index)
  assert.equal(near.length,2)
  for(const distance of [5,18,20,54,60,76,150,197]){
    eye.position.z=distance
    prepare(eye,false,distance===76)
    group.children.forEach((o,i)=>{
      assert.equal(o.count,1)
      assert.equal(o.geometry.index,near[i])
    })
  }
})

import {approachBike} from '../src/dove-arms.js'
test('Mount approaches stay outside the wheels from either end of the bike',()=>{
  const root=new T.Group()
  for(const x of [-2,1.04,1.3,2])for(const s of [-1,1]){
    const route=approachBike(new T.Vector3(x,0,s*.21),s)
    for(let i=0;i<=100;i++){
      route.step(root,i/100)
      assert.ok(Math.abs(root.position.x)>=1.04 || Math.abs(root.position.z)>=.5)
    }
    assert.ok(root.position.distanceTo(route.stop)<1e-6 && Math.abs(root.rotation.y)<1e-6)
  }
})

import {stickValue} from '../src/dove-touch.js'
test('The stick rests under a still thumb, steers finely and reaches full travel in every direction',()=>{
  assert.deepEqual(stickValue(3,-3),{x:0,y:0})
  assert.deepEqual(stickValue(0,0),{x:0,y:0})
  const up=stickValue(0,-60), across=stickValue(200,200)
  assert.ok(Math.abs(up.y-1)<1e-9 && Math.abs(up.x)<1e-9)
  assert.ok(Math.abs(Math.hypot(across.x,across.y)-1)<1e-9 && across.x>0 && across.y<0)
  const half=stickValue(26,40,true)
  assert.ok(half.x>.2 && half.x<.5 && half.y===0)
  assert.equal(stickValue(-90,0,true).x,-1)
})

import {pacer} from '../src/dove-pace.js'
test('A phone draws fewer pixels when it falls behind and more once it keeps up',()=>{
  const run=(p,ms,n)=>{for(let i=0;i<n;i++)p.frame(ms(p.ratio))}
  // Frame time that follows the pixel count settles at a ratio it can hold.
  const slow=pacer(3)
  run(slow,r=>12+7*r*r/2,2000)
  assert.ok(slow.ratio>=1 && slow.ratio<=1.25)
  const settled=slow.ratio
  run(slow,r=>12+7*r*r/2,2000)
  assert.equal(slow.ratio,settled)
  const fast=pacer(3)
  run(fast,()=>16.7,3000)
  assert.equal(fast.ratio,2)
  // Low power mode holds 30 frames a second whatever is drawn. Keep the picture sharp.
  const saver=pacer(3), start=saver.ratio
  run(saver,()=>33.3,2000)
  assert.equal(saver.ratio,start)
  assert.equal(pacer(1).ratio,1)
})

test('Partial throttle and steering give a gentler ride than full input',()=>{
  const go=(gas,turn)=>{const v=fresh();const {z}=advance(v,4,gas,turn,0);return {v,z}}
  assert.ok(go(.4,0).v.speed<go(1,0).v.speed*.8)
  assert.ok(go(1,.3).v.roll<go(1,1).v.roll && go(1,.3).v.roll>0)
  for(const turn of [-1,-.3,.3,1])assert.ok(Math.abs(advance(fresh(),20,1,turn,0).z)<=2.09)
})

import {thinLeaves} from '../src/dove-batches.js'
test('Distant trees on a phone keep whole leaves and nearby trees keep them all',()=>{
  assert.equal(tierFor('Joshua',5,true),0)
  assert.equal(tierFor('Joshua',20,true),1)
  assert.equal(tierFor('Joshua',60,true),2)
  const g=new T.BufferGeometry(), at=[], index=[]
  for(let i=0;i<30;i++){at.push(i,0,0,i+.1,0,0,i,1,0,i+.1,1,0);index.push(4*i,4*i+1,4*i+2,4*i+1,4*i+3,4*i+2)}
  g.setAttribute('position',new T.Float32BufferAttribute(at,3))
  g.setIndex(index)
  const thin=thinLeaves(g,3)
  assert.equal(thin.index.count,60)
  assert.equal(thinLeaves(g,3),thin)
  assert.equal(g.attributes.position.getX(1),Math.fround(.1))
  const p=thin.attributes.position
  assert.ok(p.getX(1)-p.getX(0)>.15 && p.getY(2)-p.getY(0)>1.5)
})

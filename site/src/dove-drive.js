// SI units. A tuned 450 twin, rider, six overall ratios and automatic shifts.
// Thrust at the contact patch competes with rolling, aero and braking loads.
const ratios=[14.8,10.5,8.1,6.65,5.8,5.12]
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x))
const damp=(a,b,k,t)=>a+(b-a)*(1-Math.exp(-k*t))
const radius=.315, mass=252, gravity=9.81
export const revs=(v,gear)=>Math.max(1450,v*ratios[gear]/radius*30/Math.PI)
export const fresh=()=>({speed:0,gear:0,throttle:0,brake:0,shift:0,yaw:0,roll:0,steering:0,dive:0,accel:0})
// Rebase by whole shadow periods so geometry, sun and contact stay in phase.
export const roadOrigin=x=>160*Math.round(x/160)

export function advance(v,seconds,drive,turn,position) {
  let dx=0,distance=0,z=position
  const steps=Math.ceil(seconds*120)
  for(let j=0;j<steps;j++) {
    const dt=seconds/steps
    v.throttle=damp(v.throttle,Math.max(0,drive),drive>0?6:16,dt)
    v.brake=damp(v.brake,Math.max(0,-drive),12,dt)
    v.shift=Math.max(0,v.shift-dt)
    const rpm=revs(v.speed,v.gear)
    if(v.shift===0 && rpm>9450 && v.gear<5){v.gear++;v.shift=.105}
    else if(v.shift===0 && rpm<4850 && v.gear>0){v.gear--;v.shift=.085}
    const engine=Math.max(3450,revs(v.speed,v.gear))
    const torque=Math.max(0,48-12*((engine-7100)/4200)**2)*clamp((11000-engine)/1300,0,1)
    const thrust=v.throttle*torque*ratios[v.gear]*.925/radius*(v.shift>0 ? .18 : 1)
    const drag=.5*1.21*.39*v.speed**2+mass*gravity*.016
    const braking=v.brake*mass*9.1+(1-v.throttle)*Math.min(1,v.speed/4)*mass*.78
    const start=v.speed
    v.speed=Math.max(0,start+(thrust-drag-braking)*dt/mass)
    v.accel=(v.speed-start)/dt
    v.dive=damp(v.dive,-.021*v.brake*clamp(v.speed/4,0,1),5,dt)
    // Smooth handlebar input independently from heading recovery. Levelling
    // the bike never commands an opposite bank when the rider lets go.
    const pace=(start+v.speed)*.5
    const limit=Math.min(.42,3.35/Math.max(1,pace))
    const edge=turn===0?1:clamp((2.09-Math.sign(turn)*z)/1.02,0,1)
    const input=turn*edge*Math.min(1,pace/3)
    v.steering=damp(v.steering,input,turn?6.4:12,dt)
    const aim=v.steering*limit
    const yawRate=(aim-v.yaw)*(turn?5.1:6.2)
    v.yaw=clamp(v.yaw+yawRate*dt,-limit,limit)
    // Road-edge assistance limits lateral travel only. A held control
    // maintains the rider's bank even after the heading reaches its target.
    const bank=turn*.192*clamp(pace/6,0,1)
    v.roll=damp(v.roll,bank,turn?5.5:8.2,dt)
    distance+=pace*dt
    dx+=pace*Math.cos(v.yaw)*dt
    z=clamp(z+pace*Math.sin(v.yaw)*dt,-2.09,2.09)
    if(Math.abs(z)>=2.09 && z*v.yaw>0)v.yaw=0
  }
  return {dx,distance,z}
}

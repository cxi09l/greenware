// Optional per-submission accounting. No queries or GPU timers on the ride.
export function measureRide(renderer, camera) {
  const panel=document.querySelector('#cost'), output=panel.querySelector('tbody')
  const fmt=n=>n.toLocaleString('en-US')
  let last=''
  return function measure(draw) {
    if (!panel.open) return draw()
    const totals=new Map(), info=renderer.info.render
    const original=renderer.renderBufferDirect
    renderer.renderBufferDirect=function(eye,world,geo,material,object,group){
      const {calls,triangles}=info
      original.call(this,eye,world,geo,material,object,group)
      if (info.calls===calls) return
      const pass=world===null?'Bike shadow':eye===camera?'Camera':eye.userData?.rear?'Mirror':world.overrideMaterial?'Fill pages':'Lighting'
      const key=pass+' · '+(object.userData.rider?'Rider':object.name||'Environment')
      const row=totals.get(key)||[0,0,0]
      row[0]+=info.calls-calls
      row[1]+=info.triangles-triangles
      row[2]=Math.max(row[2],object.isInstancedMesh?object.count:1)
      totals.set(key,row)
    }
    try {draw()} finally {renderer.renderBufferDirect=original}
    const rows=[...totals].sort((a,b)=>b[1][1]-a[1][1])
    const sum=rows.reduce((a,[,v])=>[a[0]+v[0],a[1]+v[1]],[0,0])
    rows.unshift(['Total',sum])
    const signature=JSON.stringify(rows)
    if(last===signature) return
    last=signature
    output.replaceChildren()
    for(const [key,values] of rows) {
      const tr=output.insertRow()
      for (const text of [key,...values.map(fmt)]) tr.insertCell().textContent=text
    }
  }
}

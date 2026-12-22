// Thumb controls. The left thumb steers or walks from wherever it lands. In the saddle
// the right thumb works the throttle and brake. Dragging anywhere else looks around.
import { holdButton, quietTouch, stickValue, thumbStick } from './thumb-stick.ts'
export { stickValue }

export function touchControls({act,camera}) {
  const $=id=>document.getElementById(id)
  const layer=$('touch')
  const state={x:0,y:0,gas:0,brake:0}
  let mode='view'
  const rest=thumbStick($('stick'),state,()=>mode==='ride')
  for(const key of ['gas','brake'])holdButton($(key),on=>{state[key]=Number(on)})
  $('act').onclick=act
  $('swap').onclick=camera
  $('menu').onclick=()=>{
    const open=document.body.classList.toggle('menu')
    $('menu').setAttribute('aria-expanded',String(open))
  }
  quietTouch(layer)
  function release() {
    rest()
    state.gas=state.brake=0
    for(const id of ['gas','brake'])$(id).classList.remove('held')
  }
  return {
    state,release,
    show(next) {
      mode=next
      release()
      layer.hidden=next!=='ride'&&next!=='walk'
      layer.dataset.mode=next
      document.body.classList.toggle('playing',!layer.hidden)
      document.body.classList.remove('menu')
      $('menu').setAttribute('aria-expanded','false')
    },
    offer(label) {
      const button=$('act')
      if(button.textContent!==label)button.textContent=label
      button.hidden=!label
    }
  }
}

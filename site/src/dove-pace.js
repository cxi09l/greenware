// Choose how many pixels a phone draws from the time its frames take.
const steps=[1,1.25,1.5,1.75,2]

export function pacer(most) {
  const allowed=steps.filter(s=>s<=Math.max(1,most))
  let at=allowed.length-1, sum=0, count=0, good=0, before=0, held=false, skip=20
  at=Math.min(at,2)
  let ceiling=allowed.length-1
  return {
    get ratio(){return allowed[at]},
    /** Give each frame's length in milliseconds. Returns true when the ratio changed. */
    frame(ms) {
      // A change of scene or a hidden tab says nothing about speed.
      if(held || ms>250 || skip-->0) return false
      sum+=ms
      if(++count<40) return false
      const mean=sum/count
      sum=count=0
      if(before) {
        // Fewer pixels did not help: a power-saving cap or other work sets the pace.
        if(mean>before*.93){at++;held=true;before=0;return true}
        before=0
      }
      if(mean>19.5 && at>0) {
        ceiling=at-1
        before=mean
        at--
        good=0
        skip=6
        return true
      }
      good=mean<17.6 ? good+1 : 0
      if(good>=5 && at<ceiling) {at++;good=0;skip=6;return true}
      return false
    }
  }
}

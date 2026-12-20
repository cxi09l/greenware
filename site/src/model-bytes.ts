export async function modelBytes(paths:string|string[],signal?:AbortSignal):Promise<ArrayBuffer>{
  const parts=await Promise.all([paths].flat().map(async url=>{
    const response=await fetch(url,{signal})
    if(!response.ok) throw Error('Missing model file')
    return response.arrayBuffer()
  }))
  return parts.length===1?parts[0]:new Blob(parts).arrayBuffer()
}

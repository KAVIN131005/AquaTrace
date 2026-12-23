import {ref,watch,onScopeDispose} from 'vue'
import {session} from './session'

// Keep small fields synchronous for refresh. Files may exceed the Web Storage quota.
const prefix='aquatrace:draft:'
const bucket='aquatrace-draft-images-v1'
function keyFor(screen){
  const name=session.value?.user?.name
  return name ? prefix+encodeURIComponent(name)+':'+screen : null
}
async function removeImage(url){
  if(!url)return
  try{await (await caches.open(bucket)).delete(url)}catch{}
}
export function discardDrafts(){
  try{
    for(const key of Object.keys(sessionStorage)){
      if(!key.startsWith(prefix))continue
      const url=JSON.parse(sessionStorage.getItem(key))?.image?.url
      sessionStorage.removeItem(key)
      removeImage(url)
    }
  }catch{}
}
export function useDraft(screen,fields,file,restore){
  const key=keyFor(screen)
  const status=ref('')
  let image=null,live=true,writing=false,restored=false
  onScopeDispose(()=>{live=false})
  const valid=()=>live && key && key===keyFor(screen)
  function save(){
    if(!valid())return
    try{
      sessionStorage.setItem(key,JSON.stringify({fields:fields(),image}))
      status.value=writing?'Saving image…':file.value&&!image?'Image could not be saved in this browser':'Draft saved in this tab'
    }catch{status.value='Draft storage unavailable'}
  }
  function clear(){
    removeImage(image?.url)
    image=null
    writing=false
    status.value=''
    try{sessionStorage.removeItem(key)}catch{}
  }
  async function storeFile(value){
    const previous=image
    image=null
    writing=false
    removeImage(previous?.url)
    if(!value){save();return}
    try{
      const url=new URL('/__draft__/'+crypto.randomUUID(),location.origin).href
      image={url,name:value.name,type:value.type,modified:value.lastModified}
      writing=true
      save()
      const cache=await caches.open(bucket)
      await cache.put(url,new Response(value,{headers:{'X-Created':String(Date.now())}}))
      if(image?.url!==url){await cache.delete(url);return}
      writing=false
      if(valid())save()
    }catch{
      if(file.value!==value)return
      writing=false
      image=null
      save()
      status.value='Image could not be saved in this browser'
    }
  }
  async function resume(){
    if(!valid())return
    let saved
    try{saved=JSON.parse(sessionStorage.getItem(key))}catch{status.value='Draft storage unavailable'}
    if(saved){
      restored=true
      image=saved.image
      restore(saved.fields)
      status.value='Draft restored'
      if(image){
        try{
          const hit=await (await caches.open(bucket)).match(image.url)
          if(!hit)throw Error()
          const blob=await hit.blob()
          if(!valid()||!image)return
          file.value=new File([blob],image.name,{type:image.type,lastModified:image.modified})
        }catch{image=null;status.value='Select the image again to continue.'}
      }
    }
  }
  const ready=resume()
  let initialized=false
  ready.then(()=>{initialized=true})
  watch(fields,()=>{if(initialized||image)save()},{deep:true})
  watch(file,value=>{if(initialized&&valid())storeFile(value)})
  return {status,ready,clear,restored}
}

// Remove orphaned files from closed tabs on subsequent launches.
export async function pruneImages(){
  try{
    const cache=await caches.open(bucket)
    for(const req of await cache.keys()){
      const hit=await cache.match(req)
      if(hit && Number(hit.headers.get('X-Created'))<Date.now()-7*86400000)await cache.delete(req)
    }
  }catch{}
}

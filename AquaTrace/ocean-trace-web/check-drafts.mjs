import assert from 'node:assert/strict'
import {build} from 'esbuild'
import {effectScope,ref,nextTick} from 'vue'
import {readFileSync} from 'node:fs'
import {setImmediate as settle} from 'node:timers/promises'

// Simulate two page lifecycles with the same tab storage and a local response cache.
const storage=new Map(),images=new Map()
globalThis.location=new URL('http://localhost/')
globalThis.sessionStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}
globalThis.caches={open:async()=>({
  put:async(k,v)=>images.set(k,v),match:async k=>images.get(k)?.clone(),delete:async k=>images.delete(k)
})}
globalThis.document={getElementById:()=>null}
const {outputFiles}=await build({stdin:{contents:`
  export {useWorkflow} from './src/workflow'
  export {useDraft} from './src/drafts'
  export {session} from './src/session'
`,resolveDir:process.cwd()},bundle:true,write:false,format:'esm',platform:'node',
  define:{'import.meta.env.VITE_API_BASE':'""'},external:['vue']})
const source=outputFiles[0].text.replaceAll('"vue"',JSON.stringify(import.meta.resolve('vue')))
const {useWorkflow,useDraft,session}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))
globalThis.fetch=async url=>Response.json(url.endsWith('/cases')?{id:1}:{cases:[],user:session.value.user})
session.value={user:{name:'first'}}
const mount=async()=>{
  const scope=effectScope(),patch=ref(null)
  const w=scope.run(()=>useWorkflow(false,'',patch,ref(2),ref(15)))
  do { await settle() } while(w.draftLoading.value)
  return {...w,scope,patch}
}
let w=await mount()
const file=new File([readFileSync('../data/cases/C-raw.jpg')],'C-raw.jpg',{type:'image/jpeg'})
await w.readFile({target:{files:[file]}})
w.record.value.name='Test'
w.record.value.description='Field notes'
w.stage.value=3
await settle()
assert.equal(images.size,1)
w.scope.stop()
session.value.user.name='other'
const other=await mount()
assert.equal(other.pendingFile.value,null)
assert.equal(other.record.value.name,'')
other.scope.stop()
session.value.user.name='first'
w=await mount()
assert.equal(w.stage.value,3)
assert.equal(w.record.value.description,'Field notes')
assert.deepEqual(await w.pendingFile.value.arrayBuffer(),await file.arrayBuffer())
await w.analyzeFile()
assert.equal(w.patch.value,'C')
w.clearSelection()
await nextTick()
w.scope.stop()
w=await mount()
assert.equal(w.patch.value,'C')
assert.equal(w.record.value.name,'Test')
await w.submit()
assert.equal(storage.size,0)
w.scope.stop()
const lab=async()=>{
  const scope=effectScope(),name=ref(''),selected=ref(null)
  const draft=scope.run(()=>useDraft('image',()=>({name:name.value}),selected,s=>name.value=s.name))
  await draft.ready
  return {scope,name,selected,draft}
}
let screen=await lab()
screen.name.value='Example'
screen.selected.value=file
await settle()
screen.scope.stop()
screen=await lab()
assert.equal(screen.name.value,'Example')
assert.equal(screen.selected.value.name,file.name)
screen.draft.clear()
await settle()
assert.equal(images.size,0)
assert.equal(storage.size,0)
screen.scope.stop()
console.log('Draft refresh, image bytes, account isolation, Gulf analysis, save and discard passed')

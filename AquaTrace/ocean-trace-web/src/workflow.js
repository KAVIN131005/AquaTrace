import {useDraft} from './drafts'
import {checkUpload,isTiff,fileProblem,tileMessage,imageKey} from './sarCheck'
import {request,errorDetail} from './session'
import {ref,computed,nextTick,onScopeDispose} from 'vue'
import {store} from './store'
import gulfUploads from './gulfUploads.json'

export const stages=['Dashboard','Upload SAR image','New investigation','AI Oil Spill Detection','Spill Analysis','Environmental Data','Trajectory Analysis','Historical AIS Analysis','AIS Anomaly Detection','Vessel Ranking','Investigation Results and Map']

export function useWorkflow(offline,api,patch,age,radius){
  const stage=ref(1),auth=ref({user:null,cases:[],setup:false}),accountError=ref(''),saving=ref(false)
  const caseId=ref(null),reload=ref(0)
  const record=ref({name:'',region:'Gulf of Mexico',observed:'2024-01-15T00:10',description:''})
  const currentCase=computed(()=>auth.value.cases.find(r=>r.id===caseId.value))
  const upload=ref(null),uploadError=ref(''),reading=ref(false)
  async function jump(id){
    stage.value=id
    await nextTick()
    const panel=document.getElementById('stage-'+id)
    if(!panel)return
    const bar=document.getElementById('workflow')
    const tab=bar.querySelector('[aria-current="step"]')
    if(tab)bar.scrollLeft=tab.offsetLeft-(bar.clientWidth-tab.offsetWidth)/2
    panel.style.scrollMarginTop=(bar.offsetHeight+14)+'px'
    panel.focus({preventScroll:true})
    panel.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
  }
  async function refresh(){
    auth.value=await request('')
  }
  const requestedCase=new URLSearchParams(globalThis.location?.search).get('case')
  const pendingFile=ref(null),preview=ref('')
  const restoring=ref(Boolean(!offline && requestedCase))
  const draftKey='investigation'+location.search+
    (new URLSearchParams(location.search).get('image')==='current' ? ':'+(store.activeCase?.case_id||'') : '')
  const draft=useDraft(draftKey,
    ()=>({record:record.value,patch:patch.value,age:age.value,radius:radius.value,
      stage:stage.value,result:upload.value?.case_id,caseId:caseId.value}),
    pendingFile,saved=>{
      record.value=saved.record
      patch.value=saved.patch
      age.value=saved.age
      radius.value=saved.radius
      caseId.value=saved.caseId
      if(saved.result && store.activeCase?.case_id===saved.result)upload.value=store.activeCase
      stage.value=saved.stage>3&&!patch.value&&!upload.value?3:saved.stage
    })
  const draftStatus=draft.status
  const draftLoading=ref(true)
  draft.ready.then(async()=>{
    try{
      const file=pendingFile.value
      if(!file)return
      if(isTiff(file)){
        const tile=gulfUploads[await imageKey(file)]
        if(!tile)throw Error(tileMessage)
        preview.value=api+'/api/cases/'+tile+'-raw.jpg'
      }else preview.value=URL.createObjectURL(file)
    }catch(e){clearSelection();uploadError.value=e.message}
    finally{draftLoading.value=false}
  })
  async function discard(){
    clearSelection()
    patch.value=null
    upload.value=null
    caseId.value=null
    age.value=2
    radius.value=15
    record.value={name:'',region:'Gulf of Mexico',observed:'2024-01-15T00:10',description:''}
    stage.value=1
    await nextTick()
    draft.clear()
  }
  if(!offline)refresh().then(async()=>{
    if(!requestedCase)return
    const item=auth.value.cases.find(row=>String(row.id)===requestedCase)
    if(item){
      if(draft.restored)return
      openRecord(item)
      jump(3)
    }else{
      if(draft.restored)await discard()
      accountError.value='This investigation is unavailable for the current account.'
      jump(1)
    }
  }).catch(e=>accountError.value=e.message).finally(()=>{restoring.value=false})
  async function submit(){
    if(saving.value||!patch.value||upload.value)return
    saving.value=true
    accountError.value=''
    try{
      const result=await request('/cases',{...record.value,patch:patch.value,age:age.value,radius:radius.value})
      caseId.value=result.id
      await refresh()
      await jump(4)
      draft.clear()
    }catch(e){accountError.value=e.message}
    finally{saving.value=false}
  }
  function clearSelection(){
    if(preview.value.startsWith("blob:"))URL.revokeObjectURL(preview.value)
    preview.value=''
    pendingFile.value=null
    uploadError.value=''
  }
  onScopeDispose(clearSelection)
  function openRecord(item){
    clearSelection()
    caseId.value=item.id
    record.value={name:item.name,region:item.region,observed:item.observed,description:item.description}
    patch.value=item.patch
    age.value=item.age
    radius.value=item.radius
    upload.value=null
    uploadError.value=''
    reload.value++
  }
  async function readFile(e){
    const file=e.target.files[0]
    if(!file||reading.value)return
    e.target.value=''
    clearSelection()
    patch.value=null
    caseId.value=null
    upload.value=null
    stage.value=2
    uploadError.value=fileProblem(file)
    if(uploadError.value)return
    if(isTiff(file)){
      reading.value=true
      try{
        const tile=gulfUploads[await imageKey(file)]
        if(!tile)throw Error(tileMessage)
        preview.value=offline?offline[tile+'-raw.jpg']:api+'/api/cases/'+tile+'-raw.jpg'
        pendingFile.value=file
      }catch(err){uploadError.value=err.message}
      finally{reading.value=false}
      return
    }
    pendingFile.value=file
    preview.value=URL.createObjectURL(file)
  }
  async function analyzeFile(){
    const file=pendingFile.value
    if(!file||reading.value)return
    uploadError.value=''
    reading.value=true
    try{
      const key=await imageKey(file)
      if(gulfUploads[key]){
        age.value=2
        radius.value=15
        patch.value=gulfUploads[key]
        reload.value++
        await nextTick()
        jump(4)
        return
      }
      if(offline)throw Error('Select A-raw.jpg through L-raw.jpg from data/cases. Other images require the full app.')
      await checkUpload(file,key)
      const data=new FormData()
      data.append('file',file)
      data.append('case_name',record.value.name||'Radar image analysis')
      const res=await fetch(api+'/api/investigate',{method:'POST',body:data})
      const result=await res.json()
      if(!res.ok)throw Error(errorDetail(result.detail,'Image analysis failed.'))
      caseId.value=null
      patch.value=null
      upload.value=result
      store.setCase(result)
      clearSelection()
      jump(4)
    }catch(err){uploadError.value=err.message}
    finally{reading.value=false}
  }
  return {draftStatus,draftLoading,discard,reload,restoring,stage,jump,auth,accountError,saving,record,submit,openRecord,currentCase,upload,uploadError,reading,readFile,pendingFile,preview,analyzeFile,clearSelection}
}

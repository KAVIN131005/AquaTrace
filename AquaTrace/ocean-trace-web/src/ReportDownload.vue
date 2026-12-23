<script setup>
import {ref} from 'vue'
const emit=defineEmits(['downloaded'])
const props=defineProps({record:Object,analysis:Object})
const pending=ref(false),error=ref('')
async function download(){
  const r=props.record,c=props.analysis
  const saved=r && (!c || (r.patch===c.detection.id && r.age===c.age && r.radius===c.radius))
  const path=saved ? '/workspace/cases/'+r.id+'/report'
    : '/report/'+c.detection.id+'/'+c.age+'?radius='+c.radius
  pending.value=true
  error.value=''
  try{
    const res=await fetch((import.meta.env.VITE_API_BASE||'')+'/api'+path,{credentials:'include',cache:'no-store'})
    if(!res.ok || !res.headers.get('content-type')?.includes('application/pdf')){
      error.value=res.status===401?'Sign in again to download this report.':'Report unavailable. Check the local server and retry.'
      return
    }
    const link=document.createElement('a')
    link.href=URL.createObjectURL(await res.blob())
    link.download='AquaTrace-'+(saved?'case-'+r.id:c.case_id)+'.pdf'
    link.click()
    if(saved)emit('downloaded')
    setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  }catch{error.value='Could not download the report. Check your connection and retry.'}
  finally{pending.value=false}
}
</script>
<template>
  <div class="report">
    <button type="button" :disabled="pending" @click="download">{{pending?'Preparing PDF…':'Download PDF'}}</button>
    <p v-if="error" role="alert">{{error}}</p>
  </div>
</template>
<style scoped>
.report button{border:0;border-radius:9px;padding:12px 16px;background:#78e2d3;color:#082434;cursor:pointer;font-weight:700;font-size:14px}
.report button:disabled{opacity:.7;cursor:wait}
.report p{color:#ffb2ac;font-size:13px;max-width:240px}
</style>

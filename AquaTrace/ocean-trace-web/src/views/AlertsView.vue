<script setup>
import {computed,ref,onMounted,onUnmounted} from 'vue'
import {request,session} from '../session'
const items=ref([]),error=ref(''),filter=ref('All'),loading=ref(true)
const preview=ref(false)
const samples=ref([
  ['AIS','A','Review a vessel course change near the estimated drift path.'],
  ['Investigation','B','Compare the 15 km search radius with a wider search.'],
  ['Evidence','A','Attach a radar image to document the dark patch.'],
  ['AIS','B','Check a gap in the historical vessel track.'],
  ['Report','C','The investigation PDF is ready for review.'],
  ['Investigation','A','Review the two-hour drift estimate.']
].map(([kind,tile,message],i)=>({
  id:'demo-'+i,kind,name:'Gulf tile '+tile,message,seen:i>=4
})))
const showingSamples=computed(()=>preview.value || (!loading.value && !items.value.length))
const rowsToShow=computed(()=>showingSamples.value?samples.value:items.value)
const visible=computed(()=>rowsToShow.value.filter(a=>filter.value==='All'||(filter.value==='Unread'?!a.seen:a.kind===filter.value)))
let timer,revision=0
async function refresh(){
  const version=++revision
  try{
    const rows=await request('/alerts')
    if(version!==revision || session.value?.user?.role!=='admin')return
    items.value=rows
    session.value.unread=rows.filter(a=>!a.seen&&!(session.value.user.muted??[]).includes(a.kind)).length
    error.value=''
  }catch(e){items.value=[];error.value=e.message}
  finally{loading.value=false}
}
async function mark(id){
  if(showingSamples.value){
    samples.value.find(a=>a.id===id).seen=true
    return
  }
  try{await request('/alerts/'+id+'/read',{});await refresh()}
  catch(e){error.value=e.message}
}
onMounted(()=>{refresh();timer=setInterval(refresh,30000)})
onUnmounted(()=>{revision++;clearInterval(timer)})
</script>
<template>
  <section class="library">
    <h1>Alerts &amp; notifications</h1>
    <p>Administrator inbox · Historical AIS flags indicate activity to review. They cannot establish responsibility.</p>
    <div class="bar">
      <strong v-if="showingSamples">Sample inbox · {{samples.filter(a=>!a.seen).length}} unread</strong>
      <strong v-else>{{session.unread}} unread in enabled categories</strong>
      <select v-model="filter" aria-label="Filter notifications">
        <option v-for="kind in ['All','Unread','AIS','Investigation','Evidence','Report']" :key="kind">{{kind}}</option>
      </select>
      <button v-if="items.length" @click="preview=!preview;filter='All'">{{preview?'Back to inbox':'View samples'}}</button>
      <button @click="refresh">Refresh</button>
    </div>
    <p v-if="error && items.length" role="alert">Could not update this notification.</p>
    <p v-if="showingSamples">Demo only · These examples are separate from saved cases. Read status resets when you leave this page.</p>
    <p v-if="loading">Loading notifications…</p>
    <p v-else-if="!visible.length" class="empty">No notifications in this view.</p>
    <article v-for="a in visible" :key="a.id" :class="{fresh:!a.seen}">
      <div>
        <span class="tag" :class="{pending:!a.seen}">{{a.kind}} · {{a.seen?'Read':'Unread'}}</span>
        <h2 v-if="showingSamples">Sample · {{a.name}}</h2>
        <h2 v-else>#{{a.case_id}} · {{a.name}}</h2>
        <p>{{a.message}}</p>
        <time v-if="a.created">{{a.created}} UTC</time>
      </div>
      <router-link v-if="!showingSamples" :to="{path:a.kind==='Evidence'?'/evidence':a.kind==='Report'?'/reports':'/',query:{case:a.case_id}}">Open {{a.kind==='Evidence'?'evidence':a.kind==='Report'?'report':'case'}} →</router-link>
      <button v-if="!a.seen" @click="mark(a.id)">Mark as read</button>
    </article>
  </section>
</template>

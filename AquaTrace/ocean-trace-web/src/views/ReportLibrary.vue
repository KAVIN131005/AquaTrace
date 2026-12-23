<script setup>
import SavedFiles from '../SavedFiles.vue'
import {computed,ref} from 'vue'
import {useRoute} from 'vue-router'
import {request,session} from '../session'
import ReportDownload from '../ReportDownload.vue'
const route=useRoute(),query=ref(route.query.case?'#'+route.query.case:''),status=ref('All'),error=ref('')
const rows=computed(()=>session.value.cases.filter(r=>{
  const q=query.value.trim().toLowerCase()
  const match=/^#\d+$/.test(q)?'#'+r.id===q:[r.name,r.region,r.owner,r.observed].join(' ').toLowerCase().includes(q)
  return match && (status.value==='All'||(r.generated_at?'Saved':'Pending')===status.value)
}))
async function refresh(){
  try{session.value=await request('');error.value=''}
  catch(e){error.value=e.message}
}
</script>
<template>
  <section class="library">
    <h1>Reports</h1>
    <p>Investigation PDFs, image analyses and dashboard reports are saved locally.</p>
    <div class="bar">
      <strong>{{rows.length}} investigations</strong>
      <input type="search" v-model="query" placeholder="Search name, region or #ID" aria-label="Search reports"/>
      <select v-model="status" aria-label="PDF status"><option>All</option><option>Saved</option><option value="Pending">Ready to generate</option></select>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="!session.cases.length&&!session.archive?.length" class="empty">Save an investigation on the <router-link to="/">dashboard</router-link> to generate a report.</p>
    <p v-else-if="!rows.length&&(!session.archive?.length||status==='Pending')" class="empty">No reports match these filters.</p>
    <article v-for="r in rows" :key="r.id">
      <div>
        <span class="tag" :class="{pending:!r.generated_at}">{{r.generated_at?'PDF saved · '+r.generated_at+' UTC':'Ready to generate'}}</span>
        <h2>#{{r.id}} · {{r.name}}</h2>
        <p>{{r.owner}} · Patch {{r.patch}} · {{r.age}} h · {{r.radius}} km</p>
      </div>
      <router-link :to="{path:'/',query:{case:r.id}}">Open case →</router-link>
      <ReportDownload :record="r" @downloaded="refresh"/>
    </article>
    <SavedFiles v-if="status!=='Pending'" :items="session.archive" :query="query"/>
  </section>
</template>

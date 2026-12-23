<script setup>
import SavedFiles from '../SavedFiles.vue'
import ReportDownload from '../ReportDownload.vue'
import {computed,ref,onMounted} from 'vue'
const workspace=ref(null), query=ref(''), error=ref('')
const matches=computed(()=>{
  const term=query.value.trim().toLowerCase()
  return workspace.value.cases.filter(r=>
    [`#${r.id}`,r.name,r.region,r.owner,r.observed].some(v=>v.toLowerCase().includes(term)))
})
async function load(){
  error.value=''
  try{
    const res=await fetch((import.meta.env.VITE_API_BASE||'')+'/api/workspace',{credentials:'include',cache:'no-store'})
    if(!res.ok)throw Error()
    workspace.value=await res.json()
  }catch{error.value='Could not load saved investigations. Check the local server.'}
}
onMounted(load)
</script>
<template>
  <section>
    <h1>Investigation history</h1>
    <p v-if="error" role="alert">{{error}} <button @click="load">Retry</button></p>
    <p v-else-if="!workspace" role="status">Loading investigations…</p>
    <p v-else-if="!workspace.user">Sign in on the <router-link to="/">dashboard</router-link> to view saved investigations.</p>
    <template v-else>
      <header>
        <p>{{workspace.user.role==='admin'?'All investigations':'My investigations'}} · {{workspace.cases.length}} saved</p>
        <input v-if="workspace.cases.length" v-model="query" type="search" aria-label="Search investigations" placeholder="Search by name, ID, region, owner or date"/>
      </header>
      <p v-if="!workspace.cases.length&&!workspace.archive?.length">No saved investigations yet. <router-link to="/">Open dashboard</router-link></p>
      <p v-else-if="!matches.length&&!workspace.archive?.length">No investigations match your search.</p>
      <article class="entry" v-for="r in matches" :key="r.id">
        <router-link :to="{path:'/',query:{case:r.id}}">
        <div><strong>#{{r.id}} · {{r.name}}</strong>
          <p>{{r.region}} · {{r.observed.replace('T',' ')}} UTC · {{r.owner}}</p>
          <p>{{r.status}} · {{r.investigator||'Unassigned'}}</p>
          <span>Patch {{r.patch}} · {{r.age}} h age · {{r.radius}} km radius</span>
        </div>
        <b>Open →</b>
        </router-link>
        <router-link class="evidence" :to="{path:'/evidence',query:{case:r.id}}">Evidence</router-link>
        <ReportDownload :record="r"/>
      </article>
      <SavedFiles :items="workspace.archive" :query="query"/>
    </template>
  </section>
</template>
<style scoped>
h1{font-size:clamp(25px,3vw,34px);margin:0 0 15px}
header,.entry{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
header{margin-bottom:22px}
p,span{font-size:14px;color:var(--muted);line-height:1.6;margin:6px 0}
a,b,button{color:var(--sea)}
input,button,.entry{background:var(--surface);border:1px solid var(--rim);border-radius:12px;padding:12px 16px;color:inherit}
input{width:min(100%,340px)}
button{cursor:pointer}
.entry{margin:12px 0;text-decoration:none;padding:20px;overflow-wrap:anywhere}
.entry a{display:flex;align-items:center;justify-content:space-between;gap:18px;flex:1;min-width:min(230px,100%);text-decoration:none;color:inherit}.entry a.evidence{flex:none;min-width:0;color:var(--sea);font-size:14px}.entry:hover{border-color:var(--sea)}
span,b{font-size:13px}
</style>

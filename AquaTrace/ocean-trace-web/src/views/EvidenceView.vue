<script setup>
import {ref,watch} from 'vue'
import {useRoute} from 'vue-router'
import {session,request} from '../session'
import {API_BASE} from '../store'
const route=useRoute()
const cases=session.value.cases
const id=ref(route.query.case?Number(route.query.case):cases[0]?.id)
const rows=ref([]),note=ref(''),picker=ref(null),error=ref(''),busy=ref(false)
const path=()=>'/cases/'+id.value+'/evidence'
async function update(action){
  busy.value=true
  error.value=''
  try{
    if(action==='add'){
      const file=picker.value.files[0]
      if(!file&&!note.value.trim())throw Error('Enter a note or choose a file.')
      if(file?.size>10485760)throw Error('Choose a file up to 10 MB.')
      const data=new FormData()
      data.append('note',note.value)
      if(file)data.append('file',file)
      await request(path(),data)
      note.value=''
      picker.value.value=''
    }else if(action){
      await request(path()+'/'+action+'/review',{})
    }
    rows.value=await request(path())
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
watch(id,()=>{
  rows.value=[]
  note.value=''
  if(picker.value)picker.value.value=''
  if(id.value)update()
},{immediate:true})
</script>
<template>
  <section class="library">
    <h1>Evidence management</h1>
    <p>Attach files and notes to a saved investigation. Entries are preserved with their author and time.</p>
    <p v-if="!cases.length" class="empty">Save an investigation on the <router-link to="/">dashboard</router-link> to add evidence.</p>
    <template v-else>
      <div class="bar">
        <label>Investigation
          <select v-model="id" :disabled="busy">
            <option v-for="r in cases" :key="r.id" :value="r.id">#{{r.id}} · {{r.name}} · {{r.owner}}</option>
          </select>
        </label>
        <router-link :to="{path:'/',query:{case:id}}">Open case →</router-link>
      </div>
      <form v-if="cases.some(r=>r.id===id)" @submit.prevent="update('add')">
        <label>Evidence note
          <textarea rows="3" maxlength="1000" v-model="note" :disabled="busy" placeholder="Describe the source and what you observed"></textarea>
        </label>
        <div class="bar">
          <input type="file" aria-label="Supporting file" ref="picker" :disabled="busy" accept=".png,.jpg,.jpeg,.csv,.txt,.json,.geojson,.pdf"/>
          <button class="primary" :disabled="busy">Add evidence</button>
        </div>
        <p>PNG, JPEG, CSV, TXT, JSON, GeoJSON or PDF · Up to 10 MB per file</p>
      </form>
      <p v-if="busy" role="status">Updating evidence…</p>
      <p v-else-if="error" role="alert">{{error}}</p>
      <p v-else-if="!rows.length" class="empty">No evidence attached yet.</p>
      <article v-for="r in rows" :key="r.id">
        <div>
          <span class="tag" :class="{pending:!r.reviewed_by}">{{r.reviewed_by?'Reviewed by '+r.reviewed_by:'Pending review'}}</span>
          <h2>{{r.filename||'Field note'}}</h2>
          <time>{{r.author}} · {{r.created}} UTC</time>
          <p style="white-space:pre-wrap">{{r.note}}</p>
          <details v-if="r.digest"><summary>SHA-256 checksum</summary><p>{{r.digest}}</p></details>
        </div>
        <a v-if="r.filename" :href="API_BASE+'/api/workspace'+path()+'/'+r.id" download>Download file</a>
        <button v-if="!r.reviewed_by && session.user.role==='admin'" :disabled="busy" @click="update(r.id)">Mark reviewed</button>
      </article>
    </template>
  </section>
</template>

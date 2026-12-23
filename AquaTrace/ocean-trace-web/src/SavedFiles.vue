<script setup>
import {computed,ref} from 'vue'
import {useRouter} from 'vue-router'
import {API_BASE,store} from './store'
import {request} from './session'
const props=defineProps({items:Array,query:String})
const router=useRouter(),error=ref('')
const visible=computed(()=>(props.items||[]).filter(r=>
  [r.title,r.owner,r.generated_at,r.kind].join(' ').toLowerCase().includes(props.query.trim().toLowerCase())))
async function open(item){
  try{
    const result=await request('/archive/'+item.id+'/image')
    store.setCase(result)
    await router.push('/results')
  }catch(e){error.value=e.message}
}
</script>
<template>
  <div class="library" v-if="visible.length">
    <h2>Image and dashboard reports</h2>
    <p role="alert" v-if="error">{{error}}</p>
    <article v-for="item in visible" :key="item.id">
      <div>
        <span class="tag">{{item.kind}} · {{item.generated_at}} UTC</span>
        <h2>{{item.title}}</h2>
        <p>{{item.owner}}</p>
      </div>
      <button v-if="item.kind==='Image'" @click="open(item)">Open results</button>
      <a :href="API_BASE+'/api/workspace/archive/'+item.id+'/pdf'" download>Download PDF</a>
    </article>
  </div>
</template>
<style scoped>
.library{margin-top:28px}
</style>

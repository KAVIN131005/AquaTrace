<script setup>
import {computed,onMounted,onUnmounted,ref} from 'vue'
import {request,session} from '../session'
import {realtimeApi} from '../realtimeApi'
const props=defineProps({page:String})
const titles={admin:'Admin Dashboard',users:'User Management',investigations:'Investigations',activity:'Activity Logs'}
const statuses=['New','Under Review','Investigating','Resolved','Closed']
const users=ref([]),cases=ref([]),logs=ref([]),activityUsers=ref([]),selectedActor=ref(null),overview=ref(null),busy=ref(false),error=ref(''),message=ref(''),query=ref(''),filter=ref(''),more=ref(false)
const counts=computed(()=>statuses.map(label=>({label,count:cases.value.filter(c=>c.status===label).length})))
const stats=computed(()=>[
  ['Total Investigations', overview.value?.total_investigations ?? (cases.value.length+(session.value.archive?.length||0)), '/investigations', ''],
  ['Active Incidents', overview.value?.active_incidents ?? cases.value.filter(c=>['New','Under Review','Investigating'].includes(c.status)).length, '/investigations', 'info'],
  ['Detected Oil Spills', overview.value?.detected_spills ?? '—', '/live', 'danger'],
  ['Candidate Vessels', overview.value?.candidate_vessels ?? '—', '/live', 'warn'],
  ['Unread Alerts', overview.value?.unread_alerts ?? session.value.unread, '/alerts', 'danger'],
  ['Users', listError.value?'—':users.value.length, '/users', '']
])
const matches=(...values)=>values.join(' ').toLowerCase().includes(query.value.trim().toLowerCase())
const results=computed(()=>{
  if(['admin','users'].includes(props.page))return users.value.filter(u=>matches('@'+u.name,u.display,u.role==='admin'?'Administrator':u.role==='user'?'User':''))
  if(props.page==='activity')return logs.value.filter(r=>matches(r.actor,r.action,r.detail,r.created))
  return cases.value.filter(c=>(!filter.value||filter.value===c.savedStatus)&&matches('#'+c.id,c.name,c.owner,c.investigator,c.region))
})
function reportHistory(){
  const {cases,archive=[]}=session.value
  return [
    ...cases.filter(c=>c.generated_at).map(c=>({
      id:'case-'+c.id,action:'Report generated',detail:'#'+c.id+' · '+c.name,created:c.generated_at
    })),
    ...archive.filter(r=>r.generated_at).map(r=>({
      id:'archive-'+r.id,action:'Report archived',detail:r.title,created:r.generated_at
    }))
  ].sort((a,b)=>b.created.localeCompare(a.created))
}
async function loadActivityUsers(){
  try{
    const rows=await request('/admin/activity/users')
    activityUsers.value=Array.isArray(rows)?rows:[]
  }catch{activityUsers.value=[]}
}
async function selectActor(name){
  selectedActor.value=name
  logs.value=[]
  more.value=false
  await loadLogs(false)
}
async function loadLogs(append=false){
  try{
    const params=new URLSearchParams({limit: props.page==='admin'?'5':'15'})
    if(append && logs.value.length) params.set('before', String(logs.value.at(-1).id))
    if(props.page==='activity' && selectedActor.value) params.set('actor', selectedActor.value)
    const rows=await request('/admin/activity?'+params.toString())
    if(!Array.isArray(rows))throw Error('Invalid activity list')
    more.value=rows.length===(props.page==='admin'?5:15)
    logs.value=append?[...logs.value,...rows]:rows
    logsUnavailable.value=false
  }catch(e){
    if(append){
      error.value='Older activity is unavailable.'
      return
    }
    more.value=false
    logsUnavailable.value=true
    logs.value=e.status===404 && session.value?.user?.role==='admin'?reportHistory():[]
  }
}
const listError=ref(false),refreshing=ref(false),logsUnavailable=ref(false)
async function refreshUsers(){
  if(refreshing.value)return
  refreshing.value=true
  try{
    const rows=await request('/admin/users')
    if(!Array.isArray(rows))throw Error('Invalid user list')
    listError.value=false
    users.value=rows.map(u=>({...u,active:!!u.active}))
  }catch(e){
    const workspace=session.value
    const names=new Set()
    if(e.status===404 && workspace?.user?.role==='admin'){
      names.add(workspace.user.name)
      for(const c of workspace.cases) {
        if(c.owner)names.add(c.owner)
        if(c.investigator)names.add(c.investigator)
      }
      for(const report of workspace.archive||[])if(report.owner)names.add(report.owner)
    }
    users.value=Array.from(names,name=>({name,role:name===workspace.user.name?'admin':null}))
    listError.value=true
  }finally{refreshing.value=false}
}
async function load(){
  if(props.page!=='activity'){
    cases.value=session.value.cases.map(c=>({...c,savedStatus:c.status}))
    await refreshUsers()
  }
  if(props.page==='admin'){
    try{overview.value=await realtimeApi.overview()}catch{}
  }
  if(props.page==='activity'){
    await loadActivityUsers()
    if(selectedActor.value) await loadLogs()
  } else if(props.page==='admin'){
    await loadLogs()
  }
}
async function run(fn){
  error.value=message.value=''
  busy.value=true
  try{await fn()}catch(e){error.value=e.message}
  finally{busy.value=false}
}
function save(item){
  const account=props.page==='users'
  const url=account?'/admin/users/'+encodeURIComponent(item.name):'/admin/cases/'+item.id
  const data=account?{role:item.role,active:item.active}:{status:item.status,investigator:item.investigator}
  if(account&&!window.confirm('Apply '+item.role+' access to '+item.name+' ('+(item.active?'active':'inactive')+')? This signs them out.'+(item.active?'':' Their assignments will be cleared.')))return
  run(async()=>{
    await request(url,data)
    if(!account){
      const saved=session.value.cases.find(c=>c.id===item.id)
      Object.assign(saved,data)
      item.savedStatus=item.status
    }
    message.value=account?'Updated '+item.name:'Saved investigation #'+item.id
  })
}
function refreshOverview(){
  if((props.page==='admin'||(props.page==='users'&&listError.value))&&!document.hidden)refreshUsers()
}
let timer
onMounted(()=>{
  run(()=>load())
  if(['admin','users'].includes(props.page)){
    timer=setInterval(refreshOverview,30000)
    window.addEventListener('focus',refreshOverview)
  }
})
onUnmounted(()=>{
  clearInterval(timer)
  window.removeEventListener('focus',refreshOverview)
})
</script>
<template>
  <section class="library">
    <h1>{{titles[page]}}</h1>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="busy" role="status">Updating…</p>
    <p v-if="message" role="status" class="tag">{{message}}</p>
    <template v-if="page==='admin'">
      <p v-if="!listError&&!refreshing">Workspace overview · {{users.filter(u=>u.active).length}} active accounts</p>
      <div class="kpi-grid">
        <router-link v-for="[label,value,url,tone] in stats" :key="label" :to="url" :class="['kpi-card', tone]" style="text-decoration:none">
          <div class="kpi-label">{{label}}</div>
          <div class="kpi-value">{{value}}</div>
          <div class="kpi-sub">Open view →</div>
        </router-link>
      </div>
      <section v-if="!listError||users.length" class="directory" aria-label="User accounts">
        <div class="bar">
          <h2>{{listError?'Workspace participants · Partial list':'User accounts'}}</h2>
          <router-link to="/users">Manage users →</router-link>
        </div>
        <div class="bar">
          <input type="search" v-model="query" placeholder="Search name or role" aria-label="Search user accounts"/>
          <button :disabled="refreshing" @click="refreshUsers">{{refreshing?'Refreshing…':'Refresh'}}</button>
        </div>
        <p v-if="!results.length&&!refreshing&&!listError">No matching accounts.</p>
        <ul v-if="results.length">
          <li v-for="u in results" :key="u.name">
            <div><strong>{{u.display||u.name}}</strong><span v-if="u.name===session.user.name"> · You</span><p v-if="u.display">@{{u.name}}</p></div>
            <span>{{({admin:'Administrator',officer:'Officer',analyst:'Analyst',user:'Analyst'})[u.role]||''}}</span>
            <span v-if="!listError" class="tag" :class="{pending:!u.active}">{{u.active?'Active':'Inactive'}}</span>
          </li>
        </ul>
      </section>
      <article>
        <div>
          <h2>Investigation status</h2>
          <div class="distribution" v-for="row in counts" :key="row.label">
            <span>{{row.label}}</span><progress :value="row.count" :max="cases.length||1"/><b>{{row.count}}</b>
          </div>
        </div>
      </article>
      <div v-if="!logsUnavailable||logs.length" class="bar"><h2>{{logsUnavailable?'Report history':'Recent activity'}}</h2><router-link to="/activity">View all →</router-link></div>
    </template>
    <template v-else>
      <div class="bar" v-if="page==='users'">
        <span v-if="listError">{{users.length?'Workspace participants · Partial list · Read only':'Account directory unavailable'}}</span>
        <button :disabled="refreshing||busy" @click="refreshUsers">Refresh</button>
      </div>
      <p v-if="page==='users'&&!listError">Saving access changes signs the account out. Deactivation also clears its assignments.</p>
      <p v-if="page==='investigations'">Assigned investigators can open the case, add evidence and download reports. The owner retains access.</p>
      <p v-if="page==='activity'&&logsUnavailable">{{logs.length?'Report history only · UTC':'Activity history unavailable.'}}</p>
      <div class="bar">
        <input type="search" v-model="query" :placeholder="page==='activity'?'Search loaded activity':'Search '+titles[page].toLowerCase()" aria-label="Search records"/>
        <select v-if="page==='investigations'" v-model="filter" aria-label="Filter by status"><option value="">All statuses</option><option v-for="s in statuses" :key="s">{{s}}</option></select>
        <button v-if="page==='activity'" :disabled="busy" @click="run(()=>loadLogs())">Refresh</button>
        <strong v-if="page==='activity'&&logsUnavailable&&!logs.length">—</strong>
        <strong v-else>{{results.length}} results</strong>
      </div>
    </template>
    <template v-if="page==='activity'">
      <p>Select a user below to view only that account's recent activity (15 entries per page so large histories stay clean).</p>
      <div class="bar">
        <input type="search" v-model="query" placeholder="Search users or actions" aria-label="Search records"/>
        <button v-if="selectedActor" @click="selectedActor=null;logs=[]">← All users</button>
        <button :disabled="busy" @click="run(()=>{return selectedActor?loadLogs():loadActivityUsers()})">Refresh</button>
        <strong class="mono">{{selectedActor ? `${logs.length} shown` : `${activityUsers.length} users`}}</strong>
      </div>

      <!-- User Picker (Default View: NO giant dump of 1000 logs!) -->
      <template v-if="!selectedActor">
        <p class="empty" v-if="!busy && !activityUsers.length">No user activity recorded yet.</p>
        <article
          v-for="u in activityUsers.filter(x => matches(x.name, x.last_active))"
          :key="u.name"
          style="cursor:pointer"
          @click="run(()=>selectActor(u.name))"
        >
          <div>
            <h2>@{{u.name}}</h2>
            <time>Last active: {{u.last_active}} UTC</time>
          </div>
          <div style="display:flex;align-items:center;gap:12px">
            <span class="tag info mono">{{u.count}} events</span>
            <button type="button" @click.stop="run(()=>selectActor(u.name))">View activity →</button>
          </div>
        </article>
      </template>

      <!-- Selected User's Scoped Recent Activity -->
      <template v-else>
        <div class="bar" style="background:var(--surface-2)">
          <strong>Recent activity for <span class="mono" style="color:#60a5fa">@{{selectedActor}}</span></strong>
          <button @click="selectedActor=null;logs=[]">Switch user</button>
        </div>
        <p class="empty" v-if="!busy && !results.length">No matching activity for @{{selectedActor}}.</p>
        <article class="event" v-for="r in results" :key="r.id">
          <div><strong>{{r.action}}</strong><p>{{r.detail||'Account'}}</p></div>
          <time>{{r.created}} UTC</time>
        </article>
        <button v-if="more" :disabled="busy" @click="run(()=>loadLogs(true))">Load 15 older events</button>
      </template>
    </template>
    <template v-else-if="page==='admin'">
      <p class="empty" v-if="(!logsUnavailable || logs.length) && !busy && !logs.length">No activity to display.</p>
      <article class="event" v-for="r in logs.slice(0,5)" :key="r.id">
        <div><strong>{{r.action}}</strong><p><span v-if="r.actor">@{{r.actor}} · </span>{{r.detail||'Account'}}</p></div>
        <time>{{r.created}} UTC</time>
      </article>
    </template>
    <template v-else>
      <p class="empty" v-if="!busy&&!listError&&!results.length">No matching records.</p>
      <article v-for="item in results" :key="item.id||item.name">
        <template v-if="page==='users'">
          <div><h2>{{item.display||item.name}}</h2><p>@{{item.name}} {{item.name===session.user.name?'· Your account':''}}</p></div>
          <span v-if="listError" class="tag">{{item.role==='admin'?'Administrator':'Participant'}}</span>
          <template v-else-if="item.name!==session.user.name">
            <label>Role <select v-model="item.role"><option value="user">Analyst (User)</option><option value="analyst">Analyst</option><option value="officer">Investigation Officer</option><option value="admin">Administrator</option></select></label>
            <label><input type="checkbox" v-model="item.active"/> Active</label>
            <button :disabled="busy" @click="save(item)">Save access</button>
          </template>
          <span v-else class="tag">Administrator</span>
        </template>
        <template v-else>
          <div>
            <h2>#{{item.id}} · {{item.name}}</h2>
            <p>{{item.region}} · {{item.owner}} · {{item.observed.replace('T',' ')}} UTC</p>
            <p v-if="item.description">{{item.description}}</p>
            <router-link :to="{path:'/',query:{case:item.id}}">Review case →</router-link>
          </div>
          <label>Investigator<select :disabled="listError" v-model="item.investigator">
            <option :value="null">Unassigned</option>
            <option v-for="u in users.filter(u=>u.active)" :key="u.name">{{u.name}}</option>
          </select></label>
          <label>Status<select v-model="item.status"><option v-for="s in statuses" :key="s">{{s}}</option></select></label>
          <button :disabled="busy" @click="save(item)">Save case</button>
        </template>
      </article>
    </template>
  </section>
</template>
<style scoped>
.directory{background:var(--surface);border:1px solid var(--rim);border-radius:14px;padding:20px}
.directory .bar{margin:0 0 12px}
.directory input{flex:1;min-width:135px}
.directory ul{list-style:none;padding:0;margin:0;max-height:320px;overflow:auto}
.directory li{display:grid;grid-template-columns:minmax(0,1fr) minmax(110px,25%) 85px;align-items:center;gap:12px;padding:14px 0;border-top:1px solid var(--rim);font-size:14px}
.directory li>span:last-child{justify-self:end}
.directory p,.directory div span{margin:0;color:var(--muted)}
@media(max-width:560px){.directory li{grid-template-columns:1fr auto;gap:5px}.directory li>span:last-child{grid-area:1/2/3/3}}

.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));gap:14px;margin:26px 0}
.metrics a{padding:22px;border-radius:14px;border:1px solid #2f5160;background:linear-gradient(130deg,#163944,#102032);text-decoration:none;color:#bcd3df}
.metrics a:hover{border-color:var(--sea)}
.metrics strong{display:block;color:var(--sea);font-size:38px;margin-top:12px}
.distribution{display:grid;grid-template-columns:110px 1fr 30px;gap:12px;align-items:center;margin:18px 0;font-size:14px}
progress{width:100%;height:11px;accent-color:var(--sea)}
label select{display:block;margin-top:6px;max-width:175px}
.event{padding:14px 18px}
</style>

<script setup>
import {ref} from 'vue'
import {useRouter,useRoute} from 'vue-router'
import {session,request,connectionError} from '../session'
import {store,API_BASE} from '../store'
import Icon from '../Icon.vue'

const router=useRouter(),route=useRoute()
const mode=ref(session.value?.setup?'setup':'login')
const name=ref(''),password=ref(''),error=ref(''),busy=ref(false)
const titles={setup:'Set up your workspace',login:'Welcome back',signup:'Create your account'}
const actions={setup:'Create administrator',login:'Log in',signup:'Sign up'}
function switchMode(){
  mode.value=mode.value==='login'?'signup':'login'
  password.value=''
  error.value=''
}
async function submit(){
  busy.value=true
  error.value=''
  try{
    const result=await request('/auth/'+mode.value,{name:name.value.trim(),password:password.value})
    store.setCase(null)
    const next=route.query.next
    await router.replace(typeof next==='string' && /^\/(?![\/\\])/.test(next) ? next : result.role==='admin'?'/admin':'/')
    if(!session.value?.user)error.value='Could not start a session. Enable cookies and try again.'
  }catch(e){error.value=e.message}
  finally{busy.value=false;password.value=''}
}
</script>
<template>
  <main class="landing">
    <section :style="{backgroundImage:'linear-gradient(180deg,#082237cc,#0c525d77 36%,#061826f5), url('+API_BASE+'/api/cases/C-map.jpg)'}">
      <div class="identity"><Icon name="brand"/> AquaTrace</div>
      <div>
        <small>GULF OF MEXICO &nbsp; / &nbsp; SENTINEL-1</small>
        <h1>Oil spill investigation</h1>
        <p>Review radar imagery, estimate spill drift and compare vessel tracks.</p>
      </div>
    </section>
    <form @submit.prevent="submit">
      <template v-if="connectionError">
        <h2>Workspace unavailable</h2>
        <p role="alert">{{connectionError}}</p>
        <button type="button" @click="router.go(0)">Retry</button>
      </template>
      <template v-else>
        <h2>{{titles[mode]}}</h2>
        <p>{{mode==='setup'?'Create the first administrator account on this device.':mode==='login'?'Log in to access your investigations.':'Save investigations and download reports.'}}</p>
        <label>Username
          <input v-model="name" autocomplete="username" required pattern="[a-zA-Z0-9_.@\-]{3,40}" title="Use 3–40 letters, numbers, underscores, periods, @ or hyphens" placeholder="Enter username"/>
        </label>
        <label>Password
          <input v-model="password" type="password" required minlength="8" maxlength="128" :autocomplete="mode==='login'?'current-password':'new-password'" placeholder="At least 8 characters"/>
        </label>
        <p v-if="error" role="alert">{{error}}</p>
        <button :disabled="busy">{{busy?'Please wait…':actions[mode]}}</button>
        <button v-if="mode!=='setup'" type="button" class="switch" :disabled="busy" @click="switchMode">{{mode==='login'?'Create an account':'Back to login'}}</button>
      </template>
    </form>
  </main>
</template>
<style scoped>
.landing{display:grid;grid-template-columns:1.1fr 1fr;min-height:100dvh;background:#091523;color:#f1f8ff}
section{background-size:cover;background-position:center;display:flex;flex-direction:column;justify-content:space-between;padding:clamp(36px,6vw,110px)}
.identity{display:flex;gap:13px;align-items:center;font-weight:800;letter-spacing:3px}
small{color:#8ef1de;font-weight:700;letter-spacing:2px}
h1{font-size:clamp(42px,5vw,86px);letter-spacing:-.05em;line-height:1.03;margin:20px 0}
p{line-height:1.6;color:#b7cadc;margin:8px 0 26px}
section p{font-size:18px;max-width:420px;color:#dfedf8}
form{width:min(400px,84%);margin:auto;padding:40px 0}
h2{font-size:32px;letter-spacing:-1px;margin:0}
label{display:block;font-size:14px;font-weight:600;margin:22px 0}
input,button{width:100%;border-radius:10px;font-size:16px;padding:15px}
input{margin-top:9px;border:1px solid #334a60;background:#102235;color:white}
button{cursor:pointer;border:0;color:#052530;background:var(--sea);font-weight:700}
button:disabled{opacity:.65}
.switch{color:var(--sea);background:transparent;font-size:14px;margin-top:8px}
[role=alert]{color:#ffbaba}
@media(max-width:760px){.landing{display:block}section{padding:26px 8%}section p,small{display:none}h1{font-size:30px;margin:32px 0 0}}
</style>

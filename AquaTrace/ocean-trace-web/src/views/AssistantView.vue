<script setup>
import {ref,onMounted,nextTick,computed} from 'vue'
import {session,request} from '../session'
import Icon from '../Icon.vue'
const ready=ref(null),id=ref(null),archiveId=ref(null),chat=ref(null),chats=ref([]),historyOpen=ref(false)
const lines=ref([]),draft=ref(''),busy=ref(false),error=ref(''),thread=ref(null),input=ref(null)
const liveArchives=computed(()=>(session.value?.archive||[]).filter(a=>a.kind==='Live Investigation'))
const contextKey=computed({
  get:()=>id.value!=null?'case:'+id.value:archiveId.value!=null?'live:'+archiveId.value:'',
  set:(val)=>{
    if(!val){id.value=null;archiveId.value=null}
    else if(val.startsWith('case:')){id.value=Number(val.slice(5));archiveId.value=null}
    else if(val.startsWith('live:')){archiveId.value=Number(val.slice(5));id.value=null}
    fresh()
  }
})
const prompts=[
  ['gulf','Vessel ranking','Which vessels passed near the spill origin and why is the top vessel ranked first?'],
  ['layers','Spill drift','What is the predicted spill direction and which coastal areas may be affected?'],
  ['file','Evidence summary','Summarise all collected evidence, confidence, and uncertainty for this case.']
]
const context=computed(()=>
  id.value!=null ? session.value.cases.find(c=>c.id===id.value)
  : archiveId.value!=null ? {name:(liveArchives.value.find(a=>a.id===archiveId.value)?.title||'Live Investigation')}
  : null
)
async function check(){
  ready.value=null
  error.value=''
  try{
    const status=await request('/assistant')
    ready.value=!!status.configured
    await history().catch(()=>{chats.value=[]})
  }catch{ready.value=false}
}
async function history(){chats.value=await request('/chats')}
onMounted(check)
async function resize(){
  await nextTick()
  if(input.value){
    input.value.style.height='auto'
    input.value.style.height=input.value.scrollHeight+'px'
  }
}
async function bottom(){
  await nextTick()
  if(!busy.value)input.value?.focus()
  if(thread.value)thread.value.scrollTop=thread.value.scrollHeight
}
function fresh(){
  chat.value=null
  lines.value=[]
  draft.value=''
  historyOpen.value=false
  if(ready.value!==null)error.value=''
  resize()
  input.value?.focus()
}
function suggest(text){
  draft.value=text
  resize()
  input.value.focus()
}
async function openChat(item){
  busy.value=true
  error.value=''
  try{
    const turns=await request('/chats/'+item.id)
    lines.value=turns.flatMap(t=>[{role:'user',content:t.question},{role:'assistant',content:t.answer}])
    chat.value=item.id
    id.value=item.case_id
    draft.value=''
    historyOpen.value=false
    resize()
    bottom()
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
function enter(e){
  if(!e.shiftKey&&!e.isComposing){e.preventDefault();send()}
}
async function send(){
  const text=draft.value.trim()
  if(!ready.value||busy.value||!text)return
  busy.value=true
  error.value=''
  lines.value.push({role:'user',content:text})
  draft.value=''
  resize()
  bottom()
  try{
    const result=await request('/assistant',{case_id:id.value,archive_id:archiveId.value,chat_id:chat.value,question:text})
    chat.value=result.chat_id
    lines.value.push({role:'assistant',content:result.answer})
    await history().catch(()=>{error.value='Reply saved. Refresh to reload your chat list.'})
  }catch(e){
    lines.value.pop()
    draft.value=text
    resize()
    error.value=e.message
  }finally{
    busy.value=false
    await bottom()
    input.value?.focus()
  }
}
</script>
<template>
  <section class="chat" @keydown.esc="historyOpen=false">
    <header>
      <h1>AI Investigation Assistant</h1>
      <select v-model="contextKey" :disabled="busy" aria-label="Select investigation context" style="background:#071321;color:#f1f5f9;border:1px solid var(--rim-strong);border-radius:8px;padding:7px 10px;font-size:12.5px;max-width:260px">
        <option value="">General Maritime Q&amp;A</option>
        <optgroup v-if="liveArchives.length" label="Saved Live Investigations">
          <option v-for="a in liveArchives" :key="'l'+a.id" :value="'live:'+a.id">Live · {{a.title}}</option>
        </optgroup>
        <optgroup v-if="session.cases?.length" label="Historical Gulf Cases">
          <option v-for="c in session.cases" :key="'c'+c.id" :value="'case:'+c.id">#{{c.id}} · {{c.name}}</option>
        </optgroup>
      </select>
      <button v-if="ready===false" @click="check">Reconnect</button>
      <button :disabled="busy" :aria-expanded="historyOpen" @click="historyOpen=!historyOpen"><Icon name="history"/> History</button>
      <button :disabled="busy" @click="id=null;archiveId=null;fresh()"><span aria-hidden="true">＋</span> New chat</button>
    </header>
    <aside v-if="historyOpen">
      <strong>Saved chats</strong>
      <p v-if="!chats.length">No saved conversations yet.</p>
      <button v-for="c in chats" :key="c.id" :disabled="busy" @click="openChat(c)">
        <b>{{c.title}}</b><small>{{c.case_id?'Case #'+c.case_id:'General'}} · {{c.updated}} UTC</small>
      </button>
    </aside>
    <div class="thread" ref="thread" @click="historyOpen=false">
      <div v-if="!lines.length" class="welcome">
        <svg viewBox="0 0 80 80" width="76" aria-hidden="true">
          <defs><linearGradient id="sea-light" x2="1" y2="1"><stop stop-color="#98ffee"/><stop offset="1" stop-color="#569aff"/></linearGradient></defs>
          <g fill="none" stroke="url(#sea-light)" stroke-width="4" stroke-linecap="round">
            <path v-for="n in 4" :key="n" :d="'M9 '+(30+n*9)+' C29 '+(46+n*9)+' 48 '+(5+n*9)+' 71 '+(22+n*9)"/>
          </g><path fill="#99ffea" d="M28 3 Q29 18 44 19 Q29 20 28 35 Q27 20 12 19 Q27 18 28 3"/>
        </svg>
        <h2>What would you like to explore?</h2>
        <p>{{context?'Ask about '+context.name:'Ask about a radar image, a drift estimate or a vessel track.'}}</p>
        <div class="ideas">
          <button v-for="[icon,title,text] in prompts" :key="title" @click="suggest(text)"><Icon :name="icon"/><strong>{{title}}</strong><span>{{text}}</span></button>
        </div>
      </div>
      <div v-else class="conversation" role="log" aria-label="Conversation">
        <div v-for="(line,i) in lines" :key="i" :class="line.role">
          <template v-if="line.role==='assistant'"><Icon name="brand"/><b>AquaTrace</b></template>
          <p>{{line.content}}</p>
        </div>
        <div v-if="busy" role="status">Preparing a response…</div>
      </div>
    </div>
    <footer>
      <div class="notice" v-if="error" role="status">{{error}}</div>
      <form @submit.prevent="send">
        <textarea ref="input" v-model="draft" aria-label="Message AquaTrace" @input="resize" @keydown.enter="enter" :disabled="busy" rows="1" maxlength="1500"  :placeholder="ready===false?'Chat offline':'Message AquaTrace…'"></textarea>
        <div class="toolbar">
          <select aria-label="Investigation context" :disabled="busy||!!chat" v-model="id" @change="fresh">
            <option :value="null">General chat</option>
            <option v-for="c in session.cases" :key="c.id" :value="c.id">#{{c.id}} · {{c.name}}</option>
          </select>
          <button class="send" aria-label="Send message" :disabled="!ready||busy||!draft.trim()">
            <svg viewBox="0 0 24 24" width="23" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 20V4M5 11l7-7 7 7"/></svg>
          </button>
        </div>
      </form>
      <small>Chats save locally. OpenRouter and a free model provider receive your message, up to four prior messages{{id?' and a case summary with coordinates and numbered tracks':''}}. Verify AI answers.</small>
    </footer>
  </section>
</template>
<style scoped>
.chat{display:grid;grid-template-rows:auto minmax(0,1fr) auto;height:calc(100dvh - 2 * clamp(24px,3vw,48px));position:relative}
header,.toolbar,.notice,button{display:flex;align-items:center;gap:9px}
header{border-bottom:1px solid var(--rim);padding-bottom:18px;flex-wrap:wrap}
h1{margin:0 auto 0 0;font-size:19px;letter-spacing:-.5px}
button,select{border:1px solid #2b4259;background:#112133;color:#dbeaf6;border-radius:12px;cursor:pointer;padding:10px 14px;font-weight:600;font-size:13px;font-family:inherit}
button:disabled{opacity:.5;cursor:default}
button:hover:not(:disabled),select:hover{background:#193448;border-color:#4c887f}
aside{position:absolute;right:0;top:56px;z-index:3;width:min(380px,100%);max-height:70%;overflow:auto;padding:20px;background:#102035;border:1px solid #345069;border-radius:16px;box-shadow:0 14px 42px #0006}
aside button{width:100%;display:grid;text-align:left;margin-top:10px;overflow-wrap:anywhere}
.thread{display:flex;flex-direction:column;overflow:auto;min-height:0;scrollbar-width:thin}
.welcome,.conversation,footer{width:min(100%,790px);margin-inline:auto}
.welcome{margin-block:auto;text-align:center;padding:28px 0}
.welcome svg{filter:drop-shadow(0 0 20px #47dfdc66)}
h2{font-size:clamp(27px,3vw,43px);letter-spacing:-.045em;margin:18px 0 8px;line-height:1.14}
.welcome p,small,.ideas span{color:var(--muted);line-height:1.5}
.welcome p{margin:0;overflow-wrap:anywhere}
.ideas{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:32px 0}
.ideas button{padding:20px;align-items:flex-start;flex-direction:column;text-align:left;background:#102033;border-radius:18px}
.ideas svg{color:var(--sea);margin-bottom:9px}
.ideas button:nth-child(2) svg{color:#83baff}
.ideas button:last-child svg{color:#c5adff}
.ideas strong{font-size:15px}
.ideas span{font-size:14px;font-weight:400}
.conversation{padding:20px 8px}
.conversation p{white-space:pre-wrap;line-height:1.65;overflow-wrap:anywhere;margin:10px 0}
.conversation>div{margin:18px 0 30px}
.conversation .user{margin-left:auto;max-width:85%;width:fit-content;padding:2px 18px;background:#1b3948;border-radius:20px 20px 4px 20px}
.assistant svg{width:26px;height:26px;margin-right:9px}
form{background:#132437;border:1px solid #39536a;border-radius:24px;padding:16px;box-shadow:0 10px 35px #0002}
form:focus-within{border-color:#63bcb8}
textarea{resize:none;font:inherit;line-height:24px;background:transparent;color:inherit;width:100%;outline:none;border:0;max-height:min(160px,20vh);padding:0 5px}
textarea::placeholder{color:#a2b4c9}
.toolbar{justify-content:space-between;margin-top:14px}
select{max-width:75%;border-radius:20px;padding:8px 12px}
.send{border-radius:50%;background:var(--sea);color:#082235;width:42px;height:42px;justify-content:center;padding:0}
.send:hover:not(:disabled){background:#a0f9e6}
footer small{display:block;text-align:center;font-size:11.5px;margin-top:11px}
.notice{font-size:13px;color:#edc992;justify-content:center;margin-bottom:10px}
.notice button{color:var(--sea);background:none;border:0;padding:6px}
@media(max-width:900px){.chat{height:calc(100dvh - 110px)}}
@media(max-width:600px){
 h1{width:100%;font-size:17px}
 header{padding-bottom:10px}
 aside{top:76px}
 .ideas{display:flex;flex-direction:column;gap:8px;margin:18px 0}
 .ideas button{flex-direction:row;align-items:center;padding:12px}
 .ideas span{display:none}
 .ideas svg{margin:0}
 .welcome{padding:18px 0}
 .welcome>svg{width:50px}
 .welcome p{font-size:14px}
 form{padding:12px}
}
</style>

<script setup>
import {ref} from 'vue'
import {useRouter,useRoute} from 'vue-router'
import {session,request,connectionError} from '../session'
import {store,API_BASE} from '../store'
import Icon from '../Icon.vue'

const router=useRouter(),route=useRoute()
const mode=ref(session.value?.setup?'setup':'login')
const name=ref(''),password=ref(''),error=ref(''),busy=ref(false)
const titles={setup:'Initialize Workspace',login:'Welcome Back',signup:'Create Account'}
const actions={setup:'Create Administrator',login:'Sign In to Console',signup:'Create Account'}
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
    <section
      class="hero"
      :style="{
        backgroundImage:
          'linear-gradient(180deg,#082237cc,#0c525d77 36%,#061826f5), url(' +
          API_BASE +
          '/api/cases/C-map.jpg)',
      }"
    >
      <div class="identity">
        <Icon name="brand"/>
        <div>
          <span class="brand-txt">OCEAN TRACE</span>
          <small class="brand-sub">Powered by AquaTrace</small>
        </div>
      </div>

      <div class="hero-copy">
        <span class="eyebrow">SENTINEL-1 SAR · OPENWATERS AIS · CMEMS · U-NET</span>
        <h1>Precision Maritime Oil Spill Intelligence</h1>
        <p>
          Detect dark slicks from live Synthetic Aperture Radar, simulate multi-scenario ocean drift,
          cross-verify AIS tracks, assess coastal impact, and generate officer-ready PDF evidence reports.
        </p>

        <div class="role-row">
          <div class="role-chip"><b>Administrator</b><span>Full system &amp; alerts</span></div>
          <div class="role-chip"><b>Investigation Officer</b><span>Review &amp; verify cases</span></div>
          <div class="role-chip"><b>Analyst</b><span>SAR, drift &amp; AIS runs</span></div>
        </div>
      </div>

      <div class="hero-foot mono">
        <span>U-NET SEGMENTATION</span>
        <span>·</span>
        <span>BEHAVIOUR ANALYSIS</span>
        <span>·</span>
        <span>2D-CFAR</span>
        <span>·</span>
        <span>AI ASSISTANT</span>
      </div>
    </section>

    <div class="auth-side">
      <form class="auth-card" @submit.prevent="submit">
        <template v-if="connectionError">
          <h2>Workspace unavailable</h2>
          <p role="alert" class="err">{{connectionError}}</p>
          <button type="button" class="cta" @click="router.go(0)">Retry Connection</button>
        </template>
        <template v-else>
          <div class="card-kicker mono">{{mode==='setup'?'FIRST-TIME SETUP':mode==='login'?'SECURE ACCESS':'NEW INVESTIGATOR'}}</div>
          <h2>{{titles[mode]}}</h2>
          <p class="sub">
            {{
              mode==='setup'
                ? 'Configure the primary administrator account for this local deployment.'
                : mode==='login'
                  ? 'Authenticate with your username and password to open investigations.'
                  : 'Register an investigator account to save cases and download PDF reports.'
            }}
          </p>

          <label>
            <span>Username</span>
            <input
              v-model="name"
              autocomplete="username"
              required
              pattern="[a-zA-Z0-9_.@\-]{3,40}"
              title="Use 3–40 letters, numbers, underscores, periods, @ or hyphens"
              placeholder="e.g. officer.patel"
            />
          </label>

          <label>
            <span>Password</span>
            <input
              v-model="password"
              type="password"
              required
              minlength="8"
              maxlength="128"
              :autocomplete="mode==='login'?'current-password':'new-password'"
              placeholder="Minimum 8 characters"
            />
          </label>

          <p v-if="error" role="alert" class="err">{{error}}</p>

          <button class="cta" :disabled="busy">{{busy?'Authenticating…':actions[mode]}}</button>
          <button v-if="mode!=='setup'" type="button" class="switch" :disabled="busy" @click="switchMode">
            {{mode==='login'?'Need an account? Sign up':'Already registered? Back to sign in'}}
          </button>
        </template>
      </form>
    </div>
  </main>
</template>

<style scoped>
.landing {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  min-height: 100dvh;
  background: #091523;
  color: #f1f8ff;
}

.hero {
  background-size: cover;
  background-position: center;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: clamp(30px, 5vw, 72px);
  color: #f1f8ff;
  position: relative;
  overflow: hidden;
}

.identity {
  display: flex;
  align-items: center;
  gap: 13px;
}

.brand-txt {
  display: block;
  font-weight: 800;
  font-size: 16px;
  letter-spacing: 0.12em;
  color: #f1f5f9;
}

.brand-sub {
  display: block;
  font-size: 11px;
  color: var(--muted);
  margin-top: 2px;
}

.hero-copy { max-width: 600px; margin: 28px 0; }

.eyebrow {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  color: #93c5fd;
  padding: 5px 10px;
  border-radius: 6px;
  background: rgba(37, 99, 235, 0.14);
  border: 1px solid rgba(59, 130, 246, 0.35);
}

h1 {
  font-size: clamp(34px, 4.2vw, 58px);
  font-weight: 800;
  letter-spacing: -0.04em;
  line-height: 1.07;
  margin: 20px 0 16px;
  color: #f8fafc;
}

.hero-copy p {
  font-size: 15.5px;
  line-height: 1.65;
  color: #cbd5e1;
  margin: 0 0 26px;
}

.role-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.role-chip {
  padding: 12px 13px;
  border-radius: 12px;
  background: rgba(7, 17, 30, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.18);
  backdrop-filter: blur(10px);
}

.role-chip b { display: block; font-size: 12.5px; color: #f8fafc; }
.role-chip span { display: block; font-size: 11.5px; color: var(--muted); margin-top: 3px; }

.hero-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: var(--subtle);
  letter-spacing: 0.08em;
}

.auth-side {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(24px, 4vw, 60px);
  background: #091523;
}

.auth-card {
  width: min(420px, 100%);
  padding: 34px 30px;
  border-radius: 14px;
  background: #0d1d2e;
  border: 1px solid #23394b;
  color: #f1f8ff;
}

.card-kicker {
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.12em;
  color: #8ef1de;
  margin-bottom: 8px;
}

h2 { font-size: 28px; font-weight: 700; letter-spacing: -0.025em; margin: 0 0 8px; color: #f1f8ff; }
.sub { font-size: 13.5px; color: #b7cadc; line-height: 1.55; margin: 0 0 22px; }

label { display: block; margin: 16px 0; }
label span { display: block; font-size: 13px; font-weight: 600; color: #d5e5f2; margin-bottom: 7px; }

input {
  width: 100%;
  border-radius: 10px;
  font-size: 15px;
  padding: 13px 14px;
  border: 1px solid #334a60;
  background: #102235;
  color: white;
}

input:focus {
  outline: none;
  border-color: var(--sea);
}

.cta {
  width: 100%;
  margin-top: 10px;
  border-radius: 10px;
  font-size: 15px;
  padding: 13px 16px;
  cursor: pointer;
  border: 0;
  color: #052530;
  background: var(--sea);
  font-weight: 700;
}

.cta:hover:not(:disabled) { filter: brightness(1.06); }
.cta:disabled { opacity: 0.65; cursor: wait; }

.switch {
  width: 100%;
  margin-top: 10px;
  padding: 9px;
  background: transparent;
  border: 0;
  color: var(--sea);
  font-size: 13.5px;
  font-weight: 500;
  cursor: pointer;
}

.err {
  color: #ffbaba;
  background: rgba(127, 29, 29, 0.35);
  border: 1px solid rgba(239, 68, 68, 0.4);
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 13px;
  margin: 10px 0;
}

@media (max-width: 900px) {
  .landing { grid-template-columns: 1fr; }
  .hero { border-right: 0; border-bottom: 1px solid var(--rim); padding: 26px 20px; }
  .hero-copy { margin: 18px 0 12px; }
  .role-row { grid-template-columns: 1fr; }
  .hero-foot { display: none; }
  .auth-card { padding: 28px 22px; }
}
</style>

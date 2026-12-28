<template>
  <router-view v-if="$route.path==='/login'"/>
  <div v-else-if="session?.user" class="app-shell"  @keydown.esc="mobileMenu=false">
    <!-- Mobile Top Header -->
    <header class="mobile-header">
      <div class="brand-row">
        <Icon name="brand"/>
        <span class="brand-name">AquaTrace</span>
      </div>
      <button class="menu-btn" aria-label="Toggle navigation" :aria-expanded="mobileMenu" @click="mobileMenu = !mobileMenu">☰</button>
    </header>

    <button v-if="mobileMenu" class="veil" aria-label="Close menu" @click="mobileMenu=false"></button>
    <aside :class="['sidebar', mobileMenu ? 'open' : '']">
      <div class="brand">
        <Icon name="brand"/>
        <div>
          <div class="brand-name">OCEAN TRACE</div>
          <div class="brand-role">AquaTrace · Satellite Intel</div>
        </div>
      </div>


      <nav aria-label="Main navigation" class="nav" @click="mobileMenu = false">
        <template v-if="session.user.role==='admin'">
          <div class="nav-heading">Administration</div>
          <router-link to="/admin" class="nav-link" active-class="active"><Icon name="grid"/>Admin dashboard</router-link>
          <router-link to="/investigations" class="nav-link" active-class="active"><Icon name="folder"/>Investigations</router-link>
          <router-link to="/users" class="nav-link" active-class="active"><Icon name="users"/>User management</router-link>
          <router-link to="/activity" class="nav-link" active-class="active"><Icon name="history"/>Activity logs</router-link>
        </template>
        <div class="nav-heading">Workspace</div>
        <router-link to="/" class="nav-link" active-class="active"><Icon name="grid"/>Dashboard</router-link>
        <router-link to="/live" class="nav-link" active-class="active"><Icon name="satellite"/>Live Ocean Monitor</router-link>
        <router-link to="/new-investigation" class="nav-link" active-class="active"><Icon name="lab"/>New Investigation</router-link>
        <router-link to="/history" class="nav-link" active-class="active"><Icon name="history"/>Existing Cases</router-link>
        <router-link to="/evidence" class="nav-link" active-class="active"><Icon name="folder"/>Evidence Management</router-link>
        <router-link to="/reports" class="nav-link" active-class="active"><Icon name="file"/>Reports</router-link>
        <router-link v-if="session.user.role==='admin'" to="/alerts" class="nav-link" active-class="active"><Icon name="bell"/>Alerts &amp; Notifications <b v-if="session.unread" class="count">{{session.unread}}</b></router-link>
        <router-link to="/assistant" class="nav-link" active-class="active"><Icon name="spark"/>AI Assistant</router-link>
        <div class="nav-heading">Analysis &amp; Imagery</div>
        <router-link to="/results" class="nav-link" active-class="active"><Icon name="droplet"/>Spill Results</router-link>
        <router-link to="/image-summary" class="nav-link" active-class="active"><Icon name="compare"/>Image Summary</router-link>
      </nav>

      <div class="sidebar-footer">
        <div class="user-card">
          <div class="u-name" :title="session.user.display||session.user.name">{{session.user.display||session.user.name}}</div>
          <span class="role-pill">{{roleLabel(session.user.role)}}</span>
        </div>
        <button class="logout-btn" :disabled="leaving" @click="signOut">Sign out</button>
        <p v-if="logoutError" role="alert">{{logoutError}}</p>
        <button class="logout-btn subtle" @click="clearCase(true)"><Icon name="bin"/>Clear uploaded image</button>
      </div>
    </aside>

    <!-- Main Workspace -->
    <main class="workspace">
      <div class="workspace-inner">
        <router-view :key="$route.fullPath" />
      </div>
    </main>
  </div>
</template>

<script setup>
import Icon from './Icon.vue'
import {discardDrafts,pruneImages} from './drafts'
pruneImages()
import { ref, onUnmounted } from 'vue'
import { store } from './store'

import {useRouter} from 'vue-router'
import {request,session} from './session'
const router=useRouter(),leaving=ref(false),logoutError=ref('')
const roleLabel=r=>({admin:'Administrator',officer:'Officer',analyst:'Analyst',user:'Analyst'})[r]||'User'
const poll=setInterval(async()=>{
  const user=session.value?.user
  if(!user||document.hidden)return
  try{
    const state=await request('')
    if(session.value?.user!==user)return
    if(state.user?.name!==user.name || state.user?.role!==user.role){
      clearCase()
      window.location.replace('/login')
    }
    else session.value.unread=state.unread
  }catch{ /* Keep the previous count until the local server responds. */ }
},30000)
onUnmounted(()=>clearInterval(poll))
async function signOut(){
  leaving.value=true
  try{
    await request('/logout',{})
    clearCase()
    mobileMenu.value=false
    await router.replace('/login')
  }catch(e){logoutError.value=e.message}
  finally{leaving.value=false}
}
const mobileMenu = ref(false)
function clearCase(manual=false) {
  if(manual&&!window.confirm('Clear the uploaded image and unsaved drafts in this tab?'))return
  discardDrafts()
  store.setCase(null)
  if(manual)window.location.reload()
}
</script>

<style>
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font-sans)}
button,input,select,textarea{font-family:inherit}
:focus-visible{outline:2px solid var(--cyan);outline-offset:3px}
.ot-icon,.ot-symbol{flex:none;vertical-align:middle}
.ot-symbol{width:36px;height:36px}
.app-shell{display:flex;height:100vh;height:100dvh;overflow:hidden;background:#08121f;color:#f0f6fd}
.sidebar,.mobile-header{background:#0b1726;color:#f0f6fd;border-right:1px solid #203246}
.sidebar{display:flex;flex-direction:column;width:244px;flex:none;overflow-y:auto;padding:24px 14px 18px}
.brand,.brand-row,.nav-link,.logout-btn,.mobile-header{display:flex;align-items:center;gap:11px}
.brand{padding:0 7px 20px;border-bottom:1px solid var(--rim)}
.brand-name{font-weight:780;letter-spacing:.095em;font-size:14.5px;color:#f0f6fd}
.brand-role{font-size:11.5px;color:#9bb0c5;margin-top:3px;font-weight:500}
.nav-heading{font-size:10.5px;color:#8fa6bc;font-weight:700;letter-spacing:.15em;text-transform:uppercase;margin:18px 10px 6px}
.nav{flex:1;display:flex;flex-direction:column;gap:4px}
.nav-link{position:relative;padding:9px 10px;color:var(--muted);text-decoration:none;font-size:13.5px;font-weight:520;border:1px solid transparent;border-radius:10px;transition:background .16s,color .16s}
.count{margin-left:auto;border-radius:20px;padding:2px 7px;font-size:11px;font-family:var(--font-mono);font-weight:700;background:#ffcf86;color:#34240e}
.nav-link:hover,.logout-btn:hover{background:#192c3f;color:#ffffff}
.nav-link.active{background:#123238;border-color:#20464f;color:#85eee0;font-weight:640}
.nav-link.active::before{display:none}
.sidebar-footer{border-top:1px solid var(--rim);padding:16px 4px 0;margin-top:20px}
.user-card{display:flex;flex-direction:column;align-items:flex-start;gap:6px;padding:8px 10px;margin-bottom:10px;background:#101f30;border:1px solid #23394b;border-radius:9px}
.u-name{display:flex;align-items:center;gap:7px;font-size:12.5px;font-weight:600;color:#e6f0f8;width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.u-name::before{content:"";flex:none;width:7px;height:7px;border-radius:50%;background:var(--sea);box-shadow:0 0 0 3px #68e3d219}
.role-pill{display:inline-block;font-size:10px;font-family:var(--font-mono);text-transform:uppercase;letter-spacing:.05em;padding:2px 7px;border-radius:5px;background:#123238;color:#85eee0;border:1px solid #20464f;font-weight:600}
.logout-btn,.menu-btn{cursor:pointer;background:transparent;border:1px solid #314459;border-radius:9px;color:var(--muted);padding:10px;font-size:12.5px;font-weight:500;transition:all .16s ease}
.logout-btn.subtle{border-color:#23394b;color:#9bb0c5}
.logout-btn{margin-top:7px;width:100%;justify-content:center;gap:7px}
.workspace{flex:1;min-width:0;overflow-y:auto;background:radial-gradient(ellipse 65% 460px at 85% -10%,#12354588,transparent),#08121f;color:#f0f6fd}
.workspace-inner{max-width:1360px;margin:auto;padding:clamp(18px,2.5vw,34px)}
.mobile-header,.veil{display:none}
@media(max-width:960px){
  .app-shell{flex-direction:column}
  .mobile-header{display:flex;justify-content:space-between;padding:10px 16px;height:60px;border-right:0;border-bottom:1px solid var(--rim);z-index:25}
  .menu-btn{font-size:18px;padding:6px 11px}
  .ot-symbol{width:30px;height:30px}
  .sidebar{position:fixed;top:60px;bottom:0;left:0;z-index:30;visibility:hidden;transform:translateX(-100%);transition:transform .22s ease,visibility .22s ease}
  .sidebar.open{visibility:visible;transform:none;box-shadow:16px 0 40px rgba(0,0,0,.55)}
  .veil{display:block;background:rgba(2,8,18,.68);backdrop-filter:blur(4px);position:fixed;inset:60px 0 0;width:100%;z-index:29;border:0}
  .workspace-inner{padding:18px 14px}
}
@media print{
  .sidebar,.mobile-header,.veil{display:none!important}
  .app-shell,.workspace,.workspace-inner{display:block!important;overflow:visible!important;height:auto!important;padding:0!important;background:white!important;color:#0f172a!important}
}
</style>

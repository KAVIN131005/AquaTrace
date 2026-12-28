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
          <div class="brand-name">AquaTrace</div>
          <div class="brand-role">Satellite investigation</div>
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
        <router-link to="/" class="nav-link" active-class="active"><Icon name="gulf"/>Dashboard</router-link>
        <router-link to="/live" class="nav-link" active-class="active"><Icon name="layers"/>Live Ocean Monitor</router-link>
        <router-link to="/history" class="nav-link" active-class="active"><Icon name="history"/>History</router-link>
        <router-link to="/evidence" class="nav-link" active-class="active"><Icon name="folder"/>Evidence management</router-link>
        <router-link to="/reports" class="nav-link" active-class="active"><Icon name="file"/>Reports</router-link>
        <router-link v-if="session.user.role==='admin'" to="/alerts" class="nav-link" active-class="active"><Icon name="bell"/>Alerts &amp; notifications <b v-if="session.unread" class="count">{{session.unread}}</b></router-link>
        <router-link to="/assistant" class="nav-link" active-class="active"><Icon name="chat"/>AI Investigation Assistant</router-link>
        <div class="nav-heading">Imagery</div>
        <router-link to="/new-investigation" class="nav-link" active-class="active"><Icon name="lab"/>Image lab</router-link>
        <router-link to="/results" class="nav-link" active-class="active"><Icon name="layers"/>Image results</router-link>
        <router-link to="/image-summary" class="nav-link" active-class="active"><Icon name="file"/>Image summary</router-link>
      </nav>

      <div class="sidebar-footer">
        <div class="user-email">{{session.user.display||session.user.name}} · {{session.user.role==='admin'?'Administrator':'User'}}</div>
        <button class="logout-btn" :disabled="leaving" @click="signOut">Sign out</button>
        <p v-if="logoutError" role="alert">{{logoutError}}</p>
        <button class="logout-btn" @click="clearCase(true)"><Icon name="bin"/>Clear uploaded image</button>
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
:root{color-scheme:dark;--surface:#101f30;--rim:#23394b;--muted:#adbdcc;--sea:#68e3d2}
body{margin:0}
button,input,select{font-family:inherit}
:focus-visible{outline:3px solid #7dd3fc;outline-offset:4px}
.ot-icon,.ot-symbol{flex:none;vertical-align:middle}
.ot-symbol{width:38px;height:38px}
.app-shell{display:flex;height:100vh;height:100dvh;overflow:hidden;background:#08121f;color:#f0f6fd}
.sidebar,.mobile-header{background:#0b1726;border-right:1px solid #203246}
.sidebar{display:flex;flex-direction:column;width:244px;flex:none;overflow:auto;padding:28px 16px 20px}
.brand,.brand-row,.nav-link,.logout-btn,.user-email,.mobile-header{display:flex;align-items:center;gap:12px}
.brand{padding:0 7px 26px;border-bottom:1px solid var(--rim)}
.brand-name{font-weight:780;letter-spacing:.095em;font-size:15px}
.brand-role{font-size:12px;color:#9bb0c5;margin-top:4px}
.nav-heading{font-size:10.5px;color:#8fa6bc;font-weight:700;letter-spacing:.16em;text-transform:uppercase;margin:18px 10px 6px}
.nav{flex:1;display:flex;flex-direction:column;gap:5px}
.nav-link{padding:10px;color:var(--muted);text-decoration:none;font-size:14px;font-weight:520;border:1px solid transparent;border-radius:10px;transition:background .18s,color .18s}
.count{margin-left:auto;border-radius:20px;padding:3px 7px;font-size:12px;background:#ffcf86;color:#34240e}
.nav-link:hover,.logout-btn:hover{background:#192c3f;color:white}
.nav-link.active{background:#123238;border-color:#20464f;color:#85eee0;font-weight:640}
.sidebar-footer{border-top:1px solid var(--rim);padding:20px 4px 0;margin-top:28px}
.user-email{overflow-wrap:anywhere;font-size:12px;color:var(--muted);margin:0 6px 16px;gap:9px}
.user-email:before{content:"";width:7px;height:7px;border-radius:50%;background:var(--sea);box-shadow:0 0 0 4px #68e3d219}
.logout-btn,.menu-btn{cursor:pointer;background:transparent;border:1px solid #314459;border-radius:9px;color:var(--muted);padding:11px;font-size:13px}
.logout-btn{margin-top:7px;width:100%;justify-content:center;gap:8px}
.workspace{flex:1;min-width:0;overflow-y:auto;background:radial-gradient(ellipse 65% 460px at 85% -10%,#12354588,transparent)}
.workspace-inner{max-width:1320px;margin:auto;padding:clamp(24px,3vw,48px)}
.mobile-header,.veil{display:none}
@media(max-width:900px){
  .app-shell{flex-direction:column}
  .mobile-header{display:flex;justify-content:space-between;padding:10px 18px;height:62px;border-bottom:1px solid var(--rim)}
  .menu-btn{font-size:18px;padding:6px 10px}
  .ot-symbol{width:32px;height:32px}
  .sidebar{position:fixed;top:62px;bottom:0;left:0;z-index:20;visibility:hidden;transform:translateX(-100%)}
  .sidebar.open{visibility:visible;transform:none}
  .veil{display:block;background:#02081299;position:fixed;inset:62px 0 0;width:100%;z-index:19;border:0}
  .workspace-inner{padding:24px 16px}
}
@media print{
  .sidebar,.mobile-header,.veil{display:none!important}
  .app-shell,.workspace,.workspace-inner{display:block!important;overflow:visible!important;height:auto!important;padding:0!important;background:white!important}
}
</style>

import './library.css'
import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import LoginView from './views/LoginView.vue'
import {session,connectionError,request} from './session'
import App from './App.vue'
import HistoryView from './views/HistoryView.vue'
import GulfView from './views/GulfView.vue'
import NewInvestigationView from './views/NewInvestigationView.vue'
import ResultsView from './views/ResultsView.vue'
import AdminView from './views/AdminView.vue'
import AssistantView from './views/AssistantView.vue'
import AlertsView from './views/AlertsView.vue'
import EvidenceView from './views/EvidenceView.vue'
import ReportLibrary from './views/ReportLibrary.vue'
import ReportsView from './views/ReportsView.vue'
import LiveMonitorView from './views/LiveMonitorView.vue'

const routes = [
  ...['admin','investigations','users','activity'].map(page=>({
    path:'/'+page,component:AdminView,meta:{admin:true},props:{page}
  })),
  { path:'/assistant',component:AssistantView },
  { path:'/login', component:LoginView },
  { path: '/history', component: HistoryView },
  { path: '/', component: GulfView },
  { path: '/live', component: LiveMonitorView },
  { path: '/chips', redirect: '/new-investigation' },
  { path: '/new-investigation', component: NewInvestigationView },
  { path: '/results', component: ResultsView },
  { path: '/image-summary', component: ReportsView },
  { path: '/reports', component: ReportLibrary },
  { path: '/evidence', component: EvidenceView },
  { path: '/alerts', component: AlertsView, meta:{admin:true} },
  { path: '/:pathMatch(.*)*', redirect: '/' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async to=>{
  connectionError.value=''
  try{
    session.value=await request('')
  }catch(e){
    session.value=null
    connectionError.value=e.message
  }
  if(to.path==='/login')return session.value?.user ? '/' : true
  if(!session.value?.user)return {path:'/login',query:to.fullPath==='/'?{}:{next:to.fullPath}}
  if(to.meta.admin && session.value.user.role!=='admin')return '/'
})

createApp(App).use(router).mount('#app')

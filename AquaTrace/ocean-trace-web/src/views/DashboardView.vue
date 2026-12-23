<template>
  <div class="dash">
    <div class="top-bar">
      <div>
        <h1>Image lab</h1>
        <p class="sub">
          <span class="role-tag">Research only</span>
          Use Gulf investigation for mapped cases. This lab processes individual image chips.
        </p>
      </div>
      <div class="action-row">
        <router-link to="/new-investigation" class="btn-primary">+ New Investigation</router-link>
        <button class="btn-demo" @click="openDemo">Open simulated scenario</button>
      </div>
    </div>

    <!-- Minimalist Module Filter Tabs -->
    <div class="tabs-scroll">
      <button
        v-for="tab in tabs"
        :key="tab.id"
        :class="['tab-pill', activeTab === tab.id ? 'active' : '']"
        @click="activeTab = tab.id"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- KPI Row -->
    <div class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-lbl">Inference service</span>
        <span class="kpi-num" :class="health.status === 'ready' ? 'sky' : 'amber'">{{ health.status || 'checking' }}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-lbl">Checkpoint</span>
        <span class="kpi-num" style="font-size:1rem">{{ health.checkpoint || 'unavailable' }}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-lbl">Held-out test pixel IoU</span>
        <span class="kpi-num amber">{{ health.held_out_test?.pixel_iou != null ? (health.held_out_test.pixel_iou * 100).toFixed(2) + '%' : 'not reported' }}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-lbl">Supported upload</span>
        <span class="kpi-num sky" style="font-size:1rem">JPEG / PNG chips only</span>
      </div>
    </div>
    <p class="benchmark-note">The held-out IoU is measured on 22 tiles from the supplied Cantarell dataset; it is not accuracy on new scenes or a production performance guarantee.</p>

    <!-- Ordered Sections -->
    <div class="stack">
      <section
        v-for="sec in orderedSections"
        :key="sec.id"
        :class="['card', activeTab === sec.id ? 'focused' : (activeTab !== 'dashboard' ? 'muted-card' : '')]"
      >
        <div class="card-head">
          <h2>{{ sec.label }}</h2>
          <router-link v-if="sec.route" :to="sec.route" class="link">Open →</router-link>
        </div>

        <div v-if="sec.id === 'map'">
          <div class="map-placeholder">
            <strong>No georeferenced case data</strong>
            <span>Image-chip predictions do not include map coordinates, drift, or vessel tracks.</span>
          </div>
        </div>

        <div v-else-if="sec.id === 'alerts'" class="alerts-list">
          <p v-if="!alerts.length" class="desc">No live or incident-specific alerts are connected.</p>
          <div v-for="a in alerts" :key="a.id" class="alert-row">
            <span :class="['dot', a.severity === 'HIGH' ? 'red' : 'sky']"></span>
            <div class="alert-content">
              <div class="alert-title">{{ a.title }} <span class="time">{{ a.time }}</span></div>
              <div class="alert-desc">{{ a.detail }}</div>
            </div>
          </div>
        </div>

        <div v-else-if="sec.id === 'investigations'" class="table-wrap">
          <p v-if="!investigations.length" class="desc">There is no server-side investigation history. The current result is stored only in this browser.</p>
          <table class="table">
            <thead>
              <tr>
                <th>Case ID</th><th>Name</th><th>Region</th><th>Date</th><th>Area</th><th>Top Suspect</th><th>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="inv in investigations" :key="inv.id">
                <td class="mono">{{ inv.id }}</td>
                <td class="strong">{{ inv.name }}</td>
                <td>{{ inv.region }}</td>
                <td>{{ inv.date }}</td>
                <td>{{ inv.area_km2 }} km²</td>
                <td>{{ inv.top_suspect }}</td>
                <td><span class="status-pill">{{ inv.status }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>

        <p v-else class="desc">{{ sec.summary }}</p>
      </section>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { API_BASE } from '../store'
import { store } from '../store'
import { simulatedCase } from '../demo'

const router = useRouter()
const health = ref({})
const investigations = ref([])
const alerts = ref([])
const activeTab = ref('dashboard')

const tabs = [
  { id: 'dashboard', label: 'All Modules' },
  { id: 'investigations', label: 'New Investigation' },
  { id: 'satellite', label: 'Satellite Imagery' },
  { id: 'detection', label: 'Spill Detection' },
  { id: 'trajectory', label: 'Trajectory Analysis' },
  { id: 'ais', label: 'AIS Vessel Tracking' },
  { id: 'attribution', label: 'AI Attribution' },
  { id: 'evidence', label: 'Evidence Management' },
  { id: 'reports', label: 'Reports' },
  { id: 'alerts', label: 'Alerts' },
]

const baseSections = [
  { id: 'map', label: 'Geographical Overview' },
  { id: 'alerts', label: 'Alerts & Notifications' },
  { id: 'investigations', label: 'Investigations', route: '/new-investigation' },
  { id: 'satellite', label: 'Satellite Imagery', route: '/new-investigation', summary: 'Upload one grayscale JPEG or PNG image chip. SAFE folders, GeoTIFF calibration, and Sentinel-2 ingestion are not supported.' },
  { id: 'detection', label: 'Spill Detection (U-Net)', route: '/new-investigation', summary: 'Run segmentation on an uploaded image. Metrics are reported in pixels; IoU requires labeled evaluation data.' },
  { id: 'trajectory', label: 'Trajectory Analysis', summary: 'Unavailable until georeferenced imagery and time-matched wind/current observations are supplied.' },
  { id: 'ais', label: 'AIS Vessel Tracking', summary: 'Historical AIS matching is not connected to uploaded incident results.' },
  { id: 'attribution', label: 'Vessel Attribution', summary: 'No suspect ranking is produced without incident-specific AIS and drift evidence.' },
  { id: 'evidence', label: 'Evidence Management', summary: 'Evidence storage and audit history are not implemented.' },
  { id: 'reports', label: 'Reports', summary: 'Verified forensic reports are not available in this prototype.' },
]

const orderedSections = computed(() => {
  if (activeTab.value === 'dashboard') return baseSections
  return [...baseSections.filter(s => s.id === activeTab.value), ...baseSections.filter(s => s.id !== activeTab.value)]
})

function openDemo() {
  store.setCase(simulatedCase)
  router.push('/results')
}

onMounted(async () => {
  try {
    const response = await fetch(`${API_BASE}/api/health`)
    if (response.ok) health.value = await response.json()
  } catch {
    health.value = { status: 'offline' }
  }
})
</script>

<style scoped>
.top-bar { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }
h1 { margin: 0; font-size: 1.5rem; font-weight: 700; letter-spacing: -0.025em; color: #fafafa; }
.sub { margin: 4px 0 0; font-size: 0.85rem; color: #71717a; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.role-tag { background: rgba(56,189,248,0.14); color: #38bdf8; border: 1px solid rgba(56,189,248,0.3); padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 600; }
.btn-primary { background: #fafafa; color: #09090b; padding: 9px 16px; border-radius: 8px; text-decoration: none; font-size: 0.84rem; font-weight: 600; transition: 0.15s; white-space: nowrap; }
.btn-primary:hover { background: #e4e4e7; }
.action-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.btn-demo { padding: 9px 14px; border-radius: 8px; background: #3f1d46; color: #f0abfc; border: 1px solid rgba(240,171,252,.35); font: inherit; font-size: .82rem; font-weight: 600; cursor: pointer; }
.btn-demo:hover { background: #582660; }

.tabs-scroll { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 14px; margin-bottom: 20px; border-bottom: 1px solid rgba(255,255,255,0.08); }
.tab-pill { background: transparent; color: #a1a1aa; border: 1px solid rgba(255,255,255,0.08); padding: 6px 13px; border-radius: 999px; font-size: 0.78rem; font-weight: 500; cursor: pointer; white-space: nowrap; transition: all 0.15s; }
.tab-pill:hover { color: #fafafa; border-color: rgba(255,255,255,0.2); }
.tab-pill.active { background: #fafafa; color: #09090b; border-color: #fafafa; font-weight: 600; }

.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; margin-bottom: 24px; }
.kpi-card { background: #111113; border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; padding: 18px 20px; display: flex; flex-direction: column; gap: 8px; }
.kpi-lbl { font-size: 0.76rem; color: #a1a1aa; font-weight: 500; }
.kpi-num { font-size: 1.75rem; font-weight: 700; letter-spacing: -0.03em; color: #fafafa; }
.kpi-num.amber { color: #fbbf24; }
.kpi-num.red { color: #f87171; }
.kpi-num.sky { color: #38bdf8; }
.benchmark-note { color: #fbbf24; background: rgba(120,53,15,.18); border: 1px solid rgba(251,191,36,.22); padding: 10px 12px; border-radius: 8px; font-size: .8rem; margin: -10px 0 22px; }

.stack { display: flex; flex-direction: column; gap: 16px; }
.card { background: #111113; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 20px; transition: all 0.2s ease; }
.card.focused { border-color: #38bdf8; background: #14171f; }
.card.muted-card { opacity: 0.4; }
.card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
h2 { margin: 0; font-size: 0.95rem; font-weight: 600; color: #fafafa; }
.link { font-size: 0.8rem; color: #38bdf8; text-decoration: none; font-weight: 500; }
.desc { margin: 0; font-size: 0.84rem; color: #a1a1aa; line-height: 1.5; }

.map-placeholder { min-height: 180px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.08); background: radial-gradient(ellipse at center, #14212c, #09090b 70%); display: flex; flex-direction: column; justify-content: center; align-items: center; gap: 8px; text-align: center; padding: 20px; color: #a1a1aa; }
.map-placeholder strong { color: #fafafa; }

.alerts-list { display: flex; flex-direction: column; }
.alert-row { display: flex; align-items: flex-start; gap: 12px; padding: 10px 0; border-bottom: 1px solid rgba(255,255,255,0.06); }
.alert-row:last-child { border-bottom: none; }
.dot { width: 8px; height: 8px; border-radius: 50%; margin-top: 6px; flex-shrink: 0; }
.dot.red { background: #f87171; }
.dot.sky { background: #38bdf8; }
.alert-title { font-size: 0.84rem; font-weight: 600; color: #fafafa; }
.time { color: #71717a; font-weight: 400; font-size: 0.76rem; margin-left: 6px; }
.alert-desc { font-size: 0.79rem; color: #a1a1aa; margin-top: 2px; }

.table-wrap { overflow-x: auto; }
.table { width: 100%; border-collapse: collapse; font-size: 0.83rem; }
.table th { text-align: left; padding: 10px 12px; color: #71717a; font-weight: 500; font-size: 0.75rem; border-bottom: 1px solid rgba(255,255,255,0.08); }
.table td { padding: 12px; border-bottom: 1px solid rgba(255,255,255,0.05); color: #d4d4d8; }
.table tr:hover td { background: rgba(255,255,255,0.02); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.78rem; color: #a1a1aa; }
.strong { font-weight: 600; color: #fafafa; }
.status-pill { font-size: 0.72rem; padding: 3px 9px; border-radius: 999px; background: rgba(16,185,129,0.12); color: #34d399; font-weight: 600; }
</style>

<script setup>
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { request, session } from '../session'

const items = ref([])
const error = ref('')
const filter = ref('All')
const loading = ref(true)

const CATEGORIES = ['All', 'Unread', 'LiveDetection', 'CoastalRisk', 'DarkVessel', 'HighRiskCandidate', 'AIS', 'Investigation', 'Evidence', 'Report']

const kindLabel = (k) => ({
  LiveDetection: 'Oil Spill Detected',
  CoastalRisk: 'Coastal Risk',
  DarkVessel: 'Unmatched SAR Vessel',
  HighRiskCandidate: 'High-Risk Candidate',
  AIS: 'AIS Flag',
  Investigation: 'Investigation',
  Evidence: 'Evidence',
  Report: 'Report',
})[k] || k

const kindClass = (k, seen) => {
  if (['LiveDetection', 'CoastalRisk', 'DarkVessel', 'HighRiskCandidate'].includes(k)) return 'danger'
  return seen ? '' : 'pending'
}

const visible = computed(() =>
  items.value.filter((a) => filter.value === 'All' || (filter.value === 'Unread' ? !a.seen : a.kind === filter.value))
)

const unreadCount = computed(() => items.value.filter((a) => !a.seen).length)

let timer, revision = 0
async function refresh() {
  const version = ++revision
  try {
    const rows = await request('/alerts')
    if (version !== revision || session.value?.user?.role !== 'admin') return
    items.value = rows
    session.value.unread = rows.filter((a) => !a.seen && !(session.value.user.muted ?? []).includes(a.kind)).length
    error.value = ''
  } catch (e) {
    items.value = []
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function mark(id) {
  try {
    await request('/alerts/' + id + '/read', {})
    await refresh()
  } catch (e) {
    error.value = e.message
  }
}

async function markAllRead() {
  const unread = items.value.filter((a) => !a.seen)
  for (const a of unread) {
    try { await request('/alerts/' + a.id + '/read', {}) } catch {}
  }
  await refresh()
}

onMounted(() => { refresh(); timer = setInterval(refresh, 30000) })
onUnmounted(() => { revision++; clearInterval(timer) })
</script>

<template>
  <section class="library">
    <h1>Alerts &amp; Notifications</h1>
    <p>Proactive incident inbox · Alerts are generated automatically from live Sentinel-1 oil spill detections, coastal impact risks, unmatched SAR targets, high-scoring AIS candidates, and case updates. Zero simulated or mock entries.</p>

    <div class="bar">
      <strong class="mono">{{ unreadCount }} unread · {{ items.length }} total</strong>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <select v-model="filter" aria-label="Filter notifications">
          <option v-for="kind in CATEGORIES" :key="kind" :value="kind">{{ kind === 'All' || kind === 'Unread' ? kind : kindLabel(kind) }}</option>
        </select>
        <button v-if="unreadCount" @click="markAllRead">Mark all read</button>
        <button class="primary" @click="refresh">Refresh</button>
      </div>
    </div>

    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loading">Loading live notifications…</p>
    <div v-else-if="!visible.length" class="empty">
      <p style="margin:0;font-weight:600;color:var(--text-soft)">No alerts in this view.</p>
      <p style="margin:6px 0 0">New alerts appear automatically when you save a detection in <router-link to="/live">Live Ocean Monitor</router-link>, upload evidence, or update an investigation.</p>
    </div>

    <article v-for="a in visible" :key="a.id" :class="{ fresh: !a.seen }">
      <div>
        <span class="tag" :class="kindClass(a.kind, a.seen)">{{ kindLabel(a.kind) }} · {{ a.seen ? 'Read' : 'Unread' }}</span>
        <h2>{{ a.case_id ? `#${a.case_id} · ${a.name}` : a.name }}</h2>
        <p>{{ a.message }}</p>
        <time v-if="a.created">{{ a.created }} UTC</time>
      </div>
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <router-link v-if="a.case_id" :to="{ path: a.kind === 'Evidence' ? '/evidence' : a.kind === 'Report' ? '/reports' : '/', query: { case: a.case_id } }">
          Open {{ a.kind === 'Evidence' ? 'evidence' : a.kind === 'Report' ? 'report' : 'case' }} →
        </router-link>
        <router-link v-else to="/live">Open Live Monitor →</router-link>
        <button v-if="!a.seen" @click="mark(a.id)">Mark read</button>
      </div>
    </article>
  </section>
</template>

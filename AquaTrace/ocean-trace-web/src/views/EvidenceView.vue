<script setup>
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { session, request } from '../session'
import { API_BASE } from '../store'

const route = useRoute()
const cases = session.value.cases
const id = ref(route.query.case ? Number(route.query.case) : cases[0]?.id)
const rows = ref([])
const note = ref('')
const picker = ref(null)
const error = ref('')
const busy = ref(false)
const reviewNotes = ref({})

const path = () => '/cases/' + id.value + '/evidence'

const statusClass = (s) => ({
  accepted: 'accepted',
  disputed: 'danger',
  reviewed: 'info',
  pending: 'pending',
})[s] || 'pending'

const statusLabel = (r) => {
  const s = r.review_status || (r.reviewed_by ? 'reviewed' : 'pending')
  if (s === 'pending') return 'Pending review'
  const cap = s.charAt(0).toUpperCase() + s.slice(1)
  return r.reviewed_by ? `${cap} by ${r.reviewed_by}` : cap
}

async function update(action, status = 'reviewed') {
  busy.value = true
  error.value = ''
  try {
    if (action === 'add') {
      const file = picker.value.files[0]
      if (!file && !note.value.trim()) throw Error('Enter a note or choose a file.')
      if (file?.size > 10485760) throw Error('Choose a file up to 10 MB.')
      const data = new FormData()
      data.append('note', note.value)
      if (file) data.append('file', file)
      await request(path(), data)
      note.value = ''
      picker.value.value = ''
    } else if (action) {
      await request(path() + '/' + action + '/review', {
        status,
        note: (reviewNotes.value[action] || '').trim(),
      })
      reviewNotes.value[action] = ''
    }
    rows.value = await request(path())
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

watch(id, () => {
  rows.value = []
  note.value = ''
  if (picker.value) picker.value.value = ''
  if (id.value) update()
}, { immediate: true })
</script>

<template>
  <section class="library">
    <h1>Evidence Management</h1>
    <p>Attach files and observations to a saved investigation. Entries retain their author, UTC timestamp, and SHA-256 integrity checksum. Officers can mark items Reviewed, Accepted, or Disputed.</p>
    <p v-if="!cases.length" class="empty">Save an investigation on the <router-link to="/">dashboard</router-link> to attach evidence.</p>
    <template v-else>
      <div class="bar">
        <label style="flex:1;min-width:220px">Investigation
          <select v-model="id" :disabled="busy" style="margin-left:8px;min-width:220px">
            <option v-for="r in cases" :key="r.id" :value="r.id">#{{ r.id }} · {{ r.name }} · {{ r.owner }}</option>
          </select>
        </label>
        <router-link :to="{ path: '/', query: { case: id } }">Open case →</router-link>
      </div>

      <form v-if="cases.some(r => r.id === id)" @submit.prevent="update('add')">
        <label>Evidence note
          <textarea rows="3" maxlength="1000" v-model="note" :disabled="busy" placeholder="Describe the source, satellite pass, AIS record, or field observation"></textarea>
        </label>
        <div class="bar" style="margin:12px 0 4px;padding:10px 12px">
          <input type="file" aria-label="Supporting file" ref="picker" :disabled="busy" accept=".png,.jpg,.jpeg,.csv,.txt,.json,.geojson,.pdf" />
          <button class="primary" :disabled="busy">Add evidence</button>
        </div>
        <p style="font-size:12px">Accepted formats: PNG, JPEG, CSV, TXT, JSON, GeoJSON, PDF · Max 10 MB per file</p>
      </form>

      <p v-if="busy" role="status">Updating evidence…</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <p v-else-if="!rows.length" class="empty">No evidence attached to this investigation yet.</p>

      <article v-for="r in rows" :key="r.id" style="align-items:flex-start">
        <div>
          <span class="tag" :class="statusClass(r.review_status || (r.reviewed_by ? 'reviewed' : 'pending'))">
            {{ statusLabel(r) }}
          </span>
          <h2 style="margin-top:8px">{{ r.filename || 'Field note' }}</h2>
          <time>{{ r.author }} · {{ r.created }} UTC</time>
          <p v-if="r.note" style="white-space:pre-wrap;margin-top:8px;color:var(--text-soft)">{{ r.note }}</p>
          <p v-if="r.review_note" style="font-size:12.5px;color:var(--cyan);margin-top:6px">Officer comment: {{ r.review_note }}</p>
          <details v-if="r.digest" style="margin-top:8px">
            <summary>SHA-256 checksum</summary>
            <p class="mono" style="font-size:12px">{{ r.digest }}</p>
          </details>
        </div>

        <div style="display:flex;flex-direction:column;gap:8px;min-width:210px;align-items:stretch">
          <a v-if="r.filename" :href="API_BASE + '/api/workspace' + path() + '/' + r.id" download style="text-align:right">Download file ↓</a>
          <template v-if="session.user.role === 'admin'">
            <input
              v-model="reviewNotes[r.id]"
              type="text"
              placeholder="Optional officer comment"
              style="font-size:12.5px;padding:7px 10px"
            />
            <div style="display:flex;gap:6px">
              <button :disabled="busy" style="flex:1;padding:7px 8px;font-size:12px;color:#6ee7b7;border-color:rgba(16,185,129,.4)" @click="update(r.id, 'accepted')">Accept</button>
              <button :disabled="busy" style="flex:1;padding:7px 8px;font-size:12px;color:#7dd3fc;border-color:rgba(56,189,248,.4)" @click="update(r.id, 'reviewed')">Review</button>
              <button :disabled="busy" style="flex:1;padding:7px 8px;font-size:12px;color:#fda4af;border-color:rgba(244,63,94,.4)" @click="update(r.id, 'disputed')">Dispute</button>
            </div>
          </template>
        </div>
      </article>
    </template>
  </section>
</template>

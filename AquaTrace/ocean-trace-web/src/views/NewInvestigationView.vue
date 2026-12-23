<template>
  <div class="new-inv">
    <h2>Image segmentation</h2>
    <div class="btn-row" v-if="draftStatus">
      <span role="status">{{draftStatus}}</span>
      <button class="btn-sec" :disabled="loading||restoring" @click="discard">Discard draft</button>
    </div>
    <div class="panel" style="margin-top:16px">
      <h3>Full investigation · 15 January 2024</h3>
      <p class="muted">Use a matched Gulf radar image to calculate drift and compare AIS tracks. Uploading the original JPEG selects the corresponding georeferenced source tile.</p>
      <div class="btn-row">
        <router-link class="btn-primary" to="/?patch=C">Analyze Gulf patch C</router-link>
        <a style="color:#7dd3fc" :href="sample" download="Gulf-2024-C.jpg">Download matching JPEG</a>
      </div>
    </div>
    <div class="form-grid">
      <div class="panel">
        <h3>1. Incident Details</h3>
        <label>Investigation Name</label>
        <input v-model="caseName" type="text" placeholder="Image analysis" />
        <p class="muted">The location and acquisition date come from the matched dataset. Other uploads return pixel measurements only.</p>
        <button type="button" class="btn-sec" :disabled="loading||restoring" @click="useExample">Try a held-out image</button>
        <p class="muted">IMG_07_TILE_004.png · Cantarell, 27 July 2020</p>

      </div>

      <div class="panel">
        <h3>2. Satellite SAR Imagery</h3>
        <div class="upload-box" @click="$refs.fileInput.click()">
          <input ref="fileInput" :disabled="loading||restoring" type="file" :accept="sarAccept" @change="onFileChange" style="display:none" />
          <div style="font-size:2rem;">🛰️</div>
          <div class="upload-title">{{ fileName || 'Click to Upload Sentinel-1 SAR Image' }}</div>
          <div class="muted">Grayscale JPEG, PNG or Gulf GeoTIFF (A.tif through L.tif) up to 25 MB.</div>
        </div>

        <div v-if="error" class="error-message" role="alert">
          <strong>Choose another image</strong>
          <p>{{error}}</p>
          <button class="btn-sec" @click="$refs.fileInput.click()">Choose file</button>
          <button class="btn-sec" @click="useExample">Try a radar sample</button>
        </div>
        <div class="btn-row">
          <button class="btn-primary" :disabled="loading||restoring" @click="runPipeline">
            {{ loading ? 'Running U-Net inference...' : 'Analyze image' }}
          </button>
        </div>
      </div>
    </div>
    
  </div>
</template>

<script setup>
import {errorDetail} from '../session'
import {checkUpload,sarAccept,isTiff,fileProblem,tileMessage,imageKey} from '../sarCheck'
import { ref,nextTick } from 'vue'
import {useDraft} from '../drafts'
import { useRouter } from 'vue-router'
import gulfUploads from '../gulfUploads.json'
import tileIndex from '../tileIndex.json'
import { API_BASE, store } from '../store'

const router = useRouter()
const sample=import.meta.env.DEV && !import.meta.env.VITE_API_BASE?'/observations/C-raw.jpg':API_BASE+'/api/cases/C-raw.jpg'
const caseName = ref('Radar image analysis')
const selectedFile = ref(null)
const fileName = ref('')
const loading = ref(false)
const error = ref('')

const draft=useDraft('image',()=>({name:caseName.value}),selectedFile,
  saved=>{caseName.value=saved.name})
const draftStatus=draft.status
const restoring=ref(true)
draft.ready.then(()=>{
  fileName.value=selectedFile.value?.name||''
  restoring.value=false
})
async function discard(){
  selectedFile.value=null
  fileName.value=''
  caseName.value='Radar image analysis'
  error.value=''
  await nextTick()
  draft.clear()
}
async function useExample(){
  try {
    const res = await fetch(sample.replace('C-raw.jpg','IMG_07_TILE_004.png'))
    if(!res.ok)throw Error()
    selectedFile.value=new File([await res.blob()],'IMG_07_TILE_004.png',{type:'image/png'})
    fileName.value=selectedFile.value.name
    await runPipeline()
  } catch {error.value='Could not load the example image.'}
}
function onFileChange(e) {
  const file = e.target.files?.[0]
  error.value = ''
  selectedFile.value = null
  fileName.value = ''
  if (!file) return
  error.value=fileProblem(file)
  if(error.value){
    e.target.value=''
    return
  }
  e.target.value = ''
  selectedFile.value = file
  fileName.value = file.name
}

async function runPipeline() {
  if (!selectedFile.value) {
    error.value = 'Upload the SAR image you want to analyze.'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const file = selectedFile.value
    const key = await imageKey(file)
    if (gulfUploads[key]) {
      await router.push({path:'/',query:{patch:gulfUploads[key]}})
      return
    }
    if(isTiff(file))throw Error(tileMessage)
    await checkUpload(file,key)
    const fd = new FormData()
    fd.append('file', file)
    fd.append('case_name', caseName.value)
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 120_000)
    let res
    try {
      res = await fetch(`${API_BASE}/api/investigate`, { method: 'POST', body: fd, signal: controller.signal })
    } finally {
      clearTimeout(timeout)
    }
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(errorDetail(data.detail,'Image analysis failed.'))
    // Older local inference servers return only the pixel count.
    if (!data.detection.geolocation && crypto.subtle) {
      const geo = tileIndex[key]
      if (geo) {
        const [w,s,e,n] = geo.bounds
        const area = (e-w)*(n-s)*111.32**2*Math.cos((n+s)*Math.PI/360)*data.detection.positive_pixel_fraction
        data.detection.geolocation = {...geo, area:+area.toFixed(5)}
        data.detection.area_sq_km = data.detection.geolocation.area
      }
    }
    store.setCase(data)
    router.push('/?image=current')
  } catch (err) {
    error.value = err.name === 'AbortError'
      ? 'Inference took too long. Check that the local API is running and try again.'
      : err.message || 'Could not reach the inference API.'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
h2 { margin: 0; font-size: 1.4rem; }
.muted { color: #94a3b8; font-size: 0.82rem; margin-top: 4px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-top: 20px; }
.panel { background: #0f172a; border: 1px solid #1e293b; border-radius: 10px; padding: 20px; }
h3 { margin: 0 0 14px; font-size: 1rem; color: #38bdf8; }
label { display: block; font-size: 0.8rem; color: #94a3b8; margin: 12px 0 6px; }
input, select { width: 100%; padding: 10px; background: #1e293b; border: 1px solid #334155; border-radius: 8px; color: #f8fafc; }
.row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.upload-box { border: 2px dashed #334155; border-radius: 10px; padding: 34px 20px; text-align: center; cursor: pointer; background: #131d31; margin-bottom: 16px; }
.upload-box:hover { border-color: #38bdf8; }
.upload-title { font-weight: 600; color: #38bdf8; margin-top: 8px; }
.btn-row { display: flex; flex-wrap:wrap; align-items:center; gap: 10px; }
.btn-sec { flex: 1; padding: 11px; background: #334155; color: #fff; border: none; border-radius: 8px; cursor: pointer; font-weight: 600; }
.btn-primary { flex: 1.4; padding: 11px; background: #0284c7; color: #fff; border: none; border-radius: 8px; cursor: pointer; font-weight: 700; }
.btn-primary:disabled { opacity: 0.6; cursor: wait; }
.error-message{background:#362b20;border:1px solid #78582c;padding:16px;border-radius:12px;color:#ffda9b}.error-message button{margin:4px}
.research-warning { margin-top: 12px; padding: 12px; border: 1px solid #92400e; border-radius: 8px; color: #fcd34d; background: #451a03; font-size: .85rem; }
a.btn-primary{text-decoration:none; text-align:center}
.muted{line-height:1.6}
@media(max-width:750px){.form-grid{grid-template-columns:minmax(0,1fr)}}
</style>

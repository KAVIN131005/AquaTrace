<template>
  <div class="live-root">
    <!-- Slim Single-Row Header -->
    <header class="topbar">
      <div class="brand-grp">
        <span class="dot" :class="{ ok: readyCount > 0 }"></span>
        <h1>Live Ocean Monitor</h1>
      </div>

      <div class="top-actions">
        <div class="api-menu-wrap">
          <button class="chip-pill" @click="showApiStatus = !showApiStatus">
            <span class="mini-dot" :class="readyCount === totalServices ? 'ok' : 'warn'"></span>
            APIs {{ readyCount }}/{{ totalServices }}
          </button>
          <div v-if="showApiStatus" class="api-popover">
            <div v-for="(meta, key) in serviceHealth" :key="key" class="api-row">
              <span class="mini-dot" :class="meta.configured ? 'ok' : 'warn'"></span>
              <span>{{ shortLabel(key) }}</span>
              <small>{{ meta.configured ? 'Ready' : 'Missing key' }}</small>
            </div>
            <button class="pop-refresh" @click="loadHealth">Refresh status</button>
          </div>
        </div>

        <button class="pill-btn" :disabled="busy.scan" @click="scanCurrentView" title="Scan the currently visible map region for Sentinel-1 oil spills across the chosen date range">
          {{ busy.scan ? 'Scanning view…' : 'Detect on View' }}
        </button>

        <button class="pill-btn accent" :disabled="!canSaveCase || busy.save" @click="saveCaseAndPdf">
          {{ busy.save ? 'Saving…' : 'Save PDF' }}
        </button>
      </div>
    </header>

    <!-- Full-Height Interactive Map Stage -->
    <div class="stage">
      <div ref="mapEl" class="map-fill" :class="{ crosshair: drawMode !== 'pan' }"></div>

      <!-- Map Top-Right Draw Toolbar (Native MapLibre GL v6) -->
      <div class="draw-bar">
        <button :class="['tool-btn', drawMode === 'pan' && 'active']" @click="setDrawMode('pan')">Pan</button>
        <button :class="['tool-btn', drawMode === 'polygon' && 'active']" @click="setDrawMode('polygon')">Draw Polygon</button>
        <button :class="['tool-btn', drawMode === 'rect' && 'active']" @click="setDrawMode('rect')">Draw Box</button>
        <button v-if="drawMode === 'polygon' && polyPts.length >= 3" class="tool-btn finish" @click="finishPolygon">Finish</button>
        <button class="tool-btn danger" @click="clearAll">Clear All</button>
      </div>

      <!-- Live Drawing Hint + Pixel-Size Guard -->
      <div v-if="drawMode !== 'pan'" class="draw-hint" :class="{ bad: liveDrawMetrics && liveDrawMetrics.pxM > 1400 }">
        <template v-if="drawMode === 'polygon'">Polygon ({{ polyPts.length }} pts) · Double-click or <b>Finish</b></template>
        <template v-else>{{ rectStart ? 'Click opposite corner' : 'Click first corner' }}</template>
        <template v-if="liveDrawMetrics">
          · {{ liveDrawMetrics.wKm }}×{{ liveDrawMetrics.hKm }} km ({{ liveDrawMetrics.pxM }} m/px)
          <b v-if="liveDrawMetrics.pxM > 1400"> · Draw smaller!</b>
        </template>
      </div>

      <!-- Single Non-Overlapping Bottom HUD Bar -->
      <div class="bottom-hud">
        <div class="hud-group legend">
          <span><i style="background:#facc15"></i>Oil spill</span>
          <span><i style="background:#22d3ee"></i>Ship</span>
          <span><i style="background:#a78bfa"></i>GFW</span>
          <span><i style="background:#fb7185"></i>Forward</span>
          <span><i style="background:#38bdf8"></i>Backward</span>
          <span><i style="background:#ef4444"></i>Top ship</span>
        </div>

        <!-- Animated Playback Controls (Backward · Play/Pause · Forward + Time Slider) -->
        <div v-if="hasAnimationData" class="hud-group playback">
          <button class="pb-btn" @click="stepTime(-1)" title="Step Backward">◀</button>
          <button class="pb-btn play" @click="togglePlay" :title="playing ? 'Pause' : 'Play movement animation'">
            {{ playing ? '❚❚' : '▶' }}
          </button>
          <button class="pb-btn" @click="stepTime(1)" title="Step Forward">▶|</button>
          <input type="range" :min="-backwardHours" :max="forwardHours" step="1" v-model.number="animHour" class="pb-slider" @input="updateAnimationFrame" />
          <span class="pb-label">{{ animHourLabel }}</span>
        </div>

        <div class="hud-group controls">
          <span v-if="hoverCoord" class="cursor-ll">{{ hoverCoord.lat.toFixed(3) }}°, {{ hoverCoord.lon.toFixed(3) }}°</span>
          <button :class="['bm-chip', basemap === 'dark' && 'active']" @click="setBasemap('dark')">Dark</button>
          <button :class="['bm-chip', basemap === 'satellite' && 'active']" @click="setBasemap('satellite')">Sat</button>
          <label class="hud-chk"><input type="checkbox" v-model="showSarOnMap" @change="toggleSarOnMap" /><span>SAR</span></label>
          <label class="hud-chk"><input type="checkbox" v-model="showGibs" @change="toggleGibs" /><span>GIBS</span></label>
          <input v-if="showGibs" type="date" v-model="gibsDate" @change="updateGibs" class="gibs-date" />
        </div>
      </div>

      <!-- Collapsible Floating Left Rail -->
      <button v-if="!panelOpen" class="rail-reopen" @click="panelOpen = true" title="Open panel">›</button>

      <aside v-show="panelOpen" class="left-rail">
        <div class="rail-tabs">
          <button :class="['rtab', tab === 'detect' && 'active']" @click="tab = 'detect'">Detect</button>
          <button :class="['rtab', tab === 'upload' && 'active']" @click="tab = 'upload'">Upload</button>
          <button :class="['rtab', tab === 'ais' && 'active', !regionReady && 'locked']" @click="tab = 'ais'">AIS</button>
          <button :class="['rtab', tab === 'drift' && 'active', !regionReady && 'locked']" @click="tab = 'drift'">Drift</button>
          <button :class="['rtab', tab === 'rank' && 'active', !regionReady && 'locked']" @click="tab = 'rank'">Rank</button>
          <button class="rtab-close" @click="panelOpen = false" title="Collapse">‹</button>
        </div>

        <!-- Inline Error Stack -->
        <div v-if="apiErrors.length" class="err-box" role="alert">
          <div v-for="(err, i) in apiErrors" :key="i" class="err-item">
            <div class="err-top">
              <b>{{ err.service }} / {{ err.stage }}</b>
              <span>HTTP {{ err.statusCode }}</span>
              <button @click="apiErrors.splice(i, 1)">×</button>
            </div>
            <p>{{ err.error }}</p>
          </div>
        </div>

        <!-- Saved PDF Confirmation -->
        <div v-if="savedCase" class="ok-box">
          <span>Saved <b>{{ savedCase.case_id }}</b><template v-if="savedCase.alert_created"> · Alert sent</template></span>
          <div>
            <a :href="savedCase.pdf_url" target="_blank" rel="noopener">PDF</a>
            <button @click="savedCase = null">×</button>
          </div>
        </div>

        <div class="rail-scroll">
          <!-- AOI & Date Filter -->
          <div v-if="tab !== 'upload'" class="card">
            <div class="card-head">
              <span>Global Spills &amp; Dates</span>
              <div class="quick-rng">
                <button class="mini-link" @click="setQuickRange(1)">Today</button>
                <button class="mini-link" @click="setQuickRange(7)">7d</button>
                <button class="mini-link" @click="setQuickRange(30)">30d</button>
              </div>
            </div>
            <div class="row2">
              <input type="date" v-model="startDate" @change="loadGlobalFeeds" />
              <input type="date" v-model="endDate" @change="loadGlobalFeeds" />
            </div>
            <div class="slick-stat">
              <b style="color:#facc15">{{ ceruleanTotal.toLocaleString() }}</b> global ({{ ceruleanShown }} shown) ·
              <b>{{ savedSlickCount }}</b> saved
            </div>
            <div class="slick-stat">
              <span v-if="selectedBbox" :class="aoiMetrics && aoiMetrics.pxM > 1400 ? 'aoi-bad' : 'aoi-ok'">
                {{ aoiMetrics ? `${aoiMetrics.wKm}×${aoiMetrics.hKm} km (${aoiMetrics.pxM} m/px)` : 'AOI ready' }}
              </span>
              <span v-else class="aoi-hint">Click any yellow spill or draw region</span>
            </div>
            <p v-if="aoiMetrics && aoiMetrics.pxM > 1400" class="size-warn">
              Too large for Sentinel-1 (max 1500 m/px). Draw a smaller shape.
            </p>
            <div class="ll-grid">
              <input type="number" step="0.01" v-model.number="manualBbox.west" placeholder="W lon" @change="applyManualBbox" />
              <input type="number" step="0.01" v-model.number="manualBbox.south" placeholder="S lat" @change="applyManualBbox" />
              <input type="number" step="0.01" v-model.number="manualBbox.east" placeholder="E lon" @change="applyManualBbox" />
              <input type="number" step="0.01" v-model.number="manualBbox.north" placeholder="N lat" @change="applyManualBbox" />
            </div>
            <button v-if="selectedBbox" class="btn-full accent" :disabled="busy.full" @click="analyzeSelectedRegion">
              {{ busy.full ? 'Analyzing region…' : 'Analyze Marked Region' }}
            </button>
            <div v-if="pipelineSteps.length" class="step-strip">
              <span v-for="s in pipelineSteps" :key="s.id" :class="['stp', s.state]" :title="s.msg || s.label">
                {{ s.state === 'ok' ? '✓' : s.state === 'err' ? '!' : s.state === 'run' ? '…' : '·' }} {{ s.label }}
              </span>
            </div>
          </div>

          <!-- TAB: DETECT -->
          <template v-if="tab === 'detect'">
            <div class="card">
              <div class="card-head"><span>Sentinel-1 / 2 Detection</span></div>
              <div class="row2">
                <label>Threshold <input type="number" v-model.number="threshold" step="0.05" min="0.1" max="0.95" /></label>
                <label>Layer
                  <select v-model="collection">
                    <option value="sentinel-1-grd">Sentinel-1 SAR</option>
                    <option value="sentinel-2-l2a">Sentinel-2 Optical</option>
                  </select>
                </label>
              </div>
              <label class="inline-chk"><input type="checkbox" v-model="includeOptical" /> Compare Sentinel-2 optical</label>
              <div class="row2">
                <button class="btn-sec" :disabled="!selectedBbox || busy.search" @click="searchScenes">{{ busy.search ? 'Searching…' : 'Find Scenes' }}</button>
                <button class="btn-pri" :disabled="!selectedBbox || busy.detect" @click="runLiveDetect()">{{ busy.detect ? 'Detecting…' : 'Detect Region' }}</button>
              </div>
            </div>

            <!-- Viewport Scan Dates List -->
            <div v-if="scanResults.length" class="card">
              <div class="card-head"><span>Scanned Dates ({{ scanResults.length }})</span></div>
              <div class="list-slim">
                <div v-for="r in scanResults" :key="r.id" class="list-row click" @click="focusScannedDate(r)">
                  <div>
                    <b>{{ r.date }} · {{ r.platform }}</b>
                    <small>{{ r.spill_detected ? `${r.slick_count} slick(s) · ${r.area_km2 ?? 0} km²` : 'Clear' }}</small>
                  </div>
                  <span :class="['tag', r.spill_detected ? 'red' : 'grn']">{{ r.spill_detected ? 'SPILL' : 'OK' }}</span>
                </div>
              </div>
            </div>

            <div v-if="scenes.length" class="card">
              <div class="card-head"><span>Scenes ({{ scenes.length }})</span></div>
              <div class="list-slim">
                <div v-for="sc in scenes" :key="sc.id" class="list-row" :class="{ sel: selectedScene?.id === sc.id }">
                  <div>
                    <b>{{ sc.datetime?.slice(0, 16).replace('T', ' ') }}</b>
                    <small>{{ sc.platform }} {{ sc.orbit_state || '' }}</small>
                  </div>
                  <button v-if="sc.collection === 'sentinel-1-grd'" class="mini-act" :disabled="busy.detect" @click="runLiveDetect(sc)">Run</button>
                </div>
              </div>
            </div>

            <div v-if="detection" class="card">
              <div class="card-head">
                <span>Detection<template v-if="selectedScene"> · {{ selectedScene.datetime?.slice(0, 10) }}</template></span>
                <span :class="['tag', detection.spill_detected ? 'red' : 'grn']">
                  {{ detection.spill_detected ? `${detection.slick_count} slick(s)` : 'Clear' }}
                </span>
              </div>
              <div class="metrics">
                <div><small>Area</small><b>{{ detection.area_km2 != null ? `${detection.area_km2.toFixed(2)} km²` : 'px only' }}</b></div>
                <div><small>High-conf</small><b>{{ detection.high_conf_area_km2 != null ? `${detection.high_conf_area_km2.toFixed(2)} km²` : detection.high_conf_pixels }}</b></div>
                <div><small>Uncertain</small><b>{{ detection.uncertain_area_km2 != null ? `${detection.uncertain_area_km2.toFixed(2)} km²` : detection.uncertain_pixels }}</b></div>
                <div><small>Prob</small><b>{{ (detection.mean_positive_probability * 100).toFixed(0) }}%</b></div>
              </div>
              <div class="img-pair">
                <img :src="detection.original_img_base64" alt="SAR" />
                <img :src="detection.overlay_img_base64" alt="Mask" />
              </div>
              <img v-if="opticalComparison" :src="opticalComparison.image_base64" class="opt-img" alt="Sentinel-2" />
            </div>
          </template>

          <!-- TAB: UPLOAD SAR -->
          <template v-if="tab === 'upload'">
            <div class="card">
              <div class="card-head">
                <span>Upload SAR Image</span>
                <button v-if="uploadFile" class="mini-act danger" @click="clearUpload">Clear</button>
              </div>
              <label class="drop" :class="{ ok: !!uploadFile }">
                <input type="file" accept="image/png,image/jpeg" @change="onFilePick" hidden />
                <b v-if="uploadFile">{{ uploadFile.name }}</b>
                <b v-else>Choose SAR PNG / JPEG</b>
                <small>{{ uploadFile ? `${(uploadFile.size / 1024).toFixed(0)} KB` : 'Tiled U-Net · full resolution' }}</small>
              </label>
              <img v-if="uploadPreviewUrl" :src="uploadPreviewUrl" class="up-prev" alt="Preview" />
              <div class="row2">
                <label>Threshold <input type="number" v-model.number="threshold" step="0.05" min="0.1" max="0.95" /></label>
                <label>BBox (W,S,E,N) <input type="text" v-model="uploadBbox" placeholder="optional" /></label>
              </div>
              <button v-if="selectedBbox" class="btn-sec" @click="fillUploadBbox">Use Drawn Map Box</button>
              <button class="btn-full accent" :disabled="!uploadFile || busy.upload" @click="runUploadDetect">
                {{ busy.upload ? 'Detecting…' : 'Run U-Net Detection' }}
              </button>
            </div>
            <div v-if="detection" class="card">
              <div class="card-head">
                <span>Upload Result</span>
                <span :class="['tag', detection.spill_detected ? 'red' : 'grn']">{{ detection.slick_count }} slick(s)</span>
              </div>
              <div class="metrics">
                <div><small>Area</small><b>{{ detection.area_km2 != null ? `${detection.area_km2.toFixed(2)} km²` : 'px only' }}</b></div>
                <div><small>Prob</small><b>{{ (detection.mean_positive_probability * 100).toFixed(0) }}%</b></div>
              </div>
              <div class="img-pair">
                <img :src="detection.original_img_base64" alt="SAR" />
                <img :src="detection.overlay_img_base64" alt="Overlay" />
              </div>
            </div>
          </template>

          <!-- GATED NOTICE for AIS / Drift / Rank when no region marked or detected -->
          <div v-if="['ais', 'drift', 'rank'].includes(tab) && !regionReady" class="card lock-card">
            <b>Region required</b>
            <p>Draw a polygon/box on the map (or upload a SAR image with a BBox) first. AIS, Drift, and Ranking run strictly inside your marked region.</p>
            <button class="btn-pri" @click="setDrawMode('rect'); tab = 'detect'">Draw Box Now</button>
          </div>

          <!-- TAB: AIS -->
          <template v-if="tab === 'ais' && regionReady">
            <div class="card">
              <div class="card-head">
                <span>Region AIS (OpenWaters)</span>
                <span :class="['tag', wsConnected ? 'grn' : 'mut']">{{ wsConnected ? 'LIVE WS' : 'IDLE' }}</span>
              </div>
              <input type="text" v-model="mmsiFilter" placeholder="MMSI filter (optional)" />
              <div class="row2">
                <button class="btn-sec" :disabled="busy.vessels" @click="fetchLiveVessels">{{ busy.vessels ? 'Loading…' : 'Load Ships' }}</button>
                <button :class="wsConnected ? 'btn-err' : 'btn-pri'" @click="toggleLiveStream">
                  {{ wsConnected ? 'Stop Live' : 'Start Live' }}
                </button>
              </div>
              <div class="slick-stat"><b>{{ liveVesselsList.length }}</b> ships · <b>{{ wsMessageCount }}</b> live msgs</div>
            </div>
            <div v-if="liveVesselsList.length" class="card">
              <div class="list-slim tall">
                <div v-for="v in liveVesselsList.slice(0, 60)" :key="v.mmsi || `${v.lat}-${v.lon}`" class="list-row click" @click="flyTo(v.lon, v.lat)">
                  <div>
                    <b>{{ v.name || `MMSI ${v.mmsi || '—'}` }}</b>
                    <small>{{ v.lat.toFixed(3) }}, {{ v.lon.toFixed(3) }}</small>
                  </div>
                  <div class="r-num">
                    <b>{{ v.sog != null ? `${Number(v.sog).toFixed(1)} kn` : '—' }}</b>
                    <small>{{ v.cog != null ? `${Math.round(v.cog)}°` : '' }}</small>
                  </div>
                </div>
              </div>
            </div>
          </template>

          <!-- TAB: DRIFT -->
          <template v-if="tab === 'drift' && regionReady">
            <div class="card">
              <div class="card-head"><span>Region Drift &amp; Weather</span></div>
              <div class="row2">
                <label>Forward (h) <input type="number" v-model.number="forwardHours" min="6" max="96" /></label>
                <label>Backward (h) <input type="number" v-model.number="backwardHours" min="6" max="72" /></label>
              </div>
              <label class="inline-chk"><input type="checkbox" v-model="useCmems" /> Copernicus Marine currents</label>
              <div class="row2">
                <button class="btn-sec" :disabled="busy.env" @click="fetchEnvironment">{{ busy.env ? 'Loading…' : 'Wind & Waves' }}</button>
                <button class="btn-pri" :disabled="busy.drift" @click="runDrift">{{ busy.drift ? 'Running…' : 'Run Drift' }}</button>
              </div>
            </div>
            <div v-if="envData" class="card">
              <div class="metrics">
                <div><small>Wind</small><b>{{ envWindSummary }}</b></div>
                <div><small>Waves</small><b>{{ envWaveSummary }}</b></div>
                <div><small>Current</small><b>{{ envCmemsSummary }}</b></div>
                <div><small>Source</small><b>{{ envData.wind?.source?.includes('archive') ? 'Archive' : 'Live' }}</b></div>
              </div>
            </div>
            <div v-if="driftSim" class="card">
              <div class="card-head"><span>Milestones</span><button class="mini-act" @click="togglePlay">{{ playing ? 'Pause' : 'Animate' }}</button></div>
              <div v-if="driftSim.estimated_origin" class="origin-pill">
                Origin (-{{ driftSim.backward_hours }}h): {{ driftSim.estimated_origin.lat.toFixed(3) }}°, {{ driftSim.estimated_origin.lon.toFixed(3) }}°
              </div>
              <div v-for="(pt, label) in driftSim.horizons" :key="label" class="hz-row">
                <b style="color:#fb7185">+{{ label }}</b>
                <span>{{ pt.lat.toFixed(3) }}°, {{ pt.lon.toFixed(3) }}°</span>
                <small>{{ pt.wind_speed_ms }} m/s</small>
              </div>
            </div>
          </template>

          <!-- TAB: RANK -->
          <template v-if="tab === 'rank' && regionReady">
            <div class="card">
              <div class="card-head"><span>Region Attribution</span></div>
              <div class="row-inline">
                <input type="text" v-model="gfwQuery" placeholder="Name / MMSI / IMO" />
                <button class="mini-act" :disabled="busy.gfwSearch" @click="searchGfwVessel">Find</button>
              </div>
              <div class="row2">
                <button class="btn-sec" :disabled="busy.gfwEvents" @click="fetchGfwEvents">{{ busy.gfwEvents ? 'Loading…' : 'GFW Events' }}</button>
                <button class="btn-pri" :disabled="busy.attr" @click="runAttribution">{{ busy.attr ? 'Ranking…' : 'Rank Ships' }}</button>
              </div>
            </div>
            <div v-if="gfwVessels.length" class="card">
              <div v-for="gv in gfwVessels" :key="gv.id || gv.mmsi" class="list-row">
                <div><b>{{ gv.name || 'Unknown' }}</b><small>MMSI {{ gv.mmsi || '—' }} · {{ gv.flag || '' }}</small></div>
              </div>
            </div>
            <div v-if="attribution" class="card">
              <div class="card-head"><span>Candidates ({{ attribution.candidate_count }})</span><span class="tag mut">{{ attribution.model }}</span></div>
              <div class="list-slim tall">
                <div
                  v-for="c in attribution.candidates.slice(0, 20)"
                  :key="`${c.rank}-${c.mmsi}-${c.source}`"
                  :class="['cand', highlightedShipKey === `${c.rank}-${c.mmsi}` && 'cand-active']"
                  @click="highlightCandidate(c)"
                >
                  <div class="cand-h"><b>#{{ c.rank }} {{ c.name }}</b><span class="score">{{ c.scores.combined }}</span></div>
                  <small>MMSI {{ c.mmsi || '—' }} · {{ c.distance_km }} km · {{ c.event_type }}</small>
                </div>
              </div>
            </div>
          </template>
        </div>
      </aside>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { realtimeApi, RealtimeError } from '../realtimeApi'

if (typeof maplibregl.setWorkerUrl === 'function') {
  maplibregl.setWorkerUrl('/maplibre-gl-worker.js')
}

const mapEl = ref(null)
let map = null
let ws = null
let animTimer = null

const panelOpen = ref(true)
const tab = ref('detect')
const showApiStatus = ref(false)
const basemap = ref('dark')
const showGibs = ref(false)
const gibsDate = ref('')
const showSarOnMap = ref(true)
const hoverCoord = ref(null)

const serviceHealth = ref({})
const totalServices = computed(() => Object.keys(serviceHealth.value).length || 6)
const readyCount = computed(() => Object.values(serviceHealth.value).filter((s) => s.configured).length)
const apiErrors = ref([])
const savedCase = ref(null)

const busy = ref({
  scan: false, search: false, detect: false, upload: false,
  vessels: false, env: false, drift: false, gfwSearch: false,
  gfwEvents: false, attr: false, save: false, full: false,
})
const pipelineSteps = ref([])

// Dates & Saved Detections
const today = new Date()
const monthAgo = new Date(today.getTime() - 30 * 86400 * 1000)
const fmt = (d) => d.toISOString().slice(0, 10)
const startDate = ref(fmt(monthAgo))
const endDate = ref(fmt(today))
const savedSlickCount = ref(0)
const ceruleanShown = ref(0)
const ceruleanTotal = ref(0)
const scanResults = ref([])

// Native Draw State
const drawMode = ref('pan')
const polyPts = ref([])
const rectStart = ref(null)
const cursorLngLat = ref(null)
const selectedBbox = ref(null)
const selectedGeometry = ref(null)
const manualBbox = ref({ west: null, south: null, east: null, north: null })

// Strict Scoping Gate: AIS, Drift & Rank require a marked/uploaded region
const regionReady = computed(() => Boolean(selectedBbox.value))

// Detection / Upload
const collection = ref('sentinel-1-grd')
const threshold = ref(0.65)
const includeOptical = ref(true)
const scenes = ref([])
const selectedScene = ref(null)
const detection = ref(null)
const opticalComparison = ref(null)
const uploadFile = ref(null)
const uploadPreviewUrl = ref(null)
const uploadBbox = ref('')

// AIS + Trails
const mmsiFilter = ref('')
const liveVesselsMap = ref(new Map())
const vesselTrails = new Map()
const liveVesselsList = computed(() => Array.from(liveVesselsMap.value.values()))
const wsConnected = ref(false)
const wsMessageCount = ref(0)

// Environment & Drift + Animation Playback
const forwardHours = ref(48)
const backwardHours = ref(24)
const useCmems = ref(true)
const envData = ref(null)
const driftSim = ref(null)
const animHour = ref(0)
const playing = ref(false)

const hasAnimationData = computed(() => Boolean(driftSim.value || liveVesselsList.value.length))
const animHourLabel = computed(() => {
  if (animHour.value === 0) return '0h (Now)'
  return animHour.value > 0 ? `+${animHour.value}h` : `${animHour.value}h`
})

// GFW & Attribution
const gfwQuery = ref('')
const gfwVessels = ref([])
const gfwEvents = ref([])
const attribution = ref(null)
const highlightedShipKey = ref(null)

const canSaveCase = computed(() => Boolean(detection.value || envData.value || driftSim.value || attribution.value))
const targetCoords = computed(() => {
  if (detection.value?.centroid) return detection.value.centroid
  if (selectedBbox.value) {
    return {
      lat: (selectedBbox.value[1] + selectedBbox.value[3]) / 2,
      lon: (selectedBbox.value[0] + selectedBbox.value[2]) / 2,
    }
  }
  return null
})

function bboxMetrics(bbox) {
  if (!bbox || bbox.length !== 4) return null
  const [w, s, e, n] = bbox
  const meanLat = (s + n) / 2
  const wM = Math.max(Math.abs(e - w), 1e-4) * 111320 * Math.max(Math.cos((meanLat * Math.PI) / 180), 0.1)
  const hM = Math.max(Math.abs(n - s), 1e-4) * 111320
  const aspect = wM / Math.max(hM, 1)
  const pxW = aspect >= 1 ? 1024 : Math.max(256, Math.round(1024 * aspect))
  const pxH = aspect >= 1 ? Math.max(256, Math.round(1024 / aspect)) : 1024
  return { wKm: Math.round(wM / 1000), hKm: Math.round(hM / 1000), pxM: Math.round(Math.max(wM / pxW, hM / pxH)) }
}
const aoiMetrics = computed(() => bboxMetrics(selectedBbox.value))
const liveDrawMetrics = computed(() => {
  if (drawMode.value === 'rect' && rectStart.value && cursorLngLat.value) {
    const [x1, y1] = rectStart.value
    const [x2, y2] = cursorLngLat.value
    return bboxMetrics([Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)])
  }
  if (drawMode.value === 'polygon' && polyPts.value.length >= 2) {
    const pts = cursorLngLat.value ? [...polyPts.value, cursorLngLat.value] : polyPts.value
    return bboxMetrics([Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))])
  }
  return null
})

const envWindSummary = computed(() => {
  const cur = envData.value?.wind?.current || envData.value?.wind?.hourly?.[0]
  return cur ? `${cur.wind_speed_ms} m/s` : '—'
})
const envWaveSummary = computed(() => {
  const row = envData.value?.marine?.hourly?.find((h) => h.wave_height_m != null)
  return row ? `${row.wave_height_m} m` : '—'
})
const envCmemsSummary = computed(() => {
  const row = envData.value?.copernicus_marine?.hourly?.[0]
  return row ? `${row.current_speed_ms} m/s` : '—'
})

function shortLabel(k) {
  return {
    sentinel_hub: 'Sentinel Hub', openwaters_ais: 'OpenWaters',
    global_fishing_watch: 'GFW', copernicus_marine: 'CMEMS',
    open_meteo: 'Open-Meteo', nasa_gibs: 'NASA GIBS',
  }[k] || k
}

function setQuickRange(days) {
  startDate.value = fmt(new Date(Date.now() - Math.max(days - 1, 0) * 86400 * 1000))
  endDate.value = fmt(new Date())
  loadGlobalFeeds()
}

function loadGlobalFeeds() {
  loadSavedSlicks()
  loadCeruleanGlobal()
}

function pushError(err) {
  const item = err instanceof RealtimeError
    ? { service: err.service, stage: err.stage, statusCode: err.statusCode, error: err.message }
    : { service: 'client', stage: 'error', statusCode: 'ERR', error: err?.message || String(err) }
  apiErrors.value.unshift(item)
  if (err?.errors?.length) {
    for (const e of err.errors) {
      apiErrors.value.unshift({ service: e.service, stage: e.stage, statusCode: e.status_code, error: e.error })
    }
  }
  if (apiErrors.value.length > 5) apiErrors.value.length = 5
}
function pushNestedErrors(list) {
  if (!Array.isArray(list)) return
  for (const e of list) {
    apiErrors.value.unshift({ service: e.service, stage: e.stage, statusCode: e.status_code, error: e.error })
  }
  if (apiErrors.value.length > 5) apiErrors.value.length = 5
}

async function loadHealth() {
  try {
    const res = await realtimeApi.health()
    serviceHealth.value = res.services || {}
  } catch (e) { pushError(e) }
}

// Detailed ship hull SVG icon rendered cleanly onto MapLibre canvas
function createShipHullIcon() {
  const size = 64
  const c = document.createElement('canvas')
  c.width = size; c.height = size
  const ctx = c.getContext('2d')
  ctx.translate(size / 2, size / 2)
  // Soft cyan glow
  ctx.shadowColor = '#22d3ee'
  ctx.shadowBlur = 8
  // Vessel hull silhouette pointing UP (north = 0 deg)
  ctx.beginPath()
  ctx.moveTo(0, -24)        // bow
  ctx.quadraticCurveTo(10, -10, 10, 8)
  ctx.lineTo(8, 22)         // stern starboard
  ctx.lineTo(-8, 22)        // stern port
  ctx.lineTo(-10, 8)
  ctx.quadraticCurveTo(-10, -10, 0, -24)
  ctx.closePath()
  ctx.fillStyle = '#06b6d4'
  ctx.fill()
  ctx.lineWidth = 2.4
  ctx.strokeStyle = '#ecfeff'
  ctx.stroke()
  // Deck bridge cabin
  ctx.shadowBlur = 0
  ctx.fillStyle = '#083344'
  ctx.fillRect(-5, 6, 10, 8)
  ctx.fillStyle = '#fef08a'
  ctx.fillRect(-2, -6, 4, 4)
  return ctx.getImageData(0, 0, size, size)
}

function syncManualFromSelected() {
  if (!selectedBbox.value) {
    manualBbox.value = { west: null, south: null, east: null, north: null }
    return
  }
  const [w, s, e, n] = selectedBbox.value
  manualBbox.value = {
    west: Number(w.toFixed(4)), south: Number(s.toFixed(4)),
    east: Number(e.toFixed(4)), north: Number(n.toFixed(4)),
  }
}

function applyManualBbox() {
  const { west, south, east, north } = manualBbox.value
  if (west == null || south == null || east == null || north == null) return
  if (Number(west) >= Number(east) || Number(south) >= Number(north)) return
  setSelectedBbox([Number(west), Number(south), Number(east), Number(north)], true)
}

function setSelectedBbox(bbox, fly = false) {
  const [w, s, e, n] = bbox
  selectedBbox.value = [w, s, e, n]
  selectedGeometry.value = { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] }
  syncManualFromSelected()
  setDrawMode('pan')
  updateDrawPreview()
  if (fly && map) map.fitBounds([[w, s], [e, n]], { padding: 70, duration: 700 })
}

function updateDrawPreview() {
  if (!map?.getSource('draw-aoi')) return
  const features = []
  if (selectedGeometry.value) features.push({ type: 'Feature', properties: { kind: 'final' }, geometry: selectedGeometry.value })
  if (drawMode.value === 'polygon' && polyPts.value.length) {
    const lineCoords = cursorLngLat.value ? [...polyPts.value, cursorLngLat.value] : [...polyPts.value]
    if (lineCoords.length >= 2) features.push({ type: 'Feature', properties: { kind: 'preview' }, geometry: { type: 'LineString', coordinates: lineCoords } })
    if (polyPts.value.length >= 3) features.push({ type: 'Feature', properties: { kind: 'preview' }, geometry: { type: 'Polygon', coordinates: [[...polyPts.value, polyPts.value[0]]] } })
    for (const pt of polyPts.value) features.push({ type: 'Feature', properties: { kind: 'vertex' }, geometry: { type: 'Point', coordinates: pt } })
  }
  if (drawMode.value === 'rect' && rectStart.value && cursorLngLat.value) {
    const [x1, y1] = rectStart.value
    const [x2, y2] = cursorLngLat.value
    const w = Math.min(x1, x2), e = Math.max(x1, x2), s = Math.min(y1, y2), n = Math.max(y1, y2)
    features.push({ type: 'Feature', properties: { kind: 'preview' }, geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } })
  }
  map.getSource('draw-aoi').setData({ type: 'FeatureCollection', features })
}

function setDrawMode(m) {
  drawMode.value = m
  polyPts.value = []
  rectStart.value = null
  if (map) {
    if (m === 'pan') map.doubleClickZoom.enable()
    else map.doubleClickZoom.disable()
  }
  updateDrawPreview()
}

function finishPolygon() {
  if (polyPts.value.length < 3) return
  const ring = [...polyPts.value, polyPts.value[0]]
  const lons = ring.map((p) => p[0])
  const lats = ring.map((p) => p[1])
  selectedBbox.value = [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)]
  selectedGeometry.value = { type: 'Polygon', coordinates: [ring] }
  syncManualFromSelected()
  setDrawMode('pan')
  updateDrawPreview()
}

function clearAll() {
  stopPlay()
  animHour.value = 0
  selectedBbox.value = null
  selectedGeometry.value = null
  polyPts.value = []
  rectStart.value = null
  syncManualFromSelected()
  setDrawMode('pan')
  scenes.value = []
  scanResults.value = []
  selectedScene.value = null
  detection.value = null
  opticalComparison.value = null
  envData.value = null
  driftSim.value = null
  attribution.value = null
  highlightedShipKey.value = null
  pipelineSteps.value = []
  apiErrors.value = []
  liveVesselsMap.value = new Map()
  vesselTrails.clear()
  gfwEvents.value = []
  if (!map) return
  if (map.getLayer('sar-img-layer')) map.removeLayer('sar-img-layer')
  if (map.getSource('sar-img')) map.removeSource('sar-img')
  if (map.getLayer('mask-overlay-layer')) map.removeLayer('mask-overlay-layer')
  if (map.getSource('mask-overlay')) map.removeSource('mask-overlay')
  for (const id of ['draw-aoi', 'slicks', 'viewport-slicks', 'drift', 'drift-pts', 'anim-slick', 'origin-zone', 'vessels', 'vessel-trails', 'gfw-events', 'highlight-ship', 'highlight-link']) {
    map.getSource(id)?.setData({ type: 'FeatureCollection', features: [] })
  }
}

function initMap() {
  map = new maplibregl.Map({
    container: mapEl.value,
    attributionControl: false,
    style: {
      version: 8,
      sources: {
        'esri-dark': { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16 },
        'esri-dark-labels': { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16 },
        'esri-sat': { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 18 },
        'nasa-gibs': { type: 'raster', tiles: ['https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/default/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg'], tileSize: 256, maxzoom: 9 },
      },
      layers: [
        { id: 'esri-dark-layer', type: 'raster', source: 'esri-dark' },
        { id: 'esri-dark-labels-layer', type: 'raster', source: 'esri-dark-labels', paint: { 'raster-opacity': 0.85 } },
        { id: 'esri-sat-layer', type: 'raster', source: 'esri-sat', layout: { visibility: 'none' } },
        { id: 'nasa-gibs-layer', type: 'raster', source: 'nasa-gibs', layout: { visibility: 'none' }, paint: { 'raster-opacity': 0.78 } },
      ],
    },
    center: [50, 15],
    zoom: 2.3,
  })

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left')

  map.on('load', () => {
    map.addImage('ship-hull', createShipHullIcon())

    // Saved live detections
    map.addSource('saved-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'saved-slicks-glow', type: 'circle', source: 'saved-slicks', paint: { 'circle-radius': 11, 'circle-color': '#22d3ee', 'circle-opacity': 0.25 } })
    map.addLayer({ id: 'saved-slicks-dot', type: 'circle', source: 'saved-slicks', paint: { 'circle-radius': 5.5, 'circle-color': '#22d3ee', 'circle-stroke-color': '#083344', 'circle-stroke-width': 1.4 } })

    // Live SkyTruth Cerulean GLOBAL Sentinel-1 oil spills (yellow dots across entire planet!)
    map.addSource('cerulean-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'cerulean-glow', type: 'circle', source: 'cerulean-slicks', paint: { 'circle-radius': 8, 'circle-color': '#facc15', 'circle-opacity': 0.24 } })
    map.addLayer({ id: 'cerulean-dot', type: 'circle', source: 'cerulean-slicks', paint: { 'circle-radius': 4, 'circle-color': '#facc15', 'circle-stroke-color': '#713f12', 'circle-stroke-width': 0.9 } })

    // Viewport scan slicks (any region, any date range)
    map.addSource('viewport-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'vp-slicks-fill', type: 'fill', source: 'viewport-slicks', paint: { 'fill-color': '#facc15', 'fill-opacity': 0.45 } })
    map.addLayer({ id: 'vp-slicks-line', type: 'line', source: 'viewport-slicks', paint: { 'line-color': '#fef08a', 'line-width': 1.8 } })

    // Marked region detected slick polygons
    map.addSource('slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'slicks-fill', type: 'fill', source: 'slicks', paint: { 'fill-color': ['match', ['get', 'confidence_label'], 'high', '#facc15', '#f59e0b'], 'fill-opacity': 0.52 } })
    map.addLayer({ id: 'slicks-line', type: 'line', source: 'slicks', paint: { 'line-color': '#ef4444', 'line-width': 2 } })

    // Drift origin zone & forward/backward lines
    map.addSource('origin-zone', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'origin-zone-fill', type: 'fill', source: 'origin-zone', paint: { 'fill-color': '#38bdf8', 'fill-opacity': 0.22 } })
    map.addLayer({ id: 'origin-zone-line', type: 'line', source: 'origin-zone', paint: { 'line-color': '#38bdf8', 'line-width': 1.6, 'line-dasharray': [2, 2] } })

    map.addSource('drift', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-lines', type: 'line', source: 'drift',
      paint: {
        'line-color': ['match', ['get', 'kind'], 'forward', '#fb7185', '#38bdf8'],
        'line-width': ['match', ['get', 'scenario'], 'nominal', 3.4, 1.5],
        'line-opacity': ['match', ['get', 'scenario'], 'nominal', 0.96, 0.5],
      },
    })

    map.addSource('drift-pts', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-pts-layer', type: 'circle', source: 'drift-pts',
      paint: { 'circle-radius': 6, 'circle-color': ['match', ['get', 'kind'], 'origin', '#38bdf8', '#fb7185'], 'circle-stroke-color': '#0b1620', 'circle-stroke-width': 2 },
    })

    // Animated moving oil-slick marker along forward/backward path
    map.addSource('anim-slick', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'anim-slick-ring', type: 'circle', source: 'anim-slick',
      paint: { 'circle-radius': 14, 'circle-color': '#facc15', 'circle-opacity': 0.35, 'circle-stroke-color': '#fff', 'circle-stroke-width': 2.5 },
    })

    // Live ship movement trails & ship hull icons
    map.addSource('vessel-trails', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'vessel-trails-line', type: 'line', source: 'vessel-trails', paint: { 'line-color': '#22d3ee', 'line-width': 2, 'line-opacity': 0.75 } })

    map.addSource('vessels', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'vessels-icons', type: 'symbol', source: 'vessels',
      layout: {
        'icon-image': 'ship-hull',
        'icon-size': 0.58,
        'icon-allow-overlap': true,
        'icon-rotation-alignment': 'map',
        'icon-rotate': ['coalesce', ['get', 'heading'], ['get', 'cog'], 0],
      },
    })

    // GFW historical events
    map.addSource('gfw-events', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'gfw-dots', type: 'circle', source: 'gfw-events',
      paint: { 'circle-radius': 5, 'circle-color': '#a78bfa', 'circle-stroke-color': '#2e1065', 'circle-stroke-width': 1.4 },
    })

    // Highlighted suspect ship ring + link line
    map.addSource('highlight-link', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'highlight-link-line', type: 'line', source: 'highlight-link', paint: { 'line-color': '#ef4444', 'line-width': 2.4, 'line-dasharray': [4, 3] } })
    map.addSource('highlight-ship', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'highlight-ship-ring', type: 'circle', source: 'highlight-ship', paint: { 'circle-radius': 19, 'circle-color': '#ef4444', 'circle-opacity': 0.28, 'circle-stroke-color': '#ff4d4f', 'circle-stroke-width': 3 } })

    // Native Draw AOI layer (topmost)
    map.addSource('draw-aoi', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'draw-fill', type: 'fill', source: 'draw-aoi', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': '#68e3d2', 'fill-opacity': 0.16 } })
    map.addLayer({ id: 'draw-line', type: 'line', source: 'draw-aoi', filter: ['any', ['==', ['geometry-type'], 'Polygon'], ['==', ['geometry-type'], 'LineString']], paint: { 'line-color': '#68e3d2', 'line-width': 2.5 } })
    map.addLayer({ id: 'draw-pts', type: 'circle', source: 'draw-aoi', filter: ['==', ['get', 'kind'], 'vertex'], paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#0d9488', 'circle-stroke-width': 2 } })

    // Popups
    map.on('click', 'saved-slicks-dot', (e) => {
      if (drawMode.value !== 'pan') return
      const p = e.features?.[0]?.properties
      if (!p) return
      let bbox = null
      try { bbox = typeof p.bbox === 'string' ? JSON.parse(p.bbox) : p.bbox } catch {}
      if (bbox?.length === 4) setSelectedBbox(bbox, true)
      new maplibregl.Popup({ offset: 10 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.title}</b><br/>Date: ${p.date || '—'}<br/>Area: ${p.area_km2 ?? '—'} km²`).addTo(map)
    })

    map.on('click', 'vp-slicks-fill', (e) => {
      if (drawMode.value !== 'pan') return
      const p = e.features?.[0]?.properties
      if (!p) return
      new maplibregl.Popup({ offset: 10 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.slick_id}</b><br/>Date: <b>${p.date || '—'}</b><br/>Area: ${p.area_km2} km² · ${p.platform || ''}`).addTo(map)
    })

    map.on('click', 'vessels-icons', (e) => {
      if (drawMode.value !== 'pan') return
      const p = e.features?.[0]?.properties
      if (!p) return
      new maplibregl.Popup({ offset: 12 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.name || 'Vessel'}</b><br/>MMSI: ${p.mmsi || 'N/A'}<br/>SOG: ${p.sog ?? '—'} kn · COG: ${p.cog ?? '—'}°`).addTo(map)
    })

    map.on('click', 'drift-pts-layer', (e) => {
      const p = e.features?.[0]?.properties
      if (!p) return
      new maplibregl.Popup({ offset: 10 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.label}</b><br/>${p.time || ''}`).addTo(map)
    })

    map.on('click', 'cerulean-dot', (e) => {
      if (drawMode.value !== 'pan') return
      const p = e.features?.[0]?.properties
      if (!p) return
      let bbox = null
      try { bbox = typeof p.bbox === 'string' ? JSON.parse(p.bbox) : p.bbox } catch {}
      if (bbox?.length === 4) setSelectedBbox(bbox, true)
      if (p.datetime) selectedScene.value = { id: p.s1_scene_id || p.id, datetime: p.datetime, platform: 'Sentinel-1' }
      const link = p.slick_url ? `<br/><a href="${p.slick_url}" target="_blank" rel="noopener" style="color:#68e3d2">Verify on Cerulean ↗</a>` : ''
      new maplibregl.Popup({ offset: 10 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.title}</b> (Global S1)<br/>Date: <b>${p.date || '—'}</b><br/>Area: <b>${p.area_km2 ?? '—'} km²</b> · Conf: ${(Number(p.machine_confidence || 0) * 100).toFixed(0)}%${link}`).addTo(map)
    })

    loadGlobalFeeds()
  })

  map.on('click', (e) => {
    const pt = [Number(e.lngLat.lng.toFixed(5)), Number(e.lngLat.lat.toFixed(5))]
    if (drawMode.value === 'polygon') {
      polyPts.value.push(pt)
      updateDrawPreview()
    } else if (drawMode.value === 'rect') {
      if (!rectStart.value) {
        rectStart.value = pt
        cursorLngLat.value = pt
        updateDrawPreview()
      } else {
        const [x1, y1] = rectStart.value
        const [x2, y2] = pt
        const w = Math.min(x1, x2), east = Math.max(x1, x2), s = Math.min(y1, y2), n = Math.max(y1, y2)
        if (Math.abs(east - w) > 0.01 && Math.abs(n - s) > 0.01) {
          setSelectedBbox([w, s, east, n], false)
        } else {
          setDrawMode('pan')
        }
      }
    }
  })

  map.on('mousemove', (e) => {
    hoverCoord.value = { lat: e.lngLat.lat, lon: e.lngLat.lng }
    if (drawMode.value === 'pan') return
    cursorLngLat.value = [Number(e.lngLat.lng.toFixed(5)), Number(e.lngLat.lat.toFixed(5))]
    updateDrawPreview()
  })

  map.on('dblclick', (e) => {
    if (drawMode.value === 'polygon' && polyPts.value.length >= 3) {
      e.preventDefault()
      finishPolygon()
    }
  })
}

function setBasemap(choice) {
  basemap.value = choice
  if (!map) return
  const isSat = choice === 'satellite'
  map.setLayoutProperty('esri-dark-layer', 'visibility', isSat ? 'none' : 'visible')
  map.setLayoutProperty('esri-dark-labels-layer', 'visibility', isSat ? 'none' : 'visible')
  map.setLayoutProperty('esri-sat-layer', 'visibility', isSat ? 'visible' : 'none')
}
function toggleSarOnMap() {
  if (map?.getLayer('sar-img-layer')) map.setLayoutProperty('sar-img-layer', 'visibility', showSarOnMap.value ? 'visible' : 'none')
}
function toggleGibs() {
  if (map?.getLayer('nasa-gibs-layer')) map.setLayoutProperty('nasa-gibs-layer', 'visibility', showGibs.value ? 'visible' : 'none')
}
function updateGibs() {
  if (!map?.getSource('nasa-gibs')) return
  const t = gibsDate.value || 'default'
  map.getSource('nasa-gibs').setTiles([`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/${t}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`])
}

async function loadSavedSlicks() {
  try {
    const res = await realtimeApi.globalSlicks({ start_date: startDate.value, end_date: endDate.value })
    savedSlickCount.value = res.count || 0
    map?.getSource('saved-slicks')?.setData(res.geojson)
  } catch (e) { pushError(e) }
}

async function loadCeruleanGlobal() {
  try {
    const res = await realtimeApi.ceruleanGlobal({
      start_date: startDate.value,
      end_date: endDate.value,
      min_confidence: 0.65,
      limit: 300,
    })
    ceruleanShown.value = res.count || 0
    ceruleanTotal.value = res.total_matched || res.count || 0
    map?.getSource('cerulean-slicks')?.setData(res.geojson)
  } catch (e) { pushError(e) }
}

async function scanCurrentView() {
  if (!map) return
  const b = map.getBounds()
  const bbox = selectedBbox.value || [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]
  busy.value.scan = true
  try {
    const res = await realtimeApi.scanViewport({
      bbox, start_date: startDate.value, end_date: endDate.value, threshold: threshold.value, max_scenes: 3,
    })
    scanResults.value = res.detected_scenes || []
    map.getSource('viewport-slicks')?.setData(res.geojson || { type: 'FeatureCollection', features: [] })
    pushNestedErrors(res.errors)
  } catch (e) { pushError(e) } finally { busy.value.scan = false }
}

function focusScannedDate(r) {
  if (r.datetime) selectedScene.value = { id: r.id, datetime: r.datetime, platform: r.platform }
  if (r.centroid?.lat != null && r.centroid?.lon != null) flyTo(r.centroid.lon, r.centroid.lat)
}

// Ship + Oil-Slick Forward / Backward / Side Movement Animation
function updateAnimationFrame() {
  if (!map) return
  const h = animHour.value
  // 1. Animate oil slick marker along nominal forward/backward drift track
  if (driftSim.value && map.getSource('anim-slick')) {
    const list = h >= 0 ? (driftSim.value.forward_scenarios?.[0]?.track || []) : (driftSim.value.backward_scenarios?.[0]?.track || [])
    const pt = list.find((p) => p.hour_offset === h) || list[list.length - 1]
    map.getSource('anim-slick').setData(
      pt ? { type: 'FeatureCollection', features: [{ type: 'Feature', properties: { hour: h }, geometry: { type: 'Point', coordinates: [pt.lon, pt.lat] } }] }
         : { type: 'FeatureCollection', features: [] },
    )
  }
  // 2. Project AIS ships forward/backward along their heading (COG) & speed (SOG knots)
  if (liveVesselsList.value.length && map.getSource('vessels')) {
    const projected = liveVesselsList.value.map((v) => {
      const sog = Number(v.sog ?? 0)
      const cog = v.heading ?? v.cog
      let lat = Number(v.lat)
      let lon = Number(v.lon)
      if (sog > 0.2 && cog != null && h !== 0) {
        const distKm = Math.min(Math.max(sog * 1.852 * h * 0.25, -180), 180)
        const rad = (Number(cog) * Math.PI) / 180
        lat += (distKm * Math.cos(rad)) / 111.32
        lon += (distKm * Math.sin(rad)) / (111.32 * Math.max(Math.cos((lat * Math.PI) / 180), 0.1))
      }
      return { type: 'Feature', properties: v, geometry: { type: 'Point', coordinates: [lon, lat] } }
    })
    map.getSource('vessels').setData({ type: 'FeatureCollection', features: projected })
  }
}

function stepTime(dir) {
  animHour.value = Math.max(-backwardHours.value, Math.min(forwardHours.value, animHour.value + dir * 2))
  updateAnimationFrame()
}
function stopPlay() {
  playing.value = false
  if (animTimer) { clearInterval(animTimer); animTimer = null }
}
function togglePlay() {
  if (playing.value) { stopPlay(); return }
  playing.value = true
  animTimer = setInterval(() => {
    if (animHour.value >= forwardHours.value) animHour.value = -backwardHours.value
    else animHour.value += 1
    updateAnimationFrame()
  }, 220)
}

function updateVesselsOnMap() {
  updateAnimationFrame()
  if (!map?.getSource('vessel-trails')) return
  const trails = []
  for (const [mmsi, coords] of vesselTrails.entries()) {
    if (coords.length >= 2) trails.push({ type: 'Feature', properties: { mmsi }, geometry: { type: 'LineString', coordinates: coords } })
  }
  map.getSource('vessel-trails').setData({ type: 'FeatureCollection', features: trails })
}

function recordVessel(v) {
  const key = v.mmsi || `${v.lat}-${v.lon}`
  if (v.mmsi) {
    const arr = vesselTrails.get(v.mmsi) || []
    const last = arr[arr.length - 1]
    if (!last || last[0] !== v.lon || last[1] !== v.lat) {
      arr.push([Number(v.lon), Number(v.lat)])
      if (arr.length > 40) arr.shift()
      vesselTrails.set(v.mmsi, arr)
    }
  }
  liveVesselsMap.value.set(key, v)
}

function updateDetectionOnMap(det, bbox) {
  if (!map) return
  if (bbox && det?.original_img_base64) {
    const [w, s, e, n] = bbox
    const coords = [[w, n], [e, n], [e, s], [w, s]]
    if (map.getLayer('sar-img-layer')) map.removeLayer('sar-img-layer')
    if (map.getSource('sar-img')) map.removeSource('sar-img')
    map.addSource('sar-img', { type: 'image', url: det.original_img_base64, coordinates: coords })
    map.addLayer({ id: 'sar-img-layer', type: 'raster', source: 'sar-img', layout: { visibility: showSarOnMap.value ? 'visible' : 'none' }, paint: { 'raster-opacity': 0.9 } }, 'slicks-fill')
  }
  map.getSource('slicks')?.setData(det?.geojson || { type: 'FeatureCollection', features: [] })
  if (bbox && det?.mask_rgba_base64) {
    const [w, s, e, n] = bbox
    const coords = [[w, n], [e, n], [e, s], [w, s]]
    if (map.getLayer('mask-overlay-layer')) map.removeLayer('mask-overlay-layer')
    if (map.getSource('mask-overlay')) map.removeSource('mask-overlay')
    map.addSource('mask-overlay', { type: 'image', url: det.mask_rgba_base64, coordinates: coords })
    map.addLayer({ id: 'mask-overlay-layer', type: 'raster', source: 'mask-overlay', paint: { 'raster-opacity': 0.85 } }, 'draw-fill')
  }
}

function updateDriftOnMap(sim) {
  if (!map || !sim) return
  map.getSource('drift')?.setData(sim.geojson)
  const pts = []
  if (sim.estimated_origin) {
    pts.push({ type: 'Feature', properties: { kind: 'origin', label: `Origin (-${sim.backward_hours}h)`, time: sim.estimated_origin.time }, geometry: { type: 'Point', coordinates: [sim.estimated_origin.lon, sim.estimated_origin.lat] } })
  }
  for (const [k, pt] of Object.entries(sim.horizons || {})) {
    pts.push({ type: 'Feature', properties: { kind: 'forward', label: `Forecast +${k}`, time: pt.time }, geometry: { type: 'Point', coordinates: [pt.lon, pt.lat] } })
  }
  map.getSource('drift-pts')?.setData({ type: 'FeatureCollection', features: pts })
  if (sim.origin_uncertainty_bbox) {
    const [w, s, e, n] = sim.origin_uncertainty_bbox
    map.getSource('origin-zone')?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } }] })
  }
  animHour.value = 0
  updateAnimationFrame()
}

function highlightCandidate(c) {
  if (!c || c.lat == null || c.lon == null) return
  highlightedShipKey.value = `${c.rank}-${c.mmsi}`
  if (!map) return
  map.getSource('highlight-ship')?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', properties: c, geometry: { type: 'Point', coordinates: [Number(c.lon), Number(c.lat)] } }] })
  if (targetCoords.value) {
    map.getSource('highlight-link')?.setData({
      type: 'FeatureCollection',
      features: [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [[Number(c.lon), Number(c.lat)], [Number(targetCoords.value.lon), Number(targetCoords.value.lat)]] } }],
    })
  }
  flyTo(c.lon, c.lat)
  new maplibregl.Popup({ offset: 14 }).setLngLat([Number(c.lon), Number(c.lat)])
    .setHTML(`<strong>#${c.rank} ${c.name}</strong><br/>Score: <b>${c.scores.combined}</b>/100<br/>MMSI: ${c.mmsi || 'N/A'} · ${c.distance_km} km<br/><small>${(c.evidence_reasons || []).join(' · ')}</small>`).addTo(map)
}

async function searchScenes() {
  busy.value.search = true
  try {
    const res = await realtimeApi.searchSatellite({ bbox: selectedBbox.value, geometry: selectedGeometry.value, start_date: startDate.value, end_date: endDate.value, collection: collection.value, limit: 20 })
    scenes.value = res.scenes || []
  } catch (e) { pushError(e) } finally { busy.value.search = false }
}

async function runLiveDetect(scene = null) {
  if (scene) selectedScene.value = scene
  busy.value.detect = true
  opticalComparison.value = null
  try {
    const res = await realtimeApi.detectSatellite({
      bbox: selectedBbox.value, geometry: selectedGeometry.value,
      acquired_datetime: scene?.datetime || null, start_date: startDate.value, end_date: endDate.value,
      threshold: threshold.value, include_optical: includeOptical.value,
    })
    detection.value = res.detection
    opticalComparison.value = res.optical_comparison
    if (res.optical_error) pushNestedErrors([res.optical_error])
    updateDetectionOnMap(res.detection, res.bbox)
  } catch (e) { pushError(e); throw e } finally { busy.value.detect = false }
}

function onFilePick(ev) {
  const f = ev.target.files?.[0] || null
  if (uploadPreviewUrl.value) URL.revokeObjectURL(uploadPreviewUrl.value)
  uploadFile.value = f
  uploadPreviewUrl.value = f ? URL.createObjectURL(f) : null
}
function clearUpload() {
  uploadFile.value = null
  if (uploadPreviewUrl.value) { URL.revokeObjectURL(uploadPreviewUrl.value); uploadPreviewUrl.value = null }
}
function fillUploadBbox() { if (selectedBbox.value) uploadBbox.value = selectedBbox.value.map((n) => n.toFixed(4)).join(',') }
async function runUploadDetect() {
  busy.value.upload = true
  try {
    const res = await realtimeApi.detectUpload(uploadFile.value, threshold.value, uploadBbox.value)
    detection.value = res.detection
    if (res.bbox) {
      setSelectedBbox(res.bbox, true)
      updateDetectionOnMap(res.detection, res.bbox)
    }
  } catch (e) { pushError(e) } finally { busy.value.upload = false }
}

async function fetchLiveVessels() {
  busy.value.vessels = true
  try {
    const res = await realtimeApi.vesselsSnapshot(selectedBbox.value, mmsiFilter.value)
    liveVesselsMap.value = new Map()
    for (const v of res.vessels || []) recordVessel(v)
    liveVesselsMap.value = new Map(liveVesselsMap.value)
    updateVesselsOnMap()
  } catch (e) { pushError(e) } finally { busy.value.vessels = false }
}

function closeWs() { if (ws) { ws.close(); ws = null } wsConnected.value = false }
function toggleLiveStream() {
  if (wsConnected.value) { closeWs(); return }
  ws = new WebSocket(realtimeApi.vesselsWebSocketUrl(selectedBbox.value))
  ws.onopen = () => { wsConnected.value = true }
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data)
      if (msg.ok === false) { pushNestedErrors([msg]); return }
      if (msg.stage === 'vessel_update' && msg.vessel) {
        wsMessageCount.value += 1
        recordVessel(msg.vessel)
        liveVesselsMap.value = new Map(liveVesselsMap.value)
        updateVesselsOnMap()
      }
    } catch {}
  }
  ws.onclose = () => { wsConnected.value = false }
}

async function fetchEnvironment() {
  busy.value.env = true
  try {
    const res = await realtimeApi.environment({ lat: targetCoords.value.lat, lon: targetCoords.value.lon, target_date: selectedScene.value?.datetime || endDate.value, include_cmems: useCmems.value })
    envData.value = res
    pushNestedErrors(res.errors)
  } catch (e) { pushError(e) } finally { busy.value.env = false }
}

async function runDrift() {
  busy.value.drift = true
  try {
    const res = await realtimeApi.drift({ lat: targetCoords.value.lat, lon: targetCoords.value.lon, origin_time: selectedScene.value?.datetime || new Date().toISOString(), forward_hours: forwardHours.value, backward_hours: backwardHours.value, use_cmems: useCmems.value })
    driftSim.value = res.simulation
    pushNestedErrors(res.warnings)
    updateDriftOnMap(res.simulation)
  } catch (e) { pushError(e) } finally { busy.value.drift = false }
}

async function searchGfwVessel() {
  if (!gfwQuery.value.trim()) return
  busy.value.gfwSearch = true
  try { const res = await realtimeApi.gfwVesselSearch(gfwQuery.value.trim()); gfwVessels.value = res.vessels || [] }
  catch (e) { pushError(e) } finally { busy.value.gfwSearch = false }
}

async function fetchGfwEvents() {
  busy.value.gfwEvents = true
  try {
    const res = await realtimeApi.gfwEvents({ bbox: selectedBbox.value, start_date: startDate.value, end_date: endDate.value, limit: 50 })
    gfwEvents.value = res.events || []
    map?.getSource('gfw-events')?.setData({
      type: 'FeatureCollection',
      features: gfwEvents.value.filter((x) => x.lat != null && x.lon != null).map((x) => ({ type: 'Feature', properties: x, geometry: { type: 'Point', coordinates: [Number(x.lon), Number(x.lat)] } })),
    })
  } catch (e) { pushError(e) } finally { busy.value.gfwEvents = false }
}

async function runAttribution() {
  busy.value.attr = true
  try {
    const res = await realtimeApi.attribution({ spill_lat: targetCoords.value.lat, spill_lon: targetCoords.value.lon, origin_time: selectedScene.value?.datetime || endDate.value, bbox: selectedBbox.value, start_date: startDate.value, end_date: endDate.value })
    attribution.value = res.attribution
    pushNestedErrors(res.errors)
    if (res.attribution?.candidates?.length) highlightCandidate(res.attribution.candidates[0])
  } catch (e) { pushError(e) } finally { busy.value.attr = false }
}

async function analyzeSelectedRegion() {
  busy.value.full = true
  pipelineSteps.value = [
    { id: 'sat', label: 'U-Net', state: 'wait' },
    { id: 'env', label: 'Env', state: 'wait' },
    { id: 'drift', label: 'Drift', state: 'wait' },
    { id: 'ais', label: 'AIS', state: 'wait' },
    { id: 'attr', label: 'Rank', state: 'wait' },
  ]
  const setStep = (id, state, msg = '') => { const s = pipelineSteps.value.find((x) => x.id === id); if (s) { s.state = state; s.msg = msg } }
  const run = async (id, fn) => { setStep(id, 'run'); try { await fn(); setStep(id, 'ok') } catch (e) { setStep(id, 'err', e?.message || 'failed') } }
  await run('sat', () => runLiveDetect())
  await Promise.all([
    run('env', () => fetchEnvironment()),
    run('drift', () => runDrift()),
    run('ais', () => fetchLiveVessels()),
    run('attr', () => runAttribution()),
  ])
  busy.value.full = false
}

async function saveCaseAndPdf() {
  busy.value.save = true
  try {
    const label = selectedBbox.value ? `${selectedBbox.value[1].toFixed(2)}N_${selectedBbox.value[0].toFixed(2)}E` : (uploadFile.value?.name || 'Live')
    savedCase.value = await realtimeApi.saveLiveCase({
      title: `Live ${label}`, bbox: selectedBbox.value, acquired_datetime: selectedScene.value?.datetime || null,
      detection: detection.value, optical_comparison: opticalComparison.value,
      environment: envData.value, drift: driftSim.value, attribution: attribution.value,
    })
    map.on('click', 'cerulean-dot', (e) => {
      if (drawMode.value !== 'pan') return
      const p = e.features?.[0]?.properties
      if (!p) return
      let bbox = null
      try { bbox = typeof p.bbox === 'string' ? JSON.parse(p.bbox) : p.bbox } catch {}
      if (bbox?.length === 4) setSelectedBbox(bbox, true)
      if (p.datetime) selectedScene.value = { id: p.s1_scene_id || p.id, datetime: p.datetime, platform: 'Sentinel-1' }
      const link = p.slick_url ? `<br/><a href="${p.slick_url}" target="_blank" rel="noopener" style="color:#68e3d2">Verify on Cerulean ↗</a>` : ''
      new maplibregl.Popup({ offset: 10 }).setLngLat(e.lngLat)
        .setHTML(`<b>${p.title}</b> (Global S1)<br/>Date: <b>${p.date || '—'}</b><br/>Area: <b>${p.area_km2 ?? '—'} km²</b> · Conf: ${(Number(p.machine_confidence || 0) * 100).toFixed(0)}%${link}`).addTo(map)
    })

    loadGlobalFeeds()
  } catch (e) { pushError(e) } finally { busy.value.save = false }
}

function flyTo(lon, lat) {
  if (map && lon != null && lat != null) map.flyTo({ center: [Number(lon), Number(lat)], zoom: Math.max(map.getZoom(), 9) })
}
function onKey(e) { if (e.key === 'Escape' && drawMode.value !== 'pan') setDrawMode('pan') }

onMounted(() => { loadHealth(); initMap(); window.addEventListener('keydown', onKey) })
onUnmounted(() => {
  stopPlay(); window.removeEventListener('keydown', onKey); closeWs()
  if (uploadPreviewUrl.value) URL.revokeObjectURL(uploadPreviewUrl.value)
  if (map) map.remove()
})
</script>

<style scoped>
.live-root { display: flex; flex-direction: column; height: calc(100vh - 24px); min-height: 680px; color: #e5eef5; gap: 8px; }
.topbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; background: #0b1620; border: 1px solid #1d3244; border-radius: 10px; padding: 8px 14px; flex-shrink: 0; }
.brand-grp { display: flex; align-items: center; gap: 9px; white-space: nowrap; }
.brand-grp h1 { margin: 0; font-size: 1rem; font-weight: 700; color: #f8fafc; }
.dot { width: 9px; height: 9px; border-radius: 50%; background: #f59e0b; }
.dot.ok { background: #10b981; box-shadow: 0 0 8px #10b981; }
.top-actions { display: flex; align-items: center; gap: 8px; }
.api-menu-wrap { position: relative; }
.chip-pill, .pill-btn { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; background: #102130; color: #dceaf5; border: 1px solid #264359; border-radius: 999px; padding: 5px 11px; font-size: 0.74rem; font-weight: 600; cursor: pointer; }
.pill-btn.accent { background: #0d9488; border-color: #0d9488; color: #fff; }
.pill-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.mini-dot { width: 7px; height: 7px; border-radius: 50%; background: #f59e0b; display: inline-block; }
.mini-dot.ok { background: #10b981; }
.api-popover { position: absolute; right: 0; top: 34px; z-index: 40; width: 210px; background: #0c1925; border: 1px solid #274258; border-radius: 9px; padding: 8px; display: flex; flex-direction: column; gap: 5px; box-shadow: 0 12px 28px #0009; }
.api-row { display: flex; align-items: center; gap: 6px; font-size: 0.74rem; }
.api-row small { margin-left: auto; color: #8ea6ba; }
.pop-refresh { margin-top: 4px; background: #173044; color: #cfe2f2; border: none; border-radius: 6px; padding: 4px; font-size: 0.72rem; cursor: pointer; }

.stage { position: relative; flex: 1; border-radius: 12px; overflow: hidden; border: 1px solid #1d3244; }
.map-fill { position: absolute; inset: 0; }
.map-fill.crosshair :deep(.maplibregl-canvas) { cursor: crosshair; }

.draw-bar { position: absolute; top: 12px; right: 12px; z-index: 25; display: flex; gap: 4px; background: rgba(11, 22, 32, 0.94); border: 1px solid #254057; border-radius: 8px; padding: 4px; }
.tool-btn { background: transparent; color: #cbd5e1; border: none; border-radius: 6px; padding: 5px 10px; font-size: 0.73rem; font-weight: 600; cursor: pointer; white-space: nowrap; }
.tool-btn.active { background: #144359; color: #68e3d2; }
.tool-btn.finish { background: #0d9488; color: #fff; }
.tool-btn.danger { color: #fca5a5; }

.draw-hint { position: absolute; top: 54px; left: 50%; transform: translateX(-50%); z-index: 25; background: rgba(11, 22, 32, 0.94); border: 1px solid #68e3d2; color: #e6fffb; border-radius: 999px; padding: 5px 14px; font-size: 0.73rem; pointer-events: none; white-space: nowrap; }
.draw-hint.bad { border-color: #ef4444; background: rgba(69, 10, 10, 0.94); color: #fecaca; }

/* Single unified bottom HUD — impossible to overlap */
.bottom-hud {
  position: absolute; left: 12px; right: 12px; bottom: 10px; z-index: 22;
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  pointer-events: none; overflow: hidden;
}
.hud-group {
  pointer-events: auto; display: inline-flex; align-items: center; gap: 8px;
  background: rgba(10, 21, 31, 0.92); border: 1px solid #243e54; border-radius: 8px;
  padding: 5px 10px; font-size: 0.69rem; color: #d5e5f2; white-space: nowrap; flex-shrink: 0;
}
.hud-group.legend span { display: inline-flex; align-items: center; gap: 4px; }
.hud-group.legend i { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.hud-chk { display: inline-flex !important; flex-direction: row !important; align-items: center; gap: 4px; cursor: pointer; margin: 0; color: #dbeafe; font-size: 0.69rem; }
.bm-chip { background: transparent; border: none; color: #9ab3c7; padding: 2px 7px; border-radius: 5px; cursor: pointer; font-weight: 600; font-size: 0.69rem; }
.bm-chip.active { background: #144359; color: #68e3d2; }
.cursor-ll { font-family: monospace; font-size: 0.68rem; color: #68e3d2; padding-right: 6px; border-right: 1px solid #254057; }
.gibs-date { background: #08121a; color: #e2ecf4; border: 1px solid #264359; border-radius: 4px; font-size: 0.67rem; padding: 1px 4px; }

.playback { gap: 6px; }
.pb-btn { background: #152b3d; border: 1px solid #294a63; color: #e2ecf4; border-radius: 5px; padding: 2px 7px; font-size: 0.68rem; cursor: pointer; }
.pb-btn.play { background: #0d9488; border-color: #0d9488; color: #fff; font-weight: 700; }
.pb-slider { width: 100px; accent-color: #22d3ee; }
.pb-label { font-family: monospace; font-size: 0.68rem; color: #68e3d2; min-width: 54px; text-align: right; }

.rail-reopen { position: absolute; top: 12px; left: 12px; z-index: 26; width: 30px; height: 30px; border-radius: 8px; background: #0b1620; border: 1px solid #274258; color: #68e3d2; font-size: 1.2rem; cursor: pointer; }
.left-rail { position: absolute; top: 12px; left: 12px; bottom: 52px; z-index: 24; width: 318px; display: flex; flex-direction: column; background: rgba(9, 19, 28, 0.94); backdrop-filter: blur(8px); border: 1px solid #233b50; border-radius: 10px; overflow: hidden; }
.rail-tabs { display: flex; border-bottom: 1px solid #1e3346; background: #0a1621; }
.rtab { flex: 1; background: none; border: none; color: #8ea6ba; padding: 8px 2px; font-size: 0.72rem; font-weight: 600; cursor: pointer; }
.rtab.active { color: #68e3d2; box-shadow: inset 0 -2px 0 #68e3d2; background: #102535; }
.rtab.locked { opacity: 0.5; }
.rtab-close { width: 28px; background: none; border: none; color: #8ea6ba; font-size: 1.1rem; cursor: pointer; }

.err-box { padding: 6px 8px; display: flex; flex-direction: column; gap: 4px; max-height: 110px; overflow-y: auto; }
.err-item { background: #3b1219; border: 1px solid #ef4444; border-radius: 6px; padding: 5px 7px; font-size: 0.7rem; color: #fecaca; }
.err-top { display: flex; gap: 6px; align-items: center; }
.err-top span { margin-left: auto; opacity: 0.8; }
.err-top button, .ok-box button { background: none; border: none; color: inherit; cursor: pointer; }
.err-item p { margin: 2px 0 0; word-break: break-word; }

.ok-box { display: flex; justify-content: space-between; align-items: center; background: #063d34; border-bottom: 1px solid #10b981; padding: 6px 10px; font-size: 0.73rem; color: #d1fae5; }
.ok-box a { color: #6ee7b7; font-weight: 700; margin-right: 6px; text-decoration: underline; }

.rail-scroll { padding: 8px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; flex: 1; }
.card { background: #0e1e2c; border: 1px solid #1e3346; border-radius: 8px; padding: 8px; display: flex; flex-direction: column; gap: 6px; }
.lock-card { text-align: center; padding: 14px 10px; }
.lock-card p { margin: 0; font-size: 0.72rem; color: #9ab3c7; }
.card-head { display: flex; justify-content: space-between; align-items: center; font-size: 0.76rem; font-weight: 700; color: #e6f0f8; }
.mini-link { background: none; border: none; color: #68e3d2; font-size: 0.68rem; cursor: pointer; text-decoration: underline; }
.quick-rng { display: inline-flex; gap: 6px; }
.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.row-inline { display: flex; gap: 6px; }
.row-inline input { flex: 1; }
.ll-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; }
.ll-grid input { width: 100%; min-width: 0; padding: 3px 4px; font-size: 0.65rem; font-family: monospace; }
label { display: flex; flex-direction: column; gap: 2px; font-size: 0.68rem; color: #90a8bc; }
.inline-chk { flex-direction: row; align-items: center; gap: 5px; font-size: 0.7rem; color: #b7cede; cursor: pointer; }
input[type="text"], input[type="date"], input[type="number"], select { background: #08121a; border: 1px solid #243c50; color: #f1f5f9; border-radius: 5px; padding: 4px 6px; font-size: 0.72rem; }
.slick-stat { font-size: 0.71rem; color: #9bb3c7; }
.aoi-ok { color: #6ee7b7; font-weight: 600; }
.aoi-bad { color: #fca5a5; font-weight: 700; }
.aoi-hint { color: #fcd34d; }
.size-warn { margin: 0; font-size: 0.67rem; color: #fecaca; background: #450a0a; border: 1px solid #ef4444; border-radius: 5px; padding: 4px 6px; }

.btn-pri, .btn-sec, .btn-err, .btn-full { border: none; border-radius: 6px; padding: 6px 8px; font-size: 0.72rem; font-weight: 600; cursor: pointer; }
.btn-pri { background: #1d4ed8; color: #fff; }
.btn-sec { background: #1c3549; color: #e2ecf4; }
.btn-err { background: #b91c1c; color: #fff; }
.btn-full { width: 100%; }
.btn-full.accent { background: #0d9488; color: #fff; }
button:disabled { opacity: 0.45; cursor: not-allowed; }
.mini-act { background: #1e425e; color: #fff; border: none; border-radius: 5px; padding: 3px 8px; font-size: 0.68rem; font-weight: 600; cursor: pointer; }
.mini-act.danger { background: #7f1d1d; color: #fecaca; }

.step-strip { display: flex; flex-wrap: wrap; gap: 4px; }
.stp { font-size: 0.64rem; padding: 2px 6px; border-radius: 999px; background: #172736; color: #90a8bc; }
.stp.ok { background: #064e3b; color: #6ee7b7; }
.stp.err { background: #7f1d1d; color: #fecaca; }
.stp.run { background: #1e3a8a; color: #bfdbfe; }

.tag { font-size: 0.64rem; padding: 1px 6px; border-radius: 999px; font-weight: 700; }
.tag.red { background: #7f1d1d; color: #fecaca; }
.tag.grn { background: #064e3b; color: #6ee7b7; }
.tag.mut { background: #1e293b; color: #cbd5e1; }

.metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; }
.metrics div { background: #08121a; border-radius: 5px; padding: 5px 7px; display: flex; flex-direction: column; }
.metrics small { font-size: 0.63rem; color: #8ea6ba; }
.metrics b { font-size: 0.8rem; color: #f8fafc; }

.img-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; }
.img-pair img, .opt-img, .up-prev { width: 100%; border-radius: 5px; border: 1px solid #243c50; }
.up-prev { max-height: 150px; object-fit: contain; background: #050b10; }

.drop { display: flex; flex-direction: column; align-items: center; text-align: center; border: 1.5px dashed #355873; border-radius: 7px; padding: 12px 8px; background: #08121a; cursor: pointer; gap: 2px; color: #e2ecf4; }
.drop.ok { border-color: #10b981; background: #06221c; }

.list-slim { display: flex; flex-direction: column; gap: 4px; max-height: 180px; overflow-y: auto; }
.list-slim.tall { max-height: 290px; }
.list-row { display: flex; justify-content: space-between; align-items: center; background: #08121a; border: 1px solid #1a2f40; border-radius: 5px; padding: 5px 7px; font-size: 0.7rem; }
.list-row.click { cursor: pointer; }
.list-row.sel { border-color: #68e3d2; }
.list-row div { display: flex; flex-direction: column; }
.list-row small { color: #8ea6ba; font-size: 0.64rem; }
.r-num { text-align: right; }

.origin-pill { font-size: 0.69rem; color: #7dd3fc; background: #081f2e; padding: 4px 7px; border-radius: 5px; }
.hz-row { display: flex; justify-content: space-between; font-size: 0.7rem; background: #08121a; padding: 4px 7px; border-radius: 5px; }

.cand { background: #08121a; border: 1px solid #1c3143; border-radius: 6px; padding: 6px 8px; font-size: 0.7rem; cursor: pointer; }
.cand-active { border-color: #ef4444 !important; background: #2c1015 !important; }
.cand-h { display: flex; justify-content: space-between; align-items: center; }
.cand small { color: #8ea6ba; font-size: 0.64rem; }
.score { background: #0d9488; color: #fff; font-weight: 700; padding: 1px 6px; border-radius: 999px; font-size: 0.66rem; }

:deep(.maplibregl-popup-content) { background: #0c1925 !important; color: #f1f5f9 !important; border: 1px solid #2b4860; border-radius: 8px; padding: 8px 11px; font-size: 0.74rem; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6); }
:deep(.maplibregl-popup-tip) { border-top-color: #0c1925 !important; border-bottom-color: #0c1925 !important; }
:deep(.maplibregl-popup-close-button) { color: #94a3b8; font-size: 16px; }
</style>

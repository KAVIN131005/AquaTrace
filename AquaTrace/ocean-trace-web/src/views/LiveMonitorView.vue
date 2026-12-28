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

        <button class="pill-btn accent" :disabled="!canSaveCase || busy.save" @click="showSaveModal = true">
          <Icon name="file" />
          {{ busy.save ? 'Saving…' : 'Verify & Save PDF' }}
        </button>
      </div>
    </header>

    <!-- General User-Friendly Notice Dialog Box (NO HTTP error codes / technical jargon) -->
    <div v-if="noticeDialog" class="modal-veil" @click.self="noticeDialog = null">
      <div class="modal-card notice-modal" role="dialog" aria-modal="true">
        <div class="modal-head">
          <div style="display:flex;align-items:center;gap:9px">
            <span class="notice-ico" :class="noticeDialog.tone">
              <Icon :name="noticeDialog.tone === 'ok' ? 'check' : noticeDialog.tone === 'warn' ? 'shield' : 'radar'" style="width:18px;height:18px" />
            </span>
            <h2>{{ noticeDialog.title }}</h2>
          </div>
          <button class="modal-x" @click="noticeDialog = null" aria-label="Close dialog">×</button>
        </div>
        <p class="modal-sub" style="font-size:0.86rem;line-height:1.58;color:#cbd5e1">{{ noticeDialog.message }}</p>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:4px">
          <button class="btn-full accent" style="width:auto;padding:8px 20px" @click="noticeDialog = null">Got it</button>
        </div>
      </div>
    </div>

    <!-- Officer Verification & Report Export Modal -->
    <div v-if="showSaveModal" class="modal-veil" @click.self="showSaveModal = false">
      <div class="modal-card">
        <div class="modal-head">
          <h2>Officer Verification &amp; Final Report</h2>
          <button class="modal-x" @click="showSaveModal = false">×</button>
        </div>
        <p class="modal-sub">Generates a complete multi-page PDF with satellite imagery, U-Net confidence &amp; shape metrics, environmental data, drift ensemble, coastal impact, SAR dark targets, AIS attribution, and your verification sign-off.</p>
        <label>Verification Status
          <select v-model="verificationStatus">
            <option>Pending Officer Review</option>
            <option>Verified — Requires Follow-up</option>
            <option>Accepted — Submitted for Action</option>
            <option>Disputed — Possible Look-alike</option>
          </select>
        </label>
        <label>Officer Comments &amp; Findings
          <textarea v-model="officerComments" rows="4" maxlength="2000" placeholder="Enter verification remarks, uncertainties noted, or follow-up orders…"></textarea>
        </label>
        <div class="row2">
          <button class="btn-sec" @click="showSaveModal = false">Cancel</button>
          <button class="btn-full accent" :disabled="busy.save" @click="saveCaseAndPdf">{{ busy.save ? 'Generating PDF…' : 'Save & Generate PDF' }}</button>
        </div>
      </div>
    </div>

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
          <span><Icon name="droplet" style="width:12px;height:12px;color:#facc15" />Spill</span>
          <span><Icon name="ship" style="width:12px;height:12px;color:#22d3ee" />AIS Ship</span>
          <span><Icon name="radar" style="width:12px;height:12px;color:#f43f5e" />Dark SAR</span>
          <span><Icon name="ship" style="width:12px;height:12px;color:#a78bfa" />GFW</span>
          <span><Icon name="shield" style="width:12px;height:12px;color:#10b981" />Zone</span>
          <span><Icon name="compass" style="width:12px;height:12px;color:#38bdf8" />Origin</span>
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

      <!-- Map Top-Right Floating Loading Badge (NEVER looks blank during fetches!) -->
      <div v-if="loadingFeeds || busy.scan || busy.full || busy.detect || busy.compare" class="map-loading-pill">
        <span class="ot-spinner" style="color:#eab308"></span>
        <span>{{ busy.full ? 'Running full analysis…' : busy.compare ? 'Comparing 2 Sentinel-1 dates…' : busy.detect ? 'Running U-Net detection…' : busy.scan ? 'Scanning map view…' : 'Loading live Sentinel-1 spills…' }}</span>
      </div>

      <!-- Draggable Floating Side Preview for Uploaded / Detected SAR Image -->
      <div
        v-if="sidePreviewOpen && (uploadPreviewUrl || detection)"
        class="drag-preview"
        :style="{ left: `${dragPos.x}px`, top: `${dragPos.y}px` }"
      >
        <div class="dp-bar" @pointerdown="startDrag">
          <span>⋮⋮ SAR Side Preview</span>
          <button @click="sidePreviewOpen = false" title="Close preview">×</button>
        </div>
        <div class="dp-body">
          <div v-if="detection" class="img-pair">
            <div><small class="dp-cap">SAR Input</small><img :src="detection.original_img_base64" alt="SAR" /></div>
            <div><small class="dp-cap">U-Net Mask</small><img :src="detection.overlay_img_base64" alt="Mask" /></div>
          </div>
          <img v-else :src="uploadPreviewUrl" class="up-prev" style="max-height:220px" alt="Uploaded SAR" />
          <div v-if="detection" class="dp-meta">
            <span>{{ detection.slick_count }} slick(s)</span>
            <span>{{ detection.area_km2 != null ? `${detection.area_km2.toFixed(2)} km²` : 'px only' }}</span>
            <span>{{ (detection.mean_positive_probability * 100).toFixed(0) }}% conf</span>
          </div>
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

        <!-- Friendly Inline Notice Banner (NO HTTP codes or stack paths) -->
        <div v-if="apiErrors.length" class="notice-banner">
          <div v-for="(err, i) in apiErrors" :key="i" class="nb-item">
            <span>{{ err.error }}</span>
            <button @click="apiErrors.splice(i, 1)" aria-label="Dismiss">×</button>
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
                <button :class="['mini-link', activeRange === 1 && 'rng-on']" :disabled="loadingFeeds" @click="setQuickRange(1)">Today</button>
                <button :class="['mini-link', activeRange === 7 && 'rng-on']" :disabled="loadingFeeds" @click="setQuickRange(7)">7d</button>
                <button :class="['mini-link', activeRange === 30 && 'rng-on']" :disabled="loadingFeeds" @click="setQuickRange(30)">30d</button>
              </div>
            </div>
            <div class="row2">
              <input type="date" v-model="startDate" @change="activeRange = 0; loadGlobalFeeds()" />
              <input type="date" v-model="endDate" @change="activeRange = 0; loadGlobalFeeds()" />
            </div>
            <div class="slick-stat" style="display:flex;align-items:center;gap:6px">
              <span v-if="loadingFeeds" class="ot-spinner" style="color:#eab308"></span>
              <span v-if="loadingFeeds" style="color:#cbd5e1">Loading live Sentinel-1 spills…</span>
              <template v-else>
                <b style="color:#eab308">{{ ceruleanTotal.toLocaleString() }}</b> global ({{ ceruleanShown }} shown) ·
                <b>{{ savedSlickCount }}</b> saved
              </template>
            </div>
            <div class="slick-stat">
              <span v-if="selectedBbox" :class="aoiMetrics && aoiMetrics.pxM > 1400 ? 'aoi-bad' : 'aoi-ok'">
                {{ aoiMetrics ? `${aoiMetrics.wKm}×${aoiMetrics.hKm} km (${aoiMetrics.pxM} m/px)` : 'AOI ready' }}
              </span>
              <span v-else class="aoi-hint">Click any oil droplet or mark coordinates below</span>
            </div>
            <p v-if="aoiMetrics && aoiMetrics.pxM > 1400" class="size-warn">
              Too large for Sentinel-1 (max 1500 m/px). Mark a smaller region.
            </p>
            <!-- Quick Pin by single Lat / Lon + Radius km -->
            <div class="quick-pin-box">
              <div class="qp-head">Quick Mark by Point</div>
              <div class="qp-grid">
                <label>Lat (°)<input type="number" step="0.01" v-model.number="quickPin.lat" placeholder="10.05" /></label>
                <label>Lon (°)<input type="number" step="0.01" v-model.number="quickPin.lon" placeholder="75.12" /></label>
                <label>Radius (km)<input type="number" min="5" max="150" v-model.number="quickPin.radiusKm" /></label>
              </div>
              <button class="btn-sec" style="width:100%" @click="markFromQuickPin">Go &amp; Mark Region</button>
            </div>
            <!-- Spacious 2×2 Labeled Bounding Box Grid (ZERO clipped digits!) -->
            <div class="ll-grid-2x2">
              <label>West Lon (°)<input type="number" step="0.01" v-model.number="manualBbox.west" placeholder="-92.50" @change="applyManualBbox" /></label>
              <label>South Lat (°)<input type="number" step="0.01" v-model.number="manualBbox.south" placeholder="18.90" @change="applyManualBbox" /></label>
              <label>East Lon (°)<input type="number" step="0.01" v-model.number="manualBbox.east" placeholder="-91.70" @change="applyManualBbox" /></label>
              <label>North Lat (°)<input type="number" step="0.01" v-model.number="manualBbox.north" placeholder="19.60" @change="applyManualBbox" /></label>
            </div>
            <button v-if="selectedBbox" class="btn-full accent" :disabled="busy.full" @click="analyzeSelectedRegion">
              <span v-if="busy.full" class="ot-spinner"></span>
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
              <div class="card-head">
                <span>Scenes ({{ scenes.length }})</span>
                <button
                  v-if="s1Scenes.length >= 2"
                  class="mini-act"
                  :disabled="busy.compare || !compareA || !compareB || compareA === compareB"
                  @click="runMultiEpochCompare"
                >
                  {{ busy.compare ? 'Comparing…' : 'Compare 2 Dates' }}
                </button>
              </div>
              <div v-if="s1Scenes.length >= 2" class="row2">
                <select v-model="compareA" aria-label="Earlier Sentinel-1 scene">
                  <option value="">Date A…</option>
                  <option v-for="sc in s1Scenes" :key="'a'+sc.id" :value="sc.datetime">{{ sc.datetime?.slice(0, 10) }} · {{ sc.platform }}</option>
                </select>
                <select v-model="compareB" aria-label="Later Sentinel-1 scene">
                  <option value="">Date B…</option>
                  <option v-for="sc in s1Scenes" :key="'b'+sc.id" :value="sc.datetime">{{ sc.datetime?.slice(0, 10) }} · {{ sc.platform }}</option>
                </select>
              </div>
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

            <!-- Multi-Epoch Two-Date Pixel Diff Result (PDF Enhancement #1) -->
            <div v-if="epochCompare" class="card">
              <div class="card-head">
                <span><Icon name="compare" style="width:13px;height:13px;color:#22d3ee" /> Multi-Epoch Diff</span>
                <span class="tag mut">IoU {{ (epochCompare.change_metrics.persistence_iou * 100).toFixed(0) }}%</span>
              </div>
              <div class="metrics">
                <div><small>Date A</small><b>{{ epochCompare.scene_a.area_km2 ?? 0 }} km²</b></div>
                <div><small>Date B</small><b>{{ epochCompare.scene_b.area_km2 ?? 0 }} km²</b></div>
                <div><small>Delta</small><b :style="{ color: epochCompare.change_metrics.area_delta_km2 > 0 ? '#fda4af' : '#6ee7b7' }">{{ epochCompare.change_metrics.area_delta_km2 > 0 ? '+' : '' }}{{ epochCompare.change_metrics.area_delta_km2 }} km²</b></div>
                <div><small>Change</small><b>{{ epochCompare.change_metrics.area_change_pct != null ? `${epochCompare.change_metrics.area_change_pct}%` : '—' }}</b></div>
              </div>
              <img :src="epochCompare.diff_overlay_base64" class="opt-img" alt="Multi-epoch pixel diff" />
              <div class="diff-legend">
                <span><i style="background:#facc15"></i>Both</span>
                <span><i style="background:#f43f5e"></i>New (B)</span>
                <span><i style="background:#22d3ee"></i>Cleared (A)</span>
              </div>
              <p class="caveat-note">{{ epochCompare.change_metrics.summary }}</p>
            </div>

            <div v-if="detection" class="card">
              <div class="card-head">
                <span>Detection<template v-if="selectedScene"> · {{ selectedScene.datetime?.slice(0, 10) }}</template></span>
                <div style="display:flex;gap:5px;align-items:center">
                  <button class="mini-act" @click="sidePreviewOpen = !sidePreviewOpen">{{ sidePreviewOpen ? 'Hide Side' : 'Pin Side' }}</button>
                  <span :class="['tag', detection.spill_detected ? 'red' : 'grn']">
                    {{ detection.spill_detected ? `${detection.slick_count} slick(s)` : 'Clear' }}
                  </span>
                </div>
              </div>
              <div v-if="detection.spill_detected" class="verdict-box hit">
                <b>✓ Potential Oil Spill Detected</b>
                <span>U-Net highlighted {{ detection.slick_count }} slick region(s){{ detection.area_km2 != null ? ` (${detection.area_km2.toFixed(2)} km²)` : '' }}. Review below before reporting.</span>
              </div>
              <div v-else class="verdict-box clear">
                <b>○ No Oil Spill Detected by U-Net</b>
                <span>This region does not match an oil-spill signature in the current radar image (it may be a calm-water look-alike, a different pass time, or fainter than threshold {{ threshold }}).</span>
              </div>
              <div class="metrics">
                <div><small>Area (km² / ha)</small><b>{{ detection.area_km2 != null ? `${detection.area_km2.toFixed(2)} km²` : 'px only' }}</b><small v-if="detection.area_km2 != null" class="ha-sub">~{{ Math.round(detection.area_km2 * 100).toLocaleString() }} ha</small></div>
                <div><small>Perimeter</small><b>{{ detection.perimeter_km != null ? `${detection.perimeter_km.toFixed(1)} km` : '—' }}</b></div>
                <div><small>High-conf</small><b>{{ detection.high_conf_area_km2 != null ? `${detection.high_conf_area_km2.toFixed(2)} km²` : detection.high_conf_pixels }}</b></div>
                <div><small>Uncertain</small><b>{{ detection.uncertain_area_km2 != null ? `${detection.uncertain_area_km2.toFixed(2)} km²` : detection.uncertain_pixels }}</b></div>
              </div>
              <div v-if="detection.centroid" class="origin-pill" style="display:flex;justify-content:space-between;align-items:center">
                <span>Center: {{ detection.centroid.lat.toFixed(4) }}°, {{ detection.centroid.lon.toFixed(4) }}°</span>
                <b>{{ (detection.mean_positive_probability * 100).toFixed(0) }}% conf</b>
              </div>
              <div v-if="detection.uncertainty_pct != null" class="conf-bar-wrap">
                <div class="conf-bar-labels">
                  <span>High-conf {{ (100 - detection.uncertainty_pct).toFixed(0) }}%</span>
                  <span>Uncertain {{ detection.uncertainty_pct.toFixed(0) }}%</span>
                </div>
                <div class="conf-bar"><i :style="{ width: `${Math.max(0, 100 - detection.uncertainty_pct)}%` }"></i></div>
              </div>
              <div class="img-pair">
                <img :src="detection.original_img_base64" alt="SAR" />
                <img :src="detection.overlay_img_base64" alt="Mask" />
              </div>
              <div v-if="detection.geojson?.features?.length" class="slick-review-list">
                <div class="mini-head">Detected Regions (Verify)</div>
                <div v-for="ft in detection.geojson.features.slice(0, 6)" :key="ft.properties.slick_id" class="slick-rev-row">
                  <div>
                    <b>{{ ft.properties.slick_id }}</b> · {{ ft.properties.area_km2 }} km²
                    <small>{{ ft.properties.shape_class || 'Candidate slick' }} · elong {{ ft.properties.elongation_ratio ?? '—' }} · {{ (ft.properties.mean_probability * 100).toFixed(0) }}%</small>
                  </div>
                  <div class="rev-btns">
                    <button :class="['rv-btn', ft.properties.review_status === 'accepted' && 'ok']" @click="setSlickReview(ft.properties.slick_id, 'accepted')" title="Accept slick">✓</button>
                    <button :class="['rv-btn', ft.properties.review_status === 'flagged' && 'warn']" @click="setSlickReview(ft.properties.slick_id, 'flagged')" title="Flag for verification">⚑</button>
                    <button :class="['rv-btn', ft.properties.review_status === 'rejected' && 'bad']" @click="setSlickReview(ft.properties.slick_id, 'rejected')" title="Reject look-alike">×</button>
                  </div>
                </div>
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
                <div style="display:flex;gap:5px;align-items:center">
                  <button class="mini-act" @click="sidePreviewOpen = !sidePreviewOpen">{{ sidePreviewOpen ? 'Hide Side' : 'Pin Side' }}</button>
                  <span :class="['tag', detection.spill_detected ? 'red' : 'grn']">{{ detection.slick_count }} slick(s)</span>
                </div>
              </div>
              <div v-if="detection.spill_detected" class="verdict-box hit">
                <b>✓ Potential Oil Spill Detected</b>
                <span>U-Net highlighted {{ detection.slick_count }} slick region(s){{ detection.area_km2 != null ? ` (${detection.area_km2.toFixed(2)} km²)` : '' }}. Review below before reporting.</span>
              </div>
              <div v-else class="verdict-box clear">
                <b>○ No Oil Spill Detected by U-Net</b>
                <span>This region does not match an oil-spill signature in the current radar image (it may be a calm-water look-alike, a different pass time, or fainter than threshold {{ threshold }}).</span>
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
            <!-- Dedicated AIS Anomaly Detection (Plain Language — No ML Jargon) -->
            <div class="card">
              <div class="card-head">
                <span>AIS Anomaly Detection</span>
                <span class="tag mut">Behaviour</span>
              </div>
              <button class="btn-pri" :disabled="busy.attr" @click="runAttribution(false)">
                <span v-if="busy.attr" class="ot-spinner"></span>
                {{ busy.attr ? 'Analysing behaviour…' : 'Analyse Vessel Behaviour' }}
              </button>
              <template v-if="attribution?.candidates?.length">
                <div class="slick-stat">
                  <b>{{ anomalousVessels.length }}</b> unusual pattern(s) flagged out of <b>{{ attribution.candidate_count }}</b> vessel(s)
                </div>
                <div class="list-slim">
                  <div
                    v-for="v in anomalousVessels.slice(0, 12)"
                    :key="`an-${v.rank}-${v.mmsi}`"
                    :class="['cand', highlightedShipKey === `${v.rank}-${v.mmsi}` && 'cand-active']"
                    @click="highlightCandidate(v)"
                  >
                    <div class="cand-h">
                      <b>{{ v.name }}</b>
                      <span class="score" :style="{ background: v.scores.anomaly >= 65 ? '#b91c1c' : '#b45309' }">{{ Math.round(v.scores.anomaly) }}</span>
                    </div>
                    <small>MMSI {{ v.mmsi || '—' }} · {{ v.distance_km }} km · {{ (v.evidence_reasons || [])[0] || v.event_type }}</small>
                  </div>
                </div>
                <p class="caveat-note">These are investigation indicators (loitering, speed drop, AIS gap, or unusual track), not proof of illegal activity.</p>
              </template>
            </div>
            <!-- Enhancement #4: Satellite SAR Vessel Detection & AIS Cross-Verification -->
            <div class="card">
              <div class="card-head">
                <span>SAR Dark-Vessel Check</span>
                <span class="tag mut">2D-CFAR</span>
              </div>
              <button class="btn-pri" :disabled="busy.sarVessels" @click="runSarVesselCheck">
                {{ busy.sarVessels ? 'Scanning SAR targets…' : 'Cross-Verify SAR vs AIS' }}
              </button>
              <template v-if="sarVessels">
                <div class="metrics">
                  <div><small>Targets</small><b>{{ sarVessels.total_targets }}</b></div>
                  <div><small>Matched AIS</small><b style="color:#6ee7b7">{{ sarVessels.matched_count }}</b></div>
                  <div><small>Unmatched</small><b style="color:#fda4af">{{ sarVessels.unmatched_count }}</b></div>
                  <div><small>Radius</small><b>{{ sarVessels.match_radius_km }} km</b></div>
                </div>
                <img v-if="sarVessels.overlay_img_base64" :src="sarVessels.overlay_img_base64" class="opt-img" alt="SAR CFAR targets" />
                <p class="caveat-note">{{ sarVessels.caveat }}</p>
              </template>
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
              <div class="card-head">
                <span>Oil Spill Drift ({{ driftSim.nominal_distance_km ?? 0 }} km · {{ driftSim.nominal_bearing_deg ?? 0 }}°)</span>
                <button class="mini-act" @click="togglePlay">{{ playing ? 'Pause' : 'Play' }}</button>
              </div>
              <!-- Backward / Forward / Both Toggle Cards (PDF Screen 8 & 9) -->
              <div class="drift-mode-grid">
                <button :class="['dm-btn', driftMode === 'backward' && 'active bwd']" @click="setDriftMode('backward')">
                  <b>◀ Backward</b>
                  <small>Origin (-{{ driftSim.backward_hours }}h)</small>
                </button>
                <button :class="['dm-btn', driftMode === 'both' && 'active']" @click="setDriftMode('both')">
                  <b>Both</b>
                  <small>Full plume</small>
                </button>
                <button :class="['dm-btn', driftMode === 'forward' && 'active fwd']" @click="setDriftMode('forward')">
                  <b>Forward ▶</b>
                  <small>Forecast (+{{ driftSim.forward_hours }}h)</small>
                </button>
              </div>
              <!-- Rainbow wind_drift_factor Color Scale Legend -->
              <div class="wdf-legend">
                <div class="wdf-bar"></div>
                <div class="wdf-ticks"><span>0.015</span><span>0.025</span><span>0.035</span><span>0.045</span><span>0.055</span></div>
                <small>wind_drift_factor · {{ driftSim.particle_count || 80 }} simulated oil particles</small>
              </div>
              <div v-if="driftSim.estimated_origin" class="origin-pill">
                Origin (-{{ driftSim.backward_hours }}h): {{ driftSim.estimated_origin.lat.toFixed(3) }}°, {{ driftSim.estimated_origin.lon.toFixed(3) }}°
              </div>
              <div v-for="(pt, label) in driftSim.horizons" :key="label" class="hz-row">
                <b style="color:#fb7185">+{{ label }}</b>
                <span>{{ pt.lat.toFixed(3) }}°, {{ pt.lon.toFixed(3) }}°</span>
                <small>{{ pt.wind_speed_ms }} m/s</small>
              </div>
              <div v-if="driftSim.scenario_summaries?.length" class="scen-mini">
                <div class="mini-head">Ensemble Spread (5 Scenarios)</div>
                <div v-for="sc in driftSim.scenario_summaries" :key="sc.id" class="hz-row">
                  <span>{{ sc.label }}</span>
                  <small>{{ sc.distance_km }} km · {{ sc.bearing_deg }}°</small>
                </div>
              </div>
            </div>
            <!-- Enhancement #6: Environmental Impact Assessment -->
            <div class="card">
              <div class="card-head">
                <span>Coastal &amp; MPA Impact</span>
                <span v-if="impactData" :class="['tag', ['critical','high'].includes(impactData.overall_risk) ? 'red' : 'grn']">{{ impactData.overall_risk.toUpperCase() }}</span>
              </div>
              <button class="btn-pri" :disabled="busy.impact" @click="runImpactAssessment">
                {{ busy.impact ? 'Checking sensitive zones…' : 'Assess Coastal Impact' }}
              </button>
              <template v-if="impactData">
                <div class="metrics">
                  <div><small>Zones</small><b>{{ impactData.total_sensitive_zones }}</b></div>
                  <div><small>Protected</small><b>{{ impactData.protected_area_count }}</b></div>
                  <div><small>Fishing</small><b>{{ impactData.fishing_zone_count }}</b></div>
                  <div><small>High Risk</small><b :style="{ color: impactData.high_risk_zones ? '#fda4af' : '#6ee7b7' }">{{ impactData.high_risk_zones }}</b></div>
                </div>
                <div v-if="impactData.zones?.length" class="list-slim">
                  <div v-for="z in impactData.zones.slice(0, 8)" :key="z.id" class="list-row click" @click="flyTo(z.lon, z.lat)">
                    <div>
                      <b>{{ z.name }}</b>
                      <small>{{ z.category }} · {{ z.distance_km }} km {{ z.direction }}</small>
                    </div>
                    <span :class="['tag', ['critical','high'].includes(z.risk_level) ? 'red' : 'mut']">
                      {{ z.estimated_approach_hours != null ? `~${z.estimated_approach_hours}h` : z.risk_level }}
                    </span>
                  </div>
                </div>
                <p v-else class="caveat-note">No mapped protected/coastal features within {{ impactData.search_radius_km }} km (open ocean).</p>
              </template>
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
              <div class="card-head"><span>Candidates ({{ attribution.candidate_count }})</span><span class="tag mut">{{ formatModelName(attribution.model) }}</span></div>
              <div class="list-slim tall">
                <div
                  v-for="c in attribution.candidates.slice(0, 20)"
                  :key="`${c.rank}-${c.mmsi}-${c.source}`"
                  :class="['cand', highlightedShipKey === `${c.rank}-${c.mmsi}` && 'cand-active']"
                  @click="highlightCandidate(c)"
                >
                  <div class="cand-h"><b>#{{ c.rank }} {{ c.name }}</b><span class="score">{{ c.scores.combined }}</span></div>
                  <small>MMSI {{ c.mmsi || '—' }} · {{ c.distance_km }} km · {{ c.event_type }}</small>
                  <div v-if="highlightedShipKey === `${c.rank}-${c.mmsi}`" class="cand-detail">
                    <div class="cand-parts">
                      <span>Prox {{ c.scores.proximity }}</span>
                      <span>Temp {{ c.scores.temporal }}</span>
                      <span>Traj {{ c.scores.trajectory }}</span>
                      <span>Anom {{ c.scores.anomaly }}</span>
                    </div>
                    <ul class="cand-reasons">
                      <li v-for="(r, ri) in (c.evidence_reasons || [])" :key="ri">{{ r }}</li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>

            <!-- Screen 12: Chronological Evidence Timeline -->
            <div v-if="evidenceTimeline.length" class="card">
              <div class="card-head">
                <span><Icon name="history" style="width:13px;height:13px;color:#2dd4bf" /> Evidence Timeline</span>
                <span class="tag mut">{{ evidenceTimeline.length }} events</span>
              </div>
              <div class="ev-timeline">
                <div v-for="(ev, idx) in evidenceTimeline" :key="idx" class="ev-step">
                  <span class="ev-ico" :style="{ color: ev.color }"><Icon :name="ev.icon" style="width:13px;height:13px" /></span>
                  <div>
                    <b>{{ ev.title }}</b>
                    <small>{{ ev.detail }}</small>
                  </div>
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
import { registerMapIcons } from '../mapIcons'
import Icon from '../Icon.vue'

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
  sarVessels: false, impact: false, compare: false,
})
const pipelineSteps = ref([])
const sarVessels = ref(null)
const impactData = ref(null)
const epochCompare = ref(null)
const compareA = ref('')
const compareB = ref('')
const s1Scenes = computed(() => scenes.value.filter((s) => s.collection === 'sentinel-1-grd'))
const showSaveModal = ref(false)
const verificationStatus = ref('Pending Officer Review')
const officerComments = ref('')
const formatModelName = (m) => (!m || /isolation|heuristic/i.test(m) ? 'Behaviour Analysis' : m)
const driftMode = ref('both')
const anomalousVessels = computed(() => {
  const cands = attribution.value?.candidates || []
  const flagged = cands.filter((c) => (c.scores?.anomaly || 0) >= 40 || c.loiter_indicator || (c.behaviour_profile?.deviations?.length))
  return flagged.length ? flagged : cands
})

function setDriftMode(mode) {
  driftMode.value = mode
  if (driftSim.value) {
    applyDriftModeFilter()
    if (mode === 'backward' && animHour.value >= 0) animHour.value = -Math.min(12, backwardHours.value)
    else if (mode === 'forward' && animHour.value < 0) animHour.value = Math.min(12, forwardHours.value)
    updateAnimationFrame()
  }
}

function applyDriftModeFilter() {
  if (!map || !driftSim.value?.geojson) return
  const m = driftMode.value
  const features = (driftSim.value.geojson.features || []).filter((f) => {
    const k = f.properties?.kind || ''
    if (m === 'forward') return k.includes('forward')
    if (m === 'backward') return k.includes('backward')
    return true
  })
  map.getSource('drift')?.setData({ type: 'FeatureCollection', features })
}

const loadingFeeds = ref(false)
const activeRange = ref(30)
const quickPin = ref({ lat: null, lon: null, radiusKm: 35 })

// Draggable Side Preview state
const sidePreviewOpen = ref(false)
const dragPos = ref({ x: 356, y: 66 })
let dragging = false
let dragOffset = { x: 0, y: 0 }
function startDrag(e) {
  dragging = true
  dragOffset = { x: e.clientX - dragPos.value.x, y: e.clientY - dragPos.value.y }
  window.addEventListener('pointermove', onDrag)
  window.addEventListener('pointerup', stopDrag)
}
function onDrag(e) {
  if (!dragging) return
  dragPos.value = { x: Math.max(8, e.clientX - dragOffset.x), y: Math.max(8, e.clientY - dragOffset.y) }
}
function stopDrag() {
  dragging = false
  window.removeEventListener('pointermove', onDrag)
  window.removeEventListener('pointerup', stopDrag)
}

function markFromQuickPin() {
  const { lat, lon, radiusKm } = quickPin.value
  if (lat == null || lon == null || Number.isNaN(lat) || Number.isNaN(lon)) {
    pushError(new Error('Enter both Latitude and Longitude to mark a region.'))
    return
  }
  const r = Math.max(5, Math.min(Number(radiusKm) || 35, 150))
  const dLat = r / 111.32
  const dLon = r / (111.32 * Math.max(Math.cos((lat * Math.PI) / 180), 0.1))
  const bbox = [
    Math.max(-180, Number((lon - dLon).toFixed(4))),
    Math.max(-85, Number((lat - dLat).toFixed(4))),
    Math.min(180, Number((lon + dLon).toFixed(4))),
    Math.min(85, Number((lat + dLat).toFixed(4))),
  ]
  setSelectedBbox(bbox, true)
}

// Exact 13-step workflow tracker matching OCEAN TRACE PDF pages 1 & 15
const pdfWorkflowSteps = computed(() => [
  { n: '01', short: 'Auth', title: 'Login & role verification', done: true, tab: null },
  { n: '02', short: 'Dash', title: 'Dashboard overview', done: true, tab: null },
  { n: '03', short: 'AOI', title: 'Mark Area of Interest', done: Boolean(selectedBbox.value), active: !selectedBbox.value, tab: 'detect' },
  { n: '04', short: 'Sat', title: 'Select / search Sentinel-1 imagery', done: Boolean(scenes.value.length || uploadFile.value || detection.value), tab: 'detect' },
  { n: '05', short: 'U-Net', title: 'AI Oil Spill Detection', done: Boolean(detection.value), tab: 'detect' },
  { n: '06', short: 'Shape', title: 'Spill analysis & confidence', done: Boolean(detection.value?.geojson?.features?.length || detection.value?.positive_pixels != null), tab: 'detect' },
  { n: '07', short: 'Env', title: 'Wind, waves & currents', done: Boolean(envData.value), tab: 'drift' },
  { n: '08', short: 'Drift', title: 'Backward & forward trajectory', done: Boolean(driftSim.value), tab: 'drift' },
  { n: '09', short: 'AIS', title: 'Historical & live AIS tracking', done: Boolean(liveVesselsList.value.length || gfwEvents.value.length), tab: 'ais' },
  { n: '10', short: 'Anom', title: 'Behaviour analysis & SAR dark vessels', done: Boolean(attribution.value || sarVessels.value), tab: 'ais' },
  { n: '11', short: 'Rank', title: 'Vessel attribution & evidence', done: Boolean(attribution.value?.candidates?.length), tab: 'rank' },
  { n: '12', short: 'Review', title: 'Interactive map & evidence timeline', done: Boolean(impactData.value || canSaveCase.value), tab: 'rank' },
  { n: '13', short: 'PDF', title: 'Officer verification & final report', done: Boolean(savedCase.value), action: 'save' },
])

function jumpWorkflowStep(st) {
  if (st.action === 'save') { if (canSaveCase.value) showSaveModal.value = true; return }
  if (st.tab) { panelOpen.value = true; tab.value = st.tab }
}

const evidenceTimeline = computed(() => {
  const list = []
  if (selectedScene.value?.datetime) list.push({ icon: 'satellite', color: '#38bdf8', title: 'Satellite Pass Acquired', detail: `${selectedScene.value.datetime.slice(0, 16).replace('T', ' ')} UTC · ${selectedScene.value.platform || 'Sentinel-1'}` })
  if (detection.value) list.push({ icon: 'droplet', color: '#facc15', title: detection.value.spill_detected ? `${detection.value.slick_count} Potential Slick(s) Detected` : 'No Slick Detected', detail: `${detection.value.area_km2 != null ? detection.value.area_km2.toFixed(2) + ' km² · ' : ''}Uncertainty ${detection.value.uncertainty_pct ?? 0}%` })
  if (epochCompare.value) list.push({ icon: 'compare', color: '#22d3ee', title: 'Multi-Epoch Comparison', detail: epochCompare.value.change_metrics.summary })
  if (envData.value) list.push({ icon: 'waves', color: '#2dd4bf', title: 'Environmental Forcing Loaded', detail: `Wind ${envWindSummary.value} · Wave ${envWaveSummary.value} · Current ${envCmemsSummary.value}` })
  if (driftSim.value) list.push({ icon: 'compass', color: '#fb7185', title: 'Drift Ensemble Simulated', detail: `${driftSim.value.nominal_distance_km ?? 0} km @ ${driftSim.value.nominal_bearing_deg ?? 0}° (${driftSim.value.forward_scenarios?.length || 5} scenarios)` })
  if (impactData.value) list.push({ icon: 'shield', color: ['critical', 'high'].includes(impactData.value.overall_risk) ? '#f43f5e' : '#10b981', title: `Coastal Impact: ${impactData.value.overall_risk.toUpperCase()}`, detail: `${impactData.value.total_sensitive_zones} zone(s) checked · ${impactData.value.protected_area_count} protected` })
  if (sarVessels.value) list.push({ icon: 'radar', color: sarVessels.value.unmatched_count ? '#f43f5e' : '#10b981', title: 'SAR vs AIS Cross-Check', detail: `${sarVessels.value.matched_count} matched · ${sarVessels.value.unmatched_count} unmatched radar target(s)` })
  if (attribution.value?.candidates?.length) {
    const t = attribution.value.candidates[0]
    list.push({ icon: 'ship', color: '#fb7185', title: `Top Candidate: ${t.name}`, detail: `Score ${t.scores.combined}/100 · MMSI ${t.mmsi || 'N/A'} · ${t.distance_km} km` })
  }
  if (savedCase.value) list.push({ icon: 'check', color: '#10b981', title: `Report Saved (${savedCase.value.case_id})`, detail: verificationStatus.value })
  return list
})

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

const canSaveCase = computed(() => Boolean(detection.value || envData.value || driftSim.value || attribution.value || sarVessels.value || impactData.value))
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
    smtp_email: 'Email Alerts',
  }[k] || k
}

function setQuickRange(days) {
  activeRange.value = days
  startDate.value = fmt(new Date(Date.now() - Math.max(days - 1, 0) * 86400 * 1000))
  endDate.value = fmt(new Date())
  loadGlobalFeeds()
}

async function loadGlobalFeeds() {
  loadingFeeds.value = true
  try {
    await Promise.all([loadSavedSlicks(), loadCeruleanGlobal()])
  } finally {
    loadingFeeds.value = false
  }
}

const noticeDialog = ref(null)
function showNotice(title, message, tone = 'info') {
  noticeDialog.value = { title, message, tone }
}
function friendlyText(raw) {
  const s = String(raw || '').trim()
  if (!s) return 'Unable to complete this action right now. Please try again.'
  if (/getaddrinfo|internet|network|fetch failed|timed out|timeout/i.test(s)) {
    return 'Connection issue detected. Please check your internet connection and try again.'
  }
  if (/valid backscatter|no satellite|no sentinel/i.test(s)) {
    return 'No satellite radar image covers this area and date range. Try expanding the dates or selecting an open-ocean location.'
  }
  if (/ocean current|fall on land|outside dataset/i.test(s)) {
    return 'No ocean current data is available at this location. Make sure the marked point is over open ocean (not on land).'
  }
  if (/too small/i.test(s)) {
    return 'The marked region is too small. Please draw a slightly wider ocean box.'
  }
  return s.replace(/HTTP\s*\d{3}:?\s*/gi, '').replace(/\b(copernicus_marine|drift_engine|sentinel_hub|sar_vessel_detector|open_meteo|openwaters_ais|global_fishing_watch)\s*\/?\s*\w*:?\s*/gi, '')
}
function pushError(err, popup = true) {
  const rawMsg = err?.message || err?.error || String(err)
  const cleanMsg = friendlyText(rawMsg)
  if (popup) {
    const title = /connection|internet|network/i.test(cleanMsg) ? 'Connection Issue'
      : /ocean current|land/i.test(cleanMsg) ? 'No Ocean Data Found'
      : /satellite|radar/i.test(cleanMsg) ? 'No Satellite Coverage'
      : /spill/i.test(cleanMsg) ? 'No Oil Spill Detected'
      : 'Notice'
    showNotice(title, cleanMsg, /connection|internet/i.test(cleanMsg) ? 'warn' : 'info')
  }
  apiErrors.value.unshift({ error: cleanMsg })
  if (apiErrors.value.length > 3) apiErrors.value.length = 3
}
function pushNestedErrors(list) {
  if (!Array.isArray(list) || !list.length) return
  for (const e of list) {
    const msg = friendlyText(typeof e === 'string' ? e : (e?.error || e?.message || ''))
    if (msg && !apiErrors.value.some((x) => x.error === msg)) {
      apiErrors.value.unshift({ error: msg })
    }
  }
  if (apiErrors.value.length > 3) apiErrors.value.length = 3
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
  const tooLarge = Boolean(aoiMetrics.value && aoiMetrics.value.pxM > 1400)
  const drawTooLarge = Boolean(liveDrawMetrics.value && liveDrawMetrics.value.pxM > 1400)
  const verdict = detection.value ? (detection.value.spill_detected ? 'spill' : 'clear') : null
  if (selectedGeometry.value) features.push({ type: 'Feature', properties: { kind: 'final', tooLarge, verdict }, geometry: selectedGeometry.value })
  if (drawMode.value === 'polygon' && polyPts.value.length) {
    const lineCoords = cursorLngLat.value ? [...polyPts.value, cursorLngLat.value] : [...polyPts.value]
    if (lineCoords.length >= 2) features.push({ type: 'Feature', properties: { kind: 'preview', tooLarge: drawTooLarge }, geometry: { type: 'LineString', coordinates: lineCoords } })
    if (polyPts.value.length >= 3) features.push({ type: 'Feature', properties: { kind: 'preview', tooLarge: drawTooLarge }, geometry: { type: 'Polygon', coordinates: [[...polyPts.value, polyPts.value[0]]] } })
    for (const pt of polyPts.value) features.push({ type: 'Feature', properties: { kind: 'vertex' }, geometry: { type: 'Point', coordinates: pt } })
  }
  if (drawMode.value === 'rect' && rectStart.value && cursorLngLat.value) {
    const [x1, y1] = rectStart.value
    const [x2, y2] = cursorLngLat.value
    const w = Math.min(x1, x2), e = Math.max(x1, x2), s = Math.min(y1, y2), n = Math.max(y1, y2)
    features.push({ type: 'Feature', properties: { kind: 'preview', tooLarge: drawTooLarge }, geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } })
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
  map.getSource('gfw-events')?.setData({ type: 'FeatureCollection', features: [] })
  sarVessels.value = null
  impactData.value = null
  epochCompare.value = null
  if (!map) return
  if (map.getLayer('sar-img-layer')) map.removeLayer('sar-img-layer')
  if (map.getSource('sar-img')) map.removeSource('sar-img')
  if (map.getLayer('mask-overlay-layer')) map.removeLayer('mask-overlay-layer')
  if (map.getSource('mask-overlay')) map.removeSource('mask-overlay')
  for (const id of ['draw-aoi', 'slicks', 'viewport-slicks', 'drift', 'drift-pts', 'drift-plume-hull', 'drift-cloud', 'anim-slick', 'origin-zone', 'vessels', 'vessel-trails', 'gfw-events', 'highlight-ship', 'highlight-link', 'sar-vessels', 'impact-zones']) {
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

  // Move zoom controls cleanly to bottom-right ABOVE the bottom HUD bar so they NEVER overlap the panel reopen button!
  map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'bottom-right')

  map.on('load', () => {
    registerMapIcons(map)

    // Saved live detections — glowing cyan oil-droplet icons (no plain dots)
    map.addSource('saved-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'saved-slicks-dot', type: 'symbol', source: 'saved-slicks', layout: { 'icon-image': 'oil-drop-saved', 'icon-size': 0.56, 'icon-allow-overlap': true } })

    // Live SkyTruth Cerulean GLOBAL Sentinel-1 oil spills — golden oil-droplet icons
    map.addSource('cerulean-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'cerulean-dot', type: 'symbol', source: 'cerulean-slicks', layout: { 'icon-image': 'oil-drop', 'icon-size': 0.42, 'icon-allow-overlap': true } })

    // Viewport scan slicks (any region, any date range)
    map.addSource('viewport-slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'vp-slicks-fill', type: 'fill', source: 'viewport-slicks', paint: { 'fill-color': '#facc15', 'fill-opacity': 0.45 } })
    map.addLayer({ id: 'vp-slicks-line', type: 'line', source: 'viewport-slicks', paint: { 'line-color': '#fef08a', 'line-width': 1.8 } })

    // Marked region detected slick polygons
    map.addSource('slicks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'slicks-fill', type: 'fill', source: 'slicks', paint: { 'fill-color': ['match', ['get', 'confidence_label'], 'high', '#facc15', '#f59e0b'], 'fill-opacity': 0.52 } })
    map.addLayer({ id: 'slicks-line', type: 'line', source: 'slicks', paint: { 'line-color': '#ef4444', 'line-width': 2 } })

    // Drift origin zone & forward/backward lines + spread envelope
    map.addSource('origin-zone', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'origin-zone-fill', type: 'fill', source: 'origin-zone', paint: { 'fill-color': '#38bdf8', 'fill-opacity': 0.2 } })
    map.addLayer({ id: 'origin-zone-line', type: 'line', source: 'origin-zone', paint: { 'line-color': '#38bdf8', 'line-width': 1.6, 'line-dasharray': [2, 2] } })

    map.addSource('drift', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-spread', type: 'fill', source: 'drift',
      filter: ['==', ['geometry-type'], 'Polygon'],
      paint: { 'fill-color': ['match', ['get', 'kind'], 'spread_forward', '#fb7185', '#38bdf8'], 'fill-opacity': 0.14 },
    })
    map.addLayer({
      id: 'drift-particles-lines', type: 'line', source: 'drift',
      filter: ['any', ['==', ['get', 'kind'], 'particle_forward'], ['==', ['get', 'kind'], 'particle_backward']],
      paint: {
        'line-color': [
          'interpolate', ['linear'], ['coalesce', ['get', 'wind_drift_factor'], 0.03],
          0.015, '#1d4ed8',
          0.025, '#06b6d4',
          0.035, '#22c55e',
          0.045, '#f59e0b',
          0.055, '#ef4444',
        ],
        'line-width': 1.25,
        'line-opacity': 0.58,
      },
    })
    map.addLayer({
      id: 'drift-lines', type: 'line', source: 'drift',
      filter: ['any', ['==', ['get', 'kind'], 'forward'], ['==', ['get', 'kind'], 'backward']],
      paint: {
        'line-color': ['match', ['get', 'kind'], 'forward', '#fb7185', '#38bdf8'],
        'line-width': ['match', ['get', 'scenario'], 'nominal', 3.4, 1.4],
        'line-opacity': ['match', ['get', 'scenario'], 'nominal', 0.98, 0.45],
      },
    })

    // Live spreading oil-plume polygon + particle cloud for smooth Forward/Backward animation
    map.addSource('drift-plume-hull', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-plume-fill', type: 'fill', source: 'drift-plume-hull',
      paint: { 'fill-color': '#facc15', 'fill-opacity': 0.28 },
    })
    map.addLayer({
      id: 'drift-plume-line', type: 'line', source: 'drift-plume-hull',
      paint: { 'line-color': '#fef08a', 'line-width': 1.8, 'line-dasharray': [2, 2] },
    })

    map.addSource('drift-cloud', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-cloud-pts', type: 'circle', source: 'drift-cloud',
      paint: {
        'circle-radius': 3.6,
        'circle-color': [
          'interpolate', ['linear'], ['coalesce', ['get', 'wdf'], 0.03],
          0.015, '#1d4ed8',
          0.025, '#06b6d4',
          0.035, '#22c55e',
          0.045, '#f59e0b',
          0.055, '#ef4444',
        ],
        'circle-opacity': 0.92,
        'circle-stroke-color': '#0b1620',
        'circle-stroke-width': 0.6,
      },
    })

    // Drift milestone icons: origin crosshair pin + forecast pennant flag
    map.addSource('drift-pts', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'drift-pts-layer', type: 'symbol', source: 'drift-pts',
      layout: { 'icon-image': ['match', ['get', 'kind'], 'origin', 'origin-pin', 'forecast-flag'], 'icon-size': 0.52, 'icon-allow-overlap': true },
    })

    // Animated moving oil-droplet marker along forward/backward path
    map.addSource('anim-slick', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'anim-slick-ring', type: 'symbol', source: 'anim-slick', layout: { 'icon-image': 'anim-droplet', 'icon-size': 0.62, 'icon-allow-overlap': true } })

    // Live ship movement trails & ship hull icons
    map.addSource('vessel-trails', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'vessel-trails-line', type: 'line', source: 'vessel-trails', paint: { 'line-color': '#22d3ee', 'line-width': 2, 'line-opacity': 0.75 } })

    map.addSource('vessels', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'vessels-icons', type: 'symbol', source: 'vessels',
      layout: {
        'icon-image': 'ship-hull',
        'icon-size': 0.6,
        'icon-allow-overlap': true,
        'icon-rotation-alignment': 'map',
        'icon-rotate': ['coalesce', ['get', 'heading'], ['get', 'cog'], 0],
      },
    })

    // GFW historical vessel events — violet ship icons
    map.addSource('gfw-events', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'gfw-dots', type: 'symbol', source: 'gfw-events', layout: { 'icon-image': 'ship-gfw', 'icon-size': 0.5, 'icon-allow-overlap': true } })

    // Highlighted suspect ship crosshair vessel icon + link line
    map.addSource('highlight-link', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'highlight-link-line', type: 'line', source: 'highlight-link', paint: { 'line-color': '#ef4444', 'line-width': 2.4, 'line-dasharray': [4, 3] } })
    map.addSource('highlight-ship', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({ id: 'highlight-ship-ring', type: 'symbol', source: 'highlight-ship', layout: { 'icon-image': 'ship-suspect', 'icon-size': 0.72, 'icon-allow-overlap': true } })

    // SAR CFAR bright vessel targets (emerald matched ship icon vs crimson dark-vessel icon)
    map.addSource('sar-vessels', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'sar-vessels-dot', type: 'symbol', source: 'sar-vessels',
      layout: { 'icon-image': ['match', ['get', 'status'], 'unmatched_dark_candidate', 'ship-dark', 'ship-matched'], 'icon-size': 0.56, 'icon-allow-overlap': true },
    })

    // Environmental Impact sensitive coastal & protected zones — shield / warning icons
    map.addSource('impact-zones', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'impact-zones-dot', type: 'symbol', source: 'impact-zones',
      layout: { 'icon-image': ['match', ['get', 'risk_level'], 'critical', 'impact-shield-risk', 'high', 'impact-shield-risk', 'impact-shield'], 'icon-size': 0.48, 'icon-allow-overlap': true },
    })

    // Native Draw AOI layer — turns RED immediately when drawn region is too large for Sentinel-1!
    map.addSource('draw-aoi', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    map.addLayer({
      id: 'draw-fill', type: 'fill', source: 'draw-aoi',
      filter: ['==', ['geometry-type'], 'Polygon'],
      paint: {
        'fill-color': ['case', ['==', ['get', 'tooLarge'], true], '#ef4444', ['==', ['get', 'verdict'], 'clear'], '#10b981', ['==', ['get', 'verdict'], 'spill'], '#facc15', '#2dd4bf'],
        'fill-opacity': ['case', ['==', ['get', 'tooLarge'], true], 0.24, 0.16],
      },
    })
    map.addLayer({
      id: 'draw-line', type: 'line', source: 'draw-aoi',
      filter: ['any', ['==', ['geometry-type'], 'Polygon'], ['==', ['geometry-type'], 'LineString']],
      paint: {
        'line-color': ['case', ['==', ['get', 'tooLarge'], true], '#ef4444', ['==', ['get', 'verdict'], 'clear'], '#10b981', ['==', ['get', 'verdict'], 'spill'], '#facc15', '#2dd4bf'],
        'line-width': ['case', ['==', ['get', 'tooLarge'], true], 3.2, 2.5],
      },
    })
    map.addLayer({ id: 'draw-pts', type: 'symbol', source: 'draw-aoi', filter: ['==', ['get', 'kind'], 'vertex'], layout: { 'icon-image': 'vertex-pin', 'icon-size': 0.55, 'icon-allow-overlap': true } })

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
  // 1. Animate oil slick marker + ENTIRE 80-particle spreading oil cloud + growing plume hull!
  if (driftSim.value) {
    const list = h >= 0 ? (driftSim.value.forward_scenarios?.[0]?.track || []) : (driftSim.value.backward_scenarios?.[0]?.track || [])
    const pt = list.find((p) => p.hour_offset === h) || list[list.length - 1]
    if (map.getSource('anim-slick')) {
      map.getSource('anim-slick').setData(
        pt ? { type: 'FeatureCollection', features: [{ type: 'Feature', properties: { hour: h }, geometry: { type: 'Point', coordinates: [pt.lon, pt.lat] } }] }
           : { type: 'FeatureCollection', features: [] },
      )
    }
    const cloudPts = driftSim.value.hourly_particles?.[String(h)]
    if (map.getSource('drift-cloud')) {
      map.getSource('drift-cloud').setData({
        type: 'FeatureCollection',
        features: (cloudPts || []).map((c) => ({
          type: 'Feature',
          properties: { wdf: c[2] ?? 0.03 },
          geometry: { type: 'Point', coordinates: [c[0], c[1]] },
        })),
      })
    }
    const hullRing = driftSim.value.plume_hulls?.[String(h)]
    if (map.getSource('drift-plume-hull')) {
      map.getSource('drift-plume-hull').setData(
        hullRing
          ? { type: 'FeatureCollection', features: [{ type: 'Feature', properties: { hour: h }, geometry: { type: 'Polygon', coordinates: [hullRing] } }] }
          : { type: 'FeatureCollection', features: [] },
      )
    }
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
  // Re-color drawn AOI box to match AI verdict (gold = spill confirmed, emerald = no spill detected)
  updateDrawPreview()
  // Add Manila-Bay UNOSAT-style on-map callout label showing area (km² + ha) & UTC date
  if (det?.spill_detected && det?.centroid?.lat != null && det?.centroid?.lon != null) {
    const areaKm = det.area_km2 != null ? `${det.area_km2.toFixed(2)} km²` : `${det.slick_count} slick(s)`
    const areaHa = det.area_km2 != null ? ` (~${Math.round(det.area_km2 * 100).toLocaleString()} ha)` : ''
    const dtTxt = selectedScene.value?.datetime ? selectedScene.value.datetime.slice(0, 16).replace('T', ' ') + ' UTC' : ''
    new maplibregl.Popup({ offset: 12, closeButton: true, closeOnClick: false })
      .setLngLat([Number(det.centroid.lon), Number(det.centroid.lat)])
      .setHTML(`<b style="color:#facc15">Possible Oil Spill</b><br/><b>${areaKm}</b>${areaHa}${dtTxt ? `<br/><small>${dtTxt}</small>` : ''}<br/><small>Conf: ${(det.mean_positive_probability * 100).toFixed(0)}% · Uncertainty: ${det.uncertainty_pct ?? 0}%</small>`)
      .addTo(map)
  } else if (det && !det.spill_detected && bbox?.length === 4) {
    const cLon = (bbox[0] + bbox[2]) / 2
    const cLat = (bbox[1] + bbox[3]) / 2
    new maplibregl.Popup({ offset: 10, closeButton: true, closeOnClick: false })
      .setLngLat([cLon, cLat])
      .setHTML(`<b style="color:#6ee7b7">No Oil Spill Detected</b><br/><small>U-Net found no oil-spill pattern here.<br/>The marker may be a calm-water look-alike or fainter than threshold ${threshold.value}.</small>`)
      .addTo(map)
  }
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
  applyDriftModeFilter()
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
    const s1 = scenes.value.filter((s) => s.collection === 'sentinel-1-grd')
    if (s1.length >= 2) {
      compareB.value = s1[0].datetime
      compareA.value = s1[1].datetime
    }
  } catch (e) { pushError(e) } finally { busy.value.search = false }
}

async function runMultiEpochCompare() {
  if (!selectedBbox.value || !compareA.value || !compareB.value) return
  busy.value.compare = true
  try {
    const res = await realtimeApi.compareSatellite({
      bbox: selectedBbox.value,
      datetime_a: compareA.value,
      datetime_b: compareB.value,
      threshold: threshold.value,
    })
    epochCompare.value = res
  } catch (e) { pushError(e) } finally { busy.value.compare = false }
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
    if (res.available === false || !res.detection) {
      detection.value = null
      showNotice('No Satellite Image', res.notice || 'No Sentinel-1 radar image was available for this region and date range.', 'info')
      return
    }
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
    if (res.available === false || !res.detection) {
      detection.value = null
      showNotice('No Satellite Image', res.notice || 'No Sentinel-1 radar image was available for this region and date range.', 'info')
      return
    }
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

async function fetchEnvironment(quiet = false) {
  busy.value.env = true
  try {
    const res = await realtimeApi.environment({ lat: targetCoords.value.lat, lon: targetCoords.value.lon, target_date: selectedScene.value?.datetime || endDate.value, include_cmems: useCmems.value })
    if (res.available === false) {
      if (!quiet) showNotice('Weather & Ocean Notice', res.notice || 'Conditions are unavailable at this location right now.', 'info')
      return
    }
    envData.value = res
    if (res.notice) pushNestedErrors([res.notice])
  } catch (e) { pushError(e, !quiet) } finally { busy.value.env = false }
}

async function runDrift(quiet = false) {
  busy.value.drift = true
  try {
    const res = await realtimeApi.drift({ lat: targetCoords.value.lat, lon: targetCoords.value.lon, origin_time: selectedScene.value?.datetime || new Date().toISOString(), forward_hours: forwardHours.value, backward_hours: backwardHours.value, use_cmems: useCmems.value })
    if (res.available === false || !res.simulation) {
      driftSim.value = null
      const msg = res.notice || 'No ocean current data is available at this location. Choose a point over open ocean.'
      if (!quiet) showNotice('No Ocean Data at This Location', msg, 'info')
      else apiErrors.value.unshift({ error: msg })
      return
    }
    driftSim.value = res.simulation
    if (res.info_notes?.length) pushNestedErrors(res.info_notes)
    updateDriftOnMap(res.simulation)
    // Start smoothly at observation time 0h ready for Forward/Backward playback
    animHour.value = 0
  } catch (e) { pushError(e, !quiet) } finally { busy.value.drift = false }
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

async function runAttribution(quiet = false) {
  busy.value.attr = true
  try {
    const res = await realtimeApi.attribution({ spill_lat: targetCoords.value.lat, spill_lon: targetCoords.value.lon, origin_time: selectedScene.value?.datetime || endDate.value, bbox: selectedBbox.value, start_date: startDate.value, end_date: endDate.value })
    if (res.available === false || !res.attribution) {
      if (!quiet) showNotice('No Vessel Data Found', res.notice || 'No vessels were reported near this region and date window.', 'info')
      return
    }
    // Defensive frontend radius guard: never display out-of-region vessels even if an old backend process is running
    const localCands = (res.attribution.candidates || []).filter((c) => Number(c.distance_km ?? 99999) <= 200 && !(c.event_type === 'port_visit' && Number(c.duration_hours || 0) > 720))
    localCands.forEach((c, idx) => { c.rank = idx + 1 })
    attribution.value = {
      ...res.attribution,
      model: formatModelName(res.attribution.model),
      candidate_count: localCands.length,
      candidates: localCands,
    }
    if (!localCands.length) {
      if (!quiet) showNotice('No Nearby Vessels', 'No vessels were found within 200 km of the detected spill during this time window.', 'info')
      return
    }
    highlightCandidate(localCands[0])
  } catch (e) { pushError(e, !quiet) } finally { busy.value.attr = false }
}

async function analyzeSelectedRegion() {
  busy.value.full = true
  // Clear previous drift / vessel / impact outputs so stale tracks never linger when a new check finds NO spill
  driftSim.value = null
  attribution.value = null
  impactData.value = null
  sarVessels.value = null
  highlightedShipKey.value = null
  for (const id of ['drift', 'drift-pts', 'drift-plume-hull', 'drift-cloud', 'anim-slick', 'origin-zone', 'highlight-ship', 'highlight-link', 'sar-vessels', 'impact-zones']) {
    map?.getSource(id)?.setData({ type: 'FeatureCollection', features: [] })
  }

  pipelineSteps.value = [
    { id: 'sat', label: 'U-Net', state: 'wait' },
    { id: 'env', label: 'Env', state: 'wait' },
    { id: 'drift', label: 'Drift', state: 'wait' },
    { id: 'ais', label: 'AIS', state: 'wait' },
    { id: 'attr', label: 'Rank', state: 'wait' },
    { id: 'sarv', label: 'CFAR', state: 'wait' },
    { id: 'imp', label: 'Impact', state: 'wait' },
  ]
  const setStep = (id, state, msg = '') => { const s = pipelineSteps.value.find((x) => x.id === id); if (s) { s.state = state; s.msg = msg } }
  const run = async (id, fn) => { setStep(id, 'run'); try { await fn(); setStep(id, 'ok') } catch (e) { setStep(id, 'err', e?.message || 'failed') } }

  await run('sat', () => runLiveDetect())

  // Scientific workflow gate: ONLY run drift forecast, vessel ranking & coastal impact if a spill IS actually detected!
  if (!detection.value?.spill_detected) {
    for (const skipId of ['env', 'drift', 'ais', 'attr', 'sarv', 'imp']) {
      setStep(skipId, 'skip', 'Skipped — no oil spill detected')
    }
    busy.value.full = false
    if (detection.value) {
      showNotice(
        'No Oil Spill Detected',
        `U-Net scanned this Sentinel-1 radar image and found no oil-spill pattern at threshold ${threshold.value}. Drift simulation and vessel attribution were skipped because there is no confirmed spill to trace. You can lower the Threshold (e.g. 0.40) and re-run if you want to check fainter radar signatures.`,
        'ok',
      )
    }
    return
  }

  await Promise.all([
    run('env', () => fetchEnvironment(true)),
    run('drift', () => runDrift(true)),
    run('ais', () => fetchLiveVessels()),
    run('attr', () => runAttribution(true)),
    run('sarv', () => runSarVesselCheck(true)),
  ])
  await run('imp', () => runImpactAssessment())
  busy.value.full = false
}

function setSlickReview(slickId, status) {
  const feats = detection.value?.geojson?.features || []
  const hit = feats.find((f) => f.properties?.slick_id === slickId)
  if (hit) hit.properties.review_status = status
}

async function runSarVesselCheck(quiet = false) {
  if (!selectedBbox.value) return
  busy.value.sarVessels = true
  try {
    const res = await realtimeApi.sarVessels({
      bbox: selectedBbox.value,
      acquired_datetime: selectedScene.value?.datetime || null,
      start_date: startDate.value,
      end_date: endDate.value,
    })
    if (res.available === false) {
      sarVessels.value = null
      const msg = res.notice || 'No satellite radar pass was found over this region and date range.'
      if (!quiet) showNotice('No Satellite Coverage', msg, 'info')
      else apiErrors.value.unshift({ error: msg })
      return
    }
    sarVessels.value = res.sar_vessels
    map?.getSource('sar-vessels')?.setData(res.sar_vessels?.geojson || { type: 'FeatureCollection', features: [] })
  } catch (e) { pushError(e, !quiet) } finally { busy.value.sarVessels = false }
}

async function runImpactAssessment() {
  if (!targetCoords.value) return
  busy.value.impact = true
  try {
    const nomTrack = driftSim.value?.forward_scenarios?.[0]?.track || null
    const res = await realtimeApi.impact({
      lat: targetCoords.value.lat,
      lon: targetCoords.value.lon,
      drift_horizons: driftSim.value?.horizons || null,
      drift_track: nomTrack,
      spill_area_km2: detection.value?.area_km2 || null,
    })
    impactData.value = res.impact
    map?.getSource('impact-zones')?.setData(res.impact?.geojson || { type: 'FeatureCollection', features: [] })
  } catch (e) { pushError(e) } finally { busy.value.impact = false }
}

async function saveCaseAndPdf() {
  busy.value.save = true
  try {
    const label = selectedBbox.value ? `${selectedBbox.value[1].toFixed(2)}N_${selectedBbox.value[0].toFixed(2)}E` : (uploadFile.value?.name || 'Live')
    savedCase.value = await realtimeApi.saveLiveCase({
      title: `Live ${label}`, bbox: selectedBbox.value, acquired_datetime: selectedScene.value?.datetime || null,
      detection: detection.value, optical_comparison: opticalComparison.value,
      environment: envData.value, drift: driftSim.value, attribution: attribution.value,
      sar_vessels: sarVessels.value, impact: impactData.value,
      epoch_comparison: epochCompare.value,
      verification_status: verificationStatus.value,
      officer_comments: officerComments.value,
    })
    showSaveModal.value = false
    loadGlobalFeeds()
  } catch (e) { pushError(e) } finally { busy.value.save = false }
}

function flyTo(lon, lat) {
  if (map && lon != null && lat != null) map.flyTo({ center: [Number(lon), Number(lat)], zoom: Math.max(map.getZoom(), 9) })
}
function onKey(e) { if (e.key === 'Escape' && drawMode.value !== 'pan') setDrawMode('pan') }

onMounted(() => { loadHealth(); initMap(); window.addEventListener('keydown', onKey) })
onUnmounted(() => {
  stopDrag(); stopPlay(); window.removeEventListener('keydown', onKey); closeWs()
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
.stp.skip { background: #1b2836; color: #64748b; }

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

/* PDF 13-step guided workflow stepper */
.wf-stepper { display: flex; gap: 4px; overflow-x: auto; padding: 2px 2px 4px; flex-shrink: 0; scrollbar-width: thin; }
.wf-chip { display: inline-flex; align-items: center; gap: 5px; flex: none; padding: 4px 8px; border-radius: 999px; background: #0a1624; border: 1px solid var(--rim); color: #94a3b8; font-size: 0.65rem; font-weight: 600; cursor: pointer; transition: all 0.15s ease; }
.wf-chip:hover { border-color: var(--sea); color: #f8fafc; }
.wf-chip.active { border-color: var(--cyan); background: rgba(6, 182, 212, 0.16); color: #67e8f9; }
.wf-chip.done { border-color: rgba(16, 185, 129, 0.45); background: rgba(16, 185, 129, 0.14); color: #6ee7b7; }
.wf-num { font-family: var(--font-mono); font-size: 0.6rem; opacity: 0.9; }
.wf-lbl { white-space: nowrap; }

.diff-legend { display: flex; gap: 10px; font-size: 0.63rem; color: #cbd5e1; }
.diff-legend span { display: inline-flex; align-items: center; gap: 4px; }
.diff-legend i { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }

.ev-timeline { display: flex; flex-direction: column; gap: 6px; position: relative; padding-left: 2px; }
.ev-step { display: flex; gap: 8px; align-items: flex-start; font-size: 0.67rem; background: #071220; border: 1px solid var(--rim); border-radius: 6px; padding: 5px 7px; }
.ev-ico { flex: none; margin-top: 2px; }
.ev-step b { display: block; color: #f1f5f9; }
.ev-step small { display: block; color: #94a3b8; font-size: 0.61rem; }

/* Clean neutral maritime control-room overrides + fixed 2x2 lat/lon + draggable preview */
.live-root { font-family: var(--font-sans); color: var(--text); }
.metrics b, .score, .pb-label, .cursor-ll, .ll-grid-2x2 input, .qp-grid input, .hz-row span, .origin-pill { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.topbar { background: #10151c !important; border-color: var(--rim) !important; }
.stage { border-color: var(--rim) !important; box-shadow: none !important; }
.left-rail { background: rgba(16, 21, 28, 0.96) !important; border-color: var(--rim-strong) !important; width: 336px !important; backdrop-filter: blur(8px); }
.rail-tabs { background: #0c1015 !important; border-bottom-color: var(--rim) !important; }
.rtab.active { color: #93c5fd !important; box-shadow: inset 0 -2px 0 #3b82f6 !important; background: #161e29 !important; }
.card { background: #151b23 !important; border-color: var(--rim) !important; }
.pill-btn.accent, .btn-full.accent { background: #2563eb !important; border: 1px solid #1d4ed8 !important; color: #ffffff !important; font-weight: 600 !important; box-shadow: none !important; display: inline-flex; align-items: center; justify-content: center; gap: 7px; }
.pill-btn.accent:hover:not(:disabled), .btn-full.accent:hover:not(:disabled) { background: #1d4ed8 !important; }
.btn-pri { background: #1d4ed8 !important; }
.mini-link { color: #93c5fd !important; text-decoration: none !important; padding: 2px 6px; border-radius: 4px; }
.mini-link.rng-on { background: #1d4ed8; color: #fff !important; font-weight: 700; }

.ll-grid-2x2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.ll-grid-2x2 label, .qp-grid label { font-size: 0.63rem; color: #8b949e; gap: 3px; }
.ll-grid-2x2 input, .qp-grid input { width: 100%; min-width: 0; padding: 6px 8px; font-size: 0.76rem; background: #0d1117; border: 1px solid #344254; color: #e6edf3; border-radius: 5px; }
.quick-pin-box { background: #0f141b; border: 1px solid #26303d; border-radius: 6px; padding: 7px; display: flex; flex-direction: column; gap: 5px; }
.qp-head { font-size: 0.62rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: #8b949e; }
.qp-grid { display: grid; grid-template-columns: 1fr 1fr 0.85fr; gap: 5px; }

.map-loading-pill { position: absolute; top: 56px; right: 12px; z-index: 26; display: inline-flex; align-items: center; gap: 8px; background: rgba(16, 21, 28, 0.94); border: 1px solid #344254; border-radius: 7px; padding: 6px 12px; font-size: 0.74rem; font-weight: 600; color: #e6edf3; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.45); }

.drag-preview { position: fixed; z-index: 75; width: 320px; background: #151b23; border: 1px solid #344254; border-radius: 9px; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55); overflow: hidden; }
.dp-bar { display: flex; align-items: center; justify-content: space-between; padding: 7px 10px; background: #0c1015; border-bottom: 1px solid #26303d; font-size: 0.73rem; font-weight: 600; color: #c9d1d9; cursor: grab; user-select: none; touch-action: none; }
.dp-bar:active { cursor: grabbing; }
.dp-bar button { background: none; border: none; color: #8b949e; font-size: 1.1rem; cursor: pointer; line-height: 1; }
.dp-body { padding: 8px; display: flex; flex-direction: column; gap: 6px; }
.dp-cap { display: block; font-size: 0.61rem; color: #8b949e; margin-bottom: 3px; }
.dp-meta { display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 0.68rem; color: #c9d1d9; background: #0d1117; padding: 5px 8px; border-radius: 5px; }

/* Original Enhanced typography, gradients & new PDF workflow components */
.live-root { font-family: var(--font-sans); }
.metrics b, .score, .pb-label, .cursor-ll, .ll-grid input, .hz-row span, .origin-pill { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.pill-btn.accent, .btn-full.accent { background: var(--grad-brand); border-color: transparent; color: #031520; font-weight: 700; box-shadow: 0 4px 14px rgba(6, 182, 212, 0.25); }
.topbar { background: linear-gradient(90deg, #071220 0%, #0b1929 100%); border-color: var(--rim); }
.stage { border-color: var(--rim); box-shadow: 0 18px 48px rgba(0, 0, 0, 0.4); }
.left-rail { background: rgba(7, 17, 30, 0.94); border-color: var(--rim-strong); backdrop-filter: blur(14px); }

.conf-bar-wrap { display: flex; flex-direction: column; gap: 3px; }
.conf-bar-labels { display: flex; justify-content: space-between; font-size: 0.63rem; color: #94a3b8; font-family: var(--font-mono); }
.conf-bar { height: 6px; border-radius: 99px; background: rgba(245, 158, 11, 0.35); overflow: hidden; }
.conf-bar i { display: block; height: 100%; background: linear-gradient(90deg, #2dd4bf, #22d3ee); border-radius: 99px; }

.mini-head { font-size: 0.65rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: #64748b; margin-top: 2px; }
.slick-review-list { display: flex; flex-direction: column; gap: 4px; }
.slick-rev-row { display: flex; justify-content: space-between; align-items: center; gap: 6px; background: #071220; border: 1px solid var(--rim); border-radius: 6px; padding: 5px 7px; font-size: 0.67rem; }
.slick-rev-row small { display: block; color: #94a3b8; font-size: 0.61rem; }
.rev-btns { display: flex; gap: 3px; flex-shrink: 0; }
.rv-btn { width: 22px; height: 22px; border-radius: 5px; border: 1px solid var(--rim-strong); background: #0d1f33; color: #cbd5e1; cursor: pointer; font-size: 0.72rem; line-height: 1; padding: 0; }
.rv-btn.ok { background: rgba(16, 185, 129, 0.25); border-color: #10b981; color: #6ee7b7; }
.rv-btn.warn { background: rgba(245, 158, 11, 0.25); border-color: #f59e0b; color: #fcd34d; }
.rv-btn.bad { background: rgba(244, 63, 94, 0.25); border-color: #f43f5e; color: #fda4af; }

.scen-mini { display: flex; flex-direction: column; gap: 3px; margin-top: 4px; }
.caveat-note { margin: 2px 0 0; font-size: 0.63rem; line-height: 1.4; color: #94a3b8; background: rgba(15, 32, 53, 0.6); border-left: 2px solid #f59e0b; padding: 4px 7px; border-radius: 4px; }

.cand-detail { margin-top: 6px; padding-top: 6px; border-top: 1px solid rgba(255, 255, 255, 0.1); }
.cand-parts { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; font-family: var(--font-mono); font-size: 0.61rem; color: #7dd3fc; text-align: center; }
.cand-parts span { background: rgba(7, 17, 30, 0.75); border-radius: 4px; padding: 2px; }
.cand-reasons { margin: 5px 0 0; padding-left: 14px; font-size: 0.64rem; color: #cbd5e1; line-height: 1.4; }

.modal-veil { position: fixed; inset: 0; z-index: 90; background: rgba(2, 8, 18, 0.72); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; padding: 16px; }
.modal-card { width: min(460px, 100%); background: linear-gradient(180deg, #0d1f35 0%, #071220 100%); border: 1px solid var(--rim-strong); border-radius: 16px; padding: 22px; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.6); }
.modal-head { display: flex; align-items: center; justify-content: space-between; }
.modal-head h2 { margin: 0; font-size: 1.05rem; font-weight: 700; color: #f8fafc; }
.modal-x { background: transparent; border: none; color: #94a3b8; font-size: 1.4rem; cursor: pointer; line-height: 1; }
.modal-sub { margin: 0; font-size: 0.78rem; color: #94a3b8; line-height: 1.5; }
.modal-card textarea { background: #040b14; border: 1px solid var(--rim-strong); border-radius: 8px; color: #f1f5f9; padding: 9px 11px; font-size: 0.8rem; resize: vertical; }

@media (max-width: 760px) {
  .live-root { height: calc(100vh - 82px); min-height: 540px; }
  .left-rail { width: calc(100% - 24px); max-height: 48%; bottom: auto; }
  .hud-group.legend { display: none; }
}

/* ── Dark Ocean Theme (Restored) + All Layout & Dialog Fixes Preserved ───── */
.live-root { font-family: var(--font-sans); color: #e5eef5; }
.topbar { background: #0b1620 !important; border: 1px solid #1d3244 !important; }
.brand-grp h1 { color: #f8fafc !important; font-size: 1rem; font-weight: 700; }
.chip-pill, .pill-btn { background: #102130 !important; color: #dceaf5 !important; border: 1px solid #264359 !important; border-radius: 999px !important; }
.chip-pill:hover, .pill-btn:hover:not(:disabled) { background: #183044 !important; }
.pill-btn.accent, .btn-full.accent { background: #0d9488 !important; border: 1px solid #0d9488 !important; color: #ffffff !important; font-weight: 600 !important; }
.pill-btn.accent:hover:not(:disabled), .btn-full.accent:hover:not(:disabled) { background: #0f766e !important; }
.btn-pri { background: #1d4ed8 !important; color: #ffffff !important; }
.btn-sec { background: #1c3549 !important; color: #e2ecf4 !important; border: 1px solid #294a63 !important; }
.btn-err { background: #b91c1c !important; color: #ffffff !important; }
.api-popover { background: #0c1925 !important; border: 1px solid #274258 !important; color: #e5eef5 !important; box-shadow: 0 12px 28px rgba(0, 0, 0, 0.55) !important; }
.api-row small { color: #8ea6ba !important; }
.pop-refresh { background: #173044 !important; color: #cfe2f2 !important; border: none !important; }

.stage { border: 1px solid #1d3244 !important; }
.draw-bar { background: rgba(11, 22, 32, 0.94) !important; border: 1px solid #254057 !important; }
.tool-btn { color: #cbd5e1 !important; }
.tool-btn.active { background: #144359 !important; color: #68e3d2 !important; }
.tool-btn.danger { color: #fca5a5 !important; }
.draw-hint { background: rgba(11, 22, 32, 0.94) !important; border-color: #68e3d2 !important; color: #e6fffb !important; }

.hud-group { background: rgba(10, 21, 31, 0.92) !important; border: 1px solid #243e54 !important; color: #d5e5f2 !important; }
.hud-chk { color: #dbeafe !important; }
.bm-chip { color: #9ab3c7 !important; }
.bm-chip.active { background: #144359 !important; color: #68e3d2 !important; }
.cursor-ll, .pb-label { color: #68e3d2 !important; border-right-color: #254057 !important; }
.pb-btn { background: #152b3d !important; border-color: #294a63 !important; color: #e2ecf4 !important; }
.pb-btn.play { background: #0d9488 !important; border-color: #0d9488 !important; color: #ffffff !important; }
.gibs-date { background: #08121a !important; color: #e2ecf4 !important; border-color: #264359 !important; }

/* Keep MapLibre zoom controls cleanly ABOVE the bottom HUD bar (zero overlap!) */
:deep(.maplibregl-ctrl-bottom-right) { bottom: 54px !important; right: 12px !important; }
:deep(.maplibregl-ctrl-group) { border-radius: 8px !important; border: 1px solid #274258 !important; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.45) !important; overflow: hidden; }

.rail-reopen { background: #0b1620 !important; border: 1px solid #274258 !important; color: #68e3d2 !important; width: 34px !important; height: 34px !important; font-weight: 700; }
.left-rail { background: rgba(9, 19, 28, 0.95) !important; border: 1px solid #233b50 !important; width: 340px !important; color: #e5eef5 !important; }
.rail-tabs { background: #0a1621 !important; border-bottom: 1px solid #1e3346 !important; }
.rtab { color: #8ea6ba !important; }
.rtab.active { color: #68e3d2 !important; box-shadow: inset 0 -2px 0 #68e3d2 !important; background: #102535 !important; }
.rtab-close { color: #8ea6ba !important; }

.notice-banner { padding: 6px 8px; display: flex; flex-direction: column; gap: 4px; background: #2d2210; border-bottom: 1px solid #854d0e; }
.nb-item { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; font-size: 0.72rem; color: #fde68a; line-height: 1.4; }
.nb-item button { background: none; border: none; color: #fde68a; cursor: pointer; font-weight: 700; }
.ok-box { background: #063d34 !important; border-bottom: 1px solid #10b981 !important; color: #d1fae5 !important; }
.ok-box a { color: #6ee7b7 !important; }

.card { background: #0e1e2c !important; border: 1px solid #1e3346 !important; color: #e5eef5 !important; }
.card-head { color: #e6f0f8 !important; }
.lock-card p, .slick-stat, label { color: #9ab3c7 !important; }
.aoi-ok { color: #6ee7b7 !important; }
.aoi-bad { color: #fca5a5 !important; }
.aoi-hint { color: #fcd34d !important; }
.size-warn { background: #450a0a !important; border-color: #ef4444 !important; color: #fecaca !important; }
.mini-link { color: #68e3d2 !important; }
.mini-link.rng-on { background: #0d9488 !important; color: #ffffff !important; }

.quick-pin-box { background: #0a1622 !important; border-color: #1e3346 !important; }
.qp-head, .ll-grid-2x2 label, .qp-grid label, .metrics small, .mini-head { color: #8ea6ba !important; }
.ll-grid-2x2 input, .qp-grid input, input[type="text"], input[type="date"], input[type="number"], select {
  background: #08121a !important; border: 1px solid #243c50 !important; color: #f1f5f9 !important;
}
.metrics div, .list-row, .hz-row, .slick-rev-row, .ev-step, .cand { background: #08121a !important; border: 1px solid #1a2f40 !important; color: #e5eef5 !important; }
.metrics b, .list-row b, .ev-step b, .cand-h b { color: #f8fafc !important; }
.list-row small, .cand small, .slick-rev-row small, .ev-step small { color: #8ea6ba !important; }
.list-row.sel { border-color: #68e3d2 !important; background: #102a36 !important; }
.origin-pill { background: #081f2e !important; color: #7dd3fc !important; }
.cand-active { border-color: #ef4444 !important; background: #2c1015 !important; }
.score { background: #0d9488 !important; color: #ffffff !important; }
.tag.mut { background: #1e293b !important; color: #cbd5e1 !important; }
.tag.grn { background: #064e3b !important; color: #6ee7b7 !important; }
.tag.red { background: #7f1d1d !important; color: #fecaca !important; }
.mini-act { background: #1e425e !important; color: #ffffff !important; }
.mini-act.danger { background: #7f1d1d !important; color: #fecaca !important; }
.caveat-note { background: rgba(15, 32, 53, 0.7) !important; border-left-color: #f59e0b !important; color: #cbd5e1 !important; }
.inline-chk { color: #b7cede !important; }
.drop { background: #08121a !important; border-color: #355873 !important; color: #e2ecf4 !important; }
.drop.ok { background: #06221c !important; border-color: #10b981 !important; }
.map-loading-pill { background: rgba(11, 22, 32, 0.94) !important; border-color: #274258 !important; color: #e6f0f8 !important; }
.drag-preview { background: #0c1925 !important; border-color: #274258 !important; }
.dp-bar { background: #08121a !important; border-bottom-color: #1e3346 !important; color: #e6f0f8 !important; }
.dp-meta { background: #08121a !important; color: #cbd5e1 !important; border: 1px solid #1e3346; }

.modal-veil { background: rgba(2, 8, 18, 0.72) !important; backdrop-filter: blur(5px); }
.modal-card { background: #0c1925 !important; border: 1px solid #2b4860 !important; color: #f1f5f9 !important; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.6) !important; }
.modal-head h2 { color: #f8fafc !important; }
.modal-sub { color: #cbd5e1 !important; }
.modal-card textarea, .modal-card select { background: #08121a !important; border-color: #264359 !important; color: #f1f5f9 !important; }
.notice-ico { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 8px; background: #102d3d; color: #68e3d2; }
.notice-ico.warn { background: #3b2a0c; color: #fcd34d; }
.notice-ico.ok { background: #064e3b; color: #6ee7b7; }

.cand-parts span { background: rgba(7, 17, 30, 0.85) !important; color: #7dd3fc !important; }
.cand-reasons { color: #cbd5e1 !important; }

.verdict-box { padding: 7px 9px; border-radius: 7px; display: flex; flex-direction: column; gap: 2px; font-size: 0.69rem; line-height: 1.4; }
.verdict-box.hit { background: rgba(234, 179, 8, 0.14); border: 1px solid #eab308; color: #fef08a; }
.verdict-box.clear { background: rgba(16, 185, 129, 0.12); border: 1px solid #10b981; color: #a7f3d0; }
.verdict-box span { color: #cbd5e1; font-size: 0.64rem; }

.ha-sub { display: block; font-size: 0.61rem; color: #facc15 !important; font-family: var(--font-mono); }
.drift-mode-grid { display: grid; grid-template-columns: 1fr 0.8fr 1fr; gap: 5px; }
.dm-btn { display: flex; flex-direction: column; align-items: center; padding: 6px 4px; border-radius: 6px; border: 1px solid #243c50; background: #08121a; color: #cbd5e1; cursor: pointer; font-size: 0.68rem; gap: 1px; }
.dm-btn small { font-size: 0.59rem; color: #8ea6ba; }
.dm-btn.active { border-color: #68e3d2; background: #102a36; color: #f8fafc; }
.dm-btn.active.bwd { border-color: #38bdf8; background: #082f49; color: #bae6fd; }
.dm-btn.active.fwd { border-color: #fb7185; background: #4c0519; color: #fecdd3; }
.wdf-legend { display: flex; flex-direction: column; gap: 2px; background: #08121a; padding: 6px 7px; border-radius: 6px; border: 1px solid #1a2f40; }
.wdf-bar { height: 7px; border-radius: 99px; background: linear-gradient(90deg, #1d4ed8 0%, #06b6d4 25%, #22c55e 50%, #f59e0b 75%, #ef4444 100%); }
.wdf-ticks { display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 0.58rem; color: #94a3b8; }
.wdf-legend small { font-size: 0.6rem; color: #8ea6ba; text-align: center; }

:deep(.maplibregl-popup-content) { background: #0c1925 !important; color: #f1f5f9 !important; border: 1px solid #2b4860; border-radius: 8px; padding: 9px 12px; font-size: 0.76rem; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6); }
:deep(.maplibregl-popup-tip) { border-top-color: #0c1925 !important; border-bottom-color: #0c1925 !important; }
:deep(.maplibregl-popup-close-button) { color: #94a3b8; font-size: 16px; }
</style>

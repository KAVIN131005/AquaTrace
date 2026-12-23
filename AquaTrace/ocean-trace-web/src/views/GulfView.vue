<script setup>
import ChipContext from '../ChipContext.vue'
import {sarAccept} from '../sarCheck'
import ImageMap from '../ImageMap.vue'
import {store} from '../store'
import {onMounted} from 'vue'
import ReportDownload from '../ReportDownload.vue'
import vessels from '../gulfVessels.json'
const vesselLabel = id => vessels[id] ? vessels[id]+' · '+id : id
import TrackMap from '../TrackMap.vue'
import {stages,useWorkflow} from '../workflow'
import {ref,computed,watch} from 'vue'
import {analyze} from '../analysis'
const radius=ref(15)
const API_BASE=import.meta.env.VITE_API_BASE || ''

const requested=new URLSearchParams(globalThis.location?.search).get('patch')
const gulfTiles=Array.from('ABCDEFGHIJKL')
const sampleTile=ref('C')
const patch=ref(gulfTiles.includes(requested)?requested:null), age=ref(2), c=ref(null), selected=ref(0), raw=ref(false)
const busy=ref(false), error=ref(''), step=ref(24)
const offline=globalThis.OCEAN_CASES
const {draftStatus,draftLoading,discard,reload,restoring,stage,jump,auth,accountError,saving,record,submit,openRecord,currentCase,upload,uploadError,reading,readFile,pendingFile,preview,analyzeFile,clearSelection}=useWorkflow(offline,API_BASE,patch,age,radius)
if(!draftStatus.value && !offline && !patch.value && !restoring.value && new URLSearchParams(globalThis.location?.search).get('image')==='current' && store.activeCase?.detection){
  upload.value=store.activeCase
  onMounted(()=>jump(4))
}
const coverage=[
  [7,'Source and forecast require local wind and current records.'],
  [8,'No vessel positions match this scene in the archive.'],
  [9,'Speed and course checks require consecutive AIS reports.'],
  [10,'Candidates require both a drift estimate and matching tracks.']
]
function exportMask(){
  const {geometry,date,tile}=upload.value.detection.geolocation
  const data={type:'Feature',properties:{tile,date,method:'U-Net prediction'},geometry}
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/geo+json'}))
  link.download=tile+'-prediction.geojson'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
const panel=n=>({id:'stage-'+n,tabindex:-1,'aria-label':stages[n-1],class:{focused:stage.value===n}})
const flagged=computed(()=>c.value?.candidates.filter(r=>r.flags.length)??[])
const metrics=computed(()=>{
  const det=upload.value?.detection
  if(!det)return {position:pos(d.value),area:d.value.area,score:(100*d.value.mean).toFixed(1)+'%'}
  return {area:det.area_sq_km,position:det.geolocation?.centroid?.join(', ')||'No mapped centroid',
    score:det.positive_pixels?(100*det.mean_positive_probability).toFixed(1)+'%':'No positive pixels'}
})
const asset=name=>offline?offline[name]:base+name
const base=API_BASE+'/api/cases/'
async function loadGulfImage(tile='C'){
  const filename=tile+'-raw.jpg'
  if(busy.value||reading.value||saving.value||restoring.value||draftLoading.value)return
  busy.value=true
  try{
    const res=await fetch(asset(filename))
    if(!res.ok)throw Error()
    const file=new File([await res.blob()],filename,{type:'image/jpeg'})
    await readFile({target:{files:[file]}})
    jump(2)
  }catch{uploadError.value='Could not load the Gulf image. Choose data/tiles/C.tif manually.'}
  finally{busy.value=false}
}
const active=computed(()=>c.value?.candidates[selected.value])
const d=computed(()=>c.value?.detection)
const point=computed(()=>step.value>=0?c.value.forward[step.value]:c.value.back[-step.value])
const events=computed(()=>c.value?[
  {time:c.value.source.time,label:'Assumed release'},
  ...(active.value?[{time:active.value.time,label:active.value.id+' · best scoring match'}]:[]),
  {time:c.value.time,label:'Satellite observation'},
  {time:c.value.forward[24].time,label:'End of 24 h forecast'}
].sort((a,b)=>a.time.localeCompare(b.time)):[])
const date=t=>t.slice(8,10)+' Jan '+t.slice(11,16)
const pos=p=>p.lat.toFixed(5)+'° N · '+Math.abs(p.lon).toFixed(5)+'° W'
async function load(){
  busy.value=true
  error.value=''
  try{
    if(offline){
      c.value=analyze(offline.features,offline.weather,offline.tracks,patch.value,age.value,radius.value)
    }else{
      const url=API_BASE+'/api/recalculate/'+patch.value+'/'+age.value+'?radius='+radius.value
      const response=await fetch(url,{method:'POST',cache:'no-store'})
      if(!response.ok)throw Error('Analysis failed. Check the local Python API and source data.')
      c.value=await response.json()
    }
    clearSelection()
    selected.value=0
    step.value=24
    raw.value=false

  }catch(e){c.value=null;error.value=e.message}
  finally{busy.value=false;if(error.value)jump(2);else if(stage.value>3)jump(stage.value)}
}
watch([patch,age,radius,restoring,reload],()=>{if(restoring.value)return
  if(patch.value)load()
  else{c.value=null;error.value=''}},{immediate:true})
function download(geo){
  const payload=geo?{type:'Feature',geometry:d.value.geometry,properties:{case_id:c.value.case_id,
    area_km2:d.value.area,status:'Unverified dark patch'}}:{...c.value,record:currentCase.value||null}
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}))
  a.download=c.value.case_id+(geo?'.geojson':'.json')
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
async function printCase(){
  const previous=upload.value
  upload.value=null

  raw.value=false
  const image=new Image()
  image.src=asset(patch.value+'.jpg')
  try { await image.decode() } catch {upload.value=previous;error.value='Could not prepare the radar image.';return}
  if(!offline){
    const saved=currentCase.value
    const path=saved?'/workspace/cases/'+saved.id+'/report':'/report/'+patch.value+'/'+age.value+'?radius='+radius.value
    try{
      const response=await fetch(API_BASE+'/api'+path,{credentials:'include',cache:'no-store'})
      if(!response.ok||!response.headers.get('content-type')?.includes('application/pdf'))throw Error()
      await response.blob()
    }catch{
      upload.value=previous
      error.value='Could not archive the report. Sign in again and retry.'
      jump(2)
      return
    }
  }
  window.print()
  upload.value=previous
}
</script>
<template>
<div class="gulf">
  <nav class="workflow screen" id="workflow" aria-label="Investigation workflow">
    <button v-for="(title,i) in (upload||c?stages:stages.slice(0,3))" :key="title" :aria-controls="'stage-'+(i+1)"
      :aria-current="stage===i+1?'step':undefined" @click="jump(i+1)">
      <span>{{String(i+1).padStart(2,'0')}}</span>{{i===7&&upload?.context?'Vessel tracks':title}}
    </button>
  </nav>
  <div class="heading">
    <div>
      <small>AquaTrace &nbsp; / &nbsp; {{upload?'SAR IMAGE':c?'HISTORICAL STUDY · JAN 2024':'INVESTIGATIONS'}}</small>
      <h1>{{upload?'Radar image analysis':c?'Gulf of Mexico investigation':'Investigation dashboard'}}</h1>
      <p v-if="c && !upload">Sentinel-1 radar · NOAA vessel tracks · ERA5 winds · SMOC currents · All times UTC</p>
    </div>
    <button class="primary screen" @click="jump(3)">＋ New investigation</button>
  </div>
  <div class="controls screen" v-if="draftStatus">
    <span role="status">{{draftStatus}}</span>
    <button :disabled="busy||reading||saving||draftLoading" @click="discard">Discard draft</button>
  </div>
  <p v-if="accountError && stage!==3" role="alert">{{accountError}}</p>
  <section v-bind="panel(1)" class="screen overview">
    <small>01 &nbsp; / &nbsp; MAIN DASHBOARD</small>
    <div class="stats">
      <div>Saved investigations<strong>{{auth.cases.length}}</strong></div>
      <div>Current incident<strong>{{upload?(upload.context?.simulation?'Simulation':'Image only'):currentCase?'#'+currentCase.id:c?'Gulf '+patch:'—'}}</strong></div>
      <div>Candidate tracks<strong>{{upload?upload.context?.tracks.length??'—':c?.candidates.length??'—'}}</strong></div>
      <div>Tracks with alerts<strong>{{!upload&&c?flagged.length:'—'}}</strong></div>
    </div>
    <details v-if="auth.cases.length">
      <summary>{{auth.user.role==='admin'?'All investigations':'My investigations'}} · {{auth.cases.length}}</summary>
      <button class="case-row" v-for="item in auth.cases" :key="item.id" :disabled="busy||reading||saving||draftLoading" @click="openRecord(item);jump(3)">
        #{{item.id}} · {{item.name}} · {{item.region}} · {{item.observed.replace('T',' ')}} · {{item.owner}}
      </button>
    </details>
  </section>
  <section class="screen" v-bind="panel(2)">
    <small>02 &nbsp; / &nbsp; UPLOAD SAR IMAGE</small>
    <p v-if="!pendingFile" role="status">{{reading?'Checking GeoTIFF…':offline?'Gulf JPEGs or A.tif through L.tif':'JPEG, PNG or Gulf GeoTIFF (A.tif, B.tif, C.tif) · Up to 25 MB'}}</p>
    <div v-if="pendingFile" class="sar-preview">
      <img :src="preview" alt="Selected radar image"/>
      <div><strong>{{pendingFile.name}}</strong>
        <p role="status">{{reading||busy?'Analyzing image…':'Ready for analysis'}} · {{Math.ceil(pendingFile.size/1024)}} KB</p>
      </div>
    </div>
    <div class="controls">
      <button v-if="pendingFile" class="primary" @click="analyzeFile" :disabled="reading||busy||saving||restoring">{{reading||busy?'Analyzing…':'Analyze image'}}</button>
      <button :class="{primary:!pendingFile}" @click="$refs.uploader.click()" :disabled="busy||reading||saving||restoring||draftLoading">{{pendingFile?'Change image':'Upload SAR image'}}</button>
      <button v-if="pendingFile" :disabled="busy||reading" @click="clearSelection();error=''">Remove</button>
      <input hidden ref="uploader" type="file" :accept="sarAccept" @change="readFile"/>
      <template v-if="!pendingFile">
        <label>Gulf sample · 15 Jan 2024
          <select v-model="sampleTile" :disabled="busy">
            <option v-for="id in gulfTiles" :key="id" :value="id">Tile {{id}}</option>
          </select>
        </label>
        <button :disabled="busy||reading||saving||restoring||draftLoading" @click="loadGulfImage(sampleTile)">Load sample</button>
        <a class="sample-link" :href="asset(sampleTile+'-raw.jpg')" :download="sampleTile+'-raw.jpg'">Download JPEG</a>
      </template>
    </div>
    <p v-if="uploadError||error" role="alert">{{uploadError||error}}</p>
    <button v-if="uploadError && !pendingFile" :disabled="busy||reading||saving||restoring||draftLoading" @click="loadGulfImage()">Use Gulf C image with weather and AIS</button>
  </section>
  <section v-bind="panel(3)" class="screen">
    <div class="row"><small>03 &nbsp; / &nbsp; CREATE INVESTIGATION</small>
      <span>{{currentCase?.name||'Incident details and observation time'}}</span>
      <button v-if="stage!==3" @click="jump(3)">Enter details</button>
    </div>
    <form class="fields" v-if="stage===3" @submit.prevent="submit()">
      <label>Investigation name<input required maxlength="100" placeholder="Case name" v-model="record.name"/></label>
      <label>Ocean region<input required maxlength="100" v-model="record.region"/></label>
      <label>Incident date and time (UTC)<input required type="datetime-local" v-model="record.observed"/></label>
      <label class="wide">Description<input maxlength="500" v-model="record.description" placeholder="Optional field notes"/></label>
      <p class="wide" v-if="upload?.context">This analysis is saved in Reports. Review the environmental inputs and vessel tracks in steps 06–10.</p>
      <p class="wide" v-else-if="upload">This image has no matching Gulf observations. Upload an original Gulf SAR image to save a full investigation.</p>
      <p class="wide" v-else-if="!c">Upload a Gulf SAR image in step 02 to save an investigation.</p>
      <p class="wide" v-else>Saving Gulf patch {{patch}} · 15 January 2024 · {{age}} h assumed age · {{radius}} km search radius</p>
      <button v-if="auth.user" :disabled="saving||reading||busy||!!upload||!c" class="primary">Save new investigation</button>
      <a v-else-if="!offline" href="/login">Sign in to save</a>
      <span v-else>Offline review only</span>
      <button type="button" @click="jump(2)">Go to upload ↑</button>
      <p v-if="accountError" role="alert">{{accountError}}</p>
    </form>
  </section>
  <div v-if="busy" role="status">Running Gulf analysis…</div>
  <template v-if="(c || upload) && !busy">
    <div class="columns" :class="{imageOnly:upload}">
      <section v-bind="panel(4)">
        <small>04 &nbsp; / &nbsp; AI OIL SPILL DETECTION</small>
        <template v-if="upload">
          <h2>{{upload.source_filename}}</h2>
          <p v-if="upload.detection.geolocation">Cantarell · {{upload.detection.geolocation.date}}</p>
          <img :src="upload.segmented_img_base64" alt="Uploaded tile with U-Net segmentation" class="chip"/>
          <p>U-Net · {{upload.detection.positive_pixels}} positive pixels of {{upload.detection.mask_pixels}}</p>
          <a href="/results">View image results →</a>
        </template>
        <template v-else>
          <h2>Patch {{patch}} · {{d.area}} km²</h2>
          <p>{{date(c.time)}} · {{pos(d)}}</p>
          <div class="photo">
            <img :src="asset(patch+(raw?'-raw':'')+'.jpg')" alt="Sentinel-1 VV radar tile" />
            <button class="screen" @click="raw=!raw">{{raw?'Show boundary':'View original'}}</button>
          </div>
          <p><b class="gold">Yellow</b> outlines the feature. <b class="aqua">Cyan</b> marks model overlap.</p>
          <strong>{{d.positive}} of {{d.pixels}} pixels above threshold</strong>
          <p>{{offline?'Saved U-Net++ result':'U-Net++ inference complete'}} · Source tile {{patch}}.tif · VH/VV · 512 × 512 pixels · 0.5 cutoff</p>
        </template>
      </section>
      <div class="stack">
        <section v-bind="panel(5)">
          <small>05 &nbsp; / &nbsp; SPILL ANALYSIS</small>
          <template v-if="upload">
            <h2>{{upload.detection.positive_pixels?'Possible slick areas highlighted':'No slick detected'}}</h2>
            <p v-if="upload.detection.positive_pixels">The yellow outline marks areas flagged for review.</p>
            <div class="stats">
              <div>Highlighted area<strong>{{metrics.area!=null?metrics.area+' km²':(100*upload.detection.positive_pixel_fraction).toFixed(2)+'%'}}</strong></div>
              <div>Mean model score<strong>{{upload.detection.positive_pixels?metrics.score:'—'}}</strong></div>
            </div>
            <p v-if="upload.detection.geolocation?.centroid">Center · {{metrics.position}}</p>
            <p v-if="upload.detection.geolocation?.perimeter">Boundary length · {{upload.detection.geolocation.perimeter}} km</p>
            <button @click="jump(11)">View results and map ↓</button>
          </template>
          <template v-else>
            <h2>Dark feature · {{metrics.area}} km²</h2>
            <p>{{metrics.position}}</p>
            <p>Mean model score · {{metrics.score}}</p>
            <button class="screen" @click="download(true)">Download boundary</button>
          </template>
        </section>
        <section v-if="upload" v-bind="panel(6)">
          <small>06 &nbsp; / &nbsp; ENVIRONMENTAL DATA</small>
          <ChipContext v-if="upload.context" :data="upload.context" :step="6"/>
          <p v-else-if="upload.context_error">{{upload.context_error}}</p>
          <p v-else-if="upload.detection.geolocation">The local wind and current archive covers the northern Gulf in January 2024. This scene is from Cantarell on {{upload.detection.geolocation.date}}.</p>
          <p v-else>Matching wind, waves and currents requires an image location and observation time.</p>
        </section>
        <section v-else v-bind="panel(6)">
          <small>06 &nbsp; / &nbsp; ENVIRONMENTAL DATA</small>
          <h2>Gulf patch {{patch}} · {{date(point.time)}}</h2>
          <div class="stats">
            <div>Wind<strong>{{point.wind.toFixed(2)}} m/s</strong></div>
            <div>Current<strong>{{point.current.toFixed(2)}} m/s</strong></div>
          </div>
          <p>Hourly ERA5 wind and SMOC currents. Wave observations are unavailable for this case.</p>
          <button class="screen" @click="jump(7)">Explore trajectory ↓</button>
        </section>
      </div>
    </div>
    <template v-if="upload">
      <div class="image-stages">
        <section v-for="[n,description] in coverage" :key="n" v-bind="panel(n)">
          <small>{{String(n).padStart(2,'0')}} &nbsp; / &nbsp; {{n===8&&upload.context?'VESSEL TRACKS':stages[n-1].toUpperCase()}}</small>
          <ChipContext v-if="upload.context" :key="upload.case_id+n" :data="upload.context" :step="n"/>
          <p v-else>{{description}}</p>
        </section>
      </div>
      <section class="imageOnly" v-bind="panel(11)">
        <small>11 &nbsp; / &nbsp; INVESTIGATION RESULTS AND MAP</small>
        <h2>{{upload.source_filename}}</h2>
        <div class="result-grid">
          <ImageMap v-if="upload.detection.geolocation?.bounds" :geo="upload.detection.geolocation" :image="upload.segmented_img_base64" :original="upload.original_img_base64"/>
          <div v-else>
            <img class="chip" :src="upload.original_img_base64" alt="Original image without map coordinates"/>
            <p>Map unavailable. This file has no matched geographic bounds.</p>
          </div>
          <div>
            <h3>{{upload.detection.positive_pixels?'Possible slick detected':'No slick detected'}}</h3>
            <p v-if="upload.detection.geolocation">Cantarell · {{upload.detection.geolocation.date}}</p>
            <p v-if="upload.detection.geolocation?.centroid">Center · {{metrics.position}}</p>
            <div class="stats">
              <div>Image coverage<strong>{{(upload.detection.positive_pixel_fraction*100).toFixed(2)}}%</strong></div>
              <div v-if="metrics.area!=null">Detected area<strong>{{Number(metrics.area).toFixed(3)}} km²</strong></div>
            </div>
            <p v-if="upload.detection.geolocation?.geometry">{{upload.detection.geolocation.geometry.coordinates.length}} separate regions · {{upload.detection.geolocation.perimeter}} km total boundary</p>
            <p v-if="upload.detection.iou!=null">Overlap with reference mask (IoU) · {{(upload.detection.iou*100).toFixed(1)}}%</p>
            <p>{{upload.detection.positive_pixels}} of {{upload.detection.mask_pixels}} pixels highlighted by U-Net.</p>
            <div class="controls">
              <button v-if="upload.detection.geolocation?.geometry" @click="exportMask">Boundary GeoJSON</button>
              <a v-if="upload.archive_id" class="pdf" :href="API_BASE+'/api/workspace/archive/'+upload.archive_id+'/pdf'" download>Download image report</a>
              <a href="/results">View image details →</a>
            </div>
            <ChipContext v-if="upload.context" :data="upload.context"/>
            <div v-else class="related">
              <p>For a separate investigation with weather and vessel tracks, open the Gulf scene from 15 January 2024.</p>
              <a href="/?patch=C">Open Gulf investigation →</a>
            </div>
          </div>
        </div>
      </section>
    </template>
    <template v-else>
    <div class="columns">
      <section v-bind="panel(7)">
        <small>07 &nbsp; / &nbsp; TRAJECTORY ANALYSIS</small>
        <h2>Drift and vessel tracks</h2>
        <p>North up ·  {{active?.id || 'No nearby tracks'}}</p>
        <TrackMap :key="c.case_id" :c="c" :active="active" :point="point" :asset="asset" :patch="patch" :age="age" :step="step" @change-hour="step=$event" @select-track="selected=$event"/>
        <strong>{{step>0?'+':''}}{{step}} h · {{date(point.time)}} · {{pos(point)}}</strong>
        <p>Wind {{point.wind.toFixed(2)}} m/s · Current {{point.current.toFixed(2)}} m/s</p>
      </section>

      <div class="stack screen">
        <section v-bind="panel(8)">
          <small>08 &nbsp; / &nbsp; HISTORICAL AIS ANALYSIS</small>
          <h2>{{c.candidates.length}} nearby tracks</h2>
          <p>{{date(c.start)}} – {{date(c.end)}} · {{c.radius}} km from the estimated source</p>
          <template v-if="active">
            <label>Map track <select v-model.number="selected">
              <option v-for="(r,i) in c.candidates" :key="r.id" :value="i">{{vesselLabel(r.id)}}</option>
            </select></label>
            <p>{{active.count}} reports · Best match at {{date(active.time)}} UTC · {{active.km}} km</p>
          </template>
          <p v-else>No matches in this search window.</p>
        </section>
        <section v-bind="panel(9)">
          <small>09 &nbsp; / &nbsp; AIS ANOMALY DETECTION</small>
          <h2>{{flagged.length}} tracks with flags</h2>
          <p>Review reporting gaps, repeated low speeds and abrupt course changes. Each flag contributes five points.</p>
          <div class="flags">
            <button v-for="r in flagged" :key="r.id" :aria-pressed="active?.id===r.id" @click="selected=c.candidates.indexOf(r)">
              <b>{{r.id}}</b> {{r.flags.join(' · ')}}
            </button>
          </div>
        </section>
      </div>
    </div>
    <section class="ranking" v-bind="panel(10)">
      <small>10 &nbsp; / &nbsp; VESSEL RANKING</small>
      <h2>{{c.candidates.length}} tracks within {{c.radius}} km</h2>
      <p>Select a vessel to view its track. AIS names are reported by vessels. Rankings help prioritize review and cannot establish responsibility. The score combines proximity (55), timing (30) and observed flags (5 each, up to 15). Distance and time refer to the same best-matching position.</p>
      <p v-if="!c.candidates.length">No AIS positions matched this radius and time window. Coverage may be incomplete.</p>
      <div v-else class="scroll">
        <table><thead><tr><th>Rank</th><th>Vessel / Track</th><th>Distance</th><th>UTC</th><th>Points</th><th>Score / 100</th><th>Observations</th></tr></thead>
        <tbody><tr v-for="(r,i) in c.candidates" :key="r.id" :class="{chosen:selected===i}" @click="selected=i">
          <td>{{i+1}}</td><td><button :aria-pressed="selected===i"><span v-if="vessels[r.id]" class="vessel-name">{{vessels[r.id]}}</span><span :class="{'vessel-id':vessels[r.id]}">{{r.id}}</span></button></td><td>{{r.km}} km</td><td>{{date(r.time)}}</td><td>{{r.parts.join(' + ')}}</td><td><strong>{{r.score}}</strong><i class="score" :style="{width:r.score+'%'}"></i></td><td>{{r.flags.join(' · ')||'No flags'}}</td>
        </tr></tbody></table>
      </div>
      <p v-if="active">{{active.id}} · {{active.count}} reports in window · Longest reporting gap {{active.gap==null?'unavailable':active.gap+' min'}}. Lines connect sampled positions. Coverage gaps and normal operations can explain these observations.</p>
    </section>
    <section v-bind="panel(11)">
      <small>11 &nbsp; / &nbsp; INVESTIGATION RESULTS AND MAP</small>
      <h2>Evidence timeline · {{c.case_id}}</h2>
      <p v-if="currentCase">Record #{{currentCase.id}} · {{currentCase.name}} · {{currentCase.region}} · {{currentCase.observed.replace('T',' ')}} UTC</p>
      <p v-if="currentCase?.description">{{currentCase.description}}</p>
      <div class="result-grid">
        <div class="screen">
          <TrackMap :key="c.case_id" :c="c" :active="active" :point="point" :asset="asset" :patch="patch" :age="age" :step="step" @change-hour="step=$event" @select-track="selected=$event"/>
          <p>{{date(point.time)}} UTC · {{pos(point)}}</p>
        </div>
        <div>
          <label class="screen" v-if="active">Selected track
            <select v-model.number="selected"><option v-for="(r,i) in c.candidates" :key="r.id" :value="i">{{vesselLabel(r.id)}} · {{r.score}} / 100</option></select>
          </label>
      <ol class="events">
        <li v-for="event in events" :key="event.label"><b>{{date(event.time)}}</b> {{event.label}}</li>
      </ol>
        </div>
      </div>
    <div class="timeline">
      <div><small>RELEASE WINDOW</small><h3>{{date(c.start)}} – {{date(c.end)}}</h3>±45 minutes around the assumed release</div>
      <div><small>ESTIMATED SOURCE</small><h3>{{pos(c.source)}}</h3>{{date(c.source.time)}} · {{age}} h before detection</div>
      <div><small>24 H OUTLOOK</small><h3>{{pos(c.forward[24])}}</h3>{{date(c.forward[24].time)}}</div>
    </div>
      <details><summary>Analysis methods and limitations</summary>
      <p>The model score is uncalibrated. Low wind can also darken the water.</p>
      <p>The image alone cannot establish the material or its age. Hourly drift uses the current plus 3.5% of wind velocity. Changing that fraction from 2% to 5% moves the estimated source by {{c.spread}} km. This sensitivity excludes other errors.</p>
      <p>Wind and currents come from one grid point each via Open-Meteo. This simplified path omits waves, shoreline interactions and spreading. Vessel names come from matching historical AIS reports. Scores are heuristic, not probabilities.</p>
      </details>
      <h2>Investigation report</h2>
      <p v-if="!offline">The PDF includes the Gulf radar scene, drift estimates and ranked AIS tracks. Save the current settings as an investigation to keep its report in History.</p>
      <div class="controls screen">
        <ReportDownload v-if="!offline && !busy" :record="currentCase" :analysis="c"/>
        <button @click="printCase">{{offline?'Print / Save PDF':'Print'}}</button><button @click="download(false)">Case JSON</button><button @click="download(true)">Polygon GeoJSON</button></div>
    </section>
    </template>
  </template>
  <template v-else-if="busy">
    <section v-for="n in 8" :key="n" v-bind="panel(n+3)">
      <small>{{n+3}} / {{stages[n+2]}}</small>
      <p>{{busy?'Processing the selected Gulf data…':'Gulf data unavailable. Check satellite data and retry.'}}</p>
    </section>
  </template>
</div>
</template>
<style scoped>
.sample-link{color:#87ded3;font-size:13px}
.image-stages{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1px;margin-bottom:16px;background:#2d4055;border:1px solid #2d4055;border-radius:14px;overflow:hidden}
.image-stages section{margin:0;border:0;border-radius:0;padding:14px 20px;box-shadow:none}
.image-stages section.focused{box-shadow:inset 3px 0 #87ded3}
.image-stages p{margin:5px 0 0;font-size:13px}
@media(max-width:700px){.image-stages{grid-template-columns:1fr}}
.imageOnly{align-items:flex-start}
.imageOnly h2{overflow-wrap:anywhere}
.imageOnly a{display:inline-block;color:var(--sea,#68e3d2);text-decoration:none;font-weight:600}
.imageOnly a.pdf{padding:11px 16px;background:#68e3d2;color:#092534;border-radius:10px}
.imageOnly .related{border-top:1px solid #33485c;margin-top:24px;padding-top:14px}
.gulf .workflow:has(button:nth-child(3):last-child){grid-template-columns:repeat(3,minmax(130px,1fr))}

.gulf{font-size:14px;line-height:1.5;color:#e8edf4;font-variant-numeric:tabular-nums}
h1,h2,h3{letter-spacing:-.03em;line-height:1.16;margin:9px 0}
h1{font-size:clamp(26px,3vw,39px)}h2{font-size:21px}h3{font-size:15px;color:#f5f8ff}
small{color:#71d4de;font-weight:700;font-size:11px;letter-spacing:.11em}
p{color:#b2bdc9;margin:8px 0 14px}
.sar-preview{display:flex;align-items:center;gap:16px;margin:16px 0;overflow-wrap:anywhere}
.sar-preview img{width:112px;height:88px;object-fit:contain;border-radius:10px;background:#09131f}
.sar-preview p{margin:4px 0}
.controls,.columns,.timeline{display:flex;gap:16px;flex-wrap:wrap}
.controls{align-items:center;margin:20px 0 6px;color:#b2bdc9;gap:12px}
button,select{background:#151b23;color:#f1f5fa;padding:9px 14px;border:1px solid #353e49;border-radius:8px;font:inherit;cursor:pointer;font-weight:600}
select{margin-left:6px}
button:hover,select:hover{border-color:#60dce4}
button:disabled{opacity:.55}
.primary{background:#85e2e1;color:#062125;border-color:transparent}
section{background:#10141b;padding:20px;border:1px solid #262e39;border-radius:14px;margin-bottom:16px;min-width:0}
.columns section{flex:1 1 310px}
.photo{position:relative}
.photo button{position:absolute;right:10px;bottom:10px;font-size:12px}
img,svg{width:100%;display:block;aspect-ratio:1;border-radius:8px;background:#052139}
.gold{color:#ffce74}.aqua{color:#46e5ed}.pink{color:#f699d6}
input{width:100%;accent-color:#69e4e6;margin:0 0 8px}
.timeline{margin:22px 0;font-size:13px;color:#b2bdc9}
.timeline div{flex:1 1 215px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;text-align:left;font-size:13px}
td,th{padding:11px 8px;border-bottom:1px solid #28303a;white-space:nowrap}
td:last-child{white-space:normal;min-width:140px}
th{color:#b2bdc9}
td button{background:none;color:inherit;border:none;padding:2px}
tr.chosen,tbody tr:hover{background:#153137;color:#8debe8}
tbody tr{cursor:pointer}
@media(max-width:600px){section{padding:13px}.columns{gap:0}}
@media print{
@page{size:A4;margin:12mm}
:global(.sidebar),:global(.mobile-header),.screen{display:none!important}
:global(.app-shell),:global(.workspace),:global(.workspace-inner){display:block!important;height:auto!important;overflow:visible!important;background:white!important;padding:0!important}
.gulf,.gulf *:not(svg *){color:#142436!important;background:white!important;font-size:9pt}
h1{font-size:20pt!important}h2{font-size:14pt!important}
section.ranking{break-inside:auto}tr{break-inside:avoid}section{padding:10px;border-color:#bbc5ca;margin-bottom:9px;break-inside:avoid}
.columns{flex-wrap:nowrap;gap:9px}.columns section{flex:1}
svg{background:#052139!important;print-color-adjust:exact}
.ranking{break-before:page}.scroll{overflow:visible}td,th{padding:6px 3px}td:last-child{min-width:0}
.timeline div{flex:1}.chosen td{font-weight:bold}
}
@media screen{
.gulf{color:#edf5fd;min-width:0}
.gulf .workflow{position:sticky;top:0;z-index:8;display:grid;grid-template-columns:repeat(6,minmax(132px,1fr));gap:4px;padding:8px;margin:0 0 24px;overflow-x:auto;background:#0c1929;border:1px solid #294055;border-radius:14px;box-shadow:0 12px 30px #020b1630;scrollbar-width:thin;scrollbar-color:#395467 transparent}
.workflow button{display:flex;align-items:center;text-align:left;gap:7px;padding:9px 7px;font-size:12px;line-height:1.25;border-color:transparent;color:#b5c6d9;background:transparent;min-height:42px}
.workflow button span{font:600 11px ui-monospace,monospace;color:#7f9bb5}
.workflow button:hover{background:#192f45;color:#fff}
.workflow button[aria-current=step]{background:#15413f;color:#adfff1;border-color:#30766e}
.workflow button[aria-current=step] span{color:#63ead6}
.heading,.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.heading{margin-bottom:18px}
.heading p{margin-bottom:0}
.row span{color:#afc2d5}
h1{letter-spacing:-.045em;font-weight:690}
h2{font-weight:640;letter-spacing:-.028em}
small{color:#72dfd2;letter-spacing:.12em;font-size:11px}
p{color:#acbed1}
section{background:#101f30;border:1px solid #263c50;padding:20px 22px;border-radius:16px;box-shadow:0 5px 20px #02091320;transition:border-color .16s,box-shadow .16s}
section.focused{border-color:#63decd;box-shadow:0 0 0 3px #62e2ce20,0 9px 28px #03081140;background:linear-gradient(115deg,#123138,#102234 52%)}
section:focus{outline:none}
section.focused>small:first-child{color:#95ffef}
.stack{flex:1 1 310px;min-width:0;display:flex;flex-direction:column}
.stack section{flex:1}
button,select,.fields input{font:inherit;font-size:13px;border-radius:9px;background:#162b40;border:1px solid #36506a;color:#eaf4ff;padding:10px 13px;cursor:pointer;transition:background .16s,border-color .16s}
button{font-weight:620}
button:hover{background:#214059}
button.primary{color:#042526;background:#6be2ce;border-color:#6be2ce}
button.primary:hover{background:#97efdd}
.controls,.fields{display:flex;align-items:end;flex-wrap:wrap;gap:12px;margin:12px 0 0}
.fields label,.controls label{flex:1 1 135px;display:grid;gap:6px;color:#b8c8d7;font-size:13px;min-width:0}
.fields input,select{margin:0;width:100%;min-width:0;cursor:auto;background:#091827;font-size:14px}
select{cursor:pointer}
.fields .wide{flex:1 1 100%;margin:0}
.fields label{flex-basis:190px}
[role=status]{font-size:12px;margin:12px 0 0}
[role=alert]{color:#ffb7ac}
.stats{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:14px 0 4px}
.overview .stats{grid-template-columns:repeat(4,1fr)}
.stats div{display:grid;gap:4px;color:#aec3d7;font-size:13px;padding-left:12px;border-left:2px solid #36546c}
.stats strong{font-size:clamp(18px,2vw,26px);font-weight:620;color:#f2f8ff}
summary{cursor:pointer;margin-top:15px;color:#80e1d5}
.case-row{width:100%;text-align:left;margin-top:6px}
img,svg{border-radius:12px;border:1px solid #375065}
img.chip{aspect-ratio:4/3}
.photo button{background:#071321e6}
.flags{display:grid;gap:6px;max-height:210px;overflow:auto}
.flags button{text-align:left;font-size:12px}
.flags b{margin-right:8px}
.flags button[aria-pressed=true]{border-color:#61cdbd;color:#97efdd}
td button{border:0;padding:6px;background:transparent}
th{color:#9bb4cd;background:#0b1928;text-transform:uppercase;font-size:11px;letter-spacing:.06em}
td,th{padding:13px 10px;border-color:#243b50}
tr.chosen{background:#14383f;color:#8df3e0}
tr.chosen td:first-child{box-shadow:inset 3px 0 #68e3d2}
.score{display:block;height:3px;background:#61d9c6;border-radius:5px;margin-top:5px}
.result-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:24px;margin-top:18px}
.events{display:flex;gap:16px;flex-wrap:wrap;list-style:none;padding:0}
.events li{flex:1 1 100%;border-top:2px solid #34766f;padding:12px 0;color:#b6c8d7}
.events b{display:block;color:#8eeada}
section,.case-row,h2{overflow-wrap:anywhere}
:focus-visible{outline:2px solid #7ce5d8;outline-offset:2px}
@media(max-width:1100px){.gulf .workflow{grid-template-columns:repeat(4,minmax(130px,1fr))}}
@media(max-width:650px){
  .gulf .workflow{grid-template-columns:repeat(6,144px);margin-bottom:16px;border-radius:10px}
  .overview .stats{grid-template-columns:repeat(2,1fr)}
  .result-grid{grid-template-columns:1fr}
  .columns{gap:0}
  .row,.heading{align-items:flex-start}
  section{padding:16px}
  .controls button{flex:auto}
  .fields input,select{font-size:16px}
}
}
@media print{
.stack{flex:1;min-width:0}
.stack.screen,.workflow{display:none!important}
.events{padding-left:18px}
}
.vessel-name{display:block;text-align:left;white-space:normal;line-height:1.35}
.vessel-id{display:block;text-align:left;font-size:12px;font-weight:400;opacity:.85;margin-top:3px}
</style>

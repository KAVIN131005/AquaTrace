<template>
  <main class="result">
    <section v-if="!c?.model" class="empty">
      <h1>Analyze a radar image</h1>
      <p>Choose a satellite image or try a sample from the image lab.</p>
      <router-link class="primary" to="/new-investigation">Open image lab</router-link>
    </section>
    <p v-else-if="state==='checking'" role="status">Checking the image…</p>
    <section v-else-if="state!=='ready'" class="empty">
      <Icon name="upload"/>
      <h1>{{state==='document'?'This looks like a document':'We couldn’t read this image'}}</h1>
      <p>Choose a grayscale Sentinel-1 radar image in JPEG or PNG format. You can also try a sample in the image lab.</p>
      <router-link class="primary" to="/new-investigation">Choose another image</router-link>
      <button @click="store.setCase(null)">Clear upload</button>
    </section>
    <template v-else>
      <header>
        <div><small>IMAGE RESULTS · {{c.case_id}}</small><h1>{{c.case_name}}</h1></div>
        <router-link to="/new-investigation">Analyze another image</router-link>
        <router-link class="primary" to="/image-summary">View report →</router-link>
      </header>
      <section class="finding">
        <h2>{{c.detection.positive_pixels?'Possible slick areas highlighted':'No slick detected in this image'}}</h2>
        <p>{{c.detection.positive_pixels?'Yellow outlines show areas the model flagged. Other sea conditions can look similar, so oil remains unconfirmed.':'The model found no areas above its detection threshold. Small or faint slicks can still be missed.'}}</p>
        <div class="summary">
          <div><small>Image</small>{{c.source_filename}}</div>
          <div><small>Area highlighted</small>{{geo?geo.area+' km²':(c.detection.positive_pixel_fraction*100).toFixed(2)+'% of image'}}</div>
          <div v-if="geo"><small>Location</small>Cantarell · {{geo.date}}</div>
          <div v-if="geo?.centroid"><small>Center (lat, lon)</small>{{geo.centroid.join(', ')}}</div>
        </div>
      </section>
      <div class="pair" :class="{single:!c.detection.positive_pixels}">
        <figure><img :src="c.original_img_base64" alt="Uploaded radar image"/><figcaption>Original radar image</figcaption></figure>
        <figure v-if="c.detection.positive_pixels"><img :src="c.segmented_img_base64" alt="Possible slicks outlined in yellow"/><figcaption>Highlighted areas</figcaption></figure>
      </div>
      <section v-if="c.context">
        <ChipContext :data="c.context"/>
        <router-link to="/?image=current">Explore drift and vessel tracks →</router-link>
      </section>
      <section v-else>
        <h2>Can I compare vessel tracks?</h2>
        <p>This image has no matching weather or vessel records. The separate Gulf investigation includes both.</p>
        <router-link to="/?patch=C">Explore the Gulf investigation →</router-link>
      </section>
      <details>
        <summary>Technical details and model performance</summary>
        <p>Uploaded: {{ c.source_filename }} · Input: {{ c.source_dimensions.width }} × {{ c.source_dimensions.height }} px</p>
        <p>Training source: {{ c.model.training_dataset }}</p>
        <div v-if="canCompare" class="benchmark">
          <p>The older API returned a pixel count without mask coordinates. Compare a separate 256 × 192 prediction for this same file.</p>
          <button class="btn-white" @click="compareMask">View precomputed mapped prediction</button>
          <p role="alert" v-if="comparisonError">{{comparisonError}}</p>
        </div>
        <div v-if="c.precomputed" class="benchmark">
          <p>Precomputed using the current 256 × 192 model on this exact dataset image.</p>
          <button class="btn-white" @click="store.setCase(c.previous)">Return to uploaded result</button>
        </div>
        <div class="benchmark" v-if="benchmark?.pixel_iou != null">
          Held-out benchmark: {{ (benchmark.pixel_iou * 100).toFixed(2) }}% pixel IoU · {{ benchmark.test_tiles }} test tiles
          <small>This score describes the whole test set.</small>
        </div>
        <div class="metrics-grid">
          <div class="metric"><span class="lbl">Predicted positive pixels</span><strong>{{ c.detection.positive_pixels }} / {{ c.detection.mask_pixels }}</strong></div>
          <div class="metric"><span class="lbl">Predicted pixel fraction</span><strong>{{ (c.detection.positive_pixel_fraction * 100).toFixed(2) }}%</strong></div>
          <div class="metric"><span class="lbl">Mean model score</span><strong>{{ (c.detection.mean_positive_probability * 100).toFixed(1) }}%</strong></div>
          <div class="metric"><span class="lbl">Predicted mask area</span><strong>{{geo ? geo.area + " km²" : "Location unavailable"}}</strong></div>
          <div class="metric"><span class="lbl">Mask centroid (lat, lon)</span><strong>{{geo?.centroid?.join(", ") || (c.detection.positive_pixels ? "Location unavailable" : "No positive pixels")}}</strong></div>
          <div class="metric"><span class="lbl">Checkpoint</span><strong>{{ c.model.checkpoint }}</strong></div>
        </div>
        <p v-if="c.detection.iou != null" class="benchmark">Mask IoU against the supplied label · {{ (100*c.detection.iou).toFixed(2) }}% on this {{geo?.split}} tile</p>

        <template v-if="geo">
          <p>{{geo.tile}} · {{geo.date}} · {{geo.split}} split</p>
          <p v-if="geo.split==='train'">This tile was used for training. Try IMG_07_TILE_004.png to test on a held-out image.</p>
          <p>Northwest · {{geo.bounds[3].toFixed(5)}}, {{geo.bounds[0].toFixed(5)}} · Southeast · {{geo.bounds[1].toFixed(5)}}, {{geo.bounds[2].toFixed(5)}}</p>
          <p v-if="geo.perimeter">Estimated perimeter · {{geo.perimeter}} km</p>
        </template>
        <figure v-if="c.detection.comparison">
          <img :src="c.detection.comparison" alt="Reference label and prediction comparison"/>
          <figcaption><b style="color:#48dcc6">Overlap</b> · <b style="color:#f6b353">Missed pixels</b> · <b style="color:#ef75b1">Extra predictions</b></figcaption>
        </figure>
      </details>
    </template>
  </main>
</template>
<script setup>
import ChipContext from '../ChipContext.vue'
import Icon from '../Icon.vue'
import {looksLikePage} from '../sarCheck'
import { computed, onMounted, ref, watch } from 'vue'
import tileIndex from '../tileIndex.json'
import { API_BASE, store } from '../store'

const c = computed(() => store.activeCase)
const state=ref('checking')
watch(c,async (value,_,onCleanup)=>{
  if(!value?.model)return
  let cancelled=false
  onCleanup(()=>{cancelled=true})
  state.value='checking'
  try{
    const page=!value.detection?.geolocation && await looksLikePage(value.original_img_base64)
    if(!cancelled)state.value=page?'document':'ready'
  }catch{if(!cancelled)state.value='unreadable'}
},{immediate:true})
const geo = computed(()=>c.value?.detection?.geolocation)
const canCompare = computed(()=>import.meta.env.DEV && geo.value?.tile && !geo.value.centroid && c.value.detection.positive_pixels>0 && !c.value.precomputed)
const comparisonError = ref('')
async function compareMask(){
  const prior = c.value
  const key = Object.keys(tileIndex).find(k=>tileIndex[k].tile===geo.value.tile)
  if(!key)return
  try{
    const r=await fetch('/observations/masks/'+key+'.json')
    if(!r.ok)throw Error()
    const mapped=await r.json()
    if(mapped.detection.geolocation.tile!==geo.value.tile)throw Error()
    if(c.value===prior)store.setCase({...prior,...mapped,precomputed:true,previous:prior})
  }catch{comparisonError.value='Mapped result unavailable. Run the current Python backend to recalculate.'}
}
const health = ref({})
const benchmark = computed(() => c.value?.model?.benchmark || health.value.held_out_test)
onMounted(async () => {
  try {
    const response = await fetch(`${API_BASE}/api/health`)
    if (response.ok) health.value = await response.json()
  } catch {
    // The current model output remains visible without the additional benchmark metadata.
  }
})
</script>


<style scoped>
.result{max-width:1050px;margin:auto;overflow-wrap:anywhere}
header,.summary{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header>div{margin-right:auto;min-width:0}
h1{letter-spacing:-.04em;font-size:clamp(24px,3vw,33px);margin:6px 0}
h2{margin:0;font-size:19px}
p,figcaption,.lbl{color:var(--muted);line-height:1.6;font-size:14px}
section,details,figure{background:var(--surface);border:1px solid var(--rim);border-radius:16px;margin:18px 0;padding:22px}
.finding{background:linear-gradient(115deg,#103139,#102033);border-color:#255057}
.summary{border-top:1px solid #305062;padding-top:15px;gap:18px}
.summary div{flex:1 1 150px;font-size:15px}
small,.lbl{display:block;margin-bottom:5px;font-size:12px}
small,a,summary{color:var(--sea)}
a,button,summary{font-weight:600;font-size:14px;text-decoration:none;cursor:pointer}
.primary,button{display:inline-block;background:var(--sea);color:#092333;border-radius:10px;padding:12px 16px;border:0}
.empty{text-align:center;padding:60px 20px}
.empty p{max-width:480px;margin:12px auto 25px}
.empty button{background:transparent;color:var(--muted)}
.pair,.metrics-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));gap:14px}
.metrics-grid{font-size:14px}
figure{padding:0;overflow:hidden;text-align:center;margin:0;background:#09131e}
img{width:100%;object-fit:contain;max-height:360px}
figcaption{padding:10px}
.benchmark{margin:16px 0}
</style>

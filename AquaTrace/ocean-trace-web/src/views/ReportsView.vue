<template>
  <div v-if="c?.model" class="page">
    <div class="no-print action-bar">
      <h2>Image summary</h2>
      <a v-if="c.archive_id" class="btn" :href="API_BASE+'/api/workspace/archive/'+c.archive_id+'/pdf'" download>Download PDF</a>
      <button class="btn" @click="printPage">Print / Save PDF</button>
    </div>
    <article class="sheet">
      <h1>AquaTrace · Radar image analysis</h1>
      <dl>
        <dt v-if="c.precomputed">Prediction</dt><dd v-if="c.precomputed">Separate precomputed mask for the matching dataset tile</dd>
        <dt>Case ID</dt><dd>{{ c.case_id }}</dd>
        <dt>Input file</dt><dd>{{ c.source_filename }}</dd>
        <dt>Input dimensions</dt><dd>{{ c.source_dimensions.width }} × {{ c.source_dimensions.height }} px</dd>
        <dt v-if="c.detection.iou != null">Mask IoU</dt><dd v-if="c.detection.iou != null">{{ (100*c.detection.iou).toFixed(2) }}%</dd>
        <dt>Checkpoint</dt><dd>{{ c.model.checkpoint }}</dd>
        <dt>Training source</dt><dd>{{ c.model.training_dataset }}</dd>
        <dt>Predicted positive pixels</dt><dd>{{ c.detection.positive_pixels }} / {{ c.detection.mask_pixels }}</dd>
        <dt>Mean model score on predicted pixels</dt><dd>{{ (c.detection.mean_positive_probability * 100).toFixed(1) }}%</dd>
      </dl>
      <p v-if="c.detection.geolocation">Matched {{c.detection.geolocation.tile}} · {{c.detection.geolocation.date}} · {{c.detection.geolocation.split}} split · Estimated mask area {{c.detection.area_sq_km}} km². {{c.detection.geolocation.centroid ? 'Mask centroid (lat, lon) '+c.detection.geolocation.centroid.join(', ') : ''}}</p>
      <ChipContext v-if="c.context" :data="c.context"/>
      <p v-else>No matched drift, weather or vessel tracks for this upload.</p>
      <img class="preview" :src="c.segmented_img_base64" alt="Model mask boundary overlay" />
    </article>
  </div>
  <div v-else class="empty">
    <h3>No research result to export</h3>
    <p>Run an inference first. Printed output remains labeled as unverified research material.</p>
    <router-link to="/new-investigation">Open research inference</router-link>
  </div>
</template>

<script setup>
import ChipContext from '../ChipContext.vue'
import { computed } from 'vue'
import { store,API_BASE } from '../store'

const c = computed(() => store.activeCase)
function printPage() { window.print() }
</script>

<style scoped>
.page { max-width: 900px; margin: 0 auto; }
.action-bar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
.sheet { background: #fff; color: #111827; padding: 32px; border-radius: 10px; }
.sheet h1 { font-size: 1.35rem; }
.warning { color: #92400e; font-weight: 600; }
dl { display: grid; grid-template-columns: minmax(180px, .7fr) 1.3fr; gap: 9px 16px; }
dd { margin:0; overflow-wrap:anywhere } dt { font-weight: 600; }
dd { margin: 0; overflow-wrap: anywhere; }
.preview { display: block; width: 100%; max-height: 300px; object-fit: contain; margin-top: 20px; background: #09090b; }
.btn { padding: 9px 14px; border: 0; border-radius: 7px; background: #0284c7; color: white; font-weight: 600; }
.empty { text-align: center; padding: 70px 20px; }
@media print { .no-print { display: none; } .sheet { border-radius: 0; } }
</style>

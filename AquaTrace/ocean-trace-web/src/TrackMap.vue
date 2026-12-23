<script setup>
import {computed,onMounted,onBeforeUnmount,watch,ref} from 'vue'
const props=defineProps(['c','active','point','asset','patch','age','step'])
const emit=defineEmits(['changeHour','selectTrack'])
const offline=!!globalThis.OCEAN_CASES
const host=ref(null),ready=ref(false),mode=ref(offline?'radar':'map'),fallback=ref(false)
let controller,disposed=false
onMounted(async()=>{
  if(!globalThis.ResizeObserver)return
  try{
    const {createMap}=await import('./geoMap')
    if(disposed)return
    controller=createMap(host.value,props,index=>emit('selectTrack',index),(value,failed)=>{
      mode.value=value
      fallback.value=failed
    })
    ready.value=true
  }catch(error){fallback.value=true;console.error('Map unavailable',error)}
})
watch(()=>props.active,()=>controller?.updateTrack())
watch(()=>props.point,()=>controller?.updateHour())
onBeforeUnmount(()=>{disposed=true;controller?.destroy()})
const d=computed(()=>props.c.detection)
const x=lon=>300+(lon-d.value.lon)*1113.2*Math.cos(d.value.lat*Math.PI/180)
const y=lat=>300-(lat-d.value.lat)*1113.2
const line=rows=>rows.map(r=>[x(r.lon??r[0]),y(r.lat??r[1])].join(',')).join(' ')
</script>
<template>
  <div class="track-map">
    <div class="map-tools" v-if="ready">
      <button :aria-pressed="mode==='map'" @click="controller.changeMode('map')">Track contrast</button>
      <button :aria-pressed="mode==='radar'" @click="controller.changeMode('radar')">Radar</button>
      <button @click="controller.detail()">Zoom to patch</button>
      <button @click="controller.fit()">Fit case</button>
    </div>
    <div class="map-wrap" :class="{loaded:ready}">
      <div ref="host" class="cartography" aria-label="Interactive Gulf map with vessel positions and forecast"></div>
      <svg class="snapshot" viewBox="0 0 600 600" role="img" aria-label="Satellite map with reconstructed source, hourly drift and selected AIS track">
          <image :href="asset(patch+'-map.jpg')" width="600" height="600" opacity=".5"/>
          <path v-for="i in 5" :key="i" :d="'M0 '+i*100+'h600 M'+i*100+' 0v600'" stroke="#ffffff25"/>
          <circle :cx="x(c.source.lon)" :cy="y(c.source.lat)" :r="c.radius*10" stroke="#ffce74" stroke-dasharray="6 7" fill="#ffce7408"/>
          <polyline v-if="active" :points="line(active.track)" stroke="#f699d6" stroke-width="4" fill="none"/>
          <circle v-if="active" :cx="x(active.lon)" :cy="y(active.lat)" r="7" fill="#f699d6" stroke="#111" stroke-width="2"/>
          <polyline :points="line(c.forward)" stroke="#46e5ed" stroke-width="4" fill="none"/>
          <polyline :points="line(c.back)" stroke="#ffce74" stroke-width="4" fill="none"/>
          <circle :cx="x(c.source.lon)" :cy="y(c.source.lat)" r="6" fill="#ffce74"/>
          <circle cx="300" cy="300" r="4" fill="white"/>
          <circle :cx="x(point.lon)" :cy="y(point.lat)" r="9" stroke="white" fill="none" stroke-width="3"/>
          <path d="M30 550v8h100v-8" stroke="white" stroke-width="3" fill="none"/>
          <text x="30" y="542" fill="white" font-size="20">10 km</text>
          <text x="550" y="44" fill="white" font-size="22">N ↑</text>
      </svg>
    </div>
    <p v-if="fallback" class="map-status">Showing a static view of the radar scene.</p>
        <p><b class="gold">Source &amp; search radius</b> · <b class="aqua">24 h forecast</b> · <b class="pink">Selected AIS track</b></p>
    <p v-if="ready && active" class="hint">Select a vessel dot to view its AIS route. The pink dot marks the best match.</p>
    <p class="aqua screen"><b>Spill drift · {{step>0?'+':''}}{{step}} h</b></p>
    <input class="screen" aria-label="Trajectory hour" type="range" :value="step" @input="$emit('changeHour', Number($event.target.value))" :min="-age" max="24"/>
  </div>
</template>
<style scoped>
.map-wrap{position:relative;isolation:isolate;aspect-ratio:1;background:#092638;border-radius:12px;overflow:hidden}
.cartography{position:absolute;inset:0;background:#092638;visibility:hidden}
.loaded .cartography{visibility:visible}
.loaded .snapshot{display:none}
.map-tools{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
.map-tools button{padding:8px 11px;border:1px solid #385369;border-radius:8px;background:#102838;color:#d8e9f4;font:600 12px system-ui;cursor:pointer}
.map-tools button:hover,.map-tools button[aria-pressed=true]{background:#68e3d2;color:#062632;border-color:#68e3d2}
.cartography :deep(.leaflet-control-attribution){font-size:10px;color:#20354a;background:#fffffff2}
.cartography :deep(.leaflet-control-attribution a){color:#125275}
.cartography :deep(.leaflet-control-zoom a){color:#123347;background:#f5fcff}
.cartography :deep(.leaflet-control-scale-line){color:#123347;background:#ffffffdf}
.hint,.map-status{font-size:12px}
@media print{.map-tools,.cartography,.hint,.map-status{display:none}.loaded .snapshot{display:block}}

svg{width:100%;display:block;aspect-ratio:1;border:1px solid #375065;border-radius:12px;background:#052139}
.gold{color:#ffce74}.aqua{color:#46e5ed}.pink{color:#f699d6}
p{color:#aebfcf;font-size:13px;margin:12px 0}
input{width:100%;accent-color:#69e4e6;margin:0 0 8px}
@media print{input{display:none}p,.gold,.aqua,.pink{color:#142436}svg{print-color-adjust:exact}}
</style>

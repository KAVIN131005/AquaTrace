<script setup>
import {onMounted,onBeforeUnmount,ref} from 'vue'
const props=defineProps(['geo','image','original'])
const host=ref(null),failed=ref(false),cursor=ref(''),ready=ref(false)
let map,observer,fit,focus
onMounted(async()=>{
  try{
    const {default:L}=await import('leaflet')
    await import('leaflet/dist/leaflet.css')
    if(!host.value)return
    const [west,south,east,north]=props.geo.bounds
    const bounds=L.latLngBounds([south,west],[north,east])
    map=L.map(host.value,{crs:L.CRS.EPSG4326,scrollWheelZoom:false,maxZoom:18,zoomSnap:.1,maxBounds:bounds.pad(.25)})
    fit=()=>map.fitBounds(bounds,{padding:[6,6],animate:false})
    fit()
    map.setMinZoom(map.getZoom())
    const vector=props.geo.geometry
    L.imageOverlay(vector && props.original?props.original:props.image,bounds,{attribution:'Sentinel-1 · Cantarell'}).addTo(map)
    const shapes=vector && L.geoJSON(vector,{color:'#ffe272',weight:1.5,fillOpacity:.23}).addTo(map)
    if(shapes)L.control.layers({}, {'Detected boundaries':shapes}).addTo(map)
    L.control.scale({imperial:false}).addTo(map)
    L.rectangle(bounds,{color:'#77d7c9',fill:false,weight:1,interactive:false}).addTo(map)
    if(props.geo.centroid){
      L.circleMarker(props.geo.centroid,{radius:5,color:'#062535',weight:2,fillColor:'#77fff1',fillOpacity:1}).bindTooltip('Center of highlighted pixels').addTo(map)
      focus=()=>shapes?map.fitBounds(shapes.getBounds(),{padding:[20,20]}):map.setView(props.geo.centroid,15)
    }
    map.on('mousemove click',({latlng:p})=>{
      cursor.value=bounds.contains(p)?p.lat.toFixed(5)+'° N · '+Math.abs(p.lng).toFixed(5)+'° W':''
    })
    observer=new ResizeObserver(()=>map.invalidateSize())
    observer.observe(host.value)
    ready.value=true
  }catch{failed.value=true}
})
onBeforeUnmount(()=>{observer?.disconnect();map?.remove();map=null})
</script>
<template>
  <div>
    <div v-if="!failed" class="scene-map" ref="host" aria-label="Georeferenced radar image and detection boundaries"></div>
    <img v-else :src="image" alt="Radar image with highlighted detections" style="width:100%"/>
    <div v-if="ready" class="tools">
      <button @click="fit()">Full scene</button>
      <button v-if="geo.centroid" @click="focus()">Zoom to detection</button>
      <span>{{cursor||'North up · Select a point for coordinates'}}</span>
    </div>
  </div>
</template>
<style scoped>
.scene-map{aspect-ratio:4/3;background:#0a1724;border-radius:12px;isolation:isolate}
.tools{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:12px;color:#acc4d7;margin-top:10px}
button{border-radius:8px;background:#193449;border:1px solid #395667;color:white;padding:8px;cursor:pointer}
</style>

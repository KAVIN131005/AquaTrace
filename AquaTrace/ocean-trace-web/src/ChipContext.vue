<script setup>
import {computed,ref} from 'vue'
const props=defineProps({data:Object,step:Number})
const hour=ref(24),index=ref(0),minute=ref(0)
const point=computed(()=>hour.value<0?props.data.back[-hour.value]:props.data.forward[hour.value])
const vessel=computed(()=>props.data.tracks[index.value]||props.data.tracks[0])
const trackPoint=computed(()=>vessel.value?.track[minute.value]||vessel.value?.track[0])
const pos=p=>p.lat.toFixed(5)+'°, '+p.lon.toFixed(5)+'°'
const time=t=>t.replace('T',' ').replace('Z',' UTC')
const route=computed(()=>[...props.data.back.slice(1).reverse(),...props.data.forward])
function project(points){
 const xs=points.map(p=>p.lon),ys=points.map(p=>p.lat)
 const x=Math.min(...xs),y=Math.max(...ys)
 const scale=Math.min(280/(Math.max(...xs)-x||1),100/(y-Math.min(...ys)||1))
 return points.map(p=>[10+(p.lon-x)*scale,10+(y-p.lat)*scale])
}
const path=computed(()=>project(route.value))
const track=computed(()=>project(vessel.value?.track.map(([lon,lat])=>({lat,lon}))||[]))
</script>
<template>
<div class="context">
  <b class="source">{{data.simulation?'Simulation · classroom use only':'Imported data · research only'}}</b>
  <template v-if="step===6">
    <h3>Cantarell · {{time(data.time)}}</h3>
    <p>Wind · {{data.sources.wind}}<strong>{{data.forward[0].wind.toFixed(2)}} m/s</strong></p>
    <p>Ocean current · {{data.sources.current}}<strong>{{data.forward[0].current.toFixed(2)}} m/s</strong></p>
    <small v-if="data.simulation">Simulated values are assumptions. The acquisition time comes from the satellite scene.</small>
  </template>
  <template v-if="step===7">
    <h3>Drift · {{hour>0?'+':''}}{{hour}} h</h3>
    <div>{{data.origin}} · current plus 3.5% of wind</div>
    <svg viewBox="0 0 300 120" aria-label="Drift path, north up">
      <polyline :points="path.join(' ')" fill="none" stroke="#73dfcb" stroke-width="2"/>
      <circle :cx="path[hour+2][0]" :cy="path[hour+2][1]" r="5" fill="#ffcc76"/>
    </svg>
    <input type="range" min="-2" max="24" v-model.number="hour" aria-label="Hours from satellite capture"/>
    <div>{{time(point.time)}} · {{pos(point)}}</div>
  </template>
  <template v-if="step===8">
    <h3>{{data.sources.tracks}} vessel tracks · {{data.tracks.length}}</h3>
    <template v-if="vessel">
      <select v-model="index" @change="minute=0" aria-label="Vessel track">
        <option v-for="(v,i) in data.tracks" :key="v.id" :value="i">{{v.id}}</option>
      </select>
      <svg viewBox="0 0 300 120" aria-label="Vessel route, north up">
        <polyline :points="track.join(' ')" fill="none" stroke="#8abfff" stroke-width="2"/>
        <circle :cx="track[minute]?.[0]" :cy="track[minute]?.[1]" r="5" fill="#ffcc76"/>
      </svg>
      <input type="range" min="0" :max="track.length-1" v-model.number="minute" aria-label="Vessel position"/>
      <div>{{time(trackPoint[2])}} · {{trackPoint[1].toFixed(5)}}°, {{trackPoint[0].toFixed(5)}}°</div>
    </template>
    <p v-else>No nearby tracks matched the search.</p>
  </template>
  <template v-if="step===9||step===10">
    <h3>{{data.sources.tracks}} tracks · {{step===9?'Activity flags':'Review order'}}</h3>
    <p v-for="v in data.tracks" :key="v.id">{{v.id}}<strong>{{step===9?v.flags.join(', ')||'No flags':v.km+' km · '+v.score+' / 100'}}</strong></p>
    <small>15 km search · assumed age 2 h. Scores cannot establish responsibility.</small>
  </template>
  <template v-if="!step">
    <p>Wind ({{data.sources.wind}}) {{data.forward[0].wind.toFixed(2)}} m/s · Current ({{data.sources.current}}) {{data.forward[0].current.toFixed(2)}} m/s</p>
    <div>{{data.origin}} · 24 h drift endpoint {{pos(data.forward[24])}}</div>
    <div>{{data.sources.tracks}} vessel tracks · {{data.tracks.length}}</div>
  </template>
</div>
</template>
<style scoped>
.context{font-size:14px;line-height:1.55;margin:12px 0}
.source{display:inline-block;color:#794406;background:#ffedc2;border-radius:5px;padding:3px 8px;font-size:12px}
.context p{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;margin:10px 0}
.context svg{display:block;width:100%;height:120px;margin:10px 0;background:#092034;border-radius:10px}
.context input{width:100%;accent-color:#73dfcb}
.context select{padding:5px;color:white;background:#172736;border:1px solid #465868;border-radius:6px}
</style>

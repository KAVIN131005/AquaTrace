// Same observation-based calculation as investigation.py, for local Vite sessions.
const iso = t => new Date(t).toISOString().replace('.000Z','Z')
const cos = lat => Math.cos(lat*Math.PI/180)
const round = (n,d=1) => Number(n.toFixed(d))
const distance = (a,b) => 111.32*Math.hypot(a.lat-b.lat,(a.lon-b.lon)*cos(a.lat))
const hour = 3600000

function path(patch, time, hours, weather, windage=.035){
  let {lat,lon}=patch
  const step=Math.sign(hours), rows=[]
  for(let i=0;i<=Math.abs(hours);i++){
    const t=time+i*hour*step
    const row=weather[iso(Math.floor(t/hour)*hour)]
    rows.push({lat:round(lat,6),lon:round(lon,6),time:iso(t),wind:row.wind_speed_10m_m_s,current:row.current_speed_m_s})
    if(i===Math.abs(hours))break
    const mid=t+step*hour/2, start=Math.floor(mid/hour)*hour, f=(mid-start)/hour
    const vel=key=>weather[iso(start)][key]*(1-f)+weather[iso(start+hour)][key]*f
    const east=vel('current_eastward_m_s')+windage*vel('wind_eastward_toward_m_s')
    const north=vel('current_northward_m_s')+windage*vel('wind_northward_toward_m_s')
    lon+=step*3.6*east/(111.32*cos(lat))
    lat+=step*3.6*north/111.32
  }
  return rows
}

function compare(tracks,source,time,age,radius){
  const groups=new Map()
  for(const [id,sec,lat,lon,speed,course] of tracks){
    const delta=Math.abs(sec+age*3600)
    if(delta>2700)continue
    if(!groups.has(id))groups.set(id,[])
    const km=distance(source,{lat,lon})
    groups.get(id).push({lat,lon,sec,km,speed,course,time:iso(time+sec*1000),
      proximity:55*(1-km/radius),timing:30*(1-delta/2700)})
  }
  const out=[]
  for(const [id,rows] of groups){
    const near=rows.filter(p=>p.km<=radius)
    if(!near.length)continue
    const best=near.reduce((a,b)=>a.proximity+a.timing>=b.proximity+b.timing?a:b)
    const gap=rows.reduce((g,r,i)=>i?Math.max(g,(r.sec-rows[i-1].sec)/60):0,0)
    const flags=[]
    if(gap>=30)flags.push('Reporting gap ≥30 min')
    const slow=near.filter(r=>r.speed!=null&&r.speed>=0&&r.speed<=2)
    if(slow.some((r,i)=>i&&r.sec-slow[i-1].sec<=600))flags.push('Repeated speed ≤2 kn')
    const moving=near.filter(r=>r.speed>3&&r.course!=null&&r.course>=0&&r.course<=359.99)
    if(moving.some((r,i)=>i&&r.sec-moving[i-1].sec<=600&&
      Math.abs((r.course-moving[i-1].course+540)%360-180)>=60))flags.push('Course change ≥60°')
    const parts=[round(best.proximity),round(best.timing),5*flags.length]
    out.push({id:'Track '+String(id).padStart(3,'0'),km:round(best.km,2),time:best.time,
      lat:best.lat,lon:best.lon,parts,flags,gap:gap?round(gap):null,count:rows.length,
      score:round(parts.reduce((a,b)=>a+b)),track:rows.map(r=>[r.lon,r.lat,r.time])})
  }
  return out.sort((a,b)=>b.score-a.score||a.id.localeCompare(b.id))
}

export function analyze(features,weather,tracks,id,age,radius){
  const patch=features.patches.find(p=>p.id===id), t=Date.parse(features.time)
  const back=path(patch,t,-age,weather), source=back.at(-1)
  const alt=w=>path(patch,t,-age,weather,w).at(-1)
  return {case_id:'GULF-'+id+'-0'+age+'H'+(radius===15?'':'-'+radius+'KM'),
    detection:patch,time:features.time,age,back,source,radius,
    start:iso(t-(age+.75)*hour),end:iso(t-(age-.75)*hour),
    spread:round(distance(alt(.02),alt(.05)),2),forward:path(patch,t,24,weather),
    candidates:compare(tracks,source,t,age,radius),
    inputs:['Preprocessed Sentinel-1 VH/VV and U-Net++ mask','ERA5 + SMOC hourly via Open-Meteo','NOAA AIS 14–15 Jan 2024'],
    note:'Unverified feature. Release age is assumed. Track scores cannot establish responsibility.'}
}

export async function calculate(id,age,radius){
  const inputs=await Promise.all(['features','weather','tracks'].map(async file=>{
    const res=await fetch('/observations/'+file+'.json')
    if(!res.ok)throw Error('Missing observations. Run python3 browser_inputs.py.')
    return res.json()
  }))
  return analyze(...inputs,id,age,radius)
}

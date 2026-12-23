import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const locationOf = p => [p.lat,p.lon]
const timestamp = t => t.slice(8,10)+' Jan '+t.slice(11,16)+' UTC'

// The archived background was sampled to a 60 km square in select_patches.py.
export function createMap(node,props,select,setMode){
  const d=props.c.detection
  const dy=30/111.32, dx=dy/Math.cos(d.lat*Math.PI/180)
  const bounds=L.latLngBounds([d.lat-dy,d.lon-dx],[d.lat+dy,d.lon+dx])
  const map=L.map(node,{zoomSnap:.25,minZoom:3,maxZoom:18,scrollWheelZoom:false,
    attributionControl:false,zoomControl:false,zoomAnimation:false})
  map.setView(locationOf(d),10,{animate:false})
  L.control.zoom({position:'topleft'}).addTo(map)
  L.control.scale({imperial:false,maxWidth:92}).addTo(map)
  L.control.attribution({prefix:false}).addTo(map)
  const radar=L.imageOverlay(props.asset(props.patch+'-map.jpg'),bounds,{
    alt:'Sentinel-1 Gulf radar scene',opacity:.83,attribution:'Copernicus Sentinel data (2024)'
  })
  const radius=L.circle(locationOf(props.c.source),{
    radius:props.c.radius*1000,color:'#ba6302',weight:2,dashArray:'8 6',fillColor:'#f4ad33',fillOpacity:.065,
    interactive:false
  }).addTo(map)
  const full=radius.getBounds().extend(locationOf(d))
  for(const p of props.c.forward)full.extend(locationOf(p))
  function fit(){
    map.fitBounds(full,{padding:[30,30],maxZoom:12,animate:false})
  }
  fit()
  radar.addTo(map)
  map.setMaxBounds(bounds.pad(.35))
  map.setMinZoom(Math.max(3,map.getBoundsZoom(bounds)-.25))
  function changeMode(mode){
    radar.setOpacity(mode==='radar' ? .92 : .38)
    setMode(mode,false)
  }
  changeMode('map')

  function route(points,color,weight=4){
    const group=L.layerGroup()
    for(const [stroke,width] of [['#042135',weight+2],[color,weight]]){
      L.polyline(points,{color:stroke,weight:width,opacity:.95,interactive:false}).addTo(group)
    }
    return group.addTo(map)
  }
  route(props.c.forward.map(locationOf),'#17d9de')
  route(props.c.back.map(locationOf),'#ffb846')
  const shape=L.geoJSON(d.geometry,{color:'#ffac21',weight:2,fillOpacity:.4}).addTo(map)
  shape.bindTooltip('Radar feature · '+d.area+' km²')
  function dot(p,color,r,label){
    return L.circleMarker(locationOf(p),{radius:r,color:'#082138',weight:2,fillColor:color,fillOpacity:1})
      .addTo(map).bindTooltip(label)
  }
  dot(props.c.source,'#ffbe54',6,'Estimated source · '+timestamp(props.c.source.time))
  const observed=dot(d,'#fff',5,'Satellite observation · '+timestamp(props.c.time))
  const hour=L.circleMarker(locationOf(props.point),{radius:9,fill:false,weight:3,color:'#02445c',interactive:false}).addTo(map)
  const hourInner=L.circleMarker(locationOf(props.point),{radius:7,fill:false,weight:2,color:'#fff',interactive:false}).addTo(map)
  const markers=props.c.candidates.map((track,index)=>{
    const marker=dot(track,'#fff',5,track.id+' · '+track.km+' km · '+timestamp(track.time))
    marker.on('click',()=>select(index))
    return marker
  })
  let trackLayer
  function updateTrack(){
    trackLayer?.remove()
    const chosen=props.active
    if(!chosen)return
    trackLayer=route(chosen.track.map(([lon,lat])=>[lat,lon]),'#ff77b9',3)
    markers.forEach((m,i)=>{
      const current=props.c.candidates[i].id===chosen.id
      m.setRadius(current?7:4).setStyle({fillColor:current?'#ff77b9':'#fff',color:'#70234a'})
      m.bringToFront()
    })
    const index=props.c.candidates.findIndex(r=>r.id===chosen.id)
    markers[index]?.bringToFront()
    if(!map.getBounds().contains(locationOf(chosen)))fit()
  }
  updateTrack()
  function updateHour(){
    hour.setLatLng(locationOf(props.point)).bringToFront()
    hourInner.setLatLng(locationOf(props.point)).bringToFront()
  }
  function visibility(){
    if(map.getZoom()>13)observed.remove()
    else if(!map.hasLayer(observed))observed.addTo(map)
  }
  map.on('zoomend',visibility)
  const resize=new ResizeObserver(()=>map.invalidateSize({pan:false}))
  resize.observe(node)
  return {changeMode,updateTrack,updateHour,fit,
    detail:()=>map.fitBounds(shape.getBounds(),{padding:[40,40],maxZoom:16}),
    destroy(){resize.disconnect();map.remove()}
  }
}

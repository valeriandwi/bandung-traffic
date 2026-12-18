// Moving cars and motorcycles on each camera's matched road, driven by its counts and congestion.
// The top part is plain maths, also used by test_vehicles.py in Node.
const Vehicles=(()=>{
 // Screen speeds in metres per second for each congestion level. Volume-only readings move at a typical city speed.
 const SPEED={moving:9,slow:4.5,heavy:2,stopped:.6,volume:7};
 const MAX_SIDE=20, MIN_SECONDS=12, MIN_ZOOM=14;
 const hash=(a,b)=>{const x=Math.sin(a*12.9898+b*78.233)*43758.5453;return x-Math.floor(x)};
 function metres(a,b){
  const r=6371000,rad=Math.PI/180,dLat=(b[1]-a[1])*rad,dLng=(b[0]-a[0])*rad*Math.cos((a[1]+b[1])/2*rad);
  return r*Math.hypot(dLat,dLng)
 }
 function shape(coords){
  const cum=[0];
  for(let k=1;k<coords.length;k++)cum.push(cum[k-1]+metres(coords[k-1],coords[k]));
  return {coords,cum,length:cum[cum.length-1]}
 }
 // Counts are [2W,Car,Truck,Bus] for one crossing direction, then the same for the other.
 function plan(counts,seconds,level,length){
  if(!Array.isArray(counts)||counts.length<4||!(seconds>=MIN_SECONDS)||!(length>5))return null;
  const speed=SPEED[level]??SPEED.volume;
  const sides=[0,4].map(k=>{
   const c=[0,1,2,3].map(j=>Math.max(0,+counts[k+j]||0)),total=c[0]+c[1]+c[2]+c[3];
   // Vehicles on the road at once = flow (per second) × time to drive the segment.
   const n=Math.min(MAX_SIDE,Math.round(total/seconds*length/speed));
   return {n:total?Math.max(1,n):0,moto:total?c[0]/total:0,heavy:total?(c[2]+c[3])/total:0}
  });
  return {speed,sides}
 }
 function along(s,f){
  const d=Math.min(Math.max(f,0),1)*s.length;
  let k=1;while(k<s.cum.length-1&&s.cum[k]<d)k++;
  const a=s.coords[k-1],b=s.coords[k],span=s.cum[k]-s.cum[k-1]||1,t=(d-s.cum[k-1])/span;
  const lat=(a[1]+b[1])/2*Math.PI/180;
  const bearing=(Math.atan2((b[0]-a[0])*Math.cos(lat),b[1]-a[1])*180/Math.PI+360)%360;
  return {lng:a[0]+(b[0]-a[0])*t,lat:a[1]+(b[1]-a[1])*t,bearing}
 }
 // Each vehicle keeps a fixed place in the stream, so positions only depend on the clock.
 function positions(i,s,p,t){
  const out=[];
  p.sides.forEach((side,d)=>{
   for(let k=0;k<side.n;k++){
    const f=(hash(i*2+d,k)+t*p.speed/s.length)%1;
    const at=along(s,d?1-f:f),pick=hash(k,i*2+d+.5);
    out.push({...at,bearing:(at.bearing+(d?180:0))%360,kind:pick<side.moto?'moto':pick<side.moto+side.heavy?'bus':'car'})
   }
  });
  return out
 }
 const api={SPEED,MAX_SIDE,MIN_ZOOM,shape,plan,along,positions};
 if(typeof document==='undefined')return api;

 // Drawing on the MapLibre map. The Leaflet fallback map has no vehicles.
 const ICON={
  car:'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="40" viewBox="0 0 10 20"><rect x="1" y="1" width="8" height="18" rx="2.6" fill="#eef2f5" stroke="#0b0d10" stroke-width=".9"/><rect x="2.2" y="4" width="5.6" height="3.2" rx=".8" fill="#26303b"/><rect x="2.4" y="13.4" width="5.2" height="2.4" rx=".7" fill="#26303b"/></svg>',
  moto:'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="40" viewBox="0 0 10 20"><rect x="3.4" y="3" width="3.2" height="14" rx="1.6" fill="#ffd23f" stroke="#0b0d10" stroke-width=".8"/><circle cx="5" cy="8.6" r="1.9" fill="#1d2228" stroke="#0b0d10" stroke-width=".5"/></svg>',
  bus:'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="40" viewBox="0 0 10 20"><rect x=".6" y=".4" width="8.8" height="19.2" rx="1.4" fill="#7fb2ff" stroke="#0b0d10" stroke-width=".9"/><rect x="1.8" y="1.8" width="6.4" height="2.6" rx=".6" fill="#22303f"/></svg>'
 };
 const NAME={car:'Car',moto:'Motorcycle',bus:'Truck or bus'};
 let on=localStorage.getItem('atlas-vehicles')?localStorage.getItem('atlas-vehicles')==='on':!matchMedia('(prefers-reduced-motion: reduce)').matches;
 let roads=[],shapes={},last=0,empty=true;
 function button(){
  const b=document.querySelector('#vehicleToggle');
  b.setAttribute('aria-pressed',String(on));b.textContent=on?'Vehicles on':'Vehicles off'
 }
 // Rebuilt whenever readings change; the animation only moves what is planned here.
 function refresh(){
  roads=[];
  if(!on)return;
  for(const k of Object.keys(roadLinks)){
   const i=Number(k),link=roadLinks[k];
   if(!inRegion(i)||offline(i)||!link?.coords?.length)continue;
   const r=reading(i),c=condition(i),traffic=trafficAt(i,r);
   if(!traffic.usable||!traffic.rate)continue;
   const s=shapes[k]||=shape(link.coords);
   const p=plan(r.counts,r.seconds,c&&!c.volume?c.level:'volume',s.length);
   if(p)roads.push({i,s,p,held:!!(traffic.held||c?.held),street:link.name,rate:traffic.rate,level:c?.text})
  }
 }
 function frame(now){
  requestAnimationFrame(frame);
  if(!ready||now-last<60)return;
  last=now;
  const source=map.getSource('vehicles');if(!source)return;
  if(!on||map.getZoom()<MIN_ZOOM||!roads.length){if(!empty){source.setData({type:'FeatureCollection',features:[]});empty=true}return}
  const b=map.getBounds().toArray(),t=now/1000,features=[];
  for(const r of roads){
   if(!r.s.coords.some(([x,y])=>x>=b[0][0]-.002&&x<=b[1][0]+.002&&y>=b[0][1]-.002&&y<=b[1][1]+.002))continue;
   for(const v of positions(r.i,r.s,r.p,t))features.push({type:'Feature',geometry:{type:'Point',coordinates:[v.lng,v.lat]},
    properties:{i:r.i,kind:v.kind,bearing:v.bearing,held:r.held}});
  }
  source.setData({type:'FeatureCollection',features});empty=false
 }
 function setup(){
  for(const [kind,svg] of Object.entries(ICON)){
   const img=new Image(20,40);
   img.onload=()=>{if(!map.hasImage('vehicle-'+kind))map.addImage('vehicle-'+kind,img,{pixelRatio:2})};
   img.src='data:image/svg+xml,'+encodeURIComponent(svg)
  }
  map.addSource('vehicles',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  // Traffic in Indonesia keeps left, so each icon sits left of its direction of travel.
  map.addLayer({id:'vehicles',type:'symbol',source:'vehicles',minzoom:MIN_ZOOM,layout:{'icon-image':['concat','vehicle-',['get','kind']],
   'icon-rotate':['get','bearing'],'icon-rotation-alignment':'map','icon-pitch-alignment':'map','icon-allow-overlap':true,'icon-ignore-placement':true,
   'icon-offset':[-9,0],'icon-size':['interpolate',['linear'],['zoom'],14,.45,16,.8,18,1.3,19,1.7]},
   paint:{'icon-opacity':['case',['==',['get','held'],true],.45,1]}});
  map.on('mouseenter','vehicles',()=>{map.getCanvas().style.cursor='pointer'});
  map.on('mousemove','vehicles',e=>{
   const p=e.features[0].properties,r=roads.find(x=>x.i===p.i);
   if(r&&tip)tip.setLngLat(e.lngLat).setText(NAME[p.kind]+' · '+r.street+' · '+r.rate+'/min'+(r.level?' · '+r.level:'')+(r.held?' · last reading':'')+' · from '+title(r.i)).addTo(map)
  });
  map.on('mouseleave','vehicles',()=>{map.getCanvas().style.cursor='';tip?.remove()});
  requestAnimationFrame(frame)
 }
 document.querySelector('#vehicleToggle').onclick=()=>{
  on=!on;localStorage.setItem('atlas-vehicles',on?'on':'off');button();refresh()
 };
 button();
 return {...api,setup,refresh,layer:'vehicles'}
})();
if(typeof module!=='undefined')module.exports=Vehicles;

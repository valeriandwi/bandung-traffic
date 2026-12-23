'use strict';
// What the commute page decides, with no DOM so test_commute.py can run it in Node.
const Jams=(()=>{
 const LIMIT=15*60,RANK={stopped:3,heavy:2,slow:1,moving:0};
 // /status keeps a road reading for up to an hour. Only the last 15 minutes count as current.
 function reading(row,now){
  const r=row?.road;
  if(!r||!Object.hasOwn(RANK,r.level)||!Number.isFinite(r.observed))return null;
  const age=now-r.observed;
  return age>=-10&&age<=LIMIT?{level:r.level,observed:r.observed,age:Math.max(0,age)}:null
 }
 // Cameras with the same street and landmark are one place. table is places.json.
 function places(table){
  const by=new Map();
  for(const [cam,p] of Object.entries(table)){
   const key=p.street+'\n'+p.landmark;
   if(!by.has(key))by.set(key,{street:p.street,landmark:p.landmark,cams:[]});
   by.get(key).cams.push(Number(cam))
  }
  return [...by.values()]
 }
 const better=(a,b)=>!b||RANK[a.level]>RANK[b.level]||RANK[a.level]===RANK[b.level]&&a.observed>b.observed;
 // The worst current reading among a place's cameras, the newest if tied. null when none is current.
 function worst(place,states,now){
  let best=null;
  for(const cam of place.cams){const r=reading(states[cam],now);if(r&&better(r,best))best={...r,cam}}
  return best
 }
 // Heavy and stopped places, one row per street, stopped first and then newest. count is every such street, before the cut.
 function jammed(list,states,now,max=10){
  const byStreet=new Map();
  for(const place of list){
   const r=worst(place,states,now);
   if(!r||RANK[r.level]<RANK.heavy)continue;
   const row={place,...r},old=byStreet.get(place.street);
   if(better(row,old))byStreet.set(place.street,row)
  }
  const all=[...byStreet.values()].sort((a,b)=>RANK[b.level]-RANK[a.level]||b.observed-a.observed);
  return {rows:all.slice(0,max),count:all.length}
 }
 // The time of the newest road reading of any level, however old. A stalled service shows an old time here.
 function newest(states,now){
  let t=null;
  for(const row of Object.values(states)){
   const o=row?.road?.observed;
   if(Object.hasOwn(RANK,row?.road?.level)&&Number.isFinite(o)&&now-o>=-10&&(t===null||o>t))t=o
  }
  return t
 }
 // What the list shows. An unreachable or malformed /status is an error, never "no jams".
 function board(status,list,now=status?.now,max=10){
  if(!status||status.version!==2||!status.states||typeof status.states!=='object'||!Number.isFinite(now))return {kind:'error'};
  const seen=newest(status.states,now),{rows,count}=jammed(list,status.states,now,max);
  if(count)return {kind:'jams',rows,count,seen};
  return {kind:seen!==null&&now-seen<=LIMIT?'empty':'stale',seen}
 }
 const words=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').split(' ')
  .filter(w=>w&&w!=='jalan'&&w!=='jl'&&w!=='cctv');
 // Places matching every word typed, by street, landmark or camera label. labelOf(cam) is the label.
 function find(list,labelOf,query){
  const need=words(query);
  if(!need.length)return null;
  return list.filter(p=>{
   const hay=words([p.street,p.landmark,...p.cams.map(labelOf)].join(' ')).join(' ');
   return need.every(w=>hay.includes(w))
  })
 }
 // Search results: places with a current reading first (worst first, then newest), then the others by street.
 function results(list,states,now,labelOf,query,max=20){
  const found=find(list,labelOf,query);
  if(!found)return null;
  const rows=found.map(place=>({place,...worst(place,states,now)}));
  rows.sort((a,b)=>(b.level?1:0)-(a.level?1:0)||(a.level&&(RANK[b.level]-RANK[a.level]||b.observed-a.observed))||a.place.street.localeCompare(b.place.street)||a.place.landmark.localeCompare(b.place.landmark));
  return {rows:rows.slice(0,max),count:rows.length}
 }
 // A landmark that only repeats its street ("Jalan Braga", "Braga") is left out.
 const repeats=p=>{const s=words(p.street);return words(p.landmark).every(w=>s.includes(w))};
 // Vehicles per minute from one camera's latest window, only while that window is current. null when there is none.
 function rate(row,now){
  const total=row?.counts?.reduce((a,b)=>a+b,0),age=now-row?.sourceTime;
  if(!total||!(row.seconds>=12)||!(age>=-10&&age<=LIMIT))return null;
  return Math.max(1,Math.round(total*60/row.seconds))
 }
 return {LIMIT,reading,places,worst,jammed,newest,board,find,results,repeats,rate}
})();
if(typeof module!=='undefined')module.exports=Jams;

'use strict';
let queued=new Set();
let id=0,states={},cams=[],connected=false,filter='all',offset=0;
const saved=new Set(JSON.parse(localStorage.getItem('atlas-favorites')||'[]'));
const text=(q,s)=>$(q).textContent=s,hide=(q,b)=>$(q).hidden=b;
const title=i=>cams[i].cctv_name.replace(/^CCTV\s+/i,'').toLowerCase().replace(/\b\w/g,x=>x.toUpperCase());
const streetName=i=>roadLinks[i]?.name?.replace(/^Jalan\s+/i,'Jl. ')||title(i);
const sum=a=>a.reduce((x,y)=>x+y,0);
const modal=$('dialog');
const clock=()=>text('#clock',new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Jakarta'})+' WIB');
clock();setInterval(clock,1000);

// Viewing a feed is local to this tab. Counts only come from scheduled measurements.
function syncPlayer(){
 if(!panelOpen()||$('#cameraDetail').hidden||document.hidden||!cams[id])Player.stop();
 else Player.watch(id,cams[id]);
}
function setPanel(open,keepPlayer){
 $('aside').hidden=!open;hide('#openPanel',open);
 document.body.classList.toggle('panelClosed',!open);
 if(!keepPlayer)syncPlayer();
 scheduleTags();
}
$('#closePanel').onclick=()=>{closeSite(true);setPanel(false);if(mobile())window.scrollTo(0,0)};
function overview(){
 hide('#overview',false);hide('#cameraDetail',true);backTo=null;
 setPanel(true);$('aside').scrollTop=0;
}
$('#backToReadings').onclick=overview;
$('#openPanel').onclick=()=>{overview();if(mobile())$('aside').scrollIntoView()};
document.addEventListener('visibilitychange',syncPlayer);
window.addEventListener('pagehide',Player.stop);
window.addEventListener('pageshow',e=>{if(e.persisted)syncPlayer()});
$('#help').onclick=()=>modal.showModal();
$('#close').onclick=()=>modal.close();
// The data panel opens from the help, from the daily report and directly at /atlas#data.
const about=$('#data');
document.querySelectorAll('.dataOpen').forEach(b=>b.onclick=()=>about.showModal());
$('#dataClose').onclick=()=>about.close();
$('#dataHelp').onclick=()=>{about.close();modal.showModal()};
about.onclose=()=>{if(location.hash==='#data')history.replaceState(null,'',location.pathname+location.search)};
const openFromHash=()=>{if(location.hash==='#data'&&!about.open)about.showModal()};
openFromHash();addEventListener('hashchange',openFromHash);
function currentTime(){return Date.now()/1000+offset}
const FRESH=45, MAP_LIMIT=15*60, HISTORY_LIMIT=60*60, VOLUME_SECONDS=12;
const ago=s=>s<90?tr('ago.s',{n:Math.max(0,Math.round(s))}):s<5400?tr('ago.m',{n:Math.round(s/60)}):tr('ago.h',{n:Math.round(s/3600)});
// Keep the last usable sample across polling gaps and the start of the next turn.
// Only video timestamps determine expiry. Receiving the same row never extends it.
const lastReadings=new Map();
function rememberReadings(){
 const now=currentTime();
 for(const [i,r] of lastReadings)if(now-r.sourceTime>HISTORY_LIMIT)lastReadings.delete(i);
 for(const [key,r] of Object.entries(states)){
  const i=Number(key),previous=lastReadings.get(i);
  if(!r.counts||!Number.isFinite(r.sourceTime)||r.status==='unavailable')continue;
  const age=now-r.sourceTime;
  if(age< -10||age>HISTORY_LIMIT||r.sourceTime<previous?.sourceTime)continue;
  const newRoad=r.road?.observed>=r.sourceTime-FRESH&&(!previous||r.road.observed>previous.sourceTime);
  if(r.seconds>=VOLUME_SECONDS||newRoad)lastReadings.set(i,r);
 }
}
function reading(i){
 if(offline(i))return {};
 const r=states[i]||{},last=lastReadings.get(i),now=currentTime();
 const age=now-r.sourceTime;
 if(connected&&age>=-10&&age<=FRESH){
  if(!last||last===r||now-last.sourceTime>MAP_LIMIT)return r;
  // A partial sample with no new estimate shouldn't erase the last useful result.
  if(!r.counts&&r.road?.observed>last.sourceTime)return r;
 }
 if(last&&now-last.sourceTime<=MAP_LIMIT&&now-last.sourceTime>=-10){
  return {...last,status:'held',age:now-last.sourceTime,previous:last!==r}
 }
 return {}
}
function showPrevious(i,current){
 const r=lastReadings.get(i),age=currentTime()-r?.sourceTime;
 const show=r&&!current.counts&&age>=-10&&age<=HISTORY_LIMIT;
 hide('#previousReading',!show);
 if(!show)return;
 const bits=[tr('last.reading'),ago(age)];
 const road=r.road,roadAge=currentTime()-road?.observed;
 if(roadKey[road?.level]&&roadAge>=-10&&roadAge<=HISTORY_LIMIT){
  bits.push(roadKey[road.level][0]+' ('+ago(roadAge)+')');
 }
 if(r.seconds>=VOLUME_SECONDS)bits.push(tr('per.min',{n:trafficAt(i,r).rate}));
 text('#previousReading',bits.join(' · '));
}
function trafficAt(i,r=reading(i)){
 const usable=!!r.counts&&r.status!=='unavailable',held=r.status==='held',age=held?ago(r.age):'';
 const total=usable?sum(r.counts):0;
 const rate=usable&&r.seconds>=VOLUME_SECONDS?(total?Math.max(1,Math.round(total*60/r.seconds)):0):null;
 const tier=rate===null||rate===0?0:rate<20?1:rate<50?2:3;
 const color=['#959da6','#58e1af','#ffb547','#ff7069'][tier];
 const desc=rate===null?tr('no.rate'):!total?tr('no.crossings'):['',tr('vol.low'),tr('vol.mid'),tr('vol.high')][tier];
 const time=usable&&r.stamp?r.stamp.slice(0,10)+' '+r.stamp.slice(11,16)+' WIB':'';
 const note=(rate===null?tr('no.rate'):tr('per.min',{n:rate}))+(held?' · '+age:time?' · '+time:'');
 return {rate,color,tier,desc,held,age,note,usable}
}
function updateRegionCount(){
 const ids=cams.map((c,i)=>i).filter(i=>inRegion(i));
 const levels=ids.map(i=>condition(i)?.level);
 text('#listToggle',levels.filter(l=>Labels.passes(statuses,l)).length);
 for(const b of document.querySelectorAll('[data-status]'))b.querySelector('b').textContent=levels.filter(l=>l===b.dataset.status).length;
 return ids
}

const activity={
 measured:i=>trafficAt(i).usable,
 counting:i=>!offline(i)&&['sampling','tracking'].includes(states[i]?.status)&&!!states[i].counts,
 queued:i=>queued.has(i)&&!offline(i),
 failed:offline
};
function dashboard(){
 const eligible=cams.map((_,i)=>i).filter(i=>inRegion(i)&&!cams[i].external);
 const measured=eligible.filter(activity.measured);
 text('#scope',eligible.length?tr('activity.n',{n:eligible.length}):tr('providers'));
 for(const b of document.querySelectorAll('[data-directory]')){
  const key=b.dataset.directory;
  const count=key==='measured'?measured.length:eligible.filter(activity[key]).length;
  b.querySelector('b').textContent=connected?count:'—';
  b.disabled=!connected||!eligible.length;
 }
 text('#capacity',!eligible.length?tr('capacity.video'):connected?
  tr('capacity',{off:eligible.filter(offline).length,held:measured.filter(i=>reading(i).status==='held').length}):'');
 const box=$('#readings');
 const ids=measured.map(i=>({i,time:reading(i).sourceTime})).sort((a,b)=>b.time-a.time).slice(0,6).map(item=>item.i);
 const buttons=new Map(Array.from(box.children,b=>[Number(b.dataset.i),b]));
 for(const [pos,i] of ids.entries()){
  let b=buttons.get(i);
  if(!b){
   b=document.createElement('button');b.dataset.i=i;b.onclick=()=>choose(i);
   const name=document.createElement('span');name.textContent=streetName(i);name.title=title(i);
   name.append(document.createElement('small'));b.append(name,document.createElement('b'));
  }
  if(box.children[pos]!==b)box.insertBefore(b,box.children[pos]||null);
  const road=roadMode&&condition(i),v=trafficAt(i);
  b.querySelector('small').textContent=ago(road?road.age:currentTime()-reading(i).sourceTime);
  b.querySelector('b').textContent=offline(i)?tr('offline'):road?road.text:v.rate!==null?tr('rate.short',{n:v.rate}):tr('n.crossings',{n:sum(reading(i).counts)});
  b.style.setProperty('--tone',road?.color||v.color);
 }
 while(box.children.length>ids.length)box.lastChild.remove();
}
function list(){
 const q=$('#query').value.trim().toLowerCase();
 const ids=cams.map((c,i)=>i).filter(i=>{
  const c=cams[i];
  if(!inRegion(i)||!passes(i)||![c.cctv_name,c.dinas,c.region,roadLinks[i]?.name].join(' ').toLowerCase().includes(q))return false;
  return filter==='all'||filter==='saved'&&saved.has(i)||activity[filter]?.(i)
 });
 text('#found',ids.length===1?tr('found.1',{n:1}):tr('found.n',{n:ids.length}));
 const box=$('#list');box.replaceChildren();
 const places=q&&filter==='all'?sites.filter(p=>(p.name+' '+p.area).toLowerCase().includes(q)):[];
 if(places.length){
  $('#found').textContent+=' · '+tr(places.length===1?'landmarks.1':'landmarks.n',{n:places.length});
  for(const p of places){
   const b=landmarkResult(p);b.className='placeResult';box.append(b)
  }
 }
 for(const i of ids){
  const b=document.createElement('button'),s=document.createElement('span');
  b.textContent=(saved.has(i)?'★ ':'')+title(i);
  const road=roadMode&&condition(i),v=trafficAt(i);
  const label=offline(i)?tr('offline'):road?road.text:v.rate!==null?tr('rate.short',{n:v.rate}):'';
  s.textContent=[roadLinks[i]?.name||cams[i].region,label,road?.held?ago(road.age):!road&&v.held?v.age:'',mapped(i)?'':tr('no.coords')].filter(Boolean).join(' · ');
  b.append(s);b.onclick=()=>choose(i);box.append(b)
 }
 if(!ids.length&&!places.length)box.textContent=tr('list.none');
}
function dropdown(on){hide('.dropdown',!on);if(on)list()}
$('#region').onchange=()=>{
 $('#query').value='';filter='all';document.querySelectorAll('#filters button').forEach(b=>b.classList.toggle('on',b.dataset.f==='all'));
 const ids=updateRegionCount();
 if(!ids.includes(id)&&ids.length){id=ids[0];overview()}
 render();
 refreshMap();city();dropdown(true)
};
$('#query').oninput=$('#query').onfocus=()=>dropdown(true);
$('#listToggle').onclick=()=>dropdown($('.dropdown').hidden);$('#done').onclick=()=>dropdown(false);
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#explore'))dropdown(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape')dropdown(false)});
document.querySelectorAll('#filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.f;$('#filters .on').classList.remove('on');b.classList.add('on');list()});
document.querySelectorAll('[data-directory]').forEach(b=>b.onclick=()=>{
 $('#query').value='';
 const tab=$('#filters [data-f="'+b.dataset.directory+'"]');
 tab.click();hide('.dropdown',false);$('#list').scrollTop=0;
 if(mobile())window.scrollTo(0,0);
 tab.focus({preventScroll:true})
});
$('#save').onclick=()=>{if(saved.has(id))saved.delete(id);else saved.add(id);localStorage.setItem('atlas-favorites',JSON.stringify([...saved]));render()};

// `from` is the landmark whose list the camera was picked from, so the camera can lead back to it.
function choose(i,from){
 if(!cams[i])return;
 id=Number(i);dropdown(false);$('#query').value='';backTo=from||null;closeSite();
 hide('#overview',true);hide('#cameraDetail',false);
 render();setPanel(true);refreshMap();center(id);
 $('aside').scrollTop=0;
 if(mobile())$('aside').scrollIntoView({block:'start'});
}
function render(){
 updateRegionCount();dashboard();
 const cam=cams[id],r=reading(id),volume=trafficAt(id),counts=r.counts;
 text('#provider',cam.region==='Kota Bandung'?'Pelindung Bandung':cam.region+' · '+tr('open.player'));
 $('#provider').href=cam.source||'https://pelindung.bandung.go.id/';
 text('#agency',cams[id].dinas+'  /  CCTV');text('#name',title(id));text('#save',saved.has(id)?'★':'☆');$('#save').setAttribute('aria-pressed',String(saved.has(id)));
 text('#coords',mapped(id)?at(id).reverse().map(v=>v.toFixed(5)).join(', '):tr('coords.none'));
 hide('#center',!mapped(id));
 showPrevious(id,r);
 text('#when',cam.external?tr('when.provider'):counts&&r.stamp?tr('when.last',{day:r.stamp.slice(0,10),time:r.stamp.slice(11,19)}):offline(id)?tr('cam.unavailable'):lastReadings.has(id)?tr('when.none'):tr('when.wait'));
 hide('#volumeCard',!counts);
 if(counts){
  text('#rate',volume.rate===null?'—':volume.rate);
  text('#level',volume.rate===null?tr('sampling'):volume.desc);
  $('#volumeCard').style.setProperty('--volume',volume.color);
  $('#volumeCard').dataset.tier=String(volume.tier);
 }
 hide('#stats',!counts);if(counts){
  text('#total',sum(counts));text('#duration',tr('measured.s',{n:r.seconds}));
  const names=[tr('type.twoWheelers'),tr('type.cars'),tr('type.trucks'),tr('type.buses')];
  $('tbody').innerHTML=names.map((n,j)=>'<tr><td>'+n+'</td><td>'+(counts[j]+counts[j+4])+'</td></tr>').join('');
  text('#caption',tr('caption'))
 }
 const shown=cams.map((_,i)=>i).filter(i=>mapped(i)&&inRegion(i));
 // The key ignores the congestion filter, so its tags don't move under the pointer.
 hide('#offlineKey',!shown.some(offline));
 hide('#heldKey',!shown.some(faded));
 text('#coverage',tr('coverage',{n:shown.filter(i=>trafficAt(i).usable).length}));
 text('#samplePeriod',tr('period'));
 showRoads();refreshSite();
 hide('#backToLandmark',!backTo);if(backTo)text('#backToLandmark','‹ '+backTo.name);
}
async function call(path){
 const r=await fetch(path,{signal:AbortSignal.timeout(6000)});
 if(!r.ok)throw Error('Request failed ('+r.status+')');
 return r
}
let latest='';
async function refreshStatus(){
 try{
  const s=await (await call('/status')).json();
  if(!s.states||s.version!==2)throw Error();
  offset=s.now-Date.now()/1000;
  states=s.states;queued=new Set(s.queued);connected=true;updateAvailability();
 }catch{
  states={};queued.clear();connected=false;
 }finally{
  setTimeout(refreshStatus,3000)
 }
 rememberReadings();
 const sig=cams.map((_,i)=>{
  const r=reading(i),road=condition(i);
  return [offline(i),queued.has(i),states[i]?.status,r.status,trafficAt(i,r).rate,road?.level,road?.held].join('/')
 }).join('|');
 if(latest!==sig){refreshMap();latest=sig}
 else scheduleTags();
 if(!$(".dropdown").hidden)list();
 render()

}
async function start(){
 cams=await (await fetch('cameras.json')).json();
 try{
  const links=await (await fetch('road-links.json')).json();
  if(!Array.isArray(links))roadLinks=links;
 }catch{}
 const camera=new URLSearchParams(location.search).get('camera');
 const open=camera!==null&&/^\d+$/.test(camera)&&!!cams[Number(camera)]&&!cams[Number(camera)].skip;
 if(open)id=Number(camera);
 hide('#overview',open);hide('#cameraDetail',!open);
 render();setPanel(true);initMap();refreshStatus();
}
start().catch(e=>{console.error(e);hide('#notice',false);text('#notice',tr('load.err'))});

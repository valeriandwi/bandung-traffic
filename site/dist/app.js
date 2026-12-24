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
function setPanel(open){
 $('aside').hidden=!open;hide('#openPanel',open);
 document.body.classList.toggle('panelClosed',!open);
 syncPlayer();scheduleTags();
}
$('#closePanel').onclick=()=>{setPanel(false);if(mobile())window.scrollTo(0,0)};
function overview(){
 hide('#overview',false);hide('#cameraDetail',true);
 setPanel(true);$('aside').scrollTop=0;
}
$('#backToReadings').onclick=overview;
$('#openPanel').onclick=()=>{overview();if(mobile())$('aside').scrollIntoView()};
document.addEventListener('visibilitychange',syncPlayer);
window.addEventListener('pagehide',Player.stop);
window.addEventListener('pageshow',e=>{if(e.persisted)syncPlayer()});
$('#help').onclick=()=>modal.showModal();
$('#close').onclick=()=>modal.close();
function currentTime(){return Date.now()/1000+offset}
const FRESH=45, MAP_LIMIT=15*60, HISTORY_LIMIT=60*60, VOLUME_SECONDS=12;
const ago=s=>s<90?Math.max(0,Math.round(s))+' s':s<5400?Math.round(s/60)+' min':Math.round(s/3600)+' h';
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
 const bits=['Last reading',ago(age)+' ago'];
 const road=r.road,roadAge=currentTime()-road?.observed;
 if(roadKey[road?.level]&&roadAge>=-10&&roadAge<=HISTORY_LIMIT){
  bits.push(roadKey[road.level][0]+' ('+ago(roadAge)+' ago)');
 }
 if(r.seconds>=VOLUME_SECONDS)bits.push(trafficAt(i,r).rate+' crossings/min');
 text('#previousReading',bits.join(' · '));
}
function trafficAt(i,r=reading(i)){
 const usable=!!r.counts&&r.status!=='unavailable',held=r.status==='held',age=held?ago(r.age):'';
 const total=usable?sum(r.counts):0;
 const rate=usable&&r.seconds>=VOLUME_SECONDS?(total?Math.max(1,Math.round(total*60/r.seconds)):0):null;
 const tier=rate===null||rate===0?0:rate<20?1:rate<50?2:3;
 const color=['#959da6','#58e1af','#ffb547','#ff7069'][tier];
 const desc=rate===null?'No rate':!total?'No crossings':['','Low volume','Moderate','High volume'][tier];
 const time=usable&&r.stamp?r.stamp.slice(0,10)+' '+r.stamp.slice(11,16)+' WIB':'';
 const note=(rate===null?'No rate':rate+' crossings/min')+(held?' · '+age+' ago':time?' · '+time:'');
 return {rate,color,tier,desc,held,age,note,usable}
}
function updateRegionCount(){
 const ids=cams.map((c,i)=>i).filter(i=>inRegion(i));
 text('#listToggle',ids.length);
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
 text('#scope',eligible.length?'Camera activity · '+eligible.length:'Provider cameras');
 for(const b of document.querySelectorAll('[data-directory]')){
  const key=b.dataset.directory;
  const count=key==='measured'?measured.length:eligible.filter(activity[key]).length;
  b.querySelector('b').textContent=connected?count:'—';
  b.disabled=!connected||!eligible.length;
 }
 text('#capacity',!eligible.length?'Live video only':connected?
  eligible.filter(offline).length+' offline · '+measured.filter(i=>reading(i).status==='held').length+' from earlier visits':'');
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
  b.querySelector('small').textContent=ago(road?road.age:currentTime()-reading(i).sourceTime)+' ago';
  b.querySelector('b').textContent=offline(i)?'Offline':road?road.text:v.rate!==null?v.rate+'/min':sum(reading(i).counts)+' crossings';
  b.style.setProperty('--tone',road?.color||v.color);
 }
 while(box.children.length>ids.length)box.lastChild.remove();
}
function list(){
 const q=$('#query').value.trim().toLowerCase();
 const ids=cams.map((c,i)=>i).filter(i=>{
  const c=cams[i];
  if(!inRegion(i)||![c.cctv_name,c.dinas,c.region,roadLinks[i]?.name].join(' ').toLowerCase().includes(q))return false;
  return filter==='all'||filter==='saved'&&saved.has(i)||activity[filter]?.(i)
 });
 text('#found',ids.length+(ids.length===1?' camera':' cameras'));
 const box=$('#list');box.replaceChildren();
 const places=q&&filter==='all'?sites.filter(p=>(p.name+' '+p.area).toLowerCase().includes(q)):[];
 if(places.length){
  $('#found').textContent+=' · '+places.length+' landmark'+(places.length===1?'':'s');
  for(const p of places){
   const b=landmarkResult(p);b.className='placeResult';box.append(b)
  }
 }
 for(const i of ids){
  const b=document.createElement('button'),s=document.createElement('span');
  b.textContent=(saved.has(i)?'★ ':'')+title(i);
  const road=roadMode&&condition(i),v=trafficAt(i);
  const label=offline(i)?'Offline':road?road.text:v.rate!==null?v.rate+'/min':'';
  s.textContent=[roadLinks[i]?.name||cams[i].region,label,road?.held?ago(road.age)+' ago':!road&&v.held?v.age+' ago':'',mapped(i)?'':'No coordinates'].filter(Boolean).join(' · ');
  b.append(s);b.onclick=()=>choose(i);box.append(b)
 }
 if(!ids.length&&!places.length)box.textContent='No cameras match this filter.';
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

function choose(i){
 if(!cams[i])return;
 id=Number(i);dropdown(false);$('#query').value='';
 hide('#overview',true);hide('#cameraDetail',false);
 render();setPanel(true);refreshMap();center(id);
 $('aside').scrollTop=0;
 if(mobile())$('aside').scrollIntoView({block:'start'});
}
function render(){
 dashboard();
 const cam=cams[id],r=reading(id),volume=trafficAt(id),counts=r.counts;
 text('#provider',cam.region==='Kota Bandung'?'Pelindung Bandung':cam.region+' · Open player');
 $('#provider').href=cam.source||'https://pelindung.bandung.go.id/';
 text('#agency',cams[id].dinas+'  /  CCTV');text('#name',title(id));text('#save',saved.has(id)?'★':'☆');
 text('#coords',mapped(id)?at(id).reverse().map(v=>v.toFixed(5)).join(', '):'Coordinates unavailable');
 hide('#center',!mapped(id));
 showPrevious(id,r);
 text('#when',cam.external?'Provider video only':counts&&r.stamp?'Last reading · '+r.stamp.slice(0,10)+' · '+r.stamp.slice(11,19)+' WIB':offline(id)?'Camera unavailable':lastReadings.has(id)?'No current reading':'Awaiting next traffic reading');
 hide('#volumeCard',!counts);
 if(counts){
  text('#rate',volume.rate===null?'—':volume.rate);
  text('#level',volume.rate===null?'Sampling':volume.desc);
  $('#volumeCard').style.setProperty('--volume',volume.color);
  $('#volumeCard').dataset.tier=String(volume.tier);
 }
 hide('#stats',!counts);if(counts){
  text('#total',sum(counts));text('#duration',r.seconds+' s measured');
  const names=['Two-wheelers','Cars','Trucks','Buses'];
  $('tbody').innerHTML=names.map((n,j)=>'<tr><td>'+n+'</td><td>'+(counts[j]+counts[j+4])+'</td></tr>').join('');
  text('#caption','Estimates update on scheduled visits. Dense traffic can hide vehicles.')
 }
 const shown=cams.map((_,i)=>i).filter(i=>mapped(i)&&inRegion(i));
 hide('#offlineKey',!shown.some(offline));
 hide('#heldKey',!shown.some(faded));
 text('#coverage',shown.filter(i=>trafficAt(i).usable).length+' measured');
 text('#samplePeriod','Latest traffic readings');
 showRoads();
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
 updateRegionCount();render();setPanel(true);initMap();refreshStatus();
}
start().catch(e=>{console.error(e);hide('#notice',false);text('#notice','Could not load the atlas. Refresh the page.')});

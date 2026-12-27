'use strict';
let queued=new Set(),passSeconds=0;
let id=0,states={},cams=[],connected=false,filter='all',offset=0;
const saved=new Set();
const text=(q,s)=>$(q).textContent=s,hide=(q,b)=>$(q).hidden=b;
const title=i=>cams[i].cctv_name.replace(/^CCTV\s+/i,'').toLowerCase().replace(/\b\w/g,x=>x.toUpperCase());
const streetName=i=>roadLinks[i]?.name?.replace(/^Jalan\s+/i,'Jl. ')||title(i);
const sum=a=>a.reduce((x,y)=>x+y,0);
const modal=$('dialog');
const clock=()=>text('#clock',new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Jakarta'})+' WIB');
clock();setInterval(clock,1000);

// Viewing a feed is local to this tab. Counts only come from scheduled measurements.
function syncPlayer(){
 if(site||navigator.onLine===false||!panelOpen()||$('#cameraDetail').hidden||document.hidden||!cams[id]||
    mobile()&&document.body.dataset.sheet==='mini')Player.stop();
 else Player.watch(id,cams[id]);
}
function setPanel(open){
 $('aside').hidden=!open;hide('#openPanel',open);
 document.body.classList.toggle('panelClosed',!open);
 syncPlayer();
 scheduleTags();
}
$('#closePanel').onclick=()=>{
 if(site){closeSite(true);return}
 setPanel(false);View.link();View.resize()
};
function overview(){
 hide('#overview',false);hide('#cameraDetail',true);backTo=null;
 setPanel(true);View.present('overview');Insights.refresh();View.link();
}
$('#backToReadings').onclick=overview;
$('#openPanel').onclick=overview;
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
const zeroMessages={checking:tr('zero.checking'),quality:tr('zero.quality'),motion:tr('zero.motion')};
function rememberReadings(){
 const now=currentTime();
 for(const [i,r] of lastReadings)if(now-r.sourceTime>HISTORY_LIMIT)lastReadings.delete(i);
 for(const [key,r] of Object.entries(states)){
  const i=Number(key),previous=lastReadings.get(i);
  if(r.quality?.reason==='frozen'){lastReadings.delete(i);continue}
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
 if(r.zeroReason&&age>=-10&&age<=MAP_LIMIT&&(!last||r.road?.observed>last.sourceTime))return r;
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
 const time=usable&&Number.isFinite(r.sourceTime)?ago(currentTime()-r.sourceTime):'';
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
 measured:i=>trafficAt(i).rate!==null||!!condition(i),
 counting:i=>!offline(i)&&['sampling','tracking'].includes(states[i]?.status)&&(!!states[i].counts||states[i].zeroReason==='checking'),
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
 const total=eligible.length;
 hide('#measurement',!connected||!total);
 if(total&&connected){
  const held=measured.filter(i=>reading(i).status==='held').length,fresh=measured.length-held;
  const bars=document.querySelectorAll('.sampleBar i');
  bars[0].style.width=100*fresh/total+'%';
  bars[1].style.width=100*held/total+'%';
  text('#sampleBreakdown',tr('sample.split',{fresh,held,pct:measured.length&&measured.length*100<total?'<1':Math.round(100*measured.length/total)}));
 }
 text('#capacity',!total?tr('capacity.video'):connected?
  tr('capacity',{off:eligible.filter(offline).length,missing:total-measured.length}):tr('status.wait'));
 const box=$('#readings');
 const ids=measured.filter(i=>roadMode||trafficAt(i).usable).map(i=>({i,time:(roadMode&&condition(i)?.observed)||reading(i).sourceTime})).sort((a,b)=>b.time-a.time).slice(0,6).map(item=>item.i);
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
// Build the directory index once. Queries and filters never hit the service.
const normalizeStreet=value=>value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'')
 .replace(/[^a-z0-9]+/g,' ').replace(/\b(?:jalan|jl|jln)\b/g,' ').replace(/\bdjuanda\b/g,'juanda')
 .replace(/\b(?:simpang|perempatan)\b/g,'simpang').replace(/\s+/g,' ').trim();
let directory=[];
function nearWord(x,y){
 // One insertion, deletion, substitution or transposed pair on longer words.
 if(x.length<5||Math.abs(x.length-y.length)>1)return false;
 if(x.length>y.length)[x,y]=[y,x];
 let i=0;
 while(i<x.length&&x[i]===y[i])i++;
 if(x.length!==y.length)return x.slice(i)===y.slice(i+1);
 return x.slice(i+1)===y.slice(i+1)||
  (x[i]===y[i+1]&&x[i+1]===y[i]&&x.slice(i+2)===y.slice(i+2));
}
function list(){
 const q=normalizeStreet($('#query').value),tokens=q.split(' ');
 const subset=cams.map((c,i)=>i).filter(i=>inRegion(i)&&passes(i)&&
  (filter==='all'||filter==='saved'&&saved.has(i)||activity[filter]?.(i)));
 const ids=subset.filter(i=>tokens.every(t=>directory[i].text.includes(t)));
 const suggest=!ids.length&&tokens.some(t=>t.length>=5);
 if(suggest)for(const i of subset){
  const {text,words}=directory[i];
  if(tokens.every(t=>text.includes(t)||words.some(w=>nearWord(t,w))))ids.push(i);
 }
 text('#found',ids.length===1?tr('found.1',{n:1}):tr('found.n',{n:ids.length}));
 const box=$('#list');box.replaceChildren();
 const places=q&&filter==='all'?sites.filter(p=>tokens.every(t=>normalizeStreet(p.name+' '+p.area).includes(t))):[];
 const onMap=ids.filter(mapped).length,external=ids.filter(i=>cams[i].external).length;
 text('#directorySummary',tr('dir.note',{onMap,list:ids.length-onMap,external}));
 if(suggest&&ids.length)text('#found',tr('suggested',{n:ids.length}));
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
  s.textContent=[roadLinks[i]?.name||cams[i].region,label,road?ago(road.age):v.usable?ago(currentTime()-reading(i).sourceTime):'',mapped(i)?'':tr('no.coords')].filter(Boolean).join(' · ');
  b.append(s);b.onclick=()=>choose(i);box.append(b)
 }
 if(!ids.length&&!places.length)box.textContent=tr('list.none');
}
function dropdown(on){
 hide('.dropdown',!on);$('#explore').classList.toggle('searchOpen',on);
 if(on){View.layers(false);list()}
}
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
 tab.click();dropdown(true);$('#list').scrollTop=0;
 if(mobile())window.scrollTo(0,0);
 tab.focus({preventScroll:true})
});
$('#save').onclick=Insights.toggleFavorite;

// `from` is the landmark whose list the camera was picked from, so the camera can lead back to it.
function choose(i,from){
 if(!cams[i])return;
 closeSite(false,true);id=Number(i);dropdown(false);$('#query').value='';$('#query').blur();backTo=from||null;
 if(!inRegion(id))$('#region').value='';
 hide('#overview',true);hide('#cameraDetail',false);
 setPanel(true);View.present('camera');render();refreshMap();center(id);View.link();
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
 const when=Number.isFinite(r.sourceTime)?new Date((r.sourceTime+7*3600)*1000).toISOString():'';
 text('#when',cam.external?tr('when.provider'):counts&&when?tr('when.last',{day:when.slice(0,10),time:when.slice(11,19)}):offline(id)?tr('sample.recheck'):lastReadings.has(id)?tr('when.none'):tr('when.wait'));
 const badge=$('#readingState');
 badge.hidden=!!cam.external;
 const previous=r.status==='held',running=activity.counting(id);
 badge.dataset.mode=previous?'held':counts?'fresh':'waiting';
 const age=counts?ago(currentTime()-r.sourceTime):'';
 const status=!connected?tr('status.wait'):previous?tr('sample.old',{age}):counts?tr('sample.new',{age}):
  offline(id)?tr('sample.off'):states[id]?.status==='unavailable'?tr('sample.retry'):tr('sampling.wait');
 // A previous complete pass is only a rough guide. Do not promise a
 // countdown on first visit, after a missed turn or for an offline feed.
 const pass=passSeconds>=60&&queued.has(id)&&!offline(id)&&!running;
 const expected=(lastReadings.get(id)?.sourceTime||0)+passSeconds-currentTime();
 const next=expected>0&&expected<=passSeconds?tr('sample.next',{n:Math.ceil(expected/60)}):
  tr('sample.pass',{n:Math.round(passSeconds/60)});
 const zero=states[id]?.zeroReason;
 const warning=connected&&!offline(id)&&zero&&currentTime()-states[id].sourceTime<=MAP_LIMIT?zeroMessages[zero]:'';
 badge.textContent=warning?(previous?status+' · ':'')+warning:status+(pass?' · '+next:'');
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
 showRoads();refreshSite();View.nearby();
 Insights.refresh();
 hide('#backToLandmark',!backTo);if(backTo)text('#backToLandmark','‹ '+backTo.name);
}
async function call(path){
 const r=await fetch(path,{signal:AbortSignal.timeout(6000)});
 if(!r.ok)throw Error('Request failed ('+r.status+')');
 return r
}
let latest='',revision='',pollTimer,polling=false,failures=0;
function applyStatus(s){
 if(!s.states||s.version!==2||!Number.isFinite(s.now))throw Error('Invalid snapshot');
 if(s.base){
  if(s.base!==revision)throw Error('Missing snapshot');
  for(const i of s.removed)delete states[i];
  Object.assign(states,s.states)
 }else states=s.states;
 if(!s.base||s.queued)queued=new Set(s.queued);
 revision=s.revision||'';
 offset=s.now-Date.now()/1000;
 passSeconds=s.passSeconds||0;
 connected=true;updateAvailability()
}
async function refreshStatus(){
 clearTimeout(pollTimer);
 if(document.hidden||navigator.onLine===false||polling)return;
 polling=true;
 try{
  const path='/status?since='+encodeURIComponent(revision||'0');
  const data=await (await call(path)).json();
  if(navigator.onLine===false)return;
  applyStatus(data);
  failures=0
 }catch{
  revision='';states={};queued.clear();connected=false;
  failures=Math.min(4,failures+1)
 }finally{
  polling=false;
  // One timer per visible tab. Idle dashboards and failing connections back off.
  const slow=!!navigator.connection?.saveData||(!queued.size&&!Object.keys(states).length);
  const interval=failures?Math.min(30000,3000*2**failures):slow?6000:3000;
  if(!document.hidden&&navigator.onLine!==false)pollTimer=setTimeout(refreshStatus,interval)
 }
 rememberReadings();
 AtlasPWA.remember();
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
 for(const option of $('#region').options){
  const count=cams.filter(c=>!c.skip&&(!option.value||c.region===option.value)).length;
  option.textContent=option.textContent.split(' · ')[0]+' · '+count;
 }
 directory=cams.map((c,i)=>{
  const text=normalizeStreet([c.cctv_name,c.dinas,c.region,roadLinks[i]?.name].join(' '));
  return {text,words:text.split(' ')};
 });
 Insights.init();
 AtlasPWA.remember();
 addEventListener('offline',()=>{
  clearTimeout(pollTimer);connected=false;revision='';latest='';
  states={};queued.clear();lastReadings.clear();
  Player.stop();refreshMap();render()
 });
 addEventListener('online',()=>{syncPlayer();refreshStatus()});
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden)clearTimeout(pollTimer);else refreshStatus()
 });
 View.start();
 initMap().catch(()=>{hide('#notice',false);text('#notice',tr('load.err'))});
 refreshStatus();
}
start().catch(e=>{console.error(e);hide('#notice',false);text('#notice',tr('load.err'))});

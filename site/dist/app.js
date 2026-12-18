'use strict';
let past=false;
let overview=null,paused=false,showSaved=false,retryAt=0,receivedAt=0,offset=0;
let id=68,states={},cams=[],lines={},connected=false,rotate=true,drawing=null,filter='all',frameURL='',lastId=-1,busy=false,connecting=false;
const server=document.documentElement.hasAttribute('data-server');
const local=server||['127.0.0.1','localhost'].includes(location.hostname),api=local?'':'http://127.0.0.1:8765';
const saved=new Set(JSON.parse(localStorage.getItem('atlas-favorites')||'[]'));
const text=(q,s)=>$(q).textContent=s,hide=(q,b)=>$(q).hidden=b;
const title=i=>cams[i].cctv_name.replace(/^CCTV\s+/i,'').toLowerCase().replace(/\b\w/g,x=>x.toUpperCase());
const sum=a=>a.reduce((x,y)=>x+y,0);
let baseline={},auto=null,verified=false,canFit=false;
function lineMode(i){
 if(lines[i])return 'manual';
 if(states[i]?.mode==='fleet'&&states[i].profile==='auto')return 'auto';
 if(cams[i].external)return 'external';
 if(i===68)return 'special';
 if(connected&&!auto)return 'unknown';
 if(auto)return auto[i]?'auto':states[i]?.profile==='learning'?'learning':baseline[i]?.[0]==='unavailable'?'unavailable':'learning';
 return baseline[i]?.[0]||'unknown'
}
const lineLabel=i=>({auto:'Auto line',learning:'Learning',special:'Dual lines',manual:'Manual line',unavailable:'No sample',external:'Player only',unknown:'Listed'})[lineMode(i)];
const modal=$('dialog');
const clock=()=>text('#clock',new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Jakarta'})+' WIB');
clock();setInterval(clock,1000);
let flowFilter='all';
// The live CCTV view stays hidden until asked for, and the choice is remembered.
let showLive=localStorage.getItem('atlas-live-view')==='on';
function setPanel(open){
 $('aside').hidden=!open;hide('#openPanel',open);
 document.body.classList.toggle('panelClosed',!open);
 if(typeof scheduleTags==='function')scheduleTags();
}
$('#closePanel').onclick=()=>setPanel(false);
$('#openPanel').onclick=()=>setPanel(true);
$('#liveToggle').onclick=()=>{showLive=!showLive;localStorage.setItem('atlas-live-view',showLive?'on':'off');render()};
function flow(counts,seconds){
 if(!counts)return 'unknown';
 const a=sum(counts.slice(0,4)),b=sum(counts.slice(4));
 if(Math.min(a,b)>=3)return 'two';
 if(seconds>=30&&Math.max(a,b)>=10&&Math.min(a,b)===0)return 'one';
 return 'unknown'
}
let archive={};
const reviewed={counts:[67,18,7,0,49,13,4,1],seconds:60,stamp:'2026-12-18T09:17:15+07:00',archived:true,status:'sampled'};
function currentTime(){return Date.now()/1000+offset}
const HOLD=3600;
const ago=s=>s<90?Math.round(s)+' s':s<5400?Math.round(s/60)+' min':Math.round(s/3600)+' h';
function reading(i){
 if(showSaved&&!server&&!connected)return i===68?reviewed:(archive[i]||{});
 const r=states[i]||{};
 if(!connected||paused)return {};
 if(past)return r.archived&&currentTime()-r.sourceTime<=86400?r:{};
 if(r.archived)return {};
 if(r.status==='sampled'&&!r.sourceTime)return {};
 const age=r.sourceTime?currentTime()-r.sourceTime:0;
 // Between rotation turns a camera keeps its last reading, marked held, until its next turn replaces it.
 if(r.sourceTime&&age>45){
  if(!overview?.vps&&r.counts&&age<=HOLD&&['recent','held'].includes(r.status))return {...r,status:'held',age};
  return {status:'delayed',message:'No recent measurement'}
 }
 return r
}
const onQueue=i=>connected&&!paused&&!cams[i].external&&!['tracking','sampling','loading','unavailable','delayed','waiting','paused'].includes(states[i]?.status);
const countingNow=i=>['tracking','sampling'].includes(reading(i).status)&&!!reading(i).counts;
function networkPanel(){
 const info=overview,live=connected&&!paused&&!!info;
 const mode=paused?'paused':connected?'live':showSaved?'saved':'waiting';
 $('#network').dataset.state=mode;
 hide('.survey',!live||!info?.vps);hide('#networkStats',!live||past);
 hide('#pauseMonitoring',!connected||server||!info);
 hide('#offlineKey',!connected||paused||past);
 hide('#heldKey',!connected||paused||server||!!info?.vps);
 hide('#browseSaved',server||connected);
 text('#browseSaved',showSaved?'Connect live':'Saved samples');
 text('#pauseMonitoring',paused?'Resume':'Pause');
 text('#scope',paused?'Monitoring paused':!connected?(showSaved?'Saved samples':'Waiting for service'):info?.scope==='focus'?'Selected camera only':info?'All cameras · '+info.eligible+' feeds':'Connected');
 if(live){
  text('#counting',info.counting);text('#recent',info.measured??info.freshCounts+(info.held||0));text('#pending',info.queued);
  if(info.vps){
  const v=info.vps;
  text('#scope',past?'History · last 24 hours':'VPS · '+v.mode+' · '+info.eligible+' feeds');
  text('#capacity',past?'Latest successful samples at different times. Check the timestamp on each camera.':(v.active==null?'Between visits':'Sampling '+title(v.active))+' · '+info.offline+' unavailable · '+info.learning+' learning · 45 s expiry');
  text('#surveyInfo',v.attempted+' checked · '+v.measured+' measured in 24 h'+(v.passMinutes?' · ~'+v.passMinutes+' min per pass':''));
  text('#archive',past?'Recent only':'Latest samples');$('#archive').setAttribute('aria-pressed',String(past));
   return
  }
  const cap=info.scope==='focus'?'Preview only':info.capacity+' parallel slots';
  text('#capacity',cap+' · '+info.learning+' learning · '+info.offline+' offline · '+(info.held||0)+' held · '+info.delayed+' delayed. Live counts last 45 s. Between turns the map keeps each camera\'s last reading, faded, for up to an hour.');
 }else text('#capacity',paused?'Capture and counting are paused.':connected?'Reading camera status…':showSaved?'Recorded on 18 Dec 2026. Live monitoring is disconnected.':server?'Reconnecting to the server.':'Start the local Python service. The map will reconnect automatically.')
}
function trafficAt(i){
 const r=reading(i),usable=!!r.counts&&r.status!=='unavailable',saved=!!r.archived||r.status==='sampled',held=r.status==='held',age=held?ago(r.age):'';
 const direction=usable?flow(r.counts,r.seconds):'unknown';
 const label=direction==='two'?'Two-way':direction==='one'?'One-way':'Uncertain';
 const total=usable?sum(r.counts):0;
 const rate=usable&&r.seconds>=12?(total?Math.max(1,Math.round(total*60/r.seconds)):0):null;
 const tier=rate===null||rate===0?0:rate<20?1:rate<50?2:3;
 const color=['#959da6','#58e1af','#ffb547','#ff7069'][tier];
 const desc=rate===null?'No rate':!total?'No crossings':['','Low volume','Moderate','High volume'][tier];
 const time=r.stamp?r.stamp.slice(0,10)+' '+r.stamp.slice(11,16)+' WIB':'';
 const note=(rate===null?'No rate':rate+' crossings/min')+' · '+label+' · '+(held?'Screened '+age+' ago':(saved?'Saved ':'')+time);
 return {rate,color,tier,desc,direction,label,saved,held,age,note,usable}
}
function observed(i){return trafficAt(i).direction}
const inFlow=i=>flowFilter==='all'||observed(i)===flowFilter;
function updateFlow(){
 const ids=cams.map((c,i)=>i).filter(i=>inRegion(i)&&inFlow(i));
 text('#listToggle',ids.length);
 if(flowFilter!=='all')text('#coverage',ids.filter(mapped).length+' matching');
 return ids
}
document.querySelectorAll('[data-flow]').forEach(b=>b.onclick=()=>{
 flowFilter=b.dataset.flow;
 document.querySelectorAll('[data-flow]').forEach(v=>v.classList.toggle('on',v===b));
 const ids=updateFlow();
 if(ids.length&&!ids.includes(id))choose(ids[0]);
 if(!ids.length||!$('.dropdown').hidden)dropdown(true);
 refreshMap();city();render()
});
function list(){
 const q=$('#query').value.trim().toLowerCase();
 const ids=cams.map((c,i)=>i).filter(i=>inRegion(i)&&inFlow(i)&&(cams[i].cctv_name+' '+cams[i].dinas+' '+cams[i].region).toLowerCase().includes(q)&&(filter==='all'||filter==='counting'&&countingNow(i)||['auto','learning'].includes(filter)&&lineMode(i)===filter||filter==='saved'&&saved.has(i)||filter==='measured'&&reading(i).counts||filter==='queued'&&onQueue(i)||filter==='failed'&&states[i]?.status==='unavailable'));
 text('#found',ids.length+' cameras');const box=$('#list');box.replaceChildren();
 for(let i of ids){
 const b=document.createElement('button');b.textContent=(saved.has(i)?'★ ':'')+title(i);
 const s=document.createElement('span');s.textContent=(roadMode&&condition(i)?condition(i).text+' · ':'')+cams[i].region+' · '+lineLabel(i)+(observed(i)==='two'?' · Two-way':observed(i)==='one'?' · One-way':'')+(trafficAt(i).rate!==null?' · '+trafficAt(i).rate+'/min':'')+(trafficAt(i).saved?' · Saved':trafficAt(i).held?' · '+trafficAt(i).age+' ago':states[i]?.status?' · '+states[i].status:'')+(mapped(i)?'':' · no coordinates');b.append(s);b.onclick=()=>choose(i);box.append(b)
 }
 if(!ids.length)box.textContent='No cameras match this filter.';
}
function dropdown(on){hide('.dropdown',!on);if(on)list()}
$('#region').onchange=()=>{
 $('#query').value='';filter='all';document.querySelectorAll('#filters button').forEach(b=>b.classList.toggle('on',b.dataset.f==='all'));
 const ids=updateFlow();
 text('#listToggle',ids.length);
 if(!ids.includes(id)&&ids.length)choose(ids[0]);
 refreshMap();city();dropdown(true)
};
$('#query').oninput=$('#query').onfocus=()=>dropdown(true);
$('#listToggle').onclick=()=>dropdown($('.dropdown').hidden);$('#done').onclick=()=>dropdown(false);
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#explore'))dropdown(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){dropdown(false);drawing=null;render()}});
document.querySelectorAll('#filters button').forEach(b=>b.onclick=()=>{filter=b.dataset.f;$('#filters .on').classList.remove('on');b.classList.add('on');list()});
document.querySelectorAll('[data-directory]').forEach(button=>button.onclick=()=>{
 $('#query').value='';$('#region').value='';flowFilter='all';
 document.querySelectorAll('[data-flow]').forEach(b=>b.classList.toggle('on',b.dataset.flow==='all'));
 updateFlow();refreshMap();
 const tab=$('#filters [data-f="'+button.dataset.directory+'"]');
 tab.click();hide('.dropdown',false);$('#list').scrollTop=0;tab.focus({preventScroll:true})
});
$('#save').onclick=()=>{if(saved.has(id))saved.delete(id);else saved.add(id);localStorage.setItem('atlas-favorites',JSON.stringify([...saved]));render()};
function choose(i){
 id=i;playbackSecond=-1;drawing=null;setPanel(true);dropdown(false);$('#query').value='';$('#feed').removeAttribute('src');lastId=-1;
 if(connected&&!server&&!cams[id].external&&!past)control({});
 refreshMap();center(i);render();$('aside').scrollTop=0;
}
function gate(g){
 const [x,y,u,v]=g.map(t=>t*1000),cx=(x+u)/2,cy=(y+v)/2;
 const a=Math.atan2(x-u,v-y)*180/Math.PI;
 $('#gate').innerHTML='<line x1="'+x+'" y1="'+y+'" x2="'+u+'" y2="'+v+'" stroke="#ffed35" stroke-width="6" stroke-dasharray="23 12"/><g transform="translate('+cx+' '+cy+') rotate('+a+')" fill="none" stroke-width="10"><path d="M0 0H100m-30-25 30 25-30 25" stroke="#ffed35"/><path d="M0 0H-100m30-25-30 25 30 25" stroke="white"/></g>';
 return [a,a+180].map(d=>['right','down-right','down','down-left','left','up-left','up','up-right'][(Math.round(d/45)+8)%8])
}
function render(){
 networkPanel();
 const cam=cams[id],ext=!!cam.external,viewer=$('#viewer');
 hide('#viewer',!ext);
 if(ext&&!past&&showLive&&viewer.getAttribute('src')!==cam.source)viewer.src=cam.source;
 if((past||!ext||!showLive)&&viewer.hasAttribute('src'))viewer.removeAttribute('src');
 text('#provider',cam.region==='Kota Bandung'?'Pelindung Bandung':cam.region+' · Open player');
 $('#provider').href=cam.source||'https://pelindung.bandung.go.id/';
 const r=reading(id),volume=trafficAt(id),sample=showSaved&&!server&&!connected&&id===68,live=connected&&r.status==='tracking'&&(r.mode==='focus'||r.mode==='server'),counts=r.counts;
 text('#agency',cams[id].dinas+'  /  CCTV');text('#name',title(id));text('#save',saved.has(id)?'★':'☆');
 text('#coords',mapped(id)?at(id).reverse().map(v=>v.toFixed(5)).join(', '):'Coordinates unavailable');
 hide('#center',!mapped(id));hide('video',!sample);if(!sample)$('video').pause();
 hide('#feed',!live||lastId!==id);hide('#blank',ext||sample||live&&lastId===id||(!connected&&!!r.archived));hide('#liveToggle',past);hide('#picture',past||!showLive||!sample&&!connected&&!!r.archived);
 if(!showLive)$('video').pause();
 text('#liveToggle',showLive?'Hide live view':'Show live view');$('#liveToggle').setAttribute('aria-expanded',String(showLive));
 text('#blank',paused?'Monitoring paused':r.status==='delayed'?'Waiting for fresh video…':!connected?(server?'Connecting to monitoring service…':'Connect the Python service to analyze this camera.'):r.status==='unavailable'?'Stream unavailable · '+r.message+' · Retrying automatically':server&&!r.status?'Waiting for a server worker…':overview?.vps?(r.status==='recent'?'Visit complete · Counts below':r.status==='sampling'?'Processing segment…':'Waiting for this camera’s turn'):'Opening camera stream…');
 hide('#badge',!sample&&!live);text('#badge',sample?'REPLAY':server?'SERVER · DELAYED':'LIVE · DELAYED');
 text('#when',paused?'Monitoring paused':ext?'Provider player · No ML counts':sample?'18 Dec 2026 · 09:17:15 WIB':r.stamp?(volume.saved?'Saved ':'Processed ')+r.stamp.slice(0,10)+' · '+r.stamp.slice(11,19)+' WIB':connected?(past?'No sample in the last 24 hours':'Waiting for a segment'):'Directory only');
 const kind=lineMode(id),repeat=auto?.[id]?.[1]??baseline[id]?.[1]??0;
 const learning=r.profile==='learning'||kind==='learning';
 hide('#gate',!live||learning&&!drawing);hide('#restore',past||!lines[id]||!connected);
 hide('#relearn',!live||kind!=='auto'||!canFit||!!drawing);
 text('#restore',id===68?'Restore Antapani model':'Restore automatic line');
 hide('#lineinfo',ext||sample||kind==='unknown');
 $('#lineinfo').classList.toggle('ready',['auto','special','manual'].includes(kind));
 text('#lineinfo',kind==='auto'?'Auto line · '+(repeat?'Crossed again in a later clip':'Fitted to the main traffic flow'):kind==='special'?'Two calibrated lines · Far and near traffic':kind==='manual'?'Manual line · Automatic placement paused':kind==='unavailable'?'No usable clip during the survey. Python will retry.':live?'Learning · '+(r.tracks||0)+' moving tracks. Waiting for consistent crossings.':server?'Waiting for vehicle movement and a worker report.':'Learning · Keep this feed open with Python connected to fit a line.');
 hide('#draw',!live||!!drawing);hide('#drawing',!drawing);$('#picture').style.cursor=drawing?'crosshair':'';
 const profile=r.profile==='antapani-v2'||(id===68&&Array.isArray(r.gate?.[0]));
 const dirs=sample||profile?['Far','Near']:gate(r.gate||lines[id]||[.24,.2,.72,.87]);
 if(profile)$('#gate').innerHTML='<path d="M391 406V694" stroke="#ffeb3b" stroke-width="7" stroke-dasharray="23 9"/><path d="M438 719H944" stroke="white" stroke-width="7" stroke-dasharray="23 9"/><g font-size="50" font-weight="800" fill="white" stroke="black" stroke-width="1"><text x="361" y="390">A</text><text x="900" y="695">B</text></g>';
 if(drawing?.length===2)$('#gate').innerHTML='<circle cx="'+drawing[0]*1000+'" cy="'+drawing[1]*1000+'" r="14" fill="#ffed35"/>';
 hide('#volumeCard',!counts);
 if(counts){
  text('#rate',volume.rate===null?'—':volume.rate);
  text('#level',volume.rate===null?'Sampling':volume.desc);
  $('#volumeCard').style.setProperty('--volume',volume.color);
  $('#volumeCard').dataset.tier=String(volume.tier);
 }
 hide('#flowCard',!counts);hide('#stats',!counts);if(counts){
 const a=sum(counts.slice(0,4)),b=sum(counts.slice(4)),t=a+b;
 const kind=flow(counts,sample?60:r.seconds);
 $('#flowCard').dataset.kind=kind;
 text('#arrow',kind==='two'?'⇄':kind==='one'?(a?'A':'B'):'···');
 text('#flowText',kind==='two'?'Two-way traffic observed':kind==='one'?'One-way traffic observed · '+(a?'A':'B'):'Direction uncertain');
 text('#flowNote',(sample?'Reviewed clip':volume.held?'Screened '+volume.age+' ago':connected?(past?'History · 24 h':'Last 45 seconds'):volume.saved?'Saved sample':'Current session')+' · '+(kind==='unknown'?'Waiting for stronger evidence':a+' in A and '+b+' in B')+'. Road rules may differ.'+(server&&r.gaps?' '+r.gaps+' skipped segments.':''));
 text('#total',t);text('#duration',sample?'60 s sample':r.seconds+' s analyzed');
 text('#dirA','A · '+dirs[0]+'  '+a);text('#dirB','B · '+dirs[1]+'  '+b);
 $('#split').style.background=t?'linear-gradient(to right,var(--y) '+100*a/t+'%,#eee '+100*a/t+'%)':'#333';
 const names=sample?['Two-wheelers','Cars & vans','Trucks & pickups','Other']:['Two-wheelers','Cars','Trucks','Buses'];
 $('tbody').innerHTML=names.map((n,j)=>'<tr><td>'+n+'</td><td>'+counts[j]+'</td><td>'+counts[j+4]+'</td><td>'+(counts[j]+counts[j+4])+'</td></tr>').join('');
 text('#caption',sample?'Visually reviewed minute. Far traffic moves left to right. Near traffic approaches the camera.':profile?'Antapani model · Green circles mark estimated two-wheeler crossings. Custom lines use standard tracking.':(r.profile==='auto'?'Check the line if the camera has moved. ':r.profile==='manual'?'Custom line. ':'Saved segment. ')+'ML estimates can miss vehicles in dense traffic.')
 }
 hide('#accuracy',id!==68);hide('#live',server||ext||connected);hide('#rotate',server||ext||!connected||paused||overview?.limit===1);hide('#csv',ext||!connected&&!sample);
 text('#rotate',rotate?'Focus only':'All cameras');$('#rotate').classList.toggle('on',!rotate);
 text('#csv',sample?'Sample CSV':'History CSV');text('#source',r.archived&&!sample?'Saved CCTV counts':ext?'Cimahi Smart City · External player':connected?(r.profile==='antapani-v2'?'YOLO11n + Antapani classifier':verified?'YOLO11n + Bandung classifier':'YOLO11n · Local CPU'):sample?'Visual sample':'18 Dec 2026');
 const shown=cams.map((_,i)=>i).filter(i=>mapped(i)&&inRegion(i)&&inFlow(i));
 const measured=shown.filter(i=>trafficAt(i).usable).length;
 text('#coverage',measured+' measured');
 text('#samplePeriod',paused?'Paused':connected?(past?'History · 24 h':'Last 45 seconds'):showSaved?'Saved · 18 Dec 2026':'Disconnected');
 if(server)text('#coverage',Object.values(states).filter(r=>r.status==='tracking').length+' receiving');
 updateFlow();showRoads();
 text('#engine',paused?'Paused':server?(connected?'Server connected':'Reconnecting…'):connected?(overview?.vps?'VPS connected':'Python connected'):'Connect Python');$('#engine').classList.toggle('good',connected&&!paused)
}
async function call(path,body){
 const r=await fetch(api+path,{signal:AbortSignal.timeout(4500),...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 if(!r.ok)throw Error('Service returned '+r.status);return r
}
function lost(){
 past=false;
 connected=false;paused=false;overview=null;states={};lines={};auto=null;latest='';lastId=-1;drawing=null;render();refreshMap();
 text('#feedback',server?'Waiting for the monitoring service.':'Could not reach Python. Run the updated launcher and open the local dashboard.');
}
async function control(extra){
 try{await call('/control',{id,rotate,...extra})}catch(e){lost();if(!modal.open)modal.showModal()}
}
let latest='';
async function status(first=false){
 if(connecting||!connected&&!first)return;connecting=true;
 try{
 const history=past;
 const s=await (await call(history?'/status?history=1':'/status')).json();
 if(history!==past){setTimeout(()=>status(true),0);return}
 if(showSaved)return;
 if(!s.states||s.version!==2)throw Error();
 if(s.coverage?.vps&&!overview?.vps){
 const h=modal.querySelector('h3:nth-of-type(5)');
 if(h){h.textContent='VPS monitoring';h.nextElementSibling.textContent='One worker samples direct feeds in turn. Selecting a camera requests an upcoming turn. The preview is available during that visit. Results expire after 45 seconds. Latest samples shows successful measurements from different times in the past day.';h.nextElementSibling.nextElementSibling.textContent='History CSV covers approximately seven days of completed samples. Counts exclude the time between visits.'}
 modal.querySelectorAll('a[href^="http://127."]').forEach(e=>e.remove());
 }
 if(server)text('#summary','Server · '+s.workers+' of '+s.expected+' workers reporting. '+s.receiving+' feeds receiving video, '+s.counting+' with counts and '+s.gaps+' skipped segments reported.');
 receivedAt=Date.now();overview=s.coverage||null;paused=!!s.paused;offset=overview?.now?overview.now-Date.now()/1000:0;
 connected=true;playbackSecond=-1;if(!local)localStorage.setItem('atlas-engine','connected');auto=s.auto||null;canFit=!!s.relearn;verified=!!s.verifier;states=s.states;lines=s.lines;rotate=s.rotate;
 if(first){if(local&&!server&&s.selected!==id&&cams[s.selected]){id=s.selected;center(id)}if(!local&&s.selected!==id&&!cams[id].external)await control({});if(modal.open)modal.close();text('#feedback','')}
 let sig=Object.entries(states).map(([k,v])=>k+v.status+observed(+k)+trafficAt(+k).rate+condition(+k)?.level).join();
 if(latest!==sig){refreshMap();if(!$(".dropdown").hidden)list();latest=sig}
 render()
 }catch(e){if(!showSaved){retryAt=Date.now()+6000;lost()}}finally{connecting=false}
}
async function frame(){
 if(!showLive||paused||!connected||busy||cams[id].external||states[id]?.status!=='tracking')return;
 busy=true;const i=id;
 try{
 const blob=await (await call('/frame/'+i)).blob();
 if(i===id){if(frameURL)URL.revokeObjectURL(frameURL);frameURL=URL.createObjectURL(blob);$('#feed').src=frameURL;if(lastId!==i){lastId=i;render()}}
 }catch{}finally{busy=false}
}
$('#archive').onclick=()=>{
 past=!past;if(!past&&connected&&!cams[id].external)control({});states={};latest='';lastId=-1;drawing=null;dropdown(false);refreshMap();render();status(true)
};
$('#pauseMonitoring').onclick=async()=>{const target=cams[id].external?cams.findIndex(c=>!c.external):id;await control({id:target,paused:!paused});await status()};
$('#browseSaved').onclick=()=>{showSaved=!showSaved;latest='';if(showSaved){id=68;center(id)}else{retryAt=0;status(true)}render();refreshMap()};
$('#retry').onclick=()=>{showSaved=false;retryAt=0;status(true)};$('#help').onclick=$('#engine').onclick=$('#live').onclick=()=>{hide('#retry',connected||server);modal.showModal()};$('#close').onclick=()=>modal.close();
$('#rotate').onclick=async()=>{rotate=!rotate;await control({});await status()};
$('#csv').onclick=async()=>{try{const r=connected?await call('/counts.csv'):await fetch('sample.csv');const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=connected?(server?'Bandung-hourly.csv':'Bandung-history.csv'):'Antapani-counts.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}catch{lost()}};
$('#relearn').onclick=async()=>{drawing=null;await control({relearn:true});await status()};
$('#restore').onclick=async()=>{drawing=null;await control({reset:true});await status()};
$('#draw').onclick=()=>{drawing=[];if(!showLive){showLive=true;localStorage.setItem('atlas-live-view','on')}render()};$('#cancel').onclick=()=>{drawing=null;render()};
$('#picture').onclick=async e=>{
 if(!drawing)return;let r=$('#picture').getBoundingClientRect(),x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
 if(!drawing.length){drawing=[x,y];render();return}
 if(Math.hypot(drawing[0]-x,drawing[1]-y)<.1)return;
 const pts=[...drawing,x,y];drawing=null;await control({gate:pts});render()
};
async function start(){
 cams=await (await fetch('cameras.json')).json();
 try{
  const links=await (await fetch('road-links.json')).json();
  if(!Array.isArray(links))roadLinks=links;
  if(!server){
   const data=await (await fetch('road-samples.json')).json();
   if(!Array.isArray(data))roadSamples=data;
   const playback=await (await fetch('replay-motion.json')).json();
   if(!Array.isArray(playback))replayMotion=playback
  }
 }catch{}
 try{baseline=await (await fetch('lines.json')).json()}catch{}
 if(!server)try{
  const data=await (await fetch('traffic-samples.json')).json();
  if(!Array.isArray(data))archive=data
 }catch{}
 const ready=Object.values(baseline).filter(v=>v[0]==='auto');
 text('#summary',ready.length?('18 Dec survey · '+ready.length+' automatic lines. '+ready.filter(v=>v[1]>0).length+' had repeat crossings in later footage. Live learning can add more lines.'):'Connect Python to check a camera.');
 render();initMap();
 if(server){
 $('#retry').textContent='Retry connection';
 const h=modal.querySelector('h3:nth-of-type(5)');
 if(h){h.textContent='Continuous monitoring';h.nextElementSibling.textContent='Workers monitor assigned feeds even when this page is closed. The map shows recent video measurements that expire after 45 seconds. Unavailable cameras retry automatically.';h.nextElementSibling.nextElementSibling.textContent='The history export contains hourly aggregates for today and yesterday in WIB. Gaps mean segments were skipped or unavailable.'}
 modal.querySelectorAll('a[href^="http://127."]').forEach(e=>e.remove());
}
await status(true);
 const poll=()=>{if(!showSaved&&(!past||!connected||Date.now()-receivedAt>=16000)&&Date.now()>=retryAt)status(!connected)};
 setInterval(poll,server?3000:1600);setInterval(frame,server?1000:200);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden){if(connected&&Date.now()-receivedAt>45000)lost();poll()}})
}
start().catch(e=>{console.error(e);hide('#notice',false);text('#notice','Could not load the atlas. Refresh the page.')});

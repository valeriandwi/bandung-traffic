'use strict';
const Insights=(()=>{
 const key='atlas-favorites',buttons=[...document.querySelectorAll('[data-quick]')];
 let mode='',localOnly=false,near=[],geoNote='',geoRequest=0;
 const node=(tag,label='')=>{const e=document.createElement(tag);e.textContent=label;return e};

 function store(){
  try{localStorage.setItem(key,JSON.stringify([...saved].map(i=>cams[i].id)));localOnly=false}
  catch{localOnly=true}
 }
 function restore(){
  let entries;
  try{entries=JSON.parse(localStorage.getItem(key)||'[]')}
  catch{localOnly=true;return}
  if(!Array.isArray(entries))return;
  const index=new Map(cams.map((c,i)=>[c.id,i]));
  saved.clear();
  for(const entry of entries){
   const i=Number.isInteger(entry)?entry:index.get(entry);
   if(cams[i]&&!cams[i].skip)saved.add(i)
  }
  // Earlier versions stored directory positions. Preserve those selections by camera ID.
  if(entries.some(Number.isInteger))store()
 }
 function toggleFavorite(){
  if(saved.has(id))saved.delete(id);else saved.add(id);
  store();AtlasPWA.remember();render();
  if(!$('.dropdown').hidden)list()
 }
 function locate(){
  const ticket=++geoRequest;
  near=[];geoNote='geo.wait';refresh();
  function fail(e){
   if(ticket!==geoRequest)return;
   geoNote=e?.code===1?'geo.denied':'geo.error';refresh()
  }
  if(!navigator.geolocation)return fail();
  try{
   navigator.geolocation.getCurrentPosition(({coords})=>{
    if(ticket!==geoRequest)return;
    // Discard the fix immediately. Only keep distances for this tab.
    near=Landmarks.nearest({at:[coords.longitude,coords.latitude]},cams,cams.length)
     .filter(r=>r.m<=5000).slice(0,12);
    geoNote=near.length?'geo.note':'geo.none';refresh()
   },fail,{timeout:10000,maximumAge:60000,enableHighAccuracy:false})
  }catch{fail()}
 }
 function unusual(c){
  return connected&&c?.usual&&c.age<=300&&c.days>=2&&c.quality>=60&&c.tracks>=4&&c.seconds>=8
 }
 // A live player can be several minutes ahead of the last measurement.
 function streetBrief(row,c,frozen){
  const panel=$('#streetBrief'),link=roadLinks[id];
  panel.hidden=!!cams[id].external;
  if(panel.hidden)return;
  const state=states[id];
  const reason=currentTime()-state?.sourceTime<=MAP_LIMIT&&state.zeroReason;
  const blocked=!connected?'brief.off':offline(id)?'cam.unavailable':frozen?'signal.frozen':null;
  let message;
  if(blocked)message=tr(blocked);
  else if(!c)message=zeroMessages[reason]||tr('brief.wait');
  else if(c.volume){
   const n=sum(row.counts);
   message=tr(n===1?'brief.single':n?'brief.volume':'brief.zero',{n,s:row.seconds})
  }else{
   message=tr(`brief.${c.level}`);
   if(unusual(c))message+=' '+tr('brief.usual');
   else if(c.queued>0&&c.queued<=100)message+=' '+tr('brief.queue',{q:c.queued})
  }
  text('#briefStreet',link?.name?tr('road.near',{name:streetName(id)}):title(id));
  const duration=c&&!c.volume&&c.seconds>0?tr('measured.s',{n:c.seconds})+' · ':'';
  text('#briefAge',!blocked&&c?duration+ago(c.age):'');
  text('#briefText',message);
  panel.style.setProperty('--brief-color',!blocked&&c&&!c.volume?c.color:'#939ba4')
 }
 function signal(){
  const row=reading(id),c=condition(id);
  const frozen=states[id]?.quality?.reason==='frozen';
  streetBrief(row,c,frozen);
  Incidents.refresh();
  const q=frozen||states[id]?.zeroReason?states[id].quality:row.quality;
  const panel=$('#signalCard');
  panel.hidden=!!cams[id].external||(!q&&!c);
  if(panel.hidden)return;
  const quality=$('#qualityValue'),confidence=$('#confidenceValue');
  quality.textContent=q?q.score+' / 100':'—';
  quality.dataset.tone=!q?'none':q.score>=75?'high':q.score>=45?'mid':'low';
  text('#qualityReason',q?tr(`signal.${q.reason}`):tr('signal.none'));
  const score=c?.quality??q?.score;
  let tone='none',reason=tr('signal.none');
  if(!frozen&&c?.volume)reason=tr('signal.volume');
  else if(!frozen&&c){
   tone='low';
   if(!connected||c.age>300)reason=tr('signal.old');
   else if(score==null||score<45)reason=tr('signal.weak');
   else if(c.seconds<6||c.tracks<3)reason=tr('signal.sparse');
   else{
    tone=!c.held&&c.age<=FRESH&&score>=75&&c.seconds>=10&&c.tracks>=6?'high':'mid';
    reason=tr('signal.track',{n:c.tracks,s:Math.round(c.seconds)})
   }
  }
  confidence.dataset.tone=tone;
  confidence.textContent=tone==='none'?'—':tr(`signal.${tone}`);
  text('#confidenceReason',reason);
  const alert=unusual(c);
  hide('#unusual',!alert);
  if(alert)text('#comparison',tr('signal.normal',{level:roadKey[c.usual][0],n:c.days,age:ago(c.age)}))
 }
 function alerts(){
  if(!connected)return [];
  const rows=[];
  for(const key of Object.keys(states)){
   const i=Number(key);
   if(!cams[i]||!inRegion(i))continue;
   const c=condition(i);
   if(unusual(c))rows.push({i,c})
  }
  return rows.sort((a,b)=>b.c.observed-a.c.observed)
 }
 function hotspots(){
  const jams=[];
  for(let i=0;i<cams.length;i++){
   if(!inRegion(i))continue;
   const c=condition(i);
   if(c?.level==='heavy'||c?.level==='stopped')jams.push({i,c})
  }
  jams.sort((a,b)=>Number(b.c.level==='stopped')-Number(a.c.level==='stopped')||b.c.observed-a.c.observed);
  const seen=new Set();
  return jams.filter(({i})=>{
   const street=normalizeStreet(streetName(i));
   if(seen.has(street))return false;
   seen.add(street);return true
  }).slice(0,10)
 }
 function showList(){
  let rows,note;
  if(mode==='nearMe'){
   rows=near;note=geoNote
  }else if(mode==='favorites'){
   rows=[...saved].reverse().map(i=>({i}));
   note=localOnly?'fav.temp':rows.length?'fav.note':'fav.empty'
  }else if(mode==='alerts'){
   rows=alerts();note=rows.length?'signal.note':'signal.empty'
  }else{
   rows=hotspots();note=rows.length?'hot.note':'hot.empty'
  }
  hide('#retryLocation',mode!=='nearMe'||geoNote==='geo.wait');
  if($('#quickNote').textContent!==tr(note))text('#quickNote',tr(note));
  const box=$('#quickList'),old=new Map([...box.children].map(el=>[Number(el.dataset.i),el]));
  rows.forEach(({i,m},j)=>{
   let b=old.get(i);
   if(!b){
    b=node('button');b.dataset.i=i;b.onclick=()=>choose(i);
    const name=node('span');name.append(node('strong'),node('small'));
    b.append(name,node('b'))
   }
   if(box.children[j]!==b)box.insertBefore(b,box.children[j]||null);
   const c=condition(i),v=trafficAt(i),off=offline(i);
   const metric=mode==='hotspots'||mode==='alerts'||roadMode?c:null;
   const status=off?tr('offline'):metric?metric.text:v.rate!==null?tr('rate.short',{n:v.rate}):tr('no.estimate');
   const age=metric?ago(metric.age):!off&&v.rate!==null?ago(currentTime()-reading(i).sourceTime):'';
   const flag=mode==='alerts'?tr('signal.normal',{level:roadKey[c.usual][0],n:c.days,age}):unusual(c)?tr('signal.alert'):'';
   const details=[flag,m!=null?Landmarks.distance(m,lang):'',mode==='hotspots'?title(i):'',mode==='alerts'?'':age];
   b.querySelector('strong').textContent=mode==='hotspots'?streetName(i):title(i);
   b.querySelector('small').textContent=details.filter(Boolean).join(' · ');
   b.querySelector('b').textContent=status;
   b.style.setProperty('--tone',off?'#a7afb7':metric?.color||v.color);
  });
  while(box.children.length>rows.length)box.lastChild.remove()
 }
 function select(next){
  mode=mode===next?'':next;
  if(mode==='nearMe')locate();
  else {geoRequest++;near=[];refresh()}
  if(mobile())View.expand();
  $('aside').scrollTop=0;$('#sheetBody').scrollTop=0
 }
 function refresh(){
  const overview=$('#cameraDetail').hidden;
  const active=overview&&!!mode;
  hide('#shortcuts',!overview);hide('#quickPanel',!active);
  hide('#overview',!overview||active);hide('#network',active);
  text('#favCount',saved.size||'');
  const label=saved.has(id)?tr('fav.remove'):tr('save');
  $('#save').title=label;$('#save').setAttribute('aria-label',label);
  for(const b of buttons)b.setAttribute('aria-pressed',String(mode===b.dataset.quick));
  text('#backToReadings',mode?'‹ '+tr(mode):tr('latest.back'));
  if(active&&!site&&panelOpen()){
   text('#quickTitle',tr(mode));showList()
  }
  if(overview&&!site)text('#sheetTitle',active?tr(mode):$('#scope').textContent);
  if(!overview)signal();
  else if(!active&&connected&&panelOpen()&&!site){
   const n=alerts().length;
   hide('#alertCount',!n);
   if(n)text('#alertCount',tr('signal.alerts',{n}))
  }else hide('#alertCount',true);
  updateHistory(overview)
 }

 const panel=$('#insights'),week=$('#patternDay');
 let camera=null,summary=null,expires=0,request=null;
 const levels=['moving','slow','heavy','stopped'];
 const hour=h=>String(h).padStart(2,'0')+':00';
 function drawTrend(data){
  const bins=data.trend,peak=Math.max(1,...bins.map(b=>b.rate));
  text('#trendEnd',data.end+' WIB');
  const [a,b]=bins.filter(bin=>bin.level).slice(-2);
  let message=tr('trend.limited');
  if(b){
   const diff=levels.indexOf(b.level)-levels.indexOf(a.level);
   const change=diff>0?tr('trend.worse'):diff<0?tr('trend.better'):tr('trend.steady');
   message=change+' · '+a.time+' '+roadKey[a.level][0]+' → '+b.time+' '+roadKey[b.level][0]
  }
  text('#trendDirection',message);
  const chart=$('#trendBars');
  const columns=bins.map(bin=>{
   const column=node('button'),road=roadKey[bin.level];
   const rate=bin.rate==null?'—':bin.rate.toLocaleString(lang,{maximumFractionDigits:1});
   const label=tr('trend.sample',{time:bin.time,rate,seconds:bin.seconds,level:road?.[0]||tr('no.estimate')});
   column.setAttribute('aria-label',label);column.title=label;
   column.style.setProperty('--tone',road?.[1]||'#747c86');
   column.style.setProperty('--height',(bin.rate||0)/peak*100+'%');
   const bar=node('span');bar.append(node('i'));
   column.append(node('b',rate),bar,node('small',bin.time));
   column.onclick=()=>{
    for(const el of chart.children)el.setAttribute('aria-pressed',String(el===column));
    text('#trendNote',label)
   };
   return column
  });
  chart.replaceChildren(...columns);
  text('#trendNote',tr('trend.note'))
 }
 function drawDay(){
  const rows=summary.patterns.filter(r=>r.day===Number(week.value));
  const grid=$('#patternGrid');
  const buttons=Array.from({length:24},(_,h)=>{
   const row=rows.find(r=>r.hour===h),road=roadKey[row?.level];
   const b=node('button',String(h).padStart(2,'0'));
   const label=row?tr('pattern.hour',{hour:hour(h),level:road[0],days:row.days}):tr('pattern.gap',{hour:hour(h)});
   b.title=label;b.setAttribute('aria-label',label);b.disabled=!row;
   if(row)b.style.setProperty('--tone',road[1]);
   b.onclick=()=>{
    for(const el of grid.children)el.setAttribute('aria-pressed',String(el===b));
    text('#patternReadout',label)
   };
   return b
  });
  grid.replaceChildren(...buttons);
  if(!rows.length)text('#patternReadout',tr('pattern.none'));
  else{
   const current=buttons[Number(summary.end.slice(0,2))];
   const selected=current.disabled?buttons.find(b=>!b.disabled):current;
   selected.click()
  }
 }
 function visible(){
  return panel.open&&!panel.hidden&&panelOpen()&&!site&&!document.hidden&&
   (!mobile()||document.body.dataset.sheet!=='mini')
 }
 async function load(){
  if(!visible()||request||Date.now()<expires)return;
  const i=id,controller=new AbortController();
  request=controller;
  const timer=setTimeout(()=>controller.abort(),6000);
  hide('#retryHistory',true);
  if(!summary)text('#historyNote',tr('insights.loading'));
  try{
   const r=await fetch('/insights?camera='+i,{signal:controller.signal});
   if(!r.ok)throw Error();
   const data=await r.json();
   if(request!==controller||i!==id)return;
   if(data.camera!==i)throw Error();
   const first=!summary||summary.weekday!==data.weekday;
   summary=data;expires=Date.now()+60000;
   if(first)week.value=String(data.weekday);
   drawTrend(data);
   if(first)drawDay();
   text('#historyNote','');hide('#historyContent',false)
  }catch{
   if(request!==controller)return;
   text('#historyNote',tr('insights.error'));hide('#retryHistory',false);expires=Infinity
  }finally{
   clearTimeout(timer);if(request===controller)request=null
  }
 }
 function stop(){request?.abort();request=null}
 function updateHistory(overview){
  const next=overview?null:id;
  if(camera!==next){
   stop();camera=next;summary=null;expires=0;panel.open=false;
   hide('#historyContent',true);hide('#retryHistory',true);text('#historyNote','')
  }
  panel.hidden=overview||!!cams[id]?.external||$('#dailyOpen').hidden;
  if(visible())load();else stop()
 }
 function init(){
  restore();
  addEventListener('storage',e=>{
   if(e.key===key||e.key===null){restore();AtlasPWA.remember();render();if(!$('.dropdown').hidden)list()}
  });
  for(const b of buttons)b.onclick=()=>select(b.dataset.quick);
  $('#alertCount').onclick=()=>select('alerts');
  $('#quickClose').onclick=()=>select('');
  $('#retryLocation').onclick=locate;
  const fmt=new Intl.DateTimeFormat(lang,{weekday:'long',timeZone:'UTC'});
  for(let i=0;i<7;i++)week.add(new Option(fmt.format(Date.UTC(2024,0,1+i)),String(i)));
  week.onchange=drawDay;
  panel.ontoggle=()=>{if(panel.open)load();else stop()};
  $('#retryHistory').onclick=()=>{expires=0;load()};
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else load()})
 }
 return {init,refresh,toggleFavorite}
})();

// Public incident reports are independent of the traffic classification.
const Incidents=(()=>{
 const list=$('#incidentList'),dialog=$('#reportDialog'),form=$('#reportForm');
 let data=null,next=0,loading=false,target='',sending=false,expires,lastKey;
 function paint(){
  if(!list.isConnected)return;
  const now=data?data.now+(Date.now()-data.received)/1000:currentTime();
  const rows=(data?.items||[]).filter(r=>r.camera===cams[id].id&&r.stamp+data.ttl>now);
  const key=JSON.stringify([id,navigator.onLine,!!data,loading,data?.feed,rows]);
  if(lastKey===key)return;
  lastKey=key;
  list.replaceChildren();
  clearTimeout(expires);
  const note=s=>list.append(nodeText('div',tr(`inc.${s}`)));
  if(navigator.onLine===false||!data){note(loading?'loading':'error');return}
  for(const r of rows){
   const card=document.createElement('article');
   const label=r.state==='nearby'?tr('inc.nearby',{m:r.meters}):tr(`inc.${r.kind}`);
   card.append(nodeText('strong',label));
   const stamp=new Date(r.stamp*1000).toLocaleTimeString('en-GB',{timeZone:'Asia/Jakarta',hour:'2-digit',minute:'2-digit'});
   card.append(stamp+' WIB · ');
   if(r.source){
    const link=nodeText('a',r.state==='nearby'?'PetaBencana':tr('inc.manual'));
    link.href=r.source;link.target='_blank';link.rel='noopener noreferrer';
    card.append(link)
   }else card.append(tr('inc.approved'));
   list.append(card)
  }
  if(!rows.length)note('empty');
  if(!data.feed)note('down');
  if(rows.length)expires=setTimeout(paint,Math.max(1000,(Math.min(...rows.map(r=>r.stamp))+data.ttl-now)*1000+100))
 }
 function nodeText(tag,s){const n=document.createElement(tag);n.textContent=s;return n}
 async function refresh(){
  if(navigator.onLine===false){data=null;next=0;paint();return}
  if(document.hidden||!panelOpen()||site)return;
  if(loading||Date.now()<next){paint();return}
  loading=true;paint();
  try{
   const response=await (await call('/incidents')).json();
   if(!Array.isArray(response.items)||!Number.isFinite(response.now)||!Number.isFinite(response.ttl))throw Error();
   data={...response,received:Date.now()}
  }
  catch{data=null}
  finally{loading=false;next=Date.now()+(data?60000:30000);paint()}
 }
 $('#reportOpen').onclick=()=>{
  if(sending)return;
  target=cams[id].id;
  text('#reportLocation',[...new Set([streetName(id),title(id)])].join(' · '));
  form.reset();text('#reportResult','');$('#reportSend').disabled=false;dialog.showModal()
 };
 $('#reportClose').onclick=()=>dialog.close();
 form.onsubmit=async event=>{
  event.preventDefault();
  if(sending||$('#reportSend').disabled)return;
  sending=true;$('#reportSend').disabled=true;
  let result='failed';
  try{
   const response=await fetch('/incidents',{method:'POST',signal:AbortSignal.timeout(8000),
    headers:{'Content-Type':'application/json','X-Atlas-Report':'1'},
    body:JSON.stringify({camera:target,kind:$('#reportKind').value,note:$('#reportNote').value})});
   if(response.status===202)result='sent';
   if(response.status===429)result='busy'
  }catch{}
  sending=false;$('#reportSend').disabled=result==='sent';
  text('#reportResult',tr(`inc.${result}`))
 };
 return {refresh}
})();

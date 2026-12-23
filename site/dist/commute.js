'use strict';
// player.js, loaded when the first video opens, expects these from the map page. The commute page has no offline marker.
const $=q=>document.querySelector(q),OFFLINE_ICON='',feedResult=()=>{},offline=()=>false;
const ROAD={stopped:tr('road.stopped'),heavy:tr('road.heavy'),slow:tr('road.slow'),moving:tr('road.moving')};
const REFRESH=60000;
let list,status,cams,offset=0,lastFetch=0,timer=0,open=null,openCam=0,camsFailed=false;
const now=()=>Date.now()/1000+offset;
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
const keyOf=p=>p.street+'|'+p.landmark;
const labelOf=i=>cams?.[i]?.cctv_name||'';

function pill(level,age){
 const p=el('span','pill'),w=el('span','state');
 p.style.setProperty('--tone',{moving:'#37de89',slow:'#ffb32c',heavy:'#ff4d48',stopped:'#bb1744'}[level]||'#959da6');
 p.append(el('i'),level?ROAD[level]:tr('none.recent'));
 w.append(p);
 if(level)w.append(el('small','muted',ago(age)));
 return w
}
function rowFor(place,r){
 const li=el('li'),b=el('button','row'),where=el('span','where');
 b.dataset.key=keyOf(place);
 where.append(el('b','',place.street));
 if(!Jams.repeats(place))where.append(el('small','muted',tr('near',{name:place.landmark})));
 b.append(where,pill(r?.level,r?.age));
 b.onclick=()=>openSheet(place);
 li.append(b);return li
}
const note=(text,more)=>{const p=el('p','note',text);p.setAttribute('role','status');return more?[p,...more]:[p]};
const mapButton=()=>{const a=el('a','link',tr('fullmap.see'));a.href=$('#fullMap').href;return a};

function draw(){
 const focus=document.activeElement?.dataset?.key,t=now();
 let items=[],summary='',heading=tr('jam.h'),busy=false;
 const found=list?Jams.results(list,status?.states||{},t,labelOf,$('#q').value):null;
 if(list===null||status===null)items=note(tr('jam.error'),[Object.assign(el('button','link',tr('jam.retry')),{onclick:refresh})]);
 else if(list===undefined||status===undefined)busy=true,items=note(tr('jam.loading'));
 if(found&&list){
  // Search results replace the list. Without a /status they carry no reading, and the error note stays on top.
  heading=tr('q.h');
  const ul=el('ul','rows');
  for(const r of found.rows)ul.append(rowFor(r.place,r.level&&r))
  items=[...(status===null?items:[]),...(found.count?[ul]:note(tr('q.none')))];
  if(found.count>found.rows.length)items.push(el('p','muted',tr('q.more',{n:found.rows.length,count:found.count})));
  if(camsFailed)items.push(el('p','muted',tr('q.err')));
 }else if(list&&status){
  const b=Jams.board(status,list,t);
  if(b.kind==='error')items=note(tr('jam.error'),[Object.assign(el('button','link',tr('jam.retry')),{onclick:refresh})]);
  else if(b.kind==='jams'){
   summary=tr(b.count===1?'jam.sum.1':'jam.sum.n',{n:b.count,ago:ago(t-b.seen)});
   const ul=el('ul','rows');
   for(const r of b.rows)ul.append(rowFor(r.place,r));
   items=[ul];
   if(b.count>b.rows.length)items.push(el('p','muted',tr('jam.cut',{n:b.rows.length,count:b.count})));
  }else{
   const empty=b.kind==='empty';
   items=note(tr(empty?'jam.empty':'jam.stale'),[el('p','muted',b.seen===null?'':tr(empty?'jam.empty.time':'jam.stale.time',{ago:ago(t-b.seen)})),mapButton()]);
   items[0].classList.add('big')
  }
 }
 $('#listTitle').textContent=heading;$('#summary').textContent=summary;
 const box=$('#board');box.setAttribute('aria-busy',String(busy));box.replaceChildren(...items);
 if(focus)box.querySelector('[data-key="'+CSS.escape(focus)+'"]')?.focus({preventScroll:true});
 if(open)fillSheet()
}

async function refresh(){
 lastFetch=Date.now();
 try{
  // A plain fetch also tells the service a viewer is here, which --while-open waits for.
  const r=await fetch('/status',{signal:AbortSignal.timeout(8000)});
  if(!r.ok)throw Error(r.status);
  const s=await r.json();
  if(s.version!==2||!s.states)throw Error('format');
  offset=s.now-Date.now()/1000;status=s
 }catch{status=null}
 draw()
}
// Redraw every 20 seconds so ages stay honest, and fetch once a minute. Nothing runs while the tab is hidden.
function tick(){
 clearTimeout(timer);
 if(document.hidden)return;
 if(Date.now()-lastFetch>=REFRESH)refresh();else draw();
 timer=setTimeout(tick,20000)
}
document.addEventListener('visibilitychange',tick);

// Search needs the camera labels, so cameras.json is fetched when the box is first used.
async function loadCams(){
 if(cams||camsFailed===null)return;
 camsFailed=null;
 try{cams=await (await fetch('cameras.json')).json();camsFailed=false}catch{camsFailed=true}
 draw()
}
$('#q').addEventListener('input',()=>{loadCams();draw()});
$('#q').addEventListener('keydown',e=>{if(e.key==='Escape'&&$('#q').value){$('#q').value='';draw()}});

const sheet=$('#sheet');
const script=src=>new Promise((ok,no)=>{const s=document.createElement('script');s.src=src;s.onload=ok;s.onerror=no;document.head.append(s)});
let loading=null;
// player.js and hls.js come with the first video, and a browser that plays HLS itself skips hls.js.
const video=()=>loading??=script('player.js').then(()=>document.createElement('video').canPlayType('application/vnd.apple.mpegurl')||script('hls.light.min.js')).catch(e=>{loading=null;throw e});
async function play(place,cam){
 try{await video()}catch{
  $('#playerMessage').textContent=tr('video.unavailable');$('#blank').hidden=$('#retryVideo').hidden=false;
  $('#retryVideo').onclick=()=>{$('#blank').hidden=true;play(place,cam)};return
 }
 if(open===place)Player.watch(cam,cams?.[cam]||{})
}
function fillSheet(){
 const r=status&&Jams.worst(open,status.states,now());
 $('#sheetName').textContent=open.street;
 $('#sheetWhere').textContent=Jams.repeats(open)?'':tr('near',{name:open.landmark});
 const p=pill(r?.level,r?.age).firstChild;
 $('#sheetPill').replaceWith(Object.assign(p,{id:'sheetPill'}));
 $('#sheetAge').textContent=r?ago(r.age):'';
 const n=r&&Jams.rate(status.states[r.cam],now());
 $('#sheetRate').textContent=n?tr('sheet.rate',{n}):''
}
function openSheet(place){
 open=place;
 const r=status&&Jams.worst(place,status.states,now());
 openCam=r?r.cam:place.cams[0];
 fillSheet();
 sheet.showModal();
 play(place,openCam)
}
sheet.addEventListener('close',()=>{
 const key=open&&keyOf(open);
 open=null;
 if(typeof Player!=='undefined')Player.stop();
 $('#blank').hidden=true;
 if(key)document.querySelector('[data-key="'+CSS.escape(key)+'"]')?.focus()
});
$('#sheetClose').onclick=()=>sheet.close();
sheet.addEventListener('click',e=>{if(e.target===sheet)sheet.close()});
// Swipe down on the top of the sheet to close it.
let y0=null;
sheet.addEventListener('touchstart',e=>{y0=e.target.closest('.sheetTop')?e.touches[0].clientY:null},{passive:true});
sheet.addEventListener('touchend',e=>{if(y0!==null&&e.changedTouches[0].clientY-y0>70)sheet.close();y0=null});
window.addEventListener('pagehide',()=>{if(typeof Player!=='undefined')Player.stop()});

// A link with ?lang= keeps its language on the way to the map.
if(new URLSearchParams(location.search).has('lang'))$('#fullMap').search='?lang='+lang;
tick();
fetch('places.json').then(r=>r.json()).then(t=>list=Jams.places(t),()=>list=null).then(draw);

'use strict';
// Map navigation is local to the tab. Only the selected camera owns a player.
const View=(()=>{
 const preference=()=>{
  const param=new URLSearchParams(location.search).get('lite');
  if(param==='1'||param==='0')return param==='1';
  try{
   const saved=localStorage.getItem('atlas-lite');
   if(saved!==null)return saved==='1';
  }catch{}
  return !!navigator.connection?.saveData
 };
 const lite=preference();
 const load3D=()=>Promise.all([...$('#fullMap').content.querySelectorAll('script')].map(tag=>
  new Promise((resolve,reject)=>{
   const script=document.createElement('script');
   script.src=tag.getAttribute('src');script.onload=resolve;script.onerror=reject;
   document.head.append(script)
  })));
 const body=document.body,handle=$('#sheetHandle');
 let restoring=false,loaded=false,pending=null,toastTimer;

 function urlForView(){
  const url=new URL(location.href),q=url.searchParams;
  q.delete('camera');q.delete('landmark');
  if(site||pending)q.set('landmark',(site||pending).key);
  else if(panelOpen()&&!$('#cameraDetail').hidden)q.set('camera',String(id));
  if(roadMode)q.delete('layer');else q.set('layer','volume');
  return url
 }
 function link(replace=false){
  if(restoring)return;
  if(!replace)pending=null;
  const url=urlForView();
  if(url.href!==location.href)history[replace?'replaceState':'pushState'](null,'',url)
 }
 function restore(){
  restoring=true;
  try{
   const q=new URLSearchParams(location.search),raw=q.get('camera');
   const target=sites.find(p=>p.key===q.get('landmark'));
   pending=target||null;
   dropdown(false);closeSite(false,true);backTo=null;
   setLayer(q.get('layer'));
   if(!target&&raw!==null&&/^\d+$/.test(raw)&&cams[Number(raw)]&&!cams[Number(raw)].skip){
    choose(Number(raw));
   }else{
    overview();render();refreshMap();
    if(loaded)mapReady()
   }
  }finally{restoring=false}
 }
 function mapReady(){
  loaded=true;
  const place=pending;pending=null;
  if(place)visitSite(place)
 }
 async function share(){
  const url=urlForView();
  url.hash='';
  // Share the camera or landmark and layer, without private query parameters.
  for(const key of [...url.searchParams.keys()]){
   if(!['camera','landmark','layer'].includes(key))url.searchParams.delete(key);
  }
  if(lite)url.searchParams.set('lite','1');
  const data={title:site?.name||title(id),url:url.href};
  if(navigator.share){
   try{await navigator.share(data);return}
   catch(e){if(e.name==='AbortError')return}
  }
  try{
   await navigator.clipboard.writeText(url.href);
   text('#shareNote',tr('share.copied'));hide('#shareNote',false);
   clearTimeout(toastTimer);toastTimer=setTimeout(()=>hide('#shareNote',true),2600)
  }catch{
   $('#linkText').value=url.href;$('#linkDialog').showModal();$('#linkText').select()
  }
 }
 $('#share').onclick=$('#shareSite').onclick=share;
 $('#linkClose').onclick=()=>$('#linkDialog').close();
 $('#liteToggle').setAttribute('aria-pressed',String(lite));
 $('#liteToggle').onclick=()=>{
  const url=urlForView(),value=lite?'0':'1';
  try{localStorage.setItem('atlas-lite',value)}catch{}
  url.searchParams.set('lite',value);
  // A new page releases the previous renderer, textures and animation loop.
  location.replace(url.href)
 };
 if(lite)$('#vehicleToggle').hidden=$('#vehicleCount').hidden=$('#tilt').hidden=true;

 function layers(open){
  body.classList.toggle('layersOpen',open);
  $('#layersToggle').setAttribute('aria-expanded',String(open));
  scheduleTags()
 }
 $('#layersToggle').onclick=()=>layers(!body.classList.contains('layersOpen'));
 document.addEventListener('pointerdown',e=>{
  if(body.classList.contains('layersOpen')&&!e.target.closest('#mapLayers,#layersToggle'))layers(false)
 });
 addEventListener('keydown',e=>{
  if(e.key==='Escape'&&body.classList.contains('layersOpen')){
   layers(false);$('#layersToggle').focus();
  }
 });
 function resize(){
  if(flat)flat.invalidateSize({animate:false});
  else if(map)map.resize();
  scheduleTags()
 }
 function settle(level){
  const wasMini=body.dataset.sheet==='mini';
  body.dataset.sheet=level;
  if(mobile()&&wasMini!==(level==='mini'))syncPlayer();
  const expanded=level==='full';
  $('#sheetBody').inert=mobile()&&level==='mini';
  handle.setAttribute('aria-expanded',String(expanded));
  text('#sheetAction',tr(expanded?'sheet.down':'sheet.up'));
  $('#sheetBody').scrollTop=0;
  if(mobile())resize()
 }
 function minimize(){if(mobile())settle('mini')}
 function present(kind){
  body.dataset.panel=kind;layers(false);
  text('#sheetTitle',kind==='camera'?title(id):kind==='site'?site.name:tr('activity'));
  $('aside').scrollTop=0;
  settle(kind==='camera'||kind==='site'?'peek':'summary')
 }
 const smaller=()=>body.dataset.panel==='overview'?'summary':'peek';
 handle.onclick=()=>settle(body.dataset.sheet==='full'?smaller():'full');
 let drag=null;
 handle.onpointerdown=e=>{
  if(!e.isPrimary||e.button!==0)return;
  drag={y:e.clientY,pointer:e.pointerId};
  handle.setPointerCapture(e.pointerId);
 };
 handle.onpointermove=e=>{
  if(drag?.pointer===e.pointerId){
   const delta=Math.max(-60,Math.min(60,e.clientY-drag.y));
   $('aside').style.transform='translateY('+delta+'px)'
  }
 };
 function release(){drag=null;$('aside').style.transform=''}
 handle.onpointercancel=release;
 handle.onpointerup=e=>{
  if(drag?.pointer!==e.pointerId)return;
  const delta=e.clientY-drag.y;release();
  if(Math.abs(delta)<25)return;
  // A drag also synthesizes a click. Consume only that pointer click.
  const suppress=event=>{if(event.detail)event.stopImmediatePropagation()};
  handle.addEventListener('click',suppress,{capture:true,once:true});
  setTimeout(()=>handle.removeEventListener('click',suppress,true),400);
  settle(delta<0?'full':body.dataset.sheet==='full'?smaller():'mini')
 };
 const breakpoint=matchMedia('(max-width: 760px)');
 breakpoint.addEventListener('change',()=>{
  layers(false);settle(smaller());resize();syncPlayer()
 });
 $('#jumpNear').onclick=()=>{
  const section=$('#alternatives');
  section.open=true;settle('full');
  section.querySelector('summary').focus({preventScroll:true});
  $('#sheetBody').scrollTop=section.getBoundingClientRect().top-$('#sheetBody').getBoundingClientRect().top-8
 };

 // Cache distances per selection. Region, playback health and readings can
 // change each poll. Other feeds need no requests or video thumbnails.
 let origin=-1,candidates=[],lastList='',wasOffline=false;
 function nearby(){
  const section=$('#alternatives'),list=$('#cameraNearby');
  if($('#cameraDetail').hidden||!mapped(id)){section.hidden=$('#jumpNear').hidden=true;return}
  if(origin!==id){
   origin=id;
   candidates=Landmarks.nearest({at:at(id)},cams,cams.length).filter(r=>r.i!==id&&r.m<=5000);
   section.open=false;wasOffline=false;lastList=''
  }
  if(!wasOffline&&offline(id))section.open=true;
  wasOffline=offline(id);
  const closest=candidates.filter(r=>inRegion(r.i));
  const rows=closest.filter(r=>!offline(r.i)).concat(closest.filter(r=>offline(r.i))).slice(0,6);
  section.hidden=$('#jumpNear').hidden=!rows.length;
  if(!rows.length)return;
  text('#nearCount',String(rows.length));
  const signature=rows.map(r=>r.i).join(',');
  if(lastList!==signature){
   lastList=signature;
   list.replaceChildren(...rows.map(({i})=>{
    const b=document.createElement('button'),name=document.createElement('span');
    b.type='button';b.dataset.i=i;
    name.textContent=title(i);name.append(document.createElement('small'));
    b.append(name,document.createElement('b'));
    b.onclick=()=>{choose(i);$('#name').focus({preventScroll:true})};
    return b
   }))
  }
  rows.forEach(({i,m},j)=>{
   const b=list.children[j],c=condition(i),off=offline(i);
   const status=off?tr('offline'):c?c.text:cams[i].external?tr('open.player'):tr('no.estimate');
   const distance=m<5?tr('near.same'):Landmarks.distance(m,lang);
   b.querySelector('small').textContent=[distance,c?ago(c.age):''].filter(Boolean).join(' · ');
   b.querySelector('b').textContent=status;
   b.style.setProperty('--tone',c?.color||'#a7afb7');
   b.dataset.state=Landmarks.rowState(off,c)
  })
 }
 function start(){
  restore();
  addEventListener('popstate',restore)
 }
 return {expand:()=>settle('full'),lite,load3D,link,start,mapReady,present,minimize,resize,layers,nearby}
})();

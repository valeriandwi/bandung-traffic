'use strict';
const AtlasPWA=(()=>{
 const key='atlas-offline-favorites-v1';
 const byId=id=>document.getElementById(id);
 const levels=['moving','slow','heavy','stopped'];
 function read(){
  const raw=localStorage.getItem(key);
  let items;
  try{items=JSON.parse(raw||'[]')}catch{return []}
  return Array.isArray(items)?items.filter(r=>r&&typeof r.id==='string'&&typeof r.name==='string'):[]
 }

 // Only keep a label and the last timestamped measurement per favorite.
 // No coordinates, media, camera URLs or API responses are stored.
 let previous=null;
 function remember(){
  if(!saved.size&&previous==='[]')return;
  try{
   const old=new Map(read().map(r=>[r.id,r]));
   const rows=[];
   for(const i of saved){
    const camera=cams[i],row=old.get(camera.id)||{id:camera.id,name:title(i)};
    row.name=title(i);
    const sample=connected&&condition(i);
    if(sample&&Number.isFinite(sample.observed)&&sample.observed>=(row.at||0)){
     row.at=sample.observed;
     row.level=sample.volume?null:sample.level;
     row.rate=sample.volume?trafficAt(i).rate:null
    }
    rows.push(row)
   }
   const value=JSON.stringify(rows);
   if(value===previous)return;
   if(rows.length)localStorage.setItem(key,value);
   else localStorage.removeItem(key);
   previous=value
  }catch{} // An unavailable storage area must never interrupt live viewing.
 }

 function offline(){
  const list=byId('savedList'),empty=byId('emptySaved');
  const fmt=new Intl.DateTimeFormat(lang==='id'?'id-ID':'en-GB',{
   timeZone:'Asia/Jakarta',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false
  });
  try{
   for(const row of read().reverse()){
    const li=document.createElement('li'),name=document.createElement('strong');
    const value=document.createElement('span'),when=document.createElement('small');
    name.textContent=row.name;
    const date=new Date(row.at*1000);
    if(row.at&&Number.isFinite(date.getTime())){
     when.textContent=fmt.format(date)+' WIB';
     if(levels.includes(row.level))value.textContent=tr(`road.${row.level}`);
     else if(Number.isFinite(row.rate))value.textContent=tr('rate.short',{n:row.rate})
    }else when.textContent=tr('pwa.missing');
    li.append(name,value,when);list.append(li)
   }
  }catch{empty.textContent=tr('pwa.storage')}
  empty.hidden=!!list.children.length;
  function retry(){
   if(location.pathname==='/offline.html')location.replace('/?lang='+lang);
   else location.reload()
  }
  byId('reconnect').onclick=retry;
  addEventListener('online',retry,{once:true})
 }
 if(byId('savedList')){offline();return}

 const controls=[...document.querySelectorAll('.installApp')];
 const standalone=matchMedia('(display-mode: standalone)');
 const apple=/iPhone|iPad|iPod/.test(navigator.userAgent)||
  (navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
 const dialog=byId('installInfo');
 let promptEvent=null,installed=false;
 let worker;
 // Some browsers expose the property but block access under privacy settings.
 try{if(window.isSecureContext)worker=navigator.serviceWorker}catch{}
 function updateInstall(){
  for(const b of controls)b.hidden=!worker||installed||standalone.matches||!!navigator.standalone
 }
 async function install(){
  if(promptEvent){
   const event=promptEvent;promptEvent=null;
   try{
    await event.prompt();
    const choice=await event.userChoice;
    if(choice.outcome==='accepted'){installed=true;updateInstall()}
    return
   }catch{} // A browser can invalidate the prompt before the click.
  }
  byId('installHint').textContent=apple?tr('pwa.apple'):tr('pwa.browser');
  dialog.showModal()
 }
 byId('installClose').onclick=()=>dialog.close();
 for(const b of controls)b.onclick=install;
 addEventListener('beforeinstallprompt',event=>{
  event.preventDefault();promptEvent=event;updateInstall()
 });
 addEventListener('appinstalled',()=>{installed=true;promptEvent=null;updateInstall()});
 standalone.addEventListener?.('change',updateInstall);
 updateInstall();

 const notice=byId('offlineNotice');
 function connection(){
  notice.hidden=navigator.onLine!==false;
  const link=notice.querySelector('a');
  link.hidden=!worker?.controller;
  link.href='/offline.html?lang='+lang
 }
 addEventListener('offline',connection);addEventListener('online',connection);
 connection();
 if(worker){
  worker.addEventListener('controllerchange',connection);
  worker.register('/sw.js',{scope:'/',updateViaCache:'none'})
   .catch(error=>console.warn('Atlas offline setup failed',error))
 }
 return {remember}
})();

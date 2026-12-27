'use strict';
// One live viewer per tab. Opening or closing it never sends a detector command.
const Player=(()=>{
 const video=$('#picture video'),viewer=$('#viewer'),blank=$('#blank'),badge=$('#badge');
 const retry=$('#retryVideo'),message=$('#playerMessage');
 const icon=$('#unavailableIcon');icon.src=OFFLINE_ICON;
 let stream=null,current=null,timer=null;
 function stop(){
  current=null;
  retry.onclick=null;
  clearTimeout(timer);
  video.onpause=video.onplaying=video.onerror=video.onwaiting=video.onended=null;
  if(stream){stream.destroy();stream=null}
  video.pause();video.removeAttribute('src');video.load();
  viewer.removeAttribute('src');
  video.hidden=viewer.hidden=badge.hidden=blank.hidden=true;
 }
 function watch(i,cam,attempt=0){
  stop();
  if(cam.external){
   viewer.hidden=false;
   viewer.src=cam.source;
   return;
  }
  const session=current={i};
  const url='/live/'+i+'/index.m3u8';
  function unavailable(){
   if(current!==session)return;
   stop();
   feedResult(i,false);icon.hidden=false;
   message.textContent=tr('video.unavailable');
   blank.hidden=retry.hidden=false;
   retry.onclick=()=>watch(i,cam);
   // One automatic retry per selection. stop() cancels it on camera changes,
   // manual retry, hidden tabs and panel close.
   if(!attempt)timer=setTimeout(()=>watch(i,cam,1),6000);
  }
  function loading(){
   if(current!==session)return;
   clearTimeout(timer);
   icon.hidden=!offline(i);
   message.textContent=tr('video.opening');
   blank.hidden=false;retry.hidden=badge.hidden=true;
   timer=setTimeout(unavailable,30000);
  }
  function play(){
   if(current!==session)return;
   video.play().catch(e=>{
    if(current!==session||e.name==='AbortError')return;
    if(e.name!=='NotAllowedError')return unavailable();
    clearTimeout(timer);blank.hidden=true; // Native controls allow a manual start.
   });
  }
  loading();video.muted=true;video.hidden=false;
  video.onwaiting=loading;
  video.onpause=()=>{badge.hidden=true};
  video.onplaying=()=>{
   if(current!==session)return;
   clearTimeout(timer);
   blank.hidden=true;badge.hidden=false;feedResult(i,true);
  };
  video.onended=video.onerror=unavailable;
  if(video.canPlayType('application/vnd.apple.mpegurl')){
   video.src=url;play();
  }else if(window.Hls?.isSupported()){
   stream=new Hls({backBufferLength:0,maxBufferLength:18,liveSyncDurationCount:1,
    liveMaxLatencyDurationCount:3,lowLatencyMode:false});
   stream.on(Hls.Events.ERROR,(_,data)=>{if(data.fatal)unavailable()});
   stream.on(Hls.Events.MANIFEST_PARSED,play);
   stream.loadSource(url);stream.attachMedia(video);
  }else unavailable();
 }
 return {watch,stop,playing:i=>current?.i===i&&!badge.hidden};
})();

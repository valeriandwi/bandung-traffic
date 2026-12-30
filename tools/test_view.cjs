// Offline integration test. See V1.2.md for the optional jsdom dependency.
// Load the shipped UI and Leaflet. Fake only the DOM surfaces unavailable in
// Node, video playback, status responses and a failed WebGL engine download.
const fs=require('node:fs'),assert=require('node:assert/strict'),{JSDOM}=require('jsdom')
const read=x=>fs.readFileSync('site/dist/'+x,'utf8')
const tick=(ms=5)=>new Promise(resolve=>setTimeout(resolve,ms))
async function check(lang,route,width=390){
 const {window:w}=new JSDOM(read('atlas.html'),{runScripts:'outside-only',url:'https://bandungtraffic.test/?lang='+lang+route,pretendToBeVisual:true});
 const d=w.document,$=s=>d.querySelector(s);
 const navigate=direction=>new Promise((resolve,reject)=>{
  const timeout=w.setTimeout(()=>reject(Error('Missing popstate on '+direction)),2000)
  w.addEventListener('popstate',()=>{w.clearTimeout(timeout);resolve()},{once:true})
  w.history[direction]()
 })
 try{
 let clipboard=''
 const now=Date.now()/1000
 const row=age=>({status:age<=45?'recent':'held',sourceTime:now-age,counts:[2,3,0,0,1,0,0,0],seconds:13,road:{level:'moving',observed:now-age,tracks:8,seconds:12,queued:0}})
 const status={now,revision:'first',version:2,queued:[47,48],passSeconds:1800,states:{47:row(20),48:row(660),49:{status:'unavailable'},50:row(950),51:{status:'unavailable',videoAvailable:true}}}
 const polls=[]
 status.states[47].quality={score:85,reason:'clear'}
 status.states[48].quality={score:52,reason:'dark'}
 const cameras=JSON.parse(read('cameras.json'))
 w.localStorage.setItem('atlas-favorites','[48,999999]')
 if(lang==='en')w.localStorage.setItem('atlas-offline-favorites-v1','{broken')
 let historyCalls=0,fixes=0,deny=false
 const historyData={camera:48,weekday:0,end:'08:00',patterns:[{day:0,hour:8,days:3,level:'slow'}],
  trend:Array.from({length:6},(_,i)=>({time:'07:'+i+'0',rate:i?i*4:null,seconds:i?15:0,level:i===5?'heavy':i===4?'slow':null}))}
 w.navigator.geolocation={getCurrentPosition(ok,error){
  fixes++
  if(deny)return error({code:1})
  ok({coords:{latitude:Number(cameras[48].lat),longitude:Number(cameras[48].lng)}})
 }}
 let submission
 w.fetch=async (url,options)=>{
  if(url==='/incidents'){
   if(options.method==='POST'){submission=JSON.parse(options.body);return {status:202}}
   return {ok:true,json:async()=>({now,ttl:3600,feed:true,items:[
    {camera:cameras[48].id,kind:'crash',state:'approved',stamp:now-60},
    {camera:cameras[48].id,kind:'flood',state:'nearby',meters:87,stamp:now-15,source:'https://data.petabencana.id/'},
    {camera:cameras[48].id,kind:'flood',state:'nearby',meters:123,stamp:now-3700}
   ]})}
  }
  if(url.startsWith('/insights?')){
   historyCalls++;assert.equal(url,'/insights?camera=48')
   return {ok:true,json:async()=>historyData}
  }
  if(url.startsWith('/status?since=')){
   polls.push(url)
   if(url.endsWith('=first'))return {ok:true,json:async()=>({now,version:2,revision:'second',base:'first',states:{47:{...row(1),road:null,quality:{score:40,reason:'dark'}}},removed:[49]})}
   return {ok:true,json:async()=>status}
  }
  return {ok:true,json:async()=>JSON.parse(read(url))}
 }
 Object.defineProperty(w.navigator,'clipboard',{value:{writeText:async (t)=>{clipboard=t}}})
 w.innerWidth=width;w.innerHeight=844
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true}
 w.HTMLDialogElement.prototype.close=function(){this.open=false}
 w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=()=>{}
 w.HTMLMediaElement.prototype.canPlayType=()=>'probably'
 w.HTMLMediaElement.prototype.play=async()=>{}
 w.HTMLCanvasElement.prototype.getContext=()=>new Proxy({measureText:()=>({width:80})},{get:(obj,p)=>obj[p]||(()=>{})})
 w.HTMLElement.prototype.focus=()=>{}
 w.matchMedia=()=>({matches:width<=760,addEventListener(){}})
 w.scrollTo=()=>{}
 w.requestAnimationFrame=()=>0;
 const scripts=[...d.scripts].map(el=>el.getAttribute('src')).filter(Boolean)
 const js=scripts.filter(n=>!n.includes('hls.')).map(read).join('\n;\n')
 const loaded=[]
 const append=d.head.append.bind(d.head)
 d.head.append=script=>{loaded.push(script.getAttribute('src'));append(script);if(script.onload)queueMicrotask(()=>script.onerror(new Error('3D unavailable in test')))}
 w.console.warn=err=>{if(err?.message!=='3D unavailable in test')throw err}
 w.eval(js+'\nwindow.test={render,refreshStatus,states:()=>states,getId:()=>id,select:choose,getMap:()=>flat,place:()=>visitSite(sites[0])}')
 await tick(60)
 const U=w.test,txt=s=>$(s).textContent
 console.log(lang,width,route)
 assert(U.getMap(),'missing map '+txt('#notice'))
 assert.deepEqual(loaded,route.includes('lite=1')?[]:['maplibre-gl.js','landmark3d.js','vehicles.js'])
 assert.equal($('#notice').hidden,route.includes('lite=1'))
 assert.equal(txt('.version'),'v1.6')
 const checkLayer=layer=>{
  assert.equal($('[data-layer].on')?.dataset.layer,layer)
  assert.equal($('[data-layer][aria-pressed=true]')?.dataset.layer,layer)
  assert.equal($('#roadLegend').hidden,layer!=='roads')
  assert.equal($('#countLegend').hidden,layer!=='volume')
 }
 checkLayer('roads')
 assert.equal(fixes,0);assert.equal(historyCalls,0)
 assert.deepEqual(JSON.parse(w.localStorage.getItem('atlas-favorites')),[cameras[48].id])
 const offlineKey='atlas-offline-favorites-v1'
 const snapshots=JSON.parse(w.localStorage.getItem(offlineKey))
 assert.equal(snapshots.length,1)
 assert.deepEqual(Object.keys(snapshots[0]).sort(),['at','id','level','name','rate'])
 assert.equal(snapshots[0].at,status.states[48].road.observed)
 assert.equal(snapshots[0].level,'moving')
 if(route.includes('camera=invalid')){
  assert($('#cameraDetail').hidden)
  assert(!$('#overview').hidden)
  $('[data-quick=favorites]').click()
  assert.equal($('#quickList button').dataset.i,'48')
  $('#quickList button').click()
  assert.equal($('#save').getAttribute('aria-pressed'),'true')
  $('#save').click()
  assert.equal(w.localStorage.getItem('atlas-favorites'),'[]')
  assert.equal(w.localStorage.getItem(offlineKey),null)
  $('#backToReadings').click();assert(!$('#quickList button'))
  $('[data-quick=nearMe]').click()
  assert.equal(fixes,1)
  assert($('#quickList button[data-i="48"]'))
  assert($('#quickList').children.length<=12)
  assert(!w.location.search.includes(cameras[48].lat))
  deny=true;$('#retryLocation').click()
  assert(!$('#quickList button'));assert(!$('#retryLocation').hidden)
  assert(txt('#quickNote').includes(lang==='en'?'Allow':'Izinkan'))
  status.states[47].road.level='heavy'
  Object.assign(status.states[48].road,{level:'stopped',queued:75})
  status.states[50].road.level='stopped' // expired
  U.render()
  $('[data-quick=hotspots]').click()
  assert.deepEqual([...d.querySelectorAll('#quickList button')].map(b=>b.dataset.i),['48','47'])
  $('#quickList button').click()
  assert.equal(U.getId(),48);assert.equal(historyCalls,0)
  assert.equal($('#confidenceValue').dataset.tone,'low')
  assert.equal(txt('#qualityValue'),'52 / 100')
  await tick()
  assert.equal($('#incidentList').children.length,2)
  assert(txt('#incidentList').includes('87 m'))
  assert(txt('#incidentList').includes(lang==='en'?'Crash':'Kecelakaan'))
  $('#reportOpen').click()
  $('#reportKind').value='flood'
  $('#reportNote').value='Test location'
  await $('#reportForm').onsubmit({preventDefault(){}})
  assert.deepEqual(submission,{camera:cameras[48].id,kind:'flood',note:'Test location'})
  assert(txt('#reportResult').includes(lang==='en'?'review':'peninjauan'))
  $('#reportClose').click()
  assert.equal($('#incidentList').children.length,2)
  assert(txt('#briefText').includes('75%'))
  assert(txt('#briefAge').includes('11')&&txt('#briefAge').includes('12'))
  assert(txt('#briefStreet').length>0)
  assert($('#unusual').hidden)
  $('#insights').open=true;await tick(20)
  assert.equal(historyCalls,1)
  assert.equal($('#trendBars').children.length,6)
  assert.equal($('#patternGrid').children.length,24)
  assert.equal($('#patternGrid button:enabled').textContent,'08')
  assert(txt('#trendDirection').includes(lang==='en'?'Worsening':'Makin macet'))
  $('#patternDay').value='2';$('#patternDay').onchange()
  assert(!$('#patternGrid button:enabled'))
  U.render();assert.equal(historyCalls,1)
  Object.assign(status.states[47].road,{usual:'moving',days:3,quality:85})
  U.select(47)
  assert.equal($('#confidenceValue').dataset.tone,'high')
  assert(!$('#unusual').hidden)
  assert(txt('#briefText').includes(lang==='en'?'usually lighter':'Biasanya'))
  assert(!txt('#briefText').includes('75%'))
  assert(!$('#incidentList article'))
  assert(!$('#insights').open);assert($('#historyContent').hidden)
  $('#backToReadings').click();$('#quickClose').click()
  assert(!$('#network').hidden&&!$('#overview').hidden)
  assert(!$('#alertCount').hidden)
  $('#alertCount').click()
  assert.equal($('#quickList').children.length,1)
  assert.equal($('#quickList button').dataset.i,'47')
  $('#quickList button').click()
  const before=polls.length
  Object.defineProperty(d,'hidden',{value:true,configurable:true})
  d.dispatchEvent(new w.Event('visibilitychange'))
  await U.refreshStatus()
  assert.equal(polls.length,before)
  Object.defineProperty(d,'hidden',{value:false,configurable:true})
  d.dispatchEvent(new w.Event('visibilitychange'))
  await tick(20)
  assert.equal(polls.at(-1),'/status?since=first')
  assert(!U.states()[49]);assert(U.states()[48])
  const uncertain={status:'recent',sourceTime:now,seconds:13,counts:null,zeroReason:'motion',quality:{score:35,reason:'dark'}}
  U.states()[46]=uncertain
  U.select(46)
  assert($('#volumeCard').hidden&&$('#stats').hidden)
  assert(txt('#readingState').includes(lang==='id'?'ada gerakan':'movement near'))
  assert.equal(txt('#qualityValue'),'35 / 100')
  assert.equal(txt('#briefText'),txt('#readingState'))
  // An independent traffic estimate can survive a rejected volume.
  U.states()[46]={...uncertain,road:row(1).road}
  $('[data-layer=volume]').click()
  U.render()
  assert($('#volumeCard').hidden)
  assert(!txt('#readings').includes('NaN'))
  assert(txt('#briefText').includes(lang==='en'?'flowing':'lancar'))
  $('[data-layer=roads]').click()
  U.states()[46]={...uncertain,zeroReason:'quality'}
  U.render()
  assert(txt('#readingState').includes(lang==='id'?'kurang jelas':'limited visibility'))
  U.states()[46]={...row(1),counts:Array(8).fill(0),road:null}
  U.render()
  assert(!$('#volumeCard').hidden);assert.equal(txt('#rate'),'0')
  assert(txt('#briefText').includes(lang==='en'?'No crossings':'Tidak ada kendaraan'))
  U.states()[46].quality={score:0,reason:'frozen'}
  U.render()
  assert(txt('#briefText').includes(lang==='en'?'frozen':'macet'))
  U.select(47)
  assert.equal(txt('#qualityValue'),'40 / 100')
  assert(txt('#briefText').includes(lang==='en'?'6 vehicles':'6 kendaraan'))
  assert(txt('#briefText').includes('13'))
  assert.equal($('#confidenceValue').dataset.tone,'none')
  assert($('#unusual').hidden)
  Object.defineProperty(w.navigator,'onLine',{value:false,configurable:true})
  w.dispatchEvent(new w.Event('offline'))
  assert(!$('#offlineNotice').hidden)
  assert(txt('#briefText').includes(lang==='en'?'Connection lost':'Koneksi terputus'))
  assert.equal(txt('#briefAge'),'')
  assert.equal(Object.keys(U.states()).length,0)
  const count=polls.length
  await U.refreshStatus();assert.equal(polls.length,count)
  Object.defineProperty(w.navigator,'onLine',{value:true,configurable:true})
  w.dispatchEvent(new w.Event('online'));await tick(20)
  assert($('#offlineNotice').hidden)
  assert.equal(polls.at(-1),'/status?since=0')
  return
 }
 if(route.includes('landmark=')){
  assert(d.body.classList.contains('siteOpen'));assert.equal(txt('#siteName'),'Gedung Sate')
  await $('#shareSite').onclick();assert(clipboard.includes('landmark=sate'))
  $('#nearby button').click();assert(w.location.href.includes('camera='));assert(!$('#backToLandmark').hidden)
  return
 }
 assert.equal(U.getId(),48)
 if(width<=760){
  $('#jumpNear').click();assert($('#alternatives').open)
  assert.equal(d.body.dataset.sheet,'full')
  $('#center').click();assert.equal(d.body.dataset.sheet,'mini')
  assert.equal($('#picture video').hasAttribute('src'),false)
  $('#sheetHandle').click();assert.equal(d.body.dataset.sheet,'full')
  $('#sheetHandle').click()
 }
 assert.equal($('#cameraNearby').children.length,6)
 assert.equal(d.body.dataset.sheet,'peek');$('#sheetHandle').click();assert.equal(d.body.dataset.sheet,'full')
 $('#sheetHandle').click();assert.equal(d.body.dataset.sheet,'peek')
 const list=[...d.querySelectorAll('#cameraNearby button')].map(b=>Number(b.dataset.i))
 assert(!list.includes(48));assert.notEqual(list[0],49)
 const next=list[0]
 $('#cameraNearby button').click()
 assert.equal(U.getId(),next);assert.equal(new URL(w.location.href).searchParams.get('camera'),String(next))
 $('#layersToggle').click();assert(d.body.classList.contains('layersOpen'))
 $('[data-layer=volume]').click()
 await $('#share').onclick()
 assert.equal(new URL(clipboard).searchParams.get('camera'),String(next));
 assert.equal(new URL(clipboard).searchParams.has('lite'),route.includes('lite=1'))
 let shared
 w.navigator.share=async data=>{shared=data}
 await $('#share').onclick()
 assert.equal(shared.url,clipboard)
 w.navigator.share=undefined
 const saved=w.navigator.clipboard.writeText
 w.navigator.clipboard.writeText=async()=>{throw new Error('denied')}
 await $('#share').onclick()
 assert($('#linkDialog').open)
 assert.equal($('#linkText').value,clipboard)
 $('#linkClose').click()
 w.navigator.clipboard.writeText=saved
 assert(clipboard.includes('layer=volume'));assert(!clipboard.includes('lang='))
 await navigate('back')
 assert.equal(U.getId(),48);checkLayer('roads')
 await navigate('forward');assert.equal(U.getId(),next);checkLayer('volume')
 $('#backToReadings').click();assert(!w.location.href.includes('camera='))
 assert.equal($('#cameraDetail').hidden,true);assert.equal($('#overview').hidden,false)
 U.select(49);assert.equal($('#alternatives').open,true)
 const video=$('#picture video'),source=video.getAttribute('src')
 assert.equal(source,'/live/49/index.m3u8')
 U.place();assert.equal(txt('#siteName'),'Gedung Sate')
 assert.equal(U.getId(),49);assert(!video.hasAttribute('src'),'hidden landmark stream is still active')
 d.dispatchEvent(new w.Event('visibilitychange'))
 assert(!video.hasAttribute('src'))
 $('#closePanel').click()
 assert.equal(video.getAttribute('src'),source)
 U.place()
 assert(w.location.href.includes('landmark=sate'))
 $('#nearby button').click()
 assert(w.location.href.includes('camera='))
 await navigate('back');assert(d.body.classList.contains('siteOpen'),'landmark lost on back '+w.location.href)
 }finally{w.close()}
}
;(async()=>{for(const lang of ['id','en'])for(const [route,width] of [['&camera=48&lite=1',390],['&camera=48&lite=0',1280],['&landmark=sate&lite=1',360],['&camera=invalid&lite=1&layer=invalid',390]])await check(lang,route,width)})().catch(e=>{console.error(e);process.exitCode=1})

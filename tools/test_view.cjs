// Offline integration test. See V1.2.md for the optional jsdom dependency.
// Load the shipped UI and Leaflet. Fake only the DOM surfaces unavailable in
// Node, video playback, status responses and a failed WebGL engine download.
const fs=require('node:fs'),assert=require('node:assert/strict'),{JSDOM}=require('jsdom')
const read=x=>fs.readFileSync('site/dist/'+x,'utf8')
const tick=(ms=5)=>new Promise(resolve=>setTimeout(resolve,ms))
async function check(lang,route,width=390){
 const {window:w}=new JSDOM(read('atlas.html'),{runScripts:'outside-only',url:'https://bandungtraffic.test/?lang='+lang+route,pretendToBeVisual:true});
 const d=w.document,$=s=>d.querySelector(s);
 try{
 let clipboard=''
 const now=Date.now()/1000
 const row=age=>({status:age<=45?'recent':'held',sourceTime:now-age,counts:[2,3,0,0,1,0,0,0],seconds:13,road:{level:'moving',observed:now-age,tracks:8,seconds:12,queued:0}})
 const status={now,version:2,queued:[47,48],passSeconds:1800,states:{47:row(20),48:row(660),49:{status:'unavailable'},50:row(950),51:{status:'unavailable',videoAvailable:true}}}
 w.fetch=async url=>({ok:true,json:async()=>url==='/status'?status:JSON.parse(read(url))})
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
 w.eval(js+'\nwindow.test={getId:()=>id,select:choose,getMap:()=>flat,place:()=>visitSite(sites[0])}')
 await tick(60)
 const U=w.test,txt=s=>$(s).textContent
 console.log(lang,width,route)
 assert(U.getMap(),'missing map '+txt('#notice'))
 assert.deepEqual(loaded,route.includes('lite=1')?[]:['maplibre-gl.js','landmark3d.js','vehicles.js'])
 assert.equal($('#notice').hidden,route.includes('lite=1'))
 if(route.includes('camera=invalid')){
  assert($('#cameraDetail').hidden)
  assert(!$('#overview').hidden)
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
 w.history.back();await tick(25)
 assert.equal(U.getId(),48)
 w.history.forward();await tick(25);assert.equal(U.getId(),next)
 $('#backToReadings').click();assert(!w.location.href.includes('camera='))
 assert.equal($('#cameraDetail').hidden,true);assert.equal($('#overview').hidden,false)
 U.select(49);assert.equal($('#alternatives').open,true)
 U.place();assert.equal(txt('#siteName'),'Gedung Sate')
 assert(w.location.href.includes('landmark=sate'))
 $('#nearby button').click()
 assert(w.location.href.includes('camera='))
 w.history.back();await tick(25);assert(d.body.classList.contains('siteOpen'),'landmark lost on back '+w.location.href)
 }finally{w.close()}
}
;(async()=>{for(const lang of ['id','en'])for(const [route,width] of [['&camera=48&lite=1',390],['&camera=48&lite=0',1280],['&landmark=sate&lite=1',360],['&camera=invalid&lite=1',390]])await check(lang,route,width)})().catch(e=>{console.error(e);process.exitCode=1})

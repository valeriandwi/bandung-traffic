// Run from the repository root with the same jsdom dependency as test_view.cjs.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),{JSDOM}=require('jsdom')
const read=name=>fs.readFileSync('site/dist/'+name,'utf8')
const origin='https://atlas.test'
async function worker(){
 const events={},store=new Map(),evicted=[]
 let claimed=false,online=true
 const cache={
  async addAll(requests){
   for(const req of requests){
    const path=new URL(req.url).pathname
    assert(fs.existsSync('site/dist'+path))
    store.set(path,path)
   }
  },
  match:async path=>store.get(path)
 }
 const self={location:{origin},addEventListener:(k,f)=>events[k]=f,skipWaiting(){},clients:{claim(){claimed=true}}}
 const caches={open:async()=>cache,keys:async()=>['another-app','bandung-atlas-offline-old'],delete:k=>evicted.push(k)}
 const fetch=async req=>{if(!online)throw Error('offline');return {url:req.url,status:200}}
 class LocalRequest extends Request{constructor(path,options){super(new URL(path,origin),options)}}
 vm.runInNewContext(read('sw.js'),{self,caches,fetch,URL,Request:LocalRequest,Response})
 for(const name of ['install','activate']){
  let task
  events[name]({waitUntil:p=>{task=p}})
  await task
 }
 assert(claimed);assert.deepEqual(evicted,['bandung-atlas-offline-old'])
 const get=(path,mode='navigate',method='GET',headers={})=>{
  let result
  events.fetch({request:{url:new URL(path,origin).href,mode,method,headers:new Headers(headers)},respondWith:p=>{result=p}})
  return result
 }
 assert.equal((await get('/atlas?camera=48&lite=1')).url,origin+'/atlas?camera=48&lite=1')
 online=false
 for(const path of ['/','/atlas?camera=48','/atlas.html','/offline.html','/offline.html?lang=id','/offline.html?lang=en'])assert.equal(await get(path),'/offline.html')
 for(const path of ['/i18n.js','/pwa.js','/pwa.css','/manrope.woff2'])assert.equal(await get(path,'cors'),path)
 for(const path of ['/live/0/index.m3u8','/live/0/a.ts','/daily','/export.csv','/insights?camera=1',
                     '/status?since=123','/cameras.json','/unknown','https://tiles.test/1/2.png']){
  assert.equal(get(path),undefined);assert.equal(get(path,'cors'),undefined);assert(!store.has(path))
 }
 assert.equal(get('/offline.html?lang=id','cors'),undefined)
 assert.equal(get('/pwa.js?other=1','cors'),undefined)
 assert.equal(get('/','navigate','POST'),undefined)
 assert.equal(get('/icon-192.png','cors','GET',{Range:'bytes=1-2'}),undefined)
 console.log('Worker install, cache cleanup, navigation and live-data exclusions passed')
}
async function install(standalone,apple,blocked=false){
 const dom=new JSDOM(read('atlas.html'),{url:origin+'/?lang=en',runScripts:'outside-only'})
 const w=dom.window,d=w.document
 try{
  const serviceWorker=new w.EventTarget()
  let url
  serviceWorker.register=async path=>{url=path}
  Object.defineProperty(w,'isSecureContext',{value:true})
  Object.defineProperty(w.navigator,'serviceWorker',{get(){
   if(blocked)throw new w.DOMException('Blocked','SecurityError')
   return serviceWorker
  }})
  if(apple)Object.defineProperty(w.navigator,'userAgent',{value:'iPhone'})
  w.matchMedia=()=>({matches:standalone})
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true}
  w.HTMLDialogElement.prototype.close=function(){this.open=false}
  w.eval(read('i18n.js')+'\n;'+read('pwa.js'))
  const button=d.querySelector('.installApp')
  if(blocked){
   assert.equal(url,undefined);assert(button.hidden)
   assert(d.querySelector('#offlineNotice a').hidden)
   return
  }
  assert.equal(url,'/sw.js')
  assert.equal(button.hidden,standalone)
  if(standalone)return
  button.click()
  assert(d.querySelector('#installInfo').open)
  assert(d.querySelector('#installHint').textContent.includes(apple?'Safari':'browser menu'))
  d.querySelector('#installClose').click()
  let prompts=0
  const offer=new w.Event('beforeinstallprompt',{cancelable:true})
  offer.prompt=async()=>{prompts++}
  offer.userChoice=Promise.resolve({outcome:'accepted'})
  w.dispatchEvent(offer);assert(offer.defaultPrevented)
  await button.onclick()
  assert.equal(prompts,1);assert([...d.querySelectorAll('.installApp')].every(b=>b.hidden))
 }finally{w.close()}
}
function offline(lang){
 const dom=new JSDOM(read('offline.html'),{url:origin+'/atlas?camera=48&lang='+lang,runScripts:'outside-only'})
 const w=dom.window,list=w.document.querySelector('#savedList')
 try{
  w.localStorage.setItem('atlas-offline-favorites-v1',JSON.stringify([
   {id:'a',name:'<b>Pasteur</b>',level:'heavy',at:1770000000},
   {id:'b',name:'Dago',rate:18,at:1770000000},{id:'c',name:'Braga'}]))
  w.eval(read('i18n.js')+'\n;'+read('pwa.js'))
  assert.equal(list.children.length,3);assert(!list.querySelector('b'))
  assert(list.textContent.includes(lang==='id'?'Macet':'Heavy'))
  assert(list.textContent.includes(lang==='id'?'18/menit':'18/min'))
  assert(list.textContent.includes('WIB'))
  assert(!w.document.querySelector('video,iframe'))
 }finally{w.close()}
}
;(async()=>{
 await worker()
 await install(false,false);await install(false,true);await install(true,false);await install(false,false,true)
 offline('id');offline('en')
 console.log('Install controls, native prompt, Apple instructions and saved views passed')
})().catch(e=>{console.error(e);process.exitCode=1})

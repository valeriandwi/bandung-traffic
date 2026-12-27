'use strict';
// Bump the cache name when changing the offline page or its dependencies.
const prefix='bandung-atlas-offline-';
const version=prefix+'1.6.0';
const files=['/offline.html','/pwa.css','/pwa.js','/i18n.js','/manrope.woff2',
 '/manifest.webmanifest','/icon-192.png','/icon-512.png','/apple-touch-icon.png','/icon-maskable.png'];
const pages=new Set(['/','/atlas','/atlas.html']);
self.addEventListener('install',event=>{
 event.waitUntil((async()=>{
  const cache=await caches.open(version);
  await cache.addAll(files.map(path=>new Request(path,{cache:'reload'})));
  await self.skipWaiting()
 })())
});
self.addEventListener('activate',event=>{
 event.waitUntil((async()=>{
  const keys=await caches.keys();
  await Promise.all(keys.filter(k=>k.startsWith(prefix)&&k!==version).map(k=>caches.delete(k)));
  await self.clients.claim()
 })())
});
async function cached(path){
 const cache=await caches.open(version);
 return cache.match(path)
}
async function navigate(request){
 // Keep deep links intact. A retry or reconnect reloads the original URL.
 try{
  const res=await fetch(request);
  if(res.status<500)return res;
  return await cached('/offline.html')||res
 }catch{
  return await cached('/offline.html')||Response.error()
 }
}
self.addEventListener('fetch',event=>{
 const req=event.request,url=new URL(req.url);
 if(req.method!=='GET'||url.origin!==self.location.origin||req.headers.has('range'))return;
 if(req.mode==='navigate'&&pages.has(url.pathname)){
  event.respondWith(navigate(req));return
 }
 // Only the small offline interface belongs in Cache Storage. The map,
 // CCTV, status, reports and exports always use the normal network path.
 const offlinePage=req.mode==='navigate'&&url.pathname==='/offline.html';
 if(!files.includes(url.pathname)||(url.search&&!offlinePage))return;
 if(['/i18n.js','/pwa.js','/pwa.css','/manifest.webmanifest'].includes(url.pathname)){
  event.respondWith(fetch(req).then(async res=>res.status<500?res:await cached(url.pathname)||res)
   .catch(async()=>await cached(url.pathname)||Response.error()))
 }else{
  event.respondWith(cached(url.pathname).then(hit=>hit||fetch(req)))
 }
});

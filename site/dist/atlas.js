const $=q=>document.querySelector(q),mobile=()=>innerWidth<=760;
const at=i=>[Number(cams[i].lng),Number(cams[i].lat)];
const inRegion=i=>!cams[i].skip&&(!$("#region").value||cams[i].region===$("#region").value);
// The selected or hovered camera stays on the map even when the congestion filter excludes it.
const passes=i=>Labels.passes(statuses,condition(i)?.level);
const stays=i=>i===id||i===hovered||passes(i);
const onMap=i=>inRegion(i)&&stays(i);
const mapped=i=>!cams[i].skip&&!!cams[i].lat&&!!cams[i].lng;
const color=i=>roadMode?(condition(i)?.color||'#838993'):trafficAt(i).color;
const panelOpen=()=>!$('aside').hidden;
const pad=()=>mobile()?[0,54]:[panelOpen()?-Math.min(198,innerWidth*.18):0,10];
let map,flat,markers,ready=false,view3=true,tip;
// A camera the service reports as unavailable shows a crossed-out camera instead of a colored dot.
// A pending retry, a missed status poll or selecting a marker is not a recovery.
const failedFeeds=new Map(),playedAt=new Map();
const offline=i=>failedFeeds.has(i);
function feedResult(i,available){
 const wasOffline=offline(i);
 if(available){
  failedFeeds.delete(i);
  playedAt.set(i,currentTime());
 }else{
  // A browser playback failure must not erase an independent fresh
  // measurement. The player already displays its own error and retry.
  if(!states[i]?.counts||currentTime()-states[i].sourceTime>FRESH)failedFeeds.set(i,currentTime());
  playedAt.delete(i);
 }
 if(offline(i)!==wasOffline){
  render();refreshMap();if(!$('.dropdown').hidden)list()
 }
}
function updateAvailability(){
 for(const [key,row] of Object.entries(states)){
  const i=Number(key);
  const video=playedAt.get(i)||0;
  const failed=failedFeeds.get(i)??0;
  if(Player.playing(i)||(row.videoAvailable&&!failed)||(video>failed&&currentTime()-video<=FRESH)){
   failedFeeds.delete(i);
  }else if(row.status==='unavailable'){
   if(!offline(i))failedFeeds.set(i,0);
  }else if(row.sourceTime>failed){
   failedFeeds.delete(i);
  }
 }
}
const OFFLINE_ICON='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10.5" fill="#24272b" stroke="#08090a" stroke-width="2"/><circle cx="12" cy="12" r="9.3" fill="none" stroke="#959da6" stroke-width=".9"/><path d="M6.4 9.4h7.6v5.2H6.4zM14.6 11.2l3.2-1.9v5.4l-3.2-1.9z" fill="#d3d7dc"/><path d="M6.6 6.6l10.8 10.8" stroke="#08090a" stroke-width="3.4" stroke-linecap="round"/><path d="M6.6 6.6l10.8 10.8" stroke="#ff7069" stroke-width="1.8" stroke-linecap="round"/></svg>');
const hoverText=i=>offline(i)?tr('cam.unavailable'):null;
const yellowRoads=['match',['get','class'],['motorway','trunk','primary','secondary'],'#fff21b',['tertiary','minor'],'#c4ae1c','#68632c'];
const neutralRoads=['match',['get','class'],['motorway','trunk','primary','secondary'],'#858b91',['tertiary','minor'],'#60656a','#383d41'];
const mapStyle={version:8,glyphs:'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',light:{anchor:'viewport',color:'#fff',intensity:.62,position:[1.3,205,40]},
sources:{city:{type:'vector',url:'https://tiles.openfreemap.org/planet'}},
layers:[
{id:'ground',type:'background',paint:{'background-color':'#141518'}},
{id:'park',type:'fill',source:'city','source-layer':'park',paint:{'fill-color':'#1d211d'}},
{id:'water',type:'fill',source:'city','source-layer':'water',paint:{'fill-color':'#030406'}},
{id:'roads',type:'line',source:'city','source-layer':'transportation',filter:['!in','class','rail','ferry','aerialway','transit'],paint:{
'line-color':neutralRoads,
'line-width':['interpolate',['linear'],['zoom'],10,.4,14,['match',['get','class'],['motorway','primary','secondary','trunk'],2,.65],17,['match',['get','class'],['primary','motorway','secondary','trunk'],4,1.4],20,8],
'line-opacity':['interpolate',['linear'],['zoom'],10,.5,16,.96]}},
{id:'blocks',type:'fill-extrusion',source:'city','source-layer':'building',minzoom:13.7,
// OpenFreeMap groups the two 86 m minaret blocks under the first way ID. Both landmark models supply their own.
filter:['match',['id'],[3974548750,3974548760],false,true],
paint:{'fill-extrusion-color':['interpolate',['linear'],['get','render_height'],4,'#454649',10,'#65666a',50,'#949599'],
'fill-extrusion-height':['*',1.45,['coalesce',['get','render_height'],5]],'fill-extrusion-base':['coalesce',['get','render_min_height'],0],
'fill-extrusion-opacity':['interpolate',['linear'],['zoom'],13.7,0,14.8,.97]}}
]};
function faded(i){
 return roadMode?(condition(i)?.held??trafficAt(i).held):trafficAt(i).held
}
function points(){
 return {type:'FeatureCollection',features:cams.flatMap((c,i)=>mapped(i)&&onMap(i)?[{type:'Feature',geometry:{type:'Point',coordinates:at(i)},properties:{i,color:color(i),rate:trafficAt(i).rate,offline:offline(i),held:faded(i)}}]:[])};
}
function center(i=id){
 if(!mapped(i))return;
 if(flat)flat.setView(at(i).reverse(),16);
 else if(map)map.flyTo({center:at(i),zoom:15.4,pitch:view3?57:0,bearing:view3?-27:0,offset:pad(),duration:1100});
}
// Reuse Leaflet objects across status polls. Build only new or changed
// markers and keep inactive feeds out of the clustering work.
const flatPins=new Map(),flatLines=new Map(),flatHits=new Map();
function refreshMap(){
 updateRoads();if(!flat&&typeof Vehicles!=="undefined")Vehicles.refresh();scheduleTags();
 if(flat){
  const add=[],remove=[];
  cams.forEach((c,i)=>{
   const old=flatPins.get(i);
   if(!mapped(i)||!onMap(i)){
    if(old){remove.push(old.marker);flatPins.delete(i)}
    return
   }
   const off=offline(i),tone=color(i),held=faded(i),selected=i===id;
   const key=[off,tone,held,selected].join('/');
   const title=c.cctv_name+' · '+(hoverText(i)||trafficAt(i).note);
   if(old){
    old.marker.options.title=title;
    const el=old.marker.getElement();
    if(el)el.title=title;
    if(old.key===key)return
   }
   const chosen=selected?' chosen':'';
   const html=off?'<img class="pin offlinePin'+chosen+'" src="'+OFFLINE_ICON+'" width="20" height="20" alt="">'
    :'<div class="pin'+chosen+'" style="width:16px;height:16px;background:'+tone+(held?';opacity:.5;filter:blur(1px)':'')+'"></div>';
   const icon=L.divIcon({className:'',html,iconSize:off?[20,20]:[16,16]});
   if(old){old.key=key;old.marker.setIcon(icon);return}
   const marker=L.marker(at(i).reverse(),{icon,title}).on('click',()=>choose(i))
    .on('mouseover',()=>setHover(i)).on('mouseout',()=>setHover(null));
   flatPins.set(i,{marker,key});add.push(marker)
  });
  if(remove.length)markers.removeLayers(remove);
  if(add.length)markers.addLayers(add);
  return
 }
 if(!ready)return;
 map.getSource('cams').setData(points());
 for(const l of ['selection','focus-ring','focus'])map.setFilter(l,['==','i',id]);
}
function city(){
 if(!map&&!flat)return;
 closeSite();View.minimize();
 const coords=cams.flatMap((c,i)=>mapped(i)&&inRegion(i)?[at(i)]:[]);
 if(!coords.length)return;
 if(flat)flat.fitBounds(coords.map(x=>x.reverse()),{padding:[25,25],maxZoom:16});
 else{
 const b=coords.reduce((b,p)=>b.extend(p),new maplibregl.LngLatBounds());
 view3=false;$('#tilt').classList.remove('on');closeSite();
 map.fitBounds(b,{maxZoom:16,padding:{top:mobile()?195:115,bottom:mobile()?118:88,left:40,right:mobile()||!panelOpen()?35:425},duration:950,bearing:0,pitch:0});
 }}
function fallback(requested=false){
 if(flat)return;
 ready=false;closeSite();
 if(map){map.remove();map=null}
 $('#map').innerHTML='';
 $('#map').classList.toggle('neutralBase',roadMode);
 flat=L.map('map',{zoomControl:false,preferCanvas:true,zoomAnimation:false,fadeAnimation:false}).setView(at(mapped(id)?id:0).reverse(),16);
 L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{className:'fallback',maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(flat);
 $('#landmarkOpen').disabled=false;
 flat.on('move zoom resize',scheduleTags);
 markers=L.markerClusterGroup({maxClusterRadius:30,iconCreateFunction:c=>L.divIcon({className:'cluster',html:'<span role="img" aria-label="'+tr(c.getChildCount()===1?'found.1':'found.n',{n:c.getChildCount()})+'">'+c.getChildCount()+'</span>',iconSize:[34,34]})}).addTo(flat);
 $('#tilt').hidden=$('#vehicleToggle').hidden=$('#vehicleCount').hidden=true;
 $('#notice').hidden=requested;$('#notice').textContent=requested?'':tr('map2d');
 refreshMap();View.mapReady()
}
async function initMap(){
 $('#offlineGlyph').src=OFFLINE_ICON;
 $('#city').onclick=city;$('#locate').onclick=$('#center').onclick=()=>{closeSite();View.minimize();center()};
 $('#plus').onclick=()=> (flat||map)?.zoomIn();$('#minus').onclick=()=> (flat||map)?.zoomOut();
 $('#tilt').onclick=()=>{if(!map)return;view3=!view3;if(!view3)closeSite();$('#tilt').classList.toggle('on',view3);map.easeTo({pitch:view3?57:0,bearing:view3?-27:0})};
 if(View.lite)return fallback(true);
 try{
 await View.load3D();
 map=new maplibregl.Map({container:'map',locale:{'Map.Title':tr('map.aria'),'AttributionControl.ToggleAttribution':tr('attr.toggle')},style:mapStyle,center:at(mapped(id)?id:0),zoom:15.4,pitch:57,bearing:-27,maxPitch:72,minZoom:8,maxZoom:19,attributionControl:false});
 map.addControl(new maplibregl.AttributionControl({compact:true}));
 map.easeTo({center:at(mapped(id)?id:0),offset:pad(),duration:0});
 map.on('error',e=>{console.warn(e.error);if(e.sourceId==='city'&&!map.isSourceLoaded('city')){ $('#notice').hidden=false;$('#notice').textContent=tr('tile.err') }});
 const timeout=setTimeout(()=>{if(!ready&&!flat)fallback()},14500);
 map.once('load',()=>{
 clearTimeout(timeout);
 ready=true;$('#notice').hidden=true;map.on('move',scheduleTags);scheduleTags();
 setupRoads();
 map.setPaintProperty('roads','line-color',roadMode?neutralRoads:yellowRoads);
 // MapLibre drops custom layers on context loss. Restore the original order below street names and markers.
 const custom=[Vehicles.layer,Landmarks.layer(),Landmark3D.layer(sites,()=>view3)];
 for(const layer of custom)map.addLayer(layer);
 const putBack=()=>{
  if(!map.isStyleLoaded())return map.once('idle',putBack);
  for(const layer of custom)if(!map.getLayer(layer.id))map.addLayer(layer,'street-names')
  ready=true;refreshMap()
 };
 map.getCanvas().addEventListener('webglcontextlost',()=>{ready=false});
 map.getCanvas().addEventListener('webglcontextrestored',putBack);
 $('#landmarkOpen').disabled=false;
 // Use the existing city tiles, even where no camera has measured traffic.
 map.addLayer({id:'street-names',type:'symbol',source:'city','source-layer':'transportation_name',minzoom:12,
  filter:['all',['has','name'],['match',['get','class'],['motorway','trunk','primary','secondary','tertiary','minor','service'],true,false]],
  layout:{visibility:tagsOn?'visible':'none','symbol-placement':'line','symbol-spacing':480,
   'text-field':['get','name'],'text-font':['Noto Sans Bold'],'text-keep-upright':true,'text-pitch-alignment':'viewport',
   'text-size':['interpolate',['linear'],['zoom'],12,12,16,15,19,17],'text-padding':12,
   'symbol-sort-key':['match',['get','class'],'motorway',0,'trunk',1,'primary',2,'secondary',3,'tertiary',4,5]},
  paint:{'text-color':'#fafafa','text-halo-color':'#111417','text-halo-width':2}
 });
 map.addSource('cams',{type:'geojson',data:points()});
 map.addLayer({id:'markers',type:'circle',source:'cams',filter:['!=',['get','offline'],true],paint:{'circle-pitch-alignment':'viewport','circle-color':['get','color'],'circle-stroke-width':2,'circle-stroke-color':'#08090a','circle-blur':['case',['==',['get','held'],true],.35,0],'circle-opacity':['case',['==',['get','held'],true],.5,1],'circle-stroke-opacity':['case',['==',['get','held'],true],.5,1],'circle-radius':['interpolate',['linear'],['zoom'],10,3,13,5,16,8]}});
 const glyph=new Image(48,48);
 glyph.onload=()=>{if(!map.hasImage('camera-offline'))map.addImage('camera-offline',glyph,{pixelRatio:2})};
 glyph.src=OFFLINE_ICON;
 map.addLayer({id:'offline-markers',type:'symbol',source:'cams',filter:['==',['get','offline'],true],layout:{'icon-image':'camera-offline','icon-allow-overlap':true,'icon-ignore-placement':true,'icon-pitch-alignment':'viewport','icon-size':['interpolate',['linear'],['zoom'],10,.42,13,.62,16,.9]}});
 for(const [layer,r,fill,w] of [['selection',32,'#ffee2440',0],['focus-ring',18,'#101010',2],['focus',10,['get','color'],1]])
 map.addLayer({id:layer,type:'circle',source:'cams',filter:['==','i',id],paint:{'circle-radius':r,'circle-color':fill,'circle-stroke-color':'#ffee29','circle-stroke-width':w}});
 // Draw the unavailable glyph above the selected marker as well.
 map.moveLayer('offline-markers');
 map.on('click',e=>{
 const f=map.queryRenderedFeatures([[e.point.x-6,e.point.y-6],[e.point.x+6,e.point.y+6]],{layers:['markers','offline-markers']});
 if(!f.length){
  const road=map.queryRenderedFeatures([[e.point.x-4,e.point.y-4],[e.point.x+4,e.point.y+4]],{layers:['road-traffic','road-volume','camera-hit']}).find(f=>onMap(f.properties.i));
  const car=road?null:Vehicles.pick(e);
  if(road)choose(road.properties.i);else if(car!==null)choose(car);
  else{const p=siteAt(e.point);if(p)visitSite(p);else closeSite(true)}
  return
 }
 if(f.length>1&&map.getZoom()<16.7){map.easeTo({center:e.lngLat,zoom:Math.min(18,map.getZoom()+2),offset:pad()});return}
 const ids=f.map(a=>a.properties.i);choose(ids[(ids.indexOf(id)+1)%ids.length])
 });
 // Pointing at a landmark lights its name label; no outline is drawn on the model.
 map.on('mousemove',e=>{const p=siteAt(e.point);placeLabels.forEach((b,i)=>b.classList.toggle('hot',sites[i]===p))});
 map.on('mouseout',()=>placeLabels.forEach(b=>b.classList.remove('hot')));
 tip=new maplibregl.Popup({closeButton:false,closeOnClick:false,offset:15});
 let hoverLayer;
 for(const layer of ['markers','offline-markers']){
 map.on('mousemove',layer,e=>{map.getCanvas().style.cursor='pointer';let i=e.features[0].properties.i;hoverLayer=layer;if(tagsOn){tip.remove();setHover(i);return}const c=roadMode&&condition(i);tip.setLngLat(at(i)).setText(title(i)+' · '+(hoverText(i)||(c?c.text+' · '+roadWhen(c):trafficAt(i).note))).addTo(map)});
 map.on('mouseleave',layer,()=>{map.getCanvas().style.cursor='';tip.remove();if(hoverLayer===layer)setHover(null)});
 }
 center(id);View.mapReady()
 });
 }catch(e){console.warn(e);fallback()}
}

// Keep labels in screen space, independent of the bearing of the camera or map.
let tagsOn=true, pendingTags=0;
function scheduleTags(){
 if((!ready&&!flat)||pendingTags)return;
 pendingTags=requestAnimationFrame(()=>{pendingTags=0;paintTags()})
}
// The hovered camera shows its full card. `from` is the label box under the pointer, relative to the dot.
let hovered=null,hoverFrom=null;
const tagBoxes=new Map();
function setHover(i,from=null){
 if(i===hovered)return;
 const last=hovered;
 hovered=i;hoverFrom=from;
 if(i!==null)tip?.remove();
 if(last!==null&&!stays(last))refreshMap();
 else scheduleTags()
}
const ruler=document.createElement('canvas').getContext('2d');
function textWidth(value,font){
 ruler.font=font+' Manrope, system-ui, sans-serif';
 return ruler.measureText(value).width
}
// Landmark navigation never changes the active CCTV feed or its rotation slot.
const sites=Landmarks.places;
function visitSite(place){
 $('#landmarkMenu').hidePopover?.();
 dropdown(false);$('#query').value='';
 if(flat){openSite(place);flat.setView([...place.at].reverse(),17);return}
 if(!ready){map?.once('load',()=>visitSite(place));return}
 view3=true;$('#tilt').classList.add('on');
 openSite(place);
 const narrow=mobile(),height=$('#map').clientHeight;
 // Keep the roof below the controls and the name above the attribution.
 const [half,rise,base]=place.frame;
 const width=$('#map').clientWidth+2*pad()[0];
 const room=height-(narrow?152:236);
 const scale=Math.min(1,Math.max(.32,room/(rise+base)),width/Math.max(550,half*2.6));
 const zoom=place.zoom+Math.log2(scale);
 const x=pad()[0]+(narrow?0:Math.min(70,width*.08))-(place.key==='merdeka'?80:place.key==='mosque'?45:0)*scale;
 const y=(narrow?38:18)+(rise-base)*scale*.5;
 const target={center:place.at,zoom,pitch:55,bearing:place.bearing,offset:[x,y]};
 // flyTo skips the offset when reduced motion turns the flight into a jump.
 if(matchMedia('(prefers-reduced-motion: reduce)').matches)map.easeTo({...target,duration:0});
 else map.flyTo({...target,duration:1250})
}
// The side panel lists the cameras nearest a landmark. It never changes `id`, the player or the detector.
let site=null,backTo=null,opener=null;
function openSite(p){
 if(!site)opener=document.activeElement;
 site=p;backTo=null;
 text('#siteName',p.name);text('#siteArea',p.area);
 const near=Landmarks.nearest(p,cams);
 text('#siteHint',tr('landmarks.nearest',{n:near.length}));
 $('#nearby').replaceChildren(...near.map(({i,m})=>{
  const b=document.createElement('button'),name=document.createElement('span');
  b.type='button';b.dataset.i=i;b.dataset.m=m;b.onclick=()=>{choose(i,p);$('#backToLandmark').focus({preventScroll:true})};
  name.textContent=streetName(i);name.title=title(i);name.append(document.createElement('small'));
  b.append(name,document.createElement('b'));return b
 }));
 document.body.classList.add('siteOpen');
 setPanel(true,true);refreshSite();
 $('aside').scrollTop=0;
 $('#siteName').focus({preventScroll:true});
 View.present('site');View.link()
}
function refreshSite(){
 if(!site)return;
 const put=(el,s)=>{if(el.textContent!==s)el.textContent=s};
 for(const b of $('#nearby').children){
  const i=Number(b.dataset.i),c=condition(i),state=Landmarks.rowState(offline(i),c),live=state==='current'||state==='held';
  const age=live?(state==='held'?tr('last.reading')+' · ':'')+roadWhen(c):'';
  put(b.querySelector('small'),[Landmarks.distance(Number(b.dataset.m),lang),age].filter(Boolean).join(' · '));
  put(b.querySelector('b'),live?c.text:tr(state==='none'?'no.estimate':'cam.unavailable'));
  b.dataset.state=state;b.style.setProperty('--tone',live?c.color:'#959da6')
 }
}
function closeSite(refocus,navigating=false){
 if(!site)return;
 site=null;
 document.body.classList.remove('siteOpen');
 if(!navigating){View.present($('#cameraDetail').hidden?'overview':'camera');View.link(true)}
 if(refocus)[opener,$('#landmarkOpen')].find(el=>el?.offsetParent)?.focus()
}
addEventListener('keydown',e=>{if(e.key==='Escape'&&!document.querySelector('dialog[open]'))closeSite(true)});
$('#backToLandmark').onclick=()=>visitSite(backTo);
// The tapped landmark is the nearest one whose frame on screen holds the point.
function siteAt(pt){
 if(!view3||map.getZoom()<13.5)return;
 return sites.map(p=>({p,c:map.project(p.at)})).filter(({p,c})=>{const b=modelBox(p,c);return pt.x>=b.l&&pt.x<=b.r&&pt.y>=b.t&&pt.y<=b.b})
  .sort((a,b)=>Math.hypot(pt.x-a.c.x,pt.y-a.c.y)-Math.hypot(pt.x-b.c.x,pt.y-b.c.y))[0]?.p
}
function modelBox(p,pt){
 const [half,rise,base]=p.frame,span=Math.min(1.15,2**(map.getZoom()-p.zoom));
 return {l:pt.x-half*span,r:pt.x+half*span,t:pt.y-rise*span,b:pt.y+base*span}
}
function landmarkResult(p){
 const button=document.createElement('button'),area=document.createElement('span');
 button.type='button';button.textContent=p.name;
 area.textContent=p.area;button.append(area);
 button.onclick=()=>visitSite(p);
 return button
}
const placeLabels=sites.map(p=>{
 $('#landmarkMenu').append(landmarkResult(p));
 const b=document.createElement('button');b.type='button';b.textContent=p.name;
 b.title=tr('landmarks.visit',{name:p.name});b.hidden=true;b.onclick=()=>visitSite(p);
 $('#landmarkTags').append(b);return b
});
function placeSiteLabels(panels,box){
 const zoom=(flat||map).getZoom(),layer=$('#landmarkTags');
 layer.style.width=box.width+'px';layer.style.height=box.height+'px';
 for(const [i,p] of sites.entries()){
  const b=placeLabels[i];
  const pt=flat?flat.latLngToContainerPoint([...p.at].reverse()):map.project(p.at);
  const w=Math.ceil(textWidth(p.name,'750 13px'))+36;
  const base=p.frame[2],scale=2**(zoom-p.zoom);
  const x=Math.round(pt.x-w/2),y=Math.round(pt.y+14+Math.min(165,base*scale));
  const r={l:x,t:y,r:x+w,b:y+30};
  b.hidden=zoom<12.5||x<3||r.r>box.width-3||y<3||r.b>box.height-3||
   panels.some(a=>a.l<r.r+6&&a.r>r.l-6&&a.t<r.b+6&&a.b>r.t-6);
  if(!b.hidden){
   b.style.width=w+'px';b.style.transform='translate('+x+'px,'+y+'px)';
   panels.push(r)
  }
  // Leave the main silhouette clear at close range. Hover cards still have priority.
  if(!flat&&map.getPitch()>25&&scale>.22&&pt.x>=0&&pt.x<=box.width&&pt.y>=0&&pt.y<=box.height){
   panels.push({...modelBox(p,pt),model:true})
  }
 }
}
function paintTags(){
 const layer=$('#mapTags'),box=$('#map').getBoundingClientRect();
 if(!tagsOn){layer.replaceChildren();return}
 layer.style.width=box.width+'px';layer.style.height=box.height+'px';
 const panels=['header','.nav','#explore','.key','#layersToggle','aside','#notice'].map(sel=>$(sel)).filter(el=>el&&!el.hidden).map(el=>{
  const r=el.getBoundingClientRect();return {l:r.left-box.left,r:r.right-box.left,t:r.top-box.top,b:r.bottom-box.top}
 });
 placeSiteLabels(panels,box);
 const items=[];
 for(let i=0;i<cams.length;i++){
  if(!mapped(i)||!onMap(i))continue;
  const selected=i===id,card=selected||i===hovered,off=offline(i);
  if(off&&!card)continue;
  const row=reading(i),m=trafficAt(i,row),road=roadMode&&condition(i);
  if(!card&&!road&&!m.usable)continue;
  const pt=flat?flat.latLngToContainerPoint(at(i).reverse()):map.project(at(i));
  if(pt.x<0||pt.x>box.width||pt.y<0||pt.y>box.height)continue;
  const flow=m.rate===null?'':tr('rate.short',{n:m.rate}),observed=(road?road.observed:row.sourceTime)||0;
  const status=off?tr('offline'):road?road.text:roadMode?tr('no.estimate'):flow||(m.usable?tr('sampling'):tr('no.data'));
  const name=streetName(i),rate=card&&!off&&flow!==status?flow:'';
  const age=card&&!off&&observed?ago(currentTime()-observed):'';
  const w=Math.ceil(card
   ?Math.min(238,Math.max(108,24+Math.max(textWidth(name,'750 14px'),textWidth(status,'800 13px')+textWidth(rate+age,'650 12px')+(rate?5:0)+(age?21:0))))
   :Math.min(200,46+textWidth(name+status,'500 13px')));
  items.push({i,x:pt.x,y:pt.y,w,h:card?52:26,gap:selected?24:12,from:i===hovered?hoverFrom:null,
   focus:i===hovered?2:selected?1:0,priority:Labels.priority(road&&road.level,m.rate),observed,
   card,selected,name,status,rate,age,held:!off&&(road?road.held:m.held),
   tone:off?'#c2c6ca':road?road.color:roadMode?'#abb3b8':m.color,
   caption:[name,title(i),hoverText(i)||(road?road.text+' · '+roadWhen(road):m.note)].join(' · ')})
 }
 const old=new Map([...layer.children].map(b=>[Number(b.dataset.i),b]));
 tagBoxes.clear();
 for(const p of Labels.place(items,panels,box.width,box.height)){
  const {i}=p;
  tagBoxes.set(i,{l:p.l-p.x,t:p.t-p.y,w:p.w,h:p.h});
  let el=old.get(i);
  if(!el){
   el=document.createElement('button');el.dataset.i=i;
   el.onclick=()=>choose(i);
   el.onmouseenter=()=>setHover(i,tagBoxes.get(i));
   el.onmouseleave=()=>{if(hovered===i)setHover(null)};
   layer.append(el)
  }
  old.delete(i);
  el.className='mapTag'+(p.card?' card':'')+(p.selected?' selected':'')+(i===hovered?' hovered':'')+(p.held?' held':'');
  el.style.setProperty('--tone',p.tone);
  el.style.width=p.w+'px';
  el.style.transform='translate('+p.l+'px,'+p.t+'px)';
  if(el.getAttribute('aria-label')!==p.caption)el.setAttribute('aria-label',p.caption);
  const content=[p.card,p.name,p.status,p.rate,p.age].join('|');
  if(el.dataset.content!==content){
   el.dataset.content=content;
   const name=document.createElement('span'),status=document.createElement('b');
   name.className='tagStreet';name.textContent=p.name;status.textContent=p.status;
   if(p.card){
    const info=document.createElement('span');
    info.className='tagInfo';info.append(status);
    if(p.rate){const rate=document.createElement('span');rate.textContent=p.rate;info.append(rate)}
    if(p.age){
     const clock=document.createElement('i');
     clock.className='clockIcon';clock.setAttribute('aria-hidden','true');
     info.append(clock,p.age)
    }
    el.replaceChildren(name,info)
   }else{
    const dot=document.createElement('i');dot.className='tagDot';
    el.replaceChildren(dot,name,status)
   }
  }
 }
 old.forEach((b,i)=>{
  b.remove();
  // A removed label gets no mouseleave.
  if(hoverFrom&&i===hovered)setHover(null)
 })
}
$('#tagToggle').onclick=()=>{
 tagsOn=!tagsOn;$('#landmarkTags').hidden=!tagsOn;
 $('#tagToggle').setAttribute('aria-pressed',String(tagsOn));
 $('#tagToggle').textContent=tagsOn?tr('labels.on'):tr('labels.off');
 if(ready&&map.getLayer('street-names'))map.setLayoutProperty('street-names','visibility',tagsOn?'visible':'none');
 setHover(null);
 if(!tagsOn)$('#mapTags').replaceChildren();
 else scheduleTags()
};
window.addEventListener('resize',scheduleTags);
let roadMode=true,roadLinks={},roadGroup=null;
const roadKey={moving:[tr('road.moving'),'#37de89'],slow:[tr('road.slow'),'#ffb32c'],heavy:[tr('road.heavy'),'#ff4d48'],stopped:[tr('road.stopped'),'#bb1744']};
// Congestion levels the map is limited to. Empty shows every camera.
let statuses=[];
try{statuses=Object.keys(roadKey).filter(l=>JSON.parse(localStorage.getItem('atlas-statuses')||'[]').includes(l))}catch{}
function markStatuses(){
 for(const b of document.querySelectorAll('[data-status]'))b.setAttribute('aria-pressed',String(statuses.includes(b.dataset.status)));
 $('#roadLegend').classList.toggle('filtered',!!statuses.length);
 $('#clearStatuses').hidden=!statuses.length
}
function setStatuses(next){
 statuses=next;
 try{localStorage.setItem('atlas-statuses',JSON.stringify(next))}catch{}
 markStatuses();refreshMap();render();
 if(!$('.dropdown').hidden)list()
}
document.querySelectorAll('[data-status]').forEach(b=>b.onclick=()=>setStatuses(Labels.toggle(statuses,b.dataset.status)));
$('#clearStatuses').onclick=()=>{setStatuses([]);$('[data-status]').focus({preventScroll:true})};
markStatuses();
function condition(i){
 if(offline(i))return null;
 const row=reading(i),r=row.road;
 const now=currentTime(),age=now-r?.observed;
 const motion=r&&Object.hasOwn(roadKey,r.level)&&Number.isFinite(r.observed)&&(age>=-10&&age<=MAP_LIMIT);
 // Compare video timestamps. A carried estimate can be much older than the count window.
 if(Number.isFinite(row.sourceTime)){
  const dt=now-row.sourceTime;
  const newer=!motion||row.sourceTime-r.observed>=VOLUME_SECONDS||age>FRESH&&dt<=FRESH;
  if(newer&&dt>=-10&&dt<=MAP_LIMIT){
   const v=trafficAt(i,row);
   if(Number.isFinite(v.rate)){
    return {level:'volume',volume:true,text:v.rate+'/min',color:v.color,observed:row.sourceTime,
            seconds:row.seconds,held:v.held||dt>FRESH,age:Math.max(0,Math.round(dt)),segment:roadLinks[i]};
   }
  }
 }
 if(!motion)return null;
 const [text,color]=roadKey[r.level];
 return {...r,text,color,held:age>FRESH||!!row.previous,age:Math.max(0,Math.round(age)),segment:roadLinks[i]};
}
function roadFeatures(){
 const features=[];
 if(roadMode)for(const k of Object.keys(roadLinks)){
  const i=Number(k),r=condition(i);
  if(!r||!onMap(i))continue;
  features.push({type:'Feature',geometry:{type:'LineString',coordinates:r.segment.coords},
    properties:{i,level:r.level,volume:!!r.volume,color:r.color,stamp:r.observed,street:r.segment.name,held:!!r.held}});
 }
 // At overlapping locations draw recent measurements on top and prioritize the selection.
 features.sort((a,b)=>Number(b.properties.held)-Number(a.properties.held)||Number(a.properties.i===id)-Number(b.properties.i===id)||a.properties.stamp-b.properties.stamp);
 return {type:'FeatureCollection',features}
}
const roadWidth=['interpolate',['linear'],['zoom'],9,3,13,5,16,8,19,13];
const roadLayers=[
 {id:'road-rim',type:'line',source:'conditions',layout:{'line-cap':'round','line-join':'round'},
  paint:{'line-blur':['case',['==',['get','held'],true],2,0],'line-opacity':['case',['==',['get','held'],true],.5,1],'line-color':'#10141b','line-width':['interpolate',['linear'],['zoom'],9,5,13,8,16,11,19,17]}},
 {id:'road-volume',type:'line',source:'conditions',filter:['==',['get','volume'],true],layout:{'line-cap':'butt','line-join':'round'},
  paint:{'line-color':['get','color'],'line-width':roadWidth,'line-dasharray':[2,1],'line-blur':['case',['==',['get','held'],true],2,0],'line-opacity':['case',['==',['get','held'],true],.5,1]}},
 {id:'road-traffic',type:'line',source:'conditions',filter:['!=',['get','volume'],true],layout:{'line-cap':'round','line-join':'round'},
  paint:{'line-color':['get','color'],'line-width':roadWidth,'line-blur':['case',['==',['get','held'],true],2,0],'line-opacity':['case',['==',['get','held'],true],.5,1]}}
];
// A linked street can open its camera even before its first measurement.
function setupRoads(){
 const features=Object.entries(roadLinks).map(([key,link])=>({
  type:'Feature',geometry:{type:'LineString',coordinates:link.coords},properties:{i:Number(key)}
 }));
 map.addSource('camera-roads',{type:'geojson',data:{type:'FeatureCollection',features}});
 map.addLayer({id:'camera-hit',type:'line',source:'camera-roads',paint:{'line-opacity':0,'line-width':10}});
 map.on('mousemove','camera-hit',e=>{
  if(e.features.some(f=>onMap(f.properties.i)))map.getCanvas().style.cursor='pointer'
 });
 map.on('mouseleave','camera-hit',()=>{map.getCanvas().style.cursor=''});

 map.addSource('conditions',{type:'geojson',data:roadFeatures()});
 for(const layer of roadLayers)map.addLayer(layer);
 for(const layer of ['road-traffic','road-volume']){
  map.on('mouseenter',layer,()=>{map.getCanvas().style.cursor='pointer'});
  map.on('mousemove',layer,e=>{
   const i=e.features[0].properties.i,r=condition(i);
   if(r&&r.segment&&tip)tip.setLngLat(e.lngLat).setText(r.segment.name+' · '+r.text+' · '+roadWhen(r)).addTo(map)
  });
  map.on('mouseleave',layer,()=>{map.getCanvas().style.cursor='';tip?.remove()})
 }
 Vehicles.setup()
}
function roadWhen(r){
 return (r.volume?tr('volume.prefix'):'')+ago(r.age)
}
function updateRoads(){
 const data=roadFeatures();
 if(flat){
  if(!roadGroup)roadGroup=L.layerGroup().addTo(flat);
  for(const [key,link] of Object.entries(roadLinks)){
   const i=Number(key),hit=flatHits.get(i);
   if(!onMap(i)){
    if(hit){roadGroup.removeLayer(hit);flatHits.delete(i)}
   }else if(!hit){
    flatHits.set(i,L.polyline(link.coords.map(([x,y])=>[y,x]),{opacity:0,weight:12})
     .on('click',()=>choose(i)).addTo(roadGroup))
   }
  }
  const visible=new Set(data.features.map(f=>f.properties.i));
  for(const [i,item] of flatLines)if(!visible.has(i)){
   roadGroup.removeLayer(item.rim);roadGroup.removeLayer(item.line);flatLines.delete(i)
  }
  for(const {properties:p,geometry} of data.features){
   const i=p.i,opacity=p.held?.5:1,key=[p.held,p.volume,p.color].join('/');
   let item=flatLines.get(i);
   if(!item){
    const coords=geometry.coordinates.map(([x,y])=>[y,x]);
    const rim=L.polyline(coords,{color:'#0d1218',weight:10,interactive:false}).addTo(roadGroup);
    const line=L.polyline(coords,{weight:7}).on('click',()=>choose(i)).addTo(roadGroup);
    item={rim,line};flatLines.set(i,item)
   }
   if(item.key!==key){
    item.key=key;item.rim.setStyle({opacity});
    item.line.setStyle({color:p.color,opacity,dashArray:p.volume?'14 7':null,lineCap:p.volume?'butt':'round'})
   }
   if(i===id){item.rim.bringToFront();item.line.bringToFront()}
  }
 }else if(ready)map.getSource('conditions').setData(data);
}
function showRoads(){
 const r=condition(id),link=roadLinks[id];
 hide('#roadCard',!roadMode||!!cams[id].external);
 const visible=roadFeatures().features;
 hide('#volumeKey',!roadMode||!Object.keys(roadLinks).some(i=>inRegion(i)&&condition(i)?.volume));
 if(roadMode){
  const n=visible.length;
  text('#coverage',n===1?tr('roadviews.1',{n}):tr('roadviews.n',{n}));
  $('#roadCard').style.setProperty('--road',r?.color||'#919da9');
  text('#roadName',link?tr('road.near',{name:link.name}):tr('road.viewonly'));
  text('#roadLevel',r?r.text:tr('no.estimate'));
  $('#roadCard').classList.toggle('oldReading',!!r?.held);
  text('#roadTime',r?roadWhen(r):'');
  text('#roadDetail',r?.volume?tr('road.footage.vol',{s:r.seconds}):r?tr('road.footage',{s:r.seconds,tracks:r.tracks,q:r.queued})+(link?tr('road.approx'):tr('road.nomatch')):tr('road.update'));
 }
}
function setLayer(next){
 roadMode=next==='roads';
 for(const btn of document.querySelectorAll('[data-layer]')){
  btn.classList.toggle('on',btn.dataset.layer===next);btn.setAttribute('aria-pressed',String(btn.dataset.layer===next))
 }
 hide('#roadLegend',!roadMode);hide('#countLegend',roadMode);
 if(ready)map.setPaintProperty('roads','line-color',roadMode?neutralRoads:yellowRoads);
 if(flat)$('#map').classList.toggle('neutralBase',roadMode);
 // The legend tags are hidden in Volume mode, so their filter goes too.
 if(!roadMode)statuses=[];
 markStatuses();
}
document.querySelectorAll('[data-layer]').forEach(b=>b.onclick=()=>{
 setLayer(b.dataset.layer);setStatuses(statuses);View.link(true)
});

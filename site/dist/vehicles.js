// Moving vehicles on every main road in the Bandung area, driven by the cameras' counts and congestion.
// Roads near a camera take its reading, roads between cameras blend the nearest ones, and roads far from
// any camera use the city average. The top part is plain maths, also used by test_vehicles.py in Node.
const Vehicles=(()=>{
 // Speeds in metres per second for each congestion level. Volume-only readings move at a typical city speed.
 const SPEED={moving:9,slow:4.5,heavy:2,stopped:.6,volume:7};
 // Share of a camera's flow a road of each class carries. Cameras mostly watch main roads.
 const CLASS={motorway:1.2,trunk:1.1,primary:1,secondary:.75,tertiary:.5,minor:.25};
 const NEAR=1200,MIN_SECONDS=12,MAX_ROAD=40;
 const hash=(a,b)=>{const x=Math.sin(a*12.9898+b*78.233)*43758.5453;return x-Math.floor(x)};
 function metres(a,b){
  const r=6371000,rad=Math.PI/180,dLat=(b[1]-a[1])*rad,dLng=(b[0]-a[0])*rad*Math.cos((a[1]+b[1])/2*rad);
  return r*Math.hypot(dLat,dLng)
 }
 function shape(coords){
  const cum=[0];
  for(let k=1;k<coords.length;k++)cum.push(cum[k-1]+metres(coords[k-1],coords[k]));
  return {coords,cum,length:cum[cum.length-1]}
 }
 // One camera's reading as flow per second and vehicle mix. Counts are [2W,Car,Truck,Bus] per direction.
 function sample(counts,seconds,level){
  if(!Array.isArray(counts)||counts.length<4||!(seconds>=MIN_SECONDS))return null;
  const c=[0,1,2,3].map(j=>Math.max(0,+counts[j]||0)+Math.max(0,+counts[j+4]||0)),total=c[0]+c[1]+c[2]+c[3];
  return {flow:total/seconds,moto:total?c[0]/total:0,heavy:total?(c[2]+c[3])/total:0,speed:SPEED[level]??SPEED.volume}
 }
 // Blend the cameras within NEAR metres of a point, the nearest counting most. Falls back to the city average.
 function blend(point,cams,city){
  let w=0,flow=0,moto=0,heavy=0,speed=0,best=null,bestD=Infinity,held=true;
  for(const c of cams){
   const d=metres(point,c.at);
   if(d>NEAR)continue;
   const k=1/(d*d+150*150);
   w+=k;flow+=k*c.flow;moto+=k*c.moto;heavy+=k*c.heavy;speed+=k*c.speed;held=held&&!!c.held;
   if(d<bestD){bestD=d;best=c}
  }
  if(!w)return city?{...city,source:'city',camera:null,held:false}:null;
  return {flow:flow/w,moto:moto/w,heavy:heavy/w,speed:speed/w,source:bestD<200?'camera':'nearby',camera:best,held}
 }
 function average(cams){
  if(!cams.length)return null;
  const s=k=>cams.reduce((a,c)=>a+c[k],0)/cams.length;
  return {flow:s('flow'),moto:s('moto'),heavy:s('heavy'),speed:s('speed')}
 }
 // Vehicles on a road at once = flow per second × time to drive it, per direction.
 function plan(s,est,cls,oneway){
  if(!est||!(s.length>8))return null;
  const flow=est.flow*(CLASS[cls]??CLASS.minor),dirs=oneway?1:2;
  const n=Math.min(MAX_ROAD,Math.round(flow/dirs*s.length/est.speed));
  return n?{n,dirs,speed:est.speed,moto:est.moto,heavy:est.heavy}:null
 }
 // Share of vehicles to draw so the total stays within the frame budget; every road thins evenly.
 function thin(plans,budget){
  const total=plans.reduce((a,p)=>a+p.n*p.dirs,0);
  return total<=budget?1:budget/total
 }
 function along(s,f){
  const d=Math.min(Math.max(f,0),1)*s.length;
  let k=1;while(k<s.cum.length-1&&s.cum[k]<d)k++;
  const a=s.coords[k-1],b=s.coords[k],span=s.cum[k]-s.cum[k-1]||1,t=(d-s.cum[k-1])/span;
  const lat=(a[1]+b[1])/2*Math.PI/180;
  const bearing=(Math.atan2((b[0]-a[0])*Math.cos(lat),b[1]-a[1])*180/Math.PI+360)%360;
  return {lng:a[0]+(b[0]-a[0])*t,lat:a[1]+(b[1]-a[1])*t,bearing}
 }
 // Each vehicle keeps a fixed place in the stream, so its position only depends on the clock.
 function positions(seed,s,p,t,share=1){
  const out=[];
  for(let d=0;d<p.dirs;d++)for(let k=0;k<p.n;k++){
   if(share<1&&hash(seed+d,k+.25)>share)continue;
   const f=(hash(seed+d,k)+t*p.speed/s.length)%1;
   const at=along(s,d?1-f:f),pick=hash(k,seed+d+.5);
   out.push({...at,bearing:(at.bearing+(d?180:0))%360,kind:pick<p.moto?'moto':pick<p.moto+p.heavy?'bus':'car'})
  }
  return out
 }
 const api={SPEED,CLASS,NEAR,MAX_ROAD,hash,metres,shape,sample,blend,average,plan,thin,along,positions};
 if(typeof document==='undefined')return api;

 // Drawing: a MapLibre custom layer on the GPU, redrawn in step with every map frame. The Leaflet fallback has none.
 const COLOR={car:[.93,.95,.96],moto:[1,.82,.25],bus:[.5,.7,1]};
 const SIZE={car:[1,.46],moto:[.55,.24],bus:[1.9,.56]};
 const NAME={car:'Car',moto:'Motorcycle',bus:'Truck or bus'};
 const ROADS=['motorway','trunk','primary','secondary','tertiary','minor'];
 // Web Mercator in the map's 0..1 world units, inline to keep the frame loop light.
 const mx=lng=>(lng+180)/360,my=lat=>.5-Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))/(2*Math.PI);
 const budget=()=>matchMedia('(max-width:760px)').matches?1800:5000;
 const saved=localStorage.getItem('atlas-vehicles');
 let on=saved?saved==='on':!matchMedia('(prefers-reduced-motion: reduce)').matches;
 let roads=[],feeds=[],city=null,area=null,drawn=[],label=0,pending=0,hover=false,data=new Float32Array(0);
 function button(){
  const b=document.querySelector('#vehicleToggle');
  b.setAttribute('aria-pressed',String(on));b.textContent=on?'Vehicles on':'Vehicles off';
  document.querySelector('#vehicleCount').hidden=!on
 }
 // Camera readings, rebuilt whenever the dashboard refreshes.
 function refresh(){
  const list=typeof cams!=='undefined'?cams:[];
  feeds=[];
  for(let i=0;i<list.length;i++){
   if(!mapped(i)||!inRegion(i)||offline(i)||list[i].external)continue;
   const r=reading(i),c=condition(i),traffic=trafficAt(i,r);
   if(!r||!traffic.usable||traffic.rate===null)continue;
   const s=sample(r.counts,r.seconds,c&&!c.volume?c.level:'volume');
   if(s)feeds.push({...s,i,at:at(i),held:!!(traffic.held||c?.held),level:c&&!c.volume?c.text:null})
  }
  city=average(feeds);
  if(!area&&list.length){
   const pts=list.map((c,i)=>mapped(i)?at(i):null).filter(Boolean);
   if(pts.length)area=[Math.min(...pts.map(p=>p[0]))-.02,Math.min(...pts.map(p=>p[1]))-.02,Math.max(...pts.map(p=>p[0]))+.02,Math.max(...pts.map(p=>p[1]))+.02]
  }
  assign()
 }
 // Roads come from the map tiles already loaded, so the network shown follows the zoom level.
 function collect(){
  if(!ready||!on||!area||!map.getSource('city'))return;
  const minor=map.getZoom()>=15,seen=new Set(),out=[];
  for(const f of map.querySourceFeatures('city',{sourceLayer:'transportation'})){
   const cls=f.properties.class,way=f.properties.oneway;
   if(!ROADS.includes(cls)||cls==='minor'&&!minor)continue;
   const g=f.geometry,lines=g.type==='LineString'?[g.coordinates]:g.type==='MultiLineString'?g.coordinates:[];
   for(let line of lines){
    if(line.length<2)continue;
    const mid=line[line.length>>1];
    if(mid[0]<area[0]||mid[0]>area[2]||mid[1]<area[1]||mid[1]>area[3])continue;
    // Tiles repeat a road along their edges; keep one copy.
    const key=line[0][0].toFixed(5)+line[0][1].toFixed(5)+line[line.length-1][0].toFixed(5)+line[line.length-1][1].toFixed(5);
    if(seen.has(key))continue;
    seen.add(key);
    if(way===-1)line=[...line].reverse();
    let w=180,e=-180,lo=90,hi=-90;
    for(const p of line){w=Math.min(w,p[0]);e=Math.max(e,p[0]);lo=Math.min(lo,p[1]);hi=Math.max(hi,p[1])}
    out.push({s:shape(line),cls,oneway:way===1||way===-1,mid,box:[w,lo,e,hi],seed:Math.floor(hash(mid[0]*1e3,mid[1]*1e3)*1e5)})
   }
  }
  roads=out;assign()
 }
 function assign(){
  for(const r of roads){r.est=blend(r.mid,feeds,city);r.plan=plan(r.s,r.est,r.cls,r.oneway)}
  if(typeof map!=='undefined'&&map?.triggerRepaint)map.triggerRepaint()
 }
 const VS='attribute vec2 a_pos;attribute vec4 a_color;uniform mat4 u_matrix;varying vec4 v_color;void main(){gl_Position=u_matrix*vec4(a_pos,0.,1.);v_color=a_color;}';
 const FS='precision mediump float;varying vec4 v_color;void main(){gl_FragColor=vec4(v_color.rgb*v_color.a,v_color.a);}';
 const layer={id:'vehicles',type:'custom',renderingMode:'2d',
  onAdd(m,gl){
   const make=(type,src)=>{const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);return s};
   this.program=gl.createProgram();
   gl.attachShader(this.program,make(gl.VERTEX_SHADER,VS));gl.attachShader(this.program,make(gl.FRAGMENT_SHADER,FS));gl.linkProgram(this.program);
   this.pos=gl.getAttribLocation(this.program,'a_pos');this.color=gl.getAttribLocation(this.program,'a_color');
   this.matrix=gl.getUniformLocation(this.program,'u_matrix');this.buffer=gl.createBuffer()
  },
  render(gl,args){
   drawn=[];
   if(!on||!roads.length)return count(0);
   const zoom=map.getZoom(),b=map.getBounds().toArray(),t=performance.now()/1000;
   const visible=roads.filter(r=>r.plan&&r.box[2]>=b[0][0]&&r.box[0]<=b[1][0]&&r.box[3]>=b[0][1]&&r.box[1]<=b[1][1]);
   const share=thin(visible.map(r=>r.plan),budget());
   // Vehicle length in screen pixels grows with zoom; one pixel is 1/(512·2^zoom) of the world.
   const px=Math.min(30,Math.max(2.6,7*2**(zoom-14))),unit=px/(512*2**zoom);
   const ctr=map.getCenter(),c={x:mx(ctr.lng),y:my(ctr.lat)};
   let need=0;for(const r of visible)need+=Math.ceil(r.plan.n*r.plan.dirs*share+r.plan.dirs)*36;
   if(data.length<need)data=new Float32Array(need*1.5|0);
   let o=0;
   for(const r of visible){
    const fade=(r.est.source==='city'?.4:r.est.source==='nearby'?.8:1)*(r.est.held?.5:1);
    for(const v of positions(r.seed,r.s,r.plan,t,share)){
     if(o+36>data.length)break;
     const m={x:mx(v.lng),y:my(v.lat)},[len,wid]=SIZE[v.kind],col=COLOR[v.kind];
     const a=v.bearing*Math.PI/180,fx=Math.sin(a),fy=-Math.cos(a),L=len*unit/2,W=wid*unit/2;
     // Keep left: half a lane to the left of the heading.
     const x=m.x-c.x+fy*unit*.35,y=m.y-c.y-fx*unit*.35;
     const p=[x+fx*L-fy*W,y+fy*L+fx*W,x+fx*L+fy*W,y+fy*L-fx*W,x-fx*L+fy*W,y-fy*L-fx*W,x-fx*L-fy*W,y-fy*L+fx*W];
     for(const q of [0,1,2,0,2,3]){data[o++]=p[q*2];data[o++]=p[q*2+1];data[o++]=col[0];data[o++]=col[1];data[o++]=col[2];data[o++]=fade}
     drawn.push([m.x,m.y,v.kind,r])
    }
   }
   count(drawn.length);
   if(!drawn.length)return;
   // Draw relative to the map centre so float precision holds at street zoom: M·T(c).
   const M=args.defaultProjectionData?.mainMatrix||args.modelViewProjectionMatrix,T=new Float32Array(16);
   for(let k=0;k<16;k++)T[k]=M[k];
   for(let k=0;k<4;k++)T[12+k]=M[k]*c.x+M[4+k]*c.y+M[12+k];
   gl.useProgram(this.program);
   gl.uniformMatrix4fv(this.matrix,false,T);
   gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
   gl.bufferData(gl.ARRAY_BUFFER,data.subarray(0,o),gl.DYNAMIC_DRAW);
   gl.enableVertexAttribArray(this.pos);gl.vertexAttribPointer(this.pos,2,gl.FLOAT,false,24,0);
   gl.enableVertexAttribArray(this.color);gl.vertexAttribPointer(this.color,4,gl.FLOAT,false,24,8);
   gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
   gl.drawArrays(gl.TRIANGLES,0,o/6);
   map.triggerRepaint()
  }
 };
 // The counter updates twice a second so the text doesn't flicker.
 function count(n){
  const t=performance.now();
  if(t-label<500)return;
  label=t;
  document.querySelector('#vehicleCount').textContent=n.toLocaleString('en-US')+' on screen · '+feeds.length+' cameras'
 }
 // Hover and click find the nearest drawn vehicle.
 function nearest(e){
  const m={x:mx(e.lngLat.lng),y:my(e.lngLat.lat)},reach=12/(512*2**map.getZoom());
  let best=null,bd=reach*reach;
  for(const d of drawn){const dx=d[0]-m.x,dy=d[1]-m.y,dd=dx*dx+dy*dy;if(dd<bd){bd=dd;best=d}}
  return best
 }
 function describe(kind,r){
  const e=r.est,per=Math.max(1,Math.round(e.flow*(CLASS[r.cls]??CLASS.minor)*60));
  const from=e.source==='city'?'city average, no camera nearby':e.source==='nearby'?'estimated from '+title(e.camera.i):'measured by '+title(e.camera.i);
  return [NAME[kind],'about '+per+'/min',e.camera?.level,from,e.held?'last reading':''].filter(Boolean).join(' · ')
 }
 let moved=0;
 function setup(){
  map.addLayer(layer,map.getLayer('markers')?'markers':undefined);
  map.on('idle',()=>{if(!pending)pending=setTimeout(()=>{pending=0;collect()},150)});
  map.on('mousemove',e=>{
   if(moved)return;
   moved=requestAnimationFrame(()=>{
    moved=0;
    if(!on||!tip)return;
    const hit=drawn.length&&nearest(e);
    if(hit){map.getCanvas().style.cursor='pointer';tip.setLngLat(e.lngLat).setText(describe(hit[2],hit[3])).addTo(map);hover=true}
    else if(hover){hover=false;map.getCanvas().style.cursor='';tip.remove()}
   })
  });
  refresh();collect()
 }
 // Click selects the camera whose reading drives that vehicle, if one does.
 function pick(e){
  const hit=on&&drawn.length?nearest(e):null;
  return hit&&hit[3].est.camera?hit[3].est.camera.i:null
 }
 document.querySelector('#vehicleToggle').onclick=()=>{
  on=!on;localStorage.setItem('atlas-vehicles',on?'on':'off');button();
  if(on){refresh();collect()}
  if(typeof map!=='undefined'&&map?.triggerRepaint)map.triggerRepaint()
 };
 button();
 return {...api,setup,refresh,pick}
})();
if(typeof module!=='undefined')module.exports=Vehicles;

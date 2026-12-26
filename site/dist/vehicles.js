// One connected traffic network: every camera is linked to its neighbours along the roads between them,
// each camera colours the road up to halfway to the next, and vehicles drive the links end to end.
// The top part is plain maths, also used by test_vehicles.py in Node.
const Vehicles=(()=>{
 // Speeds in metres per second for each congestion level. Volume-only readings move at a typical city speed.
 const SPEED={moving:9,slow:4.5,heavy:2,stopped:.6,volume:7};
 const MIN_SECONDS=12,SNAP=300,REACH=2500,JOIN=20,GAP=9;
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
 function along(s,f){
  const d=Math.min(Math.max(f,0),1)*s.length;
  let lo=1,hi=s.cum.length-1;
  while(lo<hi){const m=(lo+hi)>>1;if(s.cum[m]<d)lo=m+1;else hi=m}
  const k=lo,a=s.coords[k-1],b=s.coords[k],span=s.cum[k]-s.cum[k-1]||1,t=(d-s.cum[k-1])/span;
  const lat=(a[1]+b[1])/2*Math.PI/180;
  const bearing=(Math.atan2((b[0]-a[0])*Math.cos(lat),b[1]-a[1])*180/Math.PI+360)%360;
  return {lng:a[0]+(b[0]-a[0])*t,lat:a[1]+(b[1]-a[1])*t,bearing}
 }
 // A line cut at d metres: the part before and the part after.
 function cut(s,d){
  const first=s.coords[0],last=s.coords[s.coords.length-1];
  if(d<=0)return [[first,first],s.coords];
  if(d>=s.length)return [s.coords,[last,last]];
  const p=along(s,d/s.length),q=[p.lng,p.lat];
  let k=1;while(s.cum[k]<d)k++;
  return [[...s.coords.slice(0,k),q],[q,...s.coords.slice(k)]]
 }
 // One camera's reading as flow per second and vehicle mix. Counts are [2W,Car,Truck,Bus] per direction.
 function sample(counts,seconds,level){
  if(!Array.isArray(counts)||counts.length<4||!(seconds>=MIN_SECONDS))return null;
  const c=[0,1,2,3].map(j=>Math.max(0,+counts[j]||0)+Math.max(0,+counts[j+4]||0)),total=c[0]+c[1]+c[2]+c[3];
  return {flow:total/seconds,moto:total?c[0]/total:0,heavy:total?(c[2]+c[3])/total:0,levelKey:Object.hasOwn(SPEED,level)?level:"volume",speed:SPEED[level]??SPEED.volume}
 }
 function average(list){
  if(!list.length)return null;
  const s=k=>list.reduce((a,c)=>a+c[k],0)/list.length;
  const speed=s('speed');
  const measured=list.filter(e=>e.levelKey&&e.levelKey!=='volume');
  const levelKey=measured.length?measured.reduce((a,b)=>Math.abs(a.speed-speed)<=Math.abs(b.speed-speed)?a:b).levelKey:'volume';
  return {levelKey,flow:s('flow'),moto:s('moto'),heavy:s('heavy'),speed}
 }

 // Road graph from map lines. Points closer than about a metre are one node; loose ends join the nearest node
 // within JOIN metres, which mends tile seams and junctions the tiles simplified away.
 function graph(lines){
  const lat0=-6.9*Math.PI/180,kx=111320*Math.cos(lat0),ky=110574;
  const ids=new Map(),xs=[],ys=[],adj=[];
  const node=p=>{
   const key=Math.round(p[0]*1e5)+','+Math.round(p[1]*1e5);
   let n=ids.get(key);
   if(n===undefined){n=xs.length;ids.set(key,n);xs.push(p[0]);ys.push(p[1]);adj.push([])}
   return n
  };
  const dist=(a,b)=>Math.hypot((xs[a]-xs[b])*kx,(ys[a]-ys[b])*ky);
  const link=(a,b)=>{if(a===b||adj[a].some(e=>e[0]===b))return;const d=dist(a,b);adj[a].push([b,d]);adj[b].push([a,d])};
  const ends=[];
  for(const line of lines){
   let prev=null;
   for(const p of line){const n=node(p);if(prev!==null)link(prev,n);prev=n}
   if(line.length>1)ends.push(node(line[0]),node(line[line.length-1]))
  }
  const cell=JOIN/ky,grid=new Map(),at=n=>Math.floor(xs[n]/cell)+','+Math.floor(ys[n]/cell);
  for(let n=0;n<xs.length;n++){const k=at(n);if(!grid.has(k))grid.set(k,[]);grid.get(k).push(n)}
  for(const e of new Set(ends)){
   if(adj[e].length>1)continue;
   const gx=Math.floor(xs[e]/cell),gy=Math.floor(ys[e]/cell);
   let best=-1,bd=JOIN;
   for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)for(const n of grid.get((gx+dx)+','+(gy+dy))||[]){
    if(n===e||adj[e].some(a=>a[0]===n))continue;
    const d=dist(e,n);if(d<bd){bd=d;best=n}
   }
   if(best>=0)link(e,best)
  }
  return {xs,ys,adj,kx,ky,grid,cell}
 }
 // Link each camera to the cameras whose road areas touch its own: a Voronoi split of the road graph.
 // cams: [{key, at:[lng,lat]}]. Returns [{a, b, as, bs, coords, split}]: a and b own the ends, as and bs list
 // every camera at each end, and split is in metres from end a.
 function network(lines,cams,reach=REACH){
  const g=graph(lines),N=g.xs.length;
  if(!N||cams.length<2)return [];
  const dist=new Float64Array(N).fill(Infinity),owner=new Int32Array(N).fill(-1),prev=new Int32Array(N).fill(-1);
  const heap=[],push=(d,n)=>{heap.push([d,n]);let i=heap.length-1;while(i){const p=(i-1)>>1;if(heap[p][0]<=heap[i][0])break;[heap[p],heap[i]]=[heap[i],heap[p]];i=p}};
  const pop=()=>{const top=heap[0],last=heap.pop();if(heap.length){heap[0]=last;let i=0;for(;;){const l=2*i+1,r=l+1;let m=i;if(l<heap.length&&heap[l][0]<heap[m][0])m=l;if(r<heap.length&&heap[r][0]<heap[m][0])m=r;if(m===i)break;[heap[m],heap[i]]=[heap[i],heap[m]];i=m}}return top};
  // Snap each camera to its nearest graph node.
  const group=new Map();
  const snap=cams.map((c,ci)=>{
   const gx=Math.floor(c.at[0]/g.cell),gy=Math.floor(c.at[1]/g.cell),r=Math.ceil(SNAP/JOIN);
   let best=-1,bd=SNAP;
   for(let dx=-r;dx<=r;dx++)for(let dy=-r;dy<=r;dy++)for(const n of g.grid.get((gx+dx)+','+(gy+dy))||[]){
    const d=Math.hypot((g.xs[n]-c.at[0])*g.kx,(g.ys[n]-c.at[1])*g.ky);if(d<bd){bd=d;best=n}
   }
   if(best<0)return best;
   // Cameras at the same junction share one end of each link.
   if(!group.has(best))group.set(best,[]);
   group.get(best).push(ci);
   if(bd<dist[best]){dist[best]=bd;owner[best]=ci;push(bd,best)}
   return best
  });
  while(heap.length){
   const [d,n]=pop();
   if(d>dist[n]||d>reach)continue;
   for(const [m,w] of g.adj[n]){
    const nd=d+w;
    if(nd<dist[m]){dist[m]=nd;owner[m]=owner[n];prev[m]=n;push(nd,m)}
   }
  }
  // Where two road areas meet, the shortest crossing becomes the link between their cameras.
  const best=new Map();
  for(let u=0;u<N;u++){
   if(owner[u]<0)continue;
   for(const [v,w] of g.adj[u]){
    if(owner[v]<0||owner[v]===owner[u]||u>v)continue;
    const total=dist[u]+w+dist[v],key=Math.min(owner[u],owner[v])+':'+Math.max(owner[u],owner[v]);
    if(total<=2*reach&&(!best.has(key)||best.get(key).total>total))best.set(key,{u,v,w,total})
   }
  }
  const trail=n=>{const out=[];while(n>=0){out.push([g.xs[n],g.ys[n]]);n=prev[n]}return out};
  const links=[];
  for(const {u,v,w} of best.values()){
   const [a,b,x,y]=owner[u]<owner[v]?[owner[u],owner[v],u,v]:[owner[v],owner[u],v,u];
   if(snap[a]===snap[b])continue;
   const coords=[cams[a].at,...trail(x).reverse(),...trail(y),cams[b].at];
   // The Voronoi boundary sits on the crossing edge where both cameras are equally far.
   const split=dist[x]+Math.min(w,Math.max(0,(w+dist[y]-dist[x])/2));
   const keys=x=>group.get(snap[x]).map(c=>cams[c].key);
   links.push({a:cams[a].key,b:cams[b].key,as:keys(a),bs:keys(b),coords,split})
  }
  return links
 }

 // Crossings describe throughput. A green road with a high rate still needs generous headways.
 // The display uses illustrative spacing in metres, never fed back into measured counts.
 const SPACING={moving:75,slow:36,heavy:18,stopped:GAP,volume:26};
 function density(e){
  const level=e.levelKey||'volume';
  const floor=level==='stopped'?1/16:level==='heavy'?1/32:0;
  return Math.min(1/SPACING[level],Math.max(floor,e.flow/(2*e.speed)))
 }
 function plan(s,split,ea,eb){
  if(!ea||!eb||!(s.length>8))return null;
  const la=Math.min(Math.max(split,0),s.length),lb=s.length-la,T=la/ea.speed+lb/eb.speed;
  // A continuous stream spends more time at its slower end. Limit its arrival rate
  // so neither half exceeds its spacing limit, even on a green-to-red transition.
  const cap=e=>e.speed/SPACING[e.levelKey||'volume'];
  const rate=Math.min(la?cap(ea):Infinity,lb?cap(eb):Infinity);
  const n=Math.min(Math.floor(T*rate),Math.round(la*density(ea)+lb*density(eb)));
  return n?{n,la,lb,va:ea.speed,vb:eb.speed,T,moto:(ea.moto+eb.moto)/2,heavy:(ea.heavy+eb.heavy)/2}:null
 }
 // Distance travelled after time tau from one end, moving at v1 for l1 metres then at v2.
 const travel=(tau,l1,v1,v2)=>tau<l1/v1?tau*v1:l1+(tau-l1/v1)*v2;
 // Share of vehicles to draw so the total stays within the frame budget; every link thins evenly.
 function thin(plans,budget){
  const total=plans.reduce((a,p)=>a+2*p.n,0);
  return total<=budget?1:budget/total
 }
 // Each vehicle keeps a fixed place in the stream, so its position only depends on the clock.
 function positions(seed,s,p,t,share=1){
  const out=[];
  for(let d=0;d<2;d++)for(let k=0;k<p.n;k++){
   if(share<1&&hash(seed+d,k+.25)>share)continue;
   // Even headways keep adjacent models from piling up on the same point.
   const tau=(((k+hash(seed+d,0))/p.n+t/p.T)%1)*p.T;
   const m=d?s.length-travel(tau,p.lb,p.vb,p.va):travel(tau,p.la,p.va,p.vb);
   const at=along(s,m/s.length),pick=hash(k,seed+d+.5);
   out.push({...at,bearing:(at.bearing+(d?180:0))%360,end:m<p.la?0:1,kind:pick<p.moto?'moto':pick<p.moto+p.heavy?'bus':'car'})
  }
  return out
 }

 // Model axes are forward, right and up. All sizes are fractions of one car length.
 const COLORS={car:[.96,.98,1],moto:[1,.78,.12],bus:[.36,.69,1]};
 const SIZE={car:[1,.44,.34],moto:[.51,.18,.36],bus:[1.84,.55,.61]};
 function vehicleMesh(kind,detail){
  const vertices=[],paint=COLORS[kind],[l,w,h]=SIZE[kind];
  const glass=[.15,.31,.44],rubber=[.055,.07,.1],lamp=[1,.98,.69],red=[1,.12,.06];
  function face(a,b,c,d,color,light=1){
   for(const p of [a,b,c,a,c,d])vertices.push(...p,color[0]*light,color[1]*light,color[2]*light)
  }
  function ring(x,z,len,wid){
   return [[x-len/2,-wid/2,z],[x+len/2,-wid/2,z],[x+len/2,wid/2,z],[x-len/2,wid/2,z]]
  }
  function body(x,z,len,wid,height,color,roof=color,taper=1,shift=0){
   const bottom=ring(x,z,len,wid),top=ring(x+shift,z+height,len*taper,wid*taper);
   for(let i=0;i<4;i++){
    const j=(i+1)%4;
    face(bottom[i],bottom[j],top[j],top[i],color,[.71,.87,.55,.64][i])
   }
   face(...top,roof)
  }
  if(detail==='flat')face(...ring(0,.005,l,w),paint);
  else if(detail==='small'){
   body(0,.01,l,w,h,paint,paint,.78)
  }else{
   // Contact shadow, tyres and windows remain legible when the camera is pitched.
   face(...ring(-.025,.002,l*1.04,w*1.14),[.06,.08,.1]);
   if(kind==='moto'){
    for(const x of [-.18,.18])body(x,.008,.135,.072,.128,rubber,rubber,.84);
    body(0,.09,.39,.114,.105,paint,paint,.86);
    body(.12,.17,.045,.205,.04,rubber);
    body(-.03,.155,.19,.157,.136,paint,paint,.8,.043);
    body(.042,.275,.133,.134,.109,rubber,paint,.77);
    body(.196,.154,.03,.073,.045,lamp);
    body(-.196,.13,.024,.083,.045,red)
   }else{
    const bus=kind==='bus';
    for(const side of [-1,1])for(const x of [-.32*l,.32*l]){
     const y=side*(w/2-.026),r=bus?.089:.073;
     const wheel=a=>[x+r*Math.cos(a),y+side*.034,r+.006+r*Math.sin(a)];
     for(let j=0;j<8;j++){
      const p=wheel(j*Math.PI/4),q=wheel((j+1)*Math.PI/4);
      face(p,q,[x,y+side*.034,r+.006],[x,y+side*.034,r+.006],rubber)
     }
    }
    body(0,.047,l,w,bus?.223:.135,paint,paint,.982);
    if(bus){
     body(0,.27,1.8,.54,.28,glass,paint);
     body(0,.55,1.84,.55,.055,paint);
     for(let k=-3;k<=3;k++)body(k*.225,.27,.027,.55,.28,paint);
     body(-.25,.605,.53,.29,.036,[.78,.85,.94])
    }else{
     body(-.048,.182,.704,.41,.155,glass,paint,.66,-.034);
     body(-.073,.183,.036,.413,.151,paint,paint,.68)
    }
    for(const side of [-1,1]){
     const offset=side*w*.33;
     for(const [x,col] of [[l/2+.002,lamp],[-l/2-.002,red]]){
      const y=offset-.043;
      face([x,y,.1],[x,y+.086,.1],[x,y+.086,.155],[x,y,.155],col)
     }
    }
   }
  }
  return new Float32Array(vertices)
 }
 // Camera links can share a street. Keep one stream on each side, preserving opposite lanes.
 function laneSpace(unit){
  const cells=new Map(),cell=unit*2;
  return (x,y,fx,fy,length,widthUnit=unit)=>{
   const ix=Math.floor(x/cell),iy=Math.floor(y/cell);
   const key=(a,b)=>a*1000000+b;
   for(let i=ix-1;i<=ix+1;i++)for(let j=iy-1;j<=iy+1;j++){
    const group=cells.get(key(i,j));
    if(!group)continue;
    for(const v of group){
     const dx=x-v.x,dy=y-v.y;
     if(Math.abs(dx*fy-dy*fx)<widthUnit*.56&&Math.abs(dx*fx+dy*fy)<unit*((length+v.length)/2+.14))return false
    }
   }
   const k=key(ix,iy);
   if(!cells.has(k))cells.set(k,[]);
   cells.get(k).push({x,y,length});
   return true
  }
 }
 function inView(M,x,y){
  const w=M[3]*x+M[7]*y+M[15];
  return w>0&&Math.abs(M[0]*x+M[4]*y+M[12])<=w&&Math.abs(M[1]*x+M[5]*y+M[13])<=w
 }
 const api={laneSpace,inView,vehicleMesh,density,SPEED,hash,metres,shape,along,cut,sample,average,graph,network,plan,travel,thin,positions};
 if(typeof document==='undefined')return api;

 // Browser part. The network is built from the road tiles the map has loaded, kept between visits,
 // and rebuilt as more of the city loads. The Leaflet fallback has no network.
 const NAME={car:tr('v.car'),moto:tr('v.moto'),bus:tr('v.bus')};
 const ROADS=['motorway','trunk','primary','secondary','tertiary'];
 const CACHE='atlas-network-v1';
 const mx=lng=>(lng+180)/360,my=lat=>.5-Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))/(2*Math.PI);
 // Pasupati's carriageway centres are only 5 m from the median. At 5 m per car
 // even a bus and its lane offset occupy less than 3.4 m on either side.
 const bridge=Landmarks.places.find(p=>p.key==='pasupati'),angle=bridge.angle*Math.PI/180;
 const bx=mx(bridge.at[0]),by=my(bridge.at[1]),cos=Math.cos(angle),sin=Math.sin(angle);
 function bridgeUnit(x,y,fx,fy,unit,metre){
  const dx=(x-bx)/metre,dy=(y-by)/metre;
  if(Math.abs(dy*cos-dx*sin)>20||Math.abs(fx*cos+fy*sin)<.98)return unit;
  // Half the span plus half a bus. Grow gradually outside so its nose clears the rails.
  const beyond=Math.max(0,Math.abs(dx*cos+dy*sin)-90);
  return Math.min(unit,(5+beyond*.65)*metre)
 }
 const budget=()=>matchMedia('(max-width:760px)').matches?1800:5000;
 const saved=localStorage.getItem('atlas-vehicles');
 let on=saved?saved==='on':!matchMedia('(prefers-reduced-motion: reduce)').matches;
 let links=[],est=[],stay=[],city=null,store=new Map(),built=0,building=0,drawn=[],label=0,pending=0,hover=false;
 // `stay` holds the congestion filter's answer per camera, since every frame asks for it.
 const shows=i=>inRegion(i)&&stay[i];
 const seen=l=>l.as.some(shows)||l.bs.some(shows);
 const list=()=>typeof cams!=='undefined'?cams:[];
 const byKey=()=>{const m=new Map();list().forEach((c,i)=>m.set(c.id||c.cctv_name,i));return m};
 function button(){
  const b=document.querySelector('#vehicleToggle');
  b.setAttribute('aria-pressed',String(on));b.textContent=on?tr('vehicles.on'):tr('vehicles.off');
 }
 // Each camera's reading, rebuilt whenever the dashboard refreshes.
 function refresh(){
  const all=list();est=new Array(all.length).fill(null);stay=all.map((_,i)=>stays(i));
  const live=[];
  for(let i=0;i<all.length;i++){
   if(!mapped(i)||offline(i)||all[i].external)continue;
   const r=reading(i),c=condition(i),traffic=trafficAt(i,r);
   if(!r||!traffic.usable||traffic.rate===null)continue;
   const s=sample(r.counts,r.seconds,c&&!c.volume?c.level:'volume');
   if(s){est[i]={...s,held:!!(traffic.held||c?.held),level:c&&!c.volume?c.text:null};live.push(est[i])}
  }
  city=average(live);
  assign();draw()
 }
 // One end of a link: the cameras there with a reading, averaged; the first of them names the end.
 // With none, the city average stands in, drawn fainter.
 function end(group){
  const have=group.filter(i=>est[i]);
  if(!have.length)return city&&{...city,guess:true,i:group[0]};
  const e=average(have.map(i=>est[i]));
  return {...e,i:have[0],held:have.every(i=>est[i].held),level:est[have[0]].level}
 }
 function assign(){
  for(const l of links){
   l.ea=end(l.as);l.eb=end(l.bs);
   l.plan=plan(l.s,l.split,l.ea,l.eb)
  }
  if(typeof map!=='undefined'&&map?.triggerRepaint)map.triggerRepaint()
 }
 // The network on the map: each camera colours its half of every link.
 function features(){
  const out=[];
  for(const l of links){
   if(!seen(l))continue;
   const [ha,hb]=l.halves;
   for(const [e,coords] of [[l.ea,ha],[l.eb,hb]]){
    if(!e||!stay[e.i])continue;
    const i=e.i,c=est[i];
    out.push({type:'Feature',geometry:{type:'LineString',coordinates:coords},
     properties:{i,color:offline(i)||!c?'#5d636a':color(i),held:!!c?.held,none:!c}})
   }
  }
  return {type:'FeatureCollection',features:out}
 }
 function draw(){if(ready&&map.getSource?.('network'))map.getSource('network').setData(features())}
 function use(raw){
  const keys=byKey();
  links=raw.flatMap(l=>{
   const as=(l.as||[l.a]).map(k=>keys.get(k)).filter(i=>i!==undefined),bs=(l.bs||[l.b]).map(k=>keys.get(k)).filter(i=>i!==undefined);
   if(!as.length||!bs.length)return [];
   const a=as[0],b=bs[0];
   const s=shape(l.coords);
   return [{a,b,as,bs,s,split:l.split,halves:cut(s,l.split),seed:Math.floor(hash(a,b)*1e5),
    box:l.coords.reduce((b,p)=>[Math.min(b[0],p[0]),Math.min(b[1],p[1]),Math.max(b[2],p[0]),Math.max(b[3],p[1])],[180,90,-180,-90])}]
  });
  assign();draw()
 }
 // Collect main roads from the loaded tiles at startup and after the viewport changes.
 function collect(){
  if(!ready||!map.getSource('city'))return;
  for(const f of map.querySourceFeatures('city',{sourceLayer:'transportation'})){
   if(!ROADS.includes(f.properties.class))continue;
   const g=f.geometry,lines=g.type==='LineString'?[g.coordinates]:g.type==='MultiLineString'?g.coordinates:[];
   for(const line of lines){
    if(line.length<2)continue;
    const key=line.map(p=>Math.round(p[0]*1e4)+','+Math.round(p[1]*1e4)).join(';');
    if(!store.has(key))store.set(key,line.map(p=>[+p[0].toFixed(6),+p[1].toFixed(6)]))
   }
  }
  if(store.size>built+Math.min(20,Math.floor(built*.03))&&!building)building=setTimeout(build,60)
 }
 function build(){
  building=0;built=store.size;
  const cs=[];
  list().forEach((c,i)=>{if(mapped(i))cs.push({key:c.id||c.cctv_name,at:at(i)})});
  const raw=network([...store.values()],cs);
  // Keep a fuller network from an earlier visit until this one catches up.
  let old=null;try{old=JSON.parse(localStorage.getItem(CACHE)||'null')}catch{}
  if(old&&old.length>raw.length*1.05&&links.length)return;
  use(raw);
  try{localStorage.setItem(CACHE,JSON.stringify(raw.map(l=>({...l,coords:l.coords.map(p=>[+p[0].toFixed(6),+p[1].toFixed(6)]),split:Math.round(l.split)}))))}catch{}
 }
 // The GPU reuses one mesh per class and detail level. Only pose and opacity change each frame.
 const VS=`#version 300 es
 layout(location=0) in vec3 vertex;
 layout(location=1) in vec3 color;
 layout(location=2) in vec4 pose;
 layout(location=3) in float fade;
 uniform mat4 projection;
 uniform float scale;
 out vec4 tint;
 void main(){
   vec2 forward=pose.zw;
   vec2 offset=vertex.x*forward+vertex.y*vec2(-forward.y,forward.x);
   gl_Position=projection*vec4(pose.xy+offset*scale,vertex.z*scale*length(forward),1.);
   tint=vec4(color*fade,fade);
 }`;
 const FS=`#version 300 es
 precision mediump float;
 in vec4 tint;
 out vec4 pixel;
 void main(){pixel=tint;}`;
 function makeProgram(gl){
  const program=gl.createProgram();
  for(const [type,src] of [[gl.VERTEX_SHADER,VS],[gl.FRAGMENT_SHADER,FS]]){
   const shader=gl.createShader(type);
   gl.shaderSource(shader,src);gl.compileShader(shader);
   if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
   gl.attachShader(program,shader);gl.deleteShader(shader)
  }
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
  return program
 }
 function makeBatch(gl,kind){
  const vao=gl.createVertexArray(),mesh=gl.createBuffer(),poses=gl.createBuffer(),ranges={};
  const verts=[];
  for(const detail of ['flat','small','full']){
   const shape=vehicleMesh(kind,detail);
   ranges[detail]=[verts.length/6,shape.length/6];verts.push(...shape)
  }
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER,mesh);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(verts),gl.STATIC_DRAW);
  for(const i of [0,1]){
   gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,gl.FLOAT,false,24,12*i)
  }
  gl.bindBuffer(gl.ARRAY_BUFFER,poses);
  for(const i of [2,3]){
   gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,i===2?4:1,gl.FLOAT,false,20,i===2?0:16);
   gl.vertexAttribDivisor(i,1)
  }
  gl.bindVertexArray(null);
  return {vao,mesh,poses,ranges,data:new Float32Array(5*128),used:0}
 }
 const layer={id:'vehicles',type:'custom',renderingMode:'3d',
  onAdd(m,gl){
   this.program=makeProgram(gl);
   this.projection=gl.getUniformLocation(this.program,'projection');
   this.scale=gl.getUniformLocation(this.program,'scale');
   this.batches=Object.fromEntries(Object.keys(SIZE).map(k=>[k,makeBatch(gl,k)]))
  },
  onRemove(m,gl){
   for(const b of Object.values(this.batches)){
    gl.deleteVertexArray(b.vao);gl.deleteBuffer(b.mesh);gl.deleteBuffer(b.poses)
   }
   gl.deleteProgram(this.program)
  },
  render(gl,args){
   drawn=[];
   if(!on||!links.length)return count(0);
   const zoom=map.getZoom(),b=map.getBounds().toArray(),t=performance.now()/1000;
   const visible=links.filter(l=>l.plan&&seen(l)&&l.box[2]>=b[0][0]&&l.box[0]<=b[1][0]&&l.box[3]>=b[0][1]&&l.box[1]<=b[1][1]);
   const ctr=map.getCenter(),cx=mx(ctr.lng),cy=my(ctr.lat),world=512*2**zoom;
   const metre=1/(40075016.69*Math.cos(ctr.lat*Math.PI/180));
   const unit=Math.max(4.5*metre,Math.min(32,Math.max(2.8,13*2**((zoom-15)*.5)))/world);
   const detail=map.getPitch()<.5?'flat':unit*world<8?'small':'full';
   // Rebase in double precision before uploading the matrix, keeping street-level motion smooth.
   const M=args.defaultProjectionData.mainMatrix,T=new Float32Array(M);
   for(let k=0;k<4;k++)T[12+k]=M[k]*cx+M[4+k]*cy+M[12+k];
   const place=laneSpace(unit);
   const share=thin(visible.map(l=>l.plan),budget());
   for(const batch of Object.values(this.batches))batch.used=0;
   for(const l of visible){
    const p=l.plan;
    // At distant zooms the models are enlarged for visibility. Leave space between them.
    const distance=p.T*Math.min(p.va,p.vb);
    const spacing=distance/p.n+Math.max(0,unit/metre*1.6-GAP);
    const n=Math.max(1,Math.round(distance/spacing));
    for(const v of positions(l.seed,l.s,n===p.n?p:{...p,n},t,share)){
     const e=v.end?l.eb:l.ea;
     if(!stay[e.i])continue;
     const a=v.bearing*Math.PI/180,fx=Math.sin(a),fy=-Math.cos(a);
     const px=mx(v.lng),py=my(v.lat);
     const size=zoom>=13.5?bridgeUnit(px,py,fx,fy,unit,metre):unit;
     const x=px+fy*size*.35,y=py-fx*size*.35;
     if(!inView(T,x-cx,y-cy)||!place(x-cx,y-cy,fx,fy,SIZE[v.kind][0],size))continue;
     const batch=this.batches[v.kind];
     if(batch.used===batch.data.length){
      const next=new Float32Array(batch.data.length*2);next.set(batch.data);batch.data=next
     }
     const data=batch.data,o=batch.used;
     const ratio=size/unit;
     data[o]=x-cx;data[o+1]=y-cy;data[o+2]=fx*ratio;data[o+3]=fy*ratio;
     data[o+4]=e.guess?.42:e.held?.55:1;batch.used+=5;
     drawn.push([x,y,v.kind,l,v.end])
    }
   }
   count(drawn.length);
   if(!drawn.length&&!visible.length)return;
   gl.useProgram(this.program);
   gl.uniformMatrix4fv(this.projection,false,T);gl.uniform1f(this.scale,unit);
   gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
   for(const batch of Object.values(this.batches)){
    if(!batch.used)continue;
    gl.bindVertexArray(batch.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,batch.poses);
    gl.bufferData(gl.ARRAY_BUFFER,batch.data.subarray(0,batch.used),gl.DYNAMIC_DRAW);
    const [first,size]=batch.ranges[detail];
    gl.drawArraysInstanced(gl.TRIANGLES,first,size,batch.used/5)
   }
   gl.bindVertexArray(null);
   map.triggerRepaint()
  }
 };
 // The counter updates twice a second so the text doesn't flicker.
 function count(n){
  const t=performance.now();
  if(label&&t-label<500)return;
  label=t;
  const shown=links.filter(seen),linked=new Set(shown.flatMap(l=>[...l.as,...l.bs]).filter(shows));
  document.querySelector('#vehicleCount').textContent=on?tr('vcount',{n:n.toLocaleString(lang==='id'?'id-ID':'en-US'),cams:linked.size,links:shown.length}):tr('vcount.off',{cams:linked.size,links:shown.length})
 }
 function nearest(e){
  const m={x:mx(e.lngLat.lng),y:my(e.lngLat.lat)},reach=12/(512*2**map.getZoom());
  let best=null,bd=reach*reach;
  for(const d of drawn){const dx=d[0]-m.x,dy=d[1]-m.y,dd=dx*dx+dy*dy;if(dd<bd){bd=dd;best=d}}
  return best
 }
 function describe([,,kind,l,end]){
  const e=end?l.eb:l.ea,i=e.i,j=(end?l.ea:l.eb).i;
  const per=Math.round(e.flow*60);
  return [tr('sim.line',{kind:NAME[kind]}),tr('sim.between',{a:title(i),b:title(j)}),tr('sim.about',{n:per}),e.level,
   e.guess?tr('sim.city'):tr('sim.from',{a:title(i)}),e.held?tr('sim.held'):''].filter(Boolean).join(' · ')
 }
 let moved=0;
 function setup(){
  map.addSource('network',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  const before=map.getLayer('road-rim')?'road-rim':map.getLayer('road-volume')?'road-volume':undefined;
  map.addLayer({id:'network',type:'line',source:'network',layout:{'line-cap':'round','line-join':'round'},
   paint:{'line-color':['get','color'],'line-width':['interpolate',['linear'],['zoom'],10,1.4,14,3.2,17,6],
    'line-opacity':['case',['get','none'],.35,['get','held'],.5,.8]}},before);
  map.on('mousemove','network',e=>{
   if(hover)return;
   const p=e.features[0].properties;
   if(tip)tip.setLngLat(e.lngLat).setText(tr('stretch',{name:title(p.i)})+' · '+(condition(p.i)?.text||trafficAt(p.i).note||tr('no.reading.tip'))).addTo(map);
   map.getCanvas().style.cursor='pointer'
  });
  map.on('mouseleave','network',()=>{if(!hover){map.getCanvas().style.cursor='';tip?.remove()}});
  // A continuously repainted vehicle layer may never emit idle.
  const schedule=()=>{if(!pending)pending=setTimeout(()=>{pending=0;collect()},250)};
  map.on('moveend',schedule);
  map.on('sourcedata',e=>{if(e.sourceId==='city'&&e.isSourceLoaded)schedule()});
  map.on('mousemove',e=>{
   if(moved)return;
   moved=requestAnimationFrame(()=>{
    moved=0;
    if(!on||!tip||hovered!==null)return;
    const hit=drawn.length&&nearest(e);
    if(hit){map.getCanvas().style.cursor='pointer';tip.setLngLat(e.lngLat).setText(describe(hit)).addTo(map);hover=true}
    else if(hover){hover=false;map.getCanvas().style.cursor='';tip.remove()}
   })
  });
  refresh();
  try{const raw=JSON.parse(localStorage.getItem(CACHE)||'null');if(raw)use(raw)}catch{}
  collect()
 }
 // Click selects the camera whose reading drives that vehicle, or whose stretch of the network was clicked.
 function pick(e){
  const hit=on&&drawn.length?nearest(e):null;
  if(hit)return (hit[4]?hit[3].eb:hit[3].ea).i;
  const f=map.queryRenderedFeatures([[e.point.x-4,e.point.y-4],[e.point.x+4,e.point.y+4]],{layers:['network']})[0];
  return f?f.properties.i:null
 }
 document.querySelector('#vehicleToggle').onclick=()=>{
  on=!on;localStorage.setItem('atlas-vehicles',on?'on':'off');button();label=0;
  if(typeof map!=='undefined'&&map?.triggerRepaint)map.triggerRepaint()
 };
 button();
 return {...api,setup,refresh,pick,layer}
})();
if(typeof module!=='undefined')module.exports=Vehicles;

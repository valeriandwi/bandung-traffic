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
  return {flow:total/seconds,moto:total?c[0]/total:0,heavy:total?(c[2]+c[3])/total:0,speed:SPEED[level]??SPEED.volume}
 }
 function average(list){
  if(!list.length)return null;
  const s=k=>list.reduce((a,c)=>a+c[k],0)/list.length;
  return {flow:s('flow'),moto:s('moto'),heavy:s('heavy'),speed:s('speed')}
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

 // Vehicles on a link, each direction: flow × time to drive it. Each half drives at its own camera's speed,
 // so the slow half is denser, as real queues are. Capped at one vehicle per GAP metres per direction.
 function plan(s,split,ea,eb){
  if(!ea||!eb||!(s.length>8))return null;
  const la=Math.min(Math.max(split,0),s.length),lb=s.length-la,T=la/ea.speed+lb/eb.speed;
  const flow=(ea.flow+eb.flow)/4;  // both cameras count both directions; this is one direction
  const n=Math.min(Math.floor(s.length/GAP),Math.round(flow*T));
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
   const tau=((hash(seed+d,k)+t/p.T)%1)*p.T;
   const m=d?s.length-travel(tau,p.lb,p.vb,p.va):travel(tau,p.la,p.va,p.vb);
   const at=along(s,m/s.length),pick=hash(k,seed+d+.5);
   out.push({...at,bearing:(at.bearing+(d?180:0))%360,end:m<p.la?0:1,kind:pick<p.moto?'moto':pick<p.moto+p.heavy?'bus':'car'})
  }
  return out
 }
 const api={SPEED,hash,metres,shape,along,cut,sample,average,graph,network,plan,travel,thin,positions};
 if(typeof document==='undefined')return api;

 // Browser part. The network is built from the road tiles the map has loaded, kept between visits,
 // and rebuilt as more of the city loads. The Leaflet fallback has no network.
 const COLOR={car:[.93,.95,.96],moto:[1,.82,.25],bus:[.5,.7,1]};
 const SIZE={car:[1,.46],moto:[.55,.24],bus:[1.9,.56]};
 const NAME={car:'Car',moto:'Motorcycle',bus:'Truck or bus'};
 const ROADS=['motorway','trunk','primary','secondary','tertiary'];
 const CACHE='atlas-network-v1';
 const mx=lng=>(lng+180)/360,my=lat=>.5-Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))/(2*Math.PI);
 const budget=()=>matchMedia('(max-width:760px)').matches?1800:5000;
 const saved=localStorage.getItem('atlas-vehicles');
 let on=saved?saved==='on':!matchMedia('(prefers-reduced-motion: reduce)').matches;
 let links=[],est=[],city=null,store=new Map(),built=0,building=0,drawn=[],label=0,pending=0,hover=false,data=new Float32Array(0);
 const seen=l=>l.as.some(inRegion)||l.bs.some(inRegion);
 const list=()=>typeof cams!=='undefined'?cams:[];
 const byKey=()=>{const m=new Map();list().forEach((c,i)=>m.set(c.id||c.cctv_name,i));return m};
 function button(){
  const b=document.querySelector('#vehicleToggle');
  b.setAttribute('aria-pressed',String(on));b.textContent=on?'Vehicles on':'Vehicles off';
 }
 // Each camera's reading, rebuilt whenever the dashboard refreshes.
 function refresh(){
  const all=list();est=new Array(all.length).fill(null);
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
    if(!e)continue;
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
 // Collect main roads from the loaded tiles into one store; overview zooms only, so detail stays even.
 function collect(){
  if(!ready||!map.getSource('city')||map.getZoom()>14.5)return;
  for(const f of map.querySourceFeatures('city',{sourceLayer:'transportation'})){
   if(!ROADS.includes(f.properties.class))continue;
   const g=f.geometry,lines=g.type==='LineString'?[g.coordinates]:g.type==='MultiLineString'?g.coordinates:[];
   for(const line of lines){
    if(line.length<2)continue;
    const key=line.map(p=>Math.round(p[0]*1e4)+','+Math.round(p[1]*1e4)).join(';');
    if(!store.has(key))store.set(key,line.map(p=>[+p[0].toFixed(6),+p[1].toFixed(6)]))
   }
  }
  if(store.size>built*1.03+20&&!building)building=setTimeout(build,60)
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
   if(!on||!links.length)return count(0);
   const zoom=map.getZoom(),b=map.getBounds().toArray(),t=performance.now()/1000;
   const visible=links.filter(l=>l.plan&&seen(l)&&l.box[2]>=b[0][0]&&l.box[0]<=b[1][0]&&l.box[3]>=b[0][1]&&l.box[1]<=b[1][1]);
   const share=thin(visible.map(l=>l.plan),budget());
   // Vehicle length in screen pixels grows with zoom; one pixel is 1/(512·2^zoom) of the world.
   const px=Math.min(30,Math.max(2.6,7*2**(zoom-14))),unit=px/(512*2**zoom);
   const ctr=map.getCenter(),c={x:mx(ctr.lng),y:my(ctr.lat)};
   let need=0;for(const l of visible)need+=Math.ceil(2*l.plan.n*share+2)*36;
   if(data.length<need)data=new Float32Array(need*1.5|0);
   let o=0;
   for(const l of visible){
    for(const v of positions(l.seed,l.s,l.plan,t,share)){
     if(o+36>data.length)break;
     const e=v.end?l.eb:l.ea,fade=e.guess?.4:e.held?.5:1;
     const m={x:mx(v.lng),y:my(v.lat)},[len,wid]=SIZE[v.kind],col=COLOR[v.kind];
     const a=v.bearing*Math.PI/180,fx=Math.sin(a),fy=-Math.cos(a),L=len*unit/2,W=wid*unit/2;
     // Keep left: half a lane to the left of the heading.
     const x=m.x-c.x+fy*unit*.35,y=m.y-c.y-fx*unit*.35;
     const p=[x+fx*L-fy*W,y+fy*L+fx*W,x+fx*L+fy*W,y+fy*L-fx*W,x-fx*L+fy*W,y-fy*L-fx*W,x-fx*L-fy*W,y-fy*L+fx*W];
     for(const q of [0,1,2,0,2,3]){data[o++]=p[q*2];data[o++]=p[q*2+1];data[o++]=col[0];data[o++]=col[1];data[o++]=col[2];data[o++]=fade}
     drawn.push([m.x,m.y,v.kind,l,v.end])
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
  const shown=links.filter(seen),linked=new Set(shown.flatMap(l=>[...l.as,...l.bs]).filter(i=>inRegion(i)));
  document.querySelector('#vehicleCount').textContent=(on?n.toLocaleString('en-US')+' vehicles · ':'')+linked.size+' cameras linked · '+shown.length+' links'
 }
 function nearest(e){
  const m={x:mx(e.lngLat.lng),y:my(e.lngLat.lat)},reach=12/(512*2**map.getZoom());
  let best=null,bd=reach*reach;
  for(const d of drawn){const dx=d[0]-m.x,dy=d[1]-m.y,dd=dx*dx+dy*dy;if(dd<bd){bd=dd;best=d}}
  return best
 }
 function describe([,,kind,l,end]){
  const e=end?l.eb:l.ea,i=e.i,j=(end?l.ea:l.eb).i;
  const per=Math.max(1,Math.round(e.flow*60/2));
  return [NAME[kind],'between '+title(i)+' and '+title(j),'about '+per+'/min each way',e.level,
   e.guess?'city average, no reading':'from '+title(i),e.held?'last reading':''].filter(Boolean).join(' · ')
 }
 let moved=0;
 function setup(){
  map.addSource('network',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
  const before=map.getLayer('road-rim')?'road-rim':map.getLayer('road-volume')?'road-volume':undefined;
  map.addLayer({id:'network',type:'line',source:'network',layout:{'line-cap':'round','line-join':'round'},
   paint:{'line-color':['get','color'],'line-width':['interpolate',['linear'],['zoom'],10,1.4,14,3.2,17,6],
    'line-opacity':['case',['get','none'],.35,['get','held'],.5,.8]}},before);
  map.addLayer(layer,map.getLayer('markers')?'markers':undefined);
  map.on('mousemove','network',e=>{
   if(hover)return;
   const p=e.features[0].properties;
   if(tip)tip.setLngLat(e.lngLat).setText(title(p.i)+"'s stretch · "+(condition(p.i)?.text||trafficAt(p.i).note||'No reading')).addTo(map);
   map.getCanvas().style.cursor='pointer'
  });
  map.on('mouseleave','network',()=>{if(!hover){map.getCanvas().style.cursor='';tip?.remove()}});
  map.on('idle',()=>{if(!pending)pending=setTimeout(()=>{pending=0;collect()},150)});
  map.on('mousemove',e=>{
   if(moved)return;
   moved=requestAnimationFrame(()=>{
    moved=0;
    if(!on||!tip)return;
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
 return {...api,setup,refresh,pick}
})();
if(typeof module!=='undefined')module.exports=Vehicles;

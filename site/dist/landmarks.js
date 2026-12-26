// Original simplified models. Locations and orientations follow OpenStreetMap
// features in the OpenFreeMap tiles. Dimensions are illustrative, in metres.
// Coordinates are east, south, up (the same axes as MapLibre Mercator).
const Landmarks=(()=>{
 // Framing in CSS pixels at the preset zoom and pitch: half width, rise, foreground.
 const places=[
  {key:'sate',name:'Gedung Sate',area:'Gasibu',at:[107.61878,-6.90250],angle:-1,bearing:157,zoom:17.65,frame:[175,150,88],
   model:'gedung-sate.812c087c.glb',modelHeight:1.45},
  {key:'mosque',name:'Masjid Raya Bandung',area:'Alun-Alun',at:[107.60629,-6.92187],angle:21,bearing:-91,zoom:17.32,frame:[175,220,172],
   model:'masjid-raya.09b50866.glb',modelHeight:1.45},
  {key:'merdeka',name:'Gedung Merdeka',area:'Asia Afrika',at:[107.60912,-6.92107],angle:7,bearing:-19,zoom:18.08,frame:[225,116,130],
   model:'gedung-merdeka.b73e21f0.glb',modelHeight:1.45},
  {key:'cathedral',name:'Katedral Santo Petrus',area:'Jl. Merdeka',at:[107.61068,-6.91484],angle:5,bearing:63,zoom:18.19,frame:[136,216,101],
   model:'katedral.3ed23767.glb',modelHeight:1.45},
  {key:'monju',name:'Monumen Perjuangan',area:'Dipati Ukur',at:[107.61854,-6.89344],angle:0,bearing:19,zoom:18.42,frame:[185,169,133],
   model:'monju.2784276a.glb',modelHeight:1.45},
  {key:'flame',name:'Bandung Lautan Api',area:'Tegalega',at:[107.60492,-6.93385],angle:0,bearing:-31,zoom:18.46,frame:[82,355,65],
   model:'lautan-api.6574fd07.glb',modelHeight:1.45},
  {key:'pasupati',name:'Jembatan Pasupati',area:'Cikapundung',at:[107.60646,-6.89921],angle:-29,bearing:-8,zoom:17.61,frame:[231,115,88],
   model:'pasupati.709da489.glb',modelHeight:1.45},
  {key:'trans-studio',name:'Trans Studio Bandung',area:'Jl. Gatot Subroto',at:[107.63654,-6.92512],angle:10,bearing:125,zoom:16.68,frame:[218,120,178],
   model:'trans-studio.7d6452b3.glb',modelHeight:1.45},
  {key:'gbla',name:'Stadion Gelora Bandung Lautan Api',area:'Gedebage',at:[107.712048,-6.957583],angle:0,bearing:-35,zoom:17.1,frame:[256,170,170],
   model:'gbla.d14ff94b.glb',modelHeight:1.45}
 ];
 // The map draws buildings, and these simple models, this many times their real height.
 const tau=2*Math.PI,rad=Math.PI/180,heightScale=1.45;
 const ivory=0xfff1d6,stone=0xd0bea1,trim=0xfffcf0,glass=0x29394a,slate=0x525c69,
       roof=0xb95132,gold=0xffc750,tile=0x793a2a,teal=0x29958d;
 function mesh(place){
  const out=[],co=Math.cos(place.angle*rad),si=Math.sin(place.angle*rad);
  // Bake face lighting into vertex colours once. No textures, lights or draw-time tessellation.
  function face(color,a,b,c,d){
   const [x,y,z]=b.map((v,i)=>v-a[i]),[u,v,w]=c.map((n,i)=>n-a[i]);
   const nx=y*w-z*v,ny=z*u-x*w,nz=x*v-y*u;
   const length=Math.hypot(nx,ny,nz);
   if(!length)return;
   const light=.70+.29*((si*nx+co*ny)*-.48+(co*nx-si*ny)*-.48+.74*nz)/length;
   const r=(color>>16)*light/255,g=(color>>8&255)*light/255,blue=(color&255)*light/255;
   for(const [i,j,h] of d?[a,b,c,a,c,d]:[a,b,c])out.push(co*i-si*j,si*i+co*j,h,r,g,blue)
  }
  function ring(x,y,r,n=16,offset=0){
   return Array.from({length:n},(_,i)=>[x+r*Math.cos(tau*i/n+offset),y+r*Math.sin(tau*i/n+offset)])
  }
  const rectangle=(x,y,w,d)=>[[x-w/2,y-d/2],[x+w/2,y-d/2],[x+w/2,y+d/2],[x-w/2,y+d/2]];
  // Join two equal-length convex outlines, including tapered roofs and spires.
  function join(bottom,top,color,cap=true){
   for(let i=0;i<top.length;i++){
    const j=(i+1)%top.length;
    face(color,bottom[i],bottom[j],top[j],top[i]);
   }
   if(cap)for(let i=1;i<top.length-1;i++)face(color,top[0],top[i],top[i+1])
  }
  const atHeight=(path,z)=>path.map(p=>[...p,z]);
  function block(x,y,w,d,z,h,color,tw=w,td=d){
   join(atHeight(rectangle(x,y,w,d),z),atHeight(rectangle(x,y,tw,td),z+h),color)
  }
  function round(x,y,r,z,h,color,rt=r,n=16,dx=0,dy=0){
   join(atHeight(ring(x,y,r,n),z),atHeight(ring(x+dx,y+dy,rt,n),z+h),color)
  }
  function dome(x,y,z,r,color){
   for(let j=0;j<7;j++){
    const a=j*tau/28,b=(j+1)*tau/28;
    round(x,y,r*Math.cos(a),z+.83*r*Math.sin(a),.83*r*(Math.sin(b)-Math.sin(a)),color,r*Math.cos(b),24)
   }
   round(x,y,.055*r,z+.81*r,.34*r,gold,.01*r,8)
  }
  function facade(x,y,w,d,z,h,n,levels=1){
   block(x,y,w,d,z,h,ivory);
   block(x,y,w+.8,d+.8,z+h-.6,.7,trim);
   for(let floor=0;floor<levels;floor++){
    const base=z+floor*h/levels;
    for(const sign of [-1,1]){
     for(let i=0;i<n;i++)block(x+w*((i+.5)/n-.5),y+sign*d/2,w/n*.52,.32,base+.85,h/levels*.62,glass);
     const count=Math.max(2,Math.round(d*n/w));
     for(let i=0;i<count;i++)block(x+sign*w/2,y+d*((i+.5)/count-.5),.32,d/count*.52,base+.85,h/levels*.62,glass)
    }
    block(x,y,w+.5,d+.5,base,.45,stone)
   }
  }
  if(place.key==='sate'){
   // Symmetric colonial wings, terracotta hips and a tiered pavilion with six ornaments.
   facade(0,0,113,42,0,12,26,2);
   facade(0,35,42,39,0,11.25,9,2);
   block(0,35,44,41,11.25,7,roof,21,14);
   block(0,0,116,44,12,6,roof,90,6);
   for(const sign of [-1,1]){
    const x=sign*44;
    facade(x,-2,22,42,0,13,5,2);
    block(x,-2,25,45,13,7,roof,3,23);
    for(let i=0;i<6;i++)block(x-10+i*4,-23.4,1,1,0,13,trim)
   }
   facade(0,-9,29,32,0,15,7,2);
   for(let i=-3;i<=3;i++)block(i*4,-25.5,1.35,1.5,0,15,trim);
   block(0,-26,31,3,13,2,stone);
   block(0,-5,34,43,15,6,roof,19,18);
   facade(0,-5,16,16,20,7,5);
   for(let i=0;i<3;i++){
    const w=24-i*5,z=27+i*3.6;
    block(0,-5,w,w,z,.55,tile);
    block(0,-5,w,w,z+.55,3.4,slate,w-10,w-10)
   }
   round(0,-5,.38,37,9,gold,.16,8);
   for(let i=0;i<6;i++)round(0,-5,.85,37.6+i*1.25,.86,gold,.68,10)
  }else if(place.key==='mosque'){
   // Two minarets along the east colonnade, facing the city square.
   facade(-28,-19,69,45,0,12,14,2);
   facade(25,-19,34,105,0,11,7,2);
   for(const y of [-48,10]){
    round(25,y,11,11,3,stone);
    dome(25,y,14,10,teal)
   }
   round(-25,-19,19,12,4,stone,18,24);
   round(-25,-19,18.7,16,1,gold,18.7,24);
   dome(-25,-19,17,18,teal);
   for(let i=0;i<17;i++)block(42.4,-68+i*6.1,1.65,1.4,0,11,trim);
   for(const y of [-64.5,26.7]){
    const x=25.5;
    round(x,y,8,0,14,stone,7,12);
    round(x,y,6.6,14,65,ivory,5.6,12);
    for(let k=0;k<12;k++){
     const a=k*tau/12;
     round(x+6.3*Math.cos(a),y+6.3*Math.sin(a),.47,14,63,trim,.42,6,-.8*Math.cos(a),-.8*Math.sin(a))
    }
    for(const z of [21,49,73,80])round(x,y,7,z,1.5,gold,7.5,12);
    round(x,y,7,75,5,glass,7,12);
    round(x,y,7.5,81,5,ivory,6,12);
    dome(x,y,86,6,teal)
   }
  }else if(place.key==='merdeka'){
   // Art Deco assembly hall, entrance canopy, flagpoles and curved corner gallery.
   facade(0,-1,50,49,0,12,12,2);
   block(0,-4,43,40,12,5,roof,25,27);
   block(0,19,29,11,0,16,trim);
   block(0,24.7,24,.5,2,10,glass);
   for(let x=-12;x<=12;x+=4)block(x,25,1.5,1.4,0,12.5,ivory);
   block(0,26,31,6,5,.8,ivory);
   block(0,25,23,1,13.7,.72,gold);
   facade(42,.5,36,52,0,11,9,2);
   facade(56,1,31,23,0,10,7,2);
   round(55,8,17,0,11,ivory,17,28);
   for(const z of [1.4,5.6])round(55,8,17.1,z,2.25,glass,17.1,28);
   for(const z of [4,8,11])round(55,8,17.35,z,.85,trim,17.35,28);
   for(const x of [-21,-17,17,21]){
    round(x,27,.15,0,13,trim,.15,6);
    block(x+1.65,27,3.3,.18,12,1,0xed4335);
    block(x+1.65,27,3.3,.18,11,1,trim)
   }
  }else if(place.key==='cathedral'){
   facade(0,0,46,16,0,13,11);
   block(0,0,48,17,13,10,slate,47,.15);
   facade(9,0,12,26,0,13,3);
   block(9,0,14,28,13,9,slate,.1,28);
   for(let i=0;i<9;i++)for(const side of [-1,1])block(i*4.1-17,side*8,1,3,0,11,stone,1,1.5);
   facade(-20,-5,10,10,0,27,3,3);
   facade(-22,-5,14,18,0,7,3);
   block(-22,-5,15,19,7,4,slate,12,5);
   block(-29.25,-5,.6,4,0,5,glass);
   for(const x of [-25,-15])for(const y of [-10,0]){
    block(x,y,1.6,1.6,0,29,trim);
    block(x,y,1.8,1.8,29,5,slate,.1,.1)
   }
   block(-20,-5,11,11,27,4,slate,7,7);
   round(-20,-5,4.8,31,17,slate,.1,8);
   block(-20,-5,.32,.32,47,4,gold);
   block(-20,-5,.32,2.5,49.5,.32,gold)
  }else if(place.key==='monju'){
   for(let k=0;k<5;k++)round(0,0,40-k*2.6,k*.55,.56,k===4?slate:stone,40-k*2.6,48);
   // Five curved, split bamboo fins with sloping tips.
   for(let k=-2;k<=2;k++){
    for(let j=0;j<6;j++){
     const pt=(i,r,z)=>[r*Math.sin(k*.63+(i-3)*.094),-r*Math.cos(k*.63+(i-3)*.094),z];
     const h=i=>12+12*(1-Math.abs(i-3)/3)-Math.abs(k)*1.4;
     join([pt(j,32,2),pt(j+1,32,2),pt(j+1,23,2),pt(j,23,2)],
          [pt(j,33,h(j)),pt(j+1,33,h(j+1)),pt(j+1,31,h(j+1)),pt(j,31,h(j))],trim)
    }
   }
   round(0,0,9,2.8,.3,stone,9,28)
  }else if(place.key==='flame'){
   for(let i=0;i<4;i++)round(0,0,18-i*2,i,.99,i===3?slate:stone,18-i*2,32);
   for(let k=0;k<3;k++){
    const x=Math.cos(k*tau/3),y=Math.sin(k*tau/3);
    round(5*x,5*y,3.4,4,27,ivory,1.6,5,-3.25*x,-3.25*y)
   }
   round(0,0,3,30,2,slate,5);
   for(let k=0;k<7;k++){
    const x=Math.cos(k*tau/7),y=Math.sin(k*tau/7);
    round(2*x,2*y,1.7,32,4,0xee7325,2,8,1.7*x,1.7*y);
    round(3.7*x,3.7*y,2,36,4+k%3*1.8,gold,.03,8,-x+1,-y)
   }
   round(0,0,3,32,14,0xffdc57,.04,9,1,0)
  }else if(place.key==='pasupati'){
   // Traffic runs at ground level on each side of the median.
   const height=53-17.71;
   round(-21,0,1.5,0,height,ivory,1.1,8);
   block(.5,0,169,2,0,.9,slate);
   for(const y of [-16,16])block(.5,y,169,1.6,0,1.1,stone);
   const stay=(x,z)=>join(rectangle(0,.8,1.5,1.6).map(([u,v])=>[x,u,v]),
                          rectangle(0,z,1.5,1.6).map(([u,v])=>[-21,u,v]),trim);
   for(let i=0;i<5;i++)stay(-54-7*i,height-19+3.8*i);
   for(let i=0;i<9;i++)stay(-3+10*i,height-17+1.65*i)
  }else if(place.key==='trans-studio'){
   // The indoor park, mall, glass pyramid and coaster.
   const park=[[-112,-171],[-97,-186],[70,-136],[70,-80],[-92,-80],[-112,-133]];
   join(atHeight(park,0),atHeight(park,35),ivory);
   block(-52,-48,80,116,0,34,stone);
   block(23,-30,100,108,0,19,ivory);
   block(16,44,114,68,0,19,stone);
   const mall=[[-13,77],[71,77],[71,120],[66,192],[-18,192],[-39,166]];
   join(atHeight(mall,0),atHeight(mall,19),ivory);
   block(25,46,70,150,19,9,slate);
   block(19,46,40,40,28,20,0x82bac8,.2,.2);
   round(-33,26,15,0,32,glass);
   round(-33,26,15.5,32,1,trim);
   round(-32,147,25,10,1.5,trim);
   block(-29,56,26,41,19,5,0x995d66,6,18);
   const track=0xb6d4e6;
   round(-57,102,1.6,11,39,track,1.6,8);
   block(-51,46,2,76,11,2,track);
   block(-75,55,2,58,11,2,track);
   block(-57,64,2,76,11,2,track);
   for(const side of [-1,1]){
    let prev;
    for(let i=0;i<=10;i++){
     const a=tau*i/20,c=Math.cos(a),s=side*Math.sin(a);
     const x=side>0?-63+12*c:-66+9*c,y=(side>0?84:26)+14*s,z=12+(side>0?15:6)*s*s;
     const row=rectangle(0,z,2.6,2.6).map(([u,v])=>[x+u*c,y+u*s,v]);
     if(prev)join(prev,row,track,false);
     if(i%2===0)round(x,y,1,0,z,slate,1,6);
     prev=row
    }
   }
  }else if(place.key==='gbla'){
   // A point on a rounded oval, a by b metres, at an angle in degrees from east towards south.
   const oval=(t,a,b,z,n=2.4)=>{
    const c=Math.cos(t*rad),s=Math.sin(t*rad),r=(Math.abs(c/a)**n+Math.abs(s/b)**n)**(-1/n);
    return [r*c,r*s,z]
   };
   // One section from the outer foot to the pitch: side roofs sweep to the ground, ends stay open above a podium.
   // The foot and front rows also cover the map's own 5 m stadium block, whose tile ID is shared with 5,300 houses.
   const white=0xe2e6e8,seat=0x4a6078,sand=0x9b927f,pitch=0x3d5a3c,track=0x715847;
   const bowl=[[98,128,27],[66,107,14],[64,105,10.8],[53,96,5.3],[53,96,.6],[45.5,87,.6,3],[34.8,53.2,.6,60]];
   const side=[[114.4,151,0,4.6],[114.4,151,5.3,4.6],[113.2,150,9,3.8],[110,148,16,3.4],[98,138,31,3.2],[82,126,38.5,3.5],[64,115,42,8],[64,115,40.5,8],...bowl];
   const end=[[113.5,152.2,0,2.8],[113.5,152.2,5.3,2.8],[104,136,5.3],[104,136,24],[110,143,26],[108,141,31.2],[80,115,38],[80,115,36.5],...bowl];
   const podium=[stone,stone,slate];
   const colors=[white,white,white,white,white,white,trim,slate,seat,trim,sand,stone,sand,track];
   const half=[13,27,34.6,41.5],arc=[41.5,50,56.8,68,79,90];
   const sections=[0,180].flatMap(o=>[
    ...[...half].reverse().map(t=>[o-t,side]),...[0,...half].map(t=>[o+t,side]),
    ...arc.map(t=>[o+t,end]),...arc.slice(0,-1).reverse().map(t=>[o+180-t,end])]);
   const rows=sections.map(([t,cut])=>cut.map(p=>oval(t,...p)));
   rows.forEach((a,i)=>{
    const j=(i+1)%rows.length,b=rows[j],open=sections[i][1]===end||sections[j][1]===end;
    colors.forEach((color,k)=>face(open&&podium[k]||color,a[k],b[k],b[k+1],a[k+1]))
   });
   const field=rows.map(row=>row.at(-1));
   join(field,field,pitch);
   // Leaning masts and screens around the southern end only.
   let prev;
   for(let i=0;i<17;i++){
    const t=43+i*94/16;
    const mast=[[110,149,0,1.2],[113,151,9,1.2],[113,151,21,1],[109,144.5,35,.4]].map(([a,b,z,r])=>{
     const [x,y]=oval(t,a-1.2,b-1.2,z);return atHeight(ring(x,y,r,3,t*rad),z)
    });
    for(let k=0;k<3;k++)join(mast[k],mast[k+1],white,false);
    if(prev)face(0x687a8e,prev[1][0],mast[1][0],mast[2][0],prev[2][0]);
    prev=mast
   }
  }
  return new Float32Array(out)
 }
 // All landmarks share a static buffer. Each local origin is transformed in
 // double precision before uploading, so small details stay stable when zoomed in.
 function layer(){
  return {id:'landmarks',type:'custom',renderingMode:'3d',
   onAdd(m,gl){
    this.map=m;
    if(!gl.createVertexArray){console.warn('3D landmarks require WebGL 2');return}
    const program=this.program=gl.createProgram();
    const vs=`#version 300 es
     layout(location=0) in vec3 point;
     layout(location=1) in vec3 color;
     uniform mat4 projection;
     out vec3 tint;
     void main(){ gl_Position=projection*vec4(point,1.); tint=color; }`;
    const fs=`#version 300 es
     precision mediump float;
     in vec3 tint;
     out vec4 pixel;
     void main(){pixel=vec4(tint,1.);}`;
    for(const [type,src] of [[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]]){
     const shader=gl.createShader(type);
     gl.shaderSource(shader,src);gl.compileShader(shader);
     if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
     gl.attachShader(program,shader);gl.deleteShader(shader)
    }
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
    this.matrix=gl.getUniformLocation(program,'projection');
    const shapes=places.map(mesh);
    const data=new Float32Array(shapes.reduce((n,a)=>n+a.length,0));
    let start=0;
    this.parts=places.map((p,i)=>{
     const origin=maplibregl.MercatorCoordinate.fromLngLat(p.at);
     const part={place:p,origin,scale:origin.meterInMercatorCoordinateUnits(),first:start/6,count:shapes[i].length/6};
     data.set(shapes[i],start);start+=shapes[i].length;
     return part
    });
    this.vao=gl.createVertexArray();this.buffer=gl.createBuffer();
    gl.bindVertexArray(this.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
    for(const i of [0,1]){
     gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,gl.FLOAT,false,24,i*12)
    }
    gl.bindVertexArray(null);
    this.transform=new Float32Array(16)
   },
   render(gl,args){
    if(!this.vao||this.map.getZoom()<13.5)return;
    const m=args.defaultProjectionData.mainMatrix,t=this.transform;
    let drawing=false;
    for(const {place,origin,scale,first,count} of this.parts){
     // A detailed model fully faded in replaces this one.
     if(place.covered?.())continue;
     for(let j=0;j<4;j++)t[12+j]=m[j]*origin.x+m[4+j]*origin.y+m[12+j];
     if(t[15]<=0||Math.abs(t[12])>t[15]*1.6||Math.abs(t[13])>t[15]*2)continue;
     if(!drawing){
      gl.useProgram(this.program);gl.bindVertexArray(this.vao);drawing=true
     }
     // Match the city's vertical exaggeration.
     for(let j=0;j<12;j++)t[j]=m[j]*scale*(j>=8?heightScale:1);
     gl.uniformMatrix4fv(this.matrix,false,t);
     gl.drawArrays(gl.TRIANGLES,first,count)
    }
    if(drawing)gl.bindVertexArray(null)
   },
   onRemove(m,gl){
    if(!this.vao)return;
    gl.deleteVertexArray(this.vao);gl.deleteBuffer(this.buffer);gl.deleteProgram(this.program)
   }
  }
 }
 // The cameras closest to a landmark, nearest first, in straight-line metres. Hidden and position-less cameras are left out.
 function nearest(place,cams,n=6){
  const [lng0,lat0]=place.at,k=Math.cos(lat0*rad);
  return cams.flatMap((c,i)=>{
   const lng=Number(c.lng),lat=Number(c.lat);
   return c.skip||!lng||!lat?[]:[{i,m:Math.hypot((lng-lng0)*k,lat-lat0)*111320}]
  }).sort((a,b)=>a.m-b.m).slice(0,n)
 }
 // Metres to the nearest 10 under 1 km, otherwise kilometres with one decimal in the language's own format.
 const distance=(m,lang)=>Math.round(m/10)*10<1000?Math.round(m/10)*10+' m'
  :(m/1000).toLocaleString(lang,{minimumFractionDigits:1,maximumFractionDigits:1})+' km';
 // `condition` is the map's reading of a camera: null when there is none, or it is older than the map shows.
 const rowState=(offline,condition)=>offline?'unavailable':!condition?'none':condition.held?'held':'current';
 return {places,mesh,layer,nearest,distance,rowState}
})();
if(typeof module!=='undefined')module.exports=Landmarks;

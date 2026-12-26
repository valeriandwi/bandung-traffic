// Detailed 3D landmarks. Only this small file is part of the first page: three.js and the models are
// fetched when a landmark with a `model` is in or near the view in 3D from zoom 16, and not before.
// Anything that goes wrong leaves the simple model from landmarks.js on screen.
const Landmark3D=(()=>{
 const MIN_ZOOM=16,KEEP=2,FADE=320,THREE='three.min.55002b58.js';
 // The one rule for showing a detailed model. `near` means the landmark is in or near the view.
 const wanted=s=>!!s.view3&&!s.flat&&s.zoom>=MIN_ZOOM&&!!s.near&&!s.weak&&!s.saveData&&!s.failed;
 const weak=()=>navigator.deviceMemory<=2;
 const saver=()=>!!navigator.connection?.saveData;
 const reduced=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
 // Of the wanted landmarks, only the `keep` nearest the view centre may load or show. `d` is the distance to the centre.
 const nearest=(items,keep=KEEP)=>items.slice().sort((a,b)=>a.d-b.d).slice(0,keep).map(x=>x.id);
 let lib;
 function library(){return lib||(lib=import('./'+THREE).catch(e=>{lib=null;throw e}))}

 function layer(places,is3d,three=library){
  const entries=places.filter(p=>p.model).map(place=>({place,state:'idle',mix:0,root:null,parts:[],used:0}));
  const origin=e=>e.origin||(e.origin=maplibregl.MercatorCoordinate.fromLngLat(e.place.at));
  let map,gl,renderer,scene,camera,failedLib=false,last=0;
  const T=new Float64Array(16);
  const read=e=>{
   const w=map.getCanvas().clientWidth,h=map.getCanvas().clientHeight,p=map.project(e.place.at);
   return {view3:is3d(),zoom:map.getZoom(),near:p.x>-w/2&&p.x<w*1.5&&p.y>-h/2&&p.y<h*1.5,
    weak:weak(),saveData:saver(),failed:failedLib||e.state==='failed',d:Math.hypot(p.x-w/2,p.y-h/2)}
  };
  // The landmarks allowed to show now, nearest first.
  const active=()=>{
   const c=[];
   for(const e of entries){const r=read(e);if(wanted(r))c.push({id:e,d:r.d})}
   return nearest(c)
  };
  const covered=e=>e.state==='ready'&&e.mix>=1&&active().includes(e);
  const held=()=>entries.filter(e=>e.root||e.state==='loading').length;
  function free(e){
   if(!e.root)return;
   for(const {mesh} of e.parts){scene.remove(mesh);mesh.geometry.dispose();mesh.material.map?.dispose();mesh.material.dispose()}
   e.root=null;e.parts=[];e.state='idle';e.mix=0;e.place.covered=null
  }
  async function load(e){
   e.state='loading';
   try{
    let t;
    try{t=await three()}catch(err){failedLib=true;throw err}
    if(!renderer){
     // Share the map's context. The viewport is set on every draw, so the canvas is never resized from here.
     renderer=new t.WebGLRenderer({canvas:map.getCanvas(),context:gl});
     renderer.autoClear=false;renderer.setPixelRatio(1);
     scene=new t.Scene();scene.matrixWorldAutoUpdate=false;
     camera=new t.Camera();camera.matrixWorldAutoUpdate=false
    }
    const loader=new t.GLTFLoader().setMeshoptDecoder(t.MeshoptDecoder);
    const gltf=await loader.loadAsync(e.place.model);
    gltf.scene.updateMatrixWorld(true);
    const aniso=Math.min(4,renderer.capabilities.getMaxAnisotropy());
    const meshes=[];
    gltf.scene.traverse(o=>{if(o.isMesh)meshes.push(o)});
    for(const o of meshes){
     const shadow=o.material.name==='shadow',map=o.material.map;
     map.anisotropy=aniso;
     // The light is baked in, so both parts draw unlit. The shadow is the same atlas with alpha.
     // Map space is mirrored against glTF's, and three flips the front face by the sign of the matrix: faces end up back-to-front.
     const material=new t.MeshBasicMaterial({map,transparent:shadow,depthWrite:!shadow,side:shadow?2:1});
     o.material.dispose();o.material=material;o.userData.shadow=shadow;
     o.frustumCulled=false;o.renderOrder=shadow?1:0;o.matrixAutoUpdate=false;
     e.parts.push({mesh:o,local:o.matrixWorld.clone()});scene.add(o)
    }
    e.root=gltf.scene;e.state='ready';e.used=performance.now();
    e.place.covered=()=>covered(e);
    // The view moved on while this was loading: do not keep it.
    if(!active().includes(e))free(e);
    map.triggerRepaint()
   }catch(err){
    console.warn('Detailed landmark not shown:',err);
    e.state='failed';e.place.covered=null;map.triggerRepaint()
   }
   check()
  }
  function check(){
   const act=active();
   // Make room for the allowed ones by freeing the oldest that are not allowed. An allowed one is never freed.
   const room=held()+act.filter(x=>x.state==='idle').length-KEEP;
   const idle=entries.filter(x=>x.root&&!act.includes(x)).sort((a,b)=>a.used-b.used);
   for(const old of idle.slice(0,Math.max(0,room)))free(old);
   for(const e of act)if(e.state==='idle'&&held()<KEEP)load(e)
  }
  function draw(e,m,t){
   const o=origin(e),s=o.meterInMercatorCoordinateUnits(),a=e.place.angle*Math.PI/180,c=Math.cos(a)*s,n=Math.sin(a)*s,h=s*(e.place.modelHeight||1);
   // Model axes (glTF): x east, y up, z south. Map axes: east, south, up, scaled to metres, turned by the landmark's heading.
   for(let j=0;j<4;j++){
    T[j]=m[j]*c+m[4+j]*n;
    T[4+j]=m[8+j]*h;
    T[8+j]=-m[j]*n+m[4+j]*c;
    T[12+j]=m[j]*o.x+m[4+j]*o.y+m[12+j]
   }
   if(T[15]<=0)return false;
   for(const {mesh,local} of e.parts){
    mesh.matrixWorld.fromArray(T).multiply(local)
   }
   return true
  }
  return {id:'landmark-detail',type:'custom',renderingMode:'3d',
   onAdd(m,g){map=m;gl=g;map.on('move',check);check()},
   render(g,args){
    if(!renderer)return;
    const now=performance.now(),dt=Math.min(100,now-last);last=now;
    let animating=false,drew=false;
    const act=active();
    for(const e of entries){
     if(e.state!=='ready')continue;
     const target=act.includes(e)?1:0;
     if(e.mix!==target){
      e.mix=reduced()?target:target?Math.min(1,e.mix+dt/FADE):Math.max(0,e.mix-dt/FADE);
      animating=e.mix!==target
     }
     if(e.mix<=0)continue;
     if(!drew){renderer.resetState();renderer.setViewport(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight);drew=true}
     if(!draw(e,args.defaultProjectionData.mainMatrix))continue;
     e.used=now;
     // One scene holds every loaded model but only this one has a current matrix.
     for(const x of entries)for(const {mesh} of x.parts)mesh.visible=x===e;
     for(const {mesh} of e.parts){mesh.material.opacity=e.mix;mesh.material.transparent=mesh.userData.shadow||e.mix<1}
     renderer.render(scene,camera)
    }
    if(drew)renderer.resetState();
    if(animating)map.triggerRepaint()
   },
   onRemove(){map.off('move',check);for(const e of entries)free(e);renderer?.dispose();renderer=null}
  }
 }
 return {layer,wanted,nearest,MIN_ZOOM,KEEP}
})();
if(typeof module!=='undefined')module.exports=Landmark3D;

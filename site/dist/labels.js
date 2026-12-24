// Collision-aware placement for the camera labels, and the congestion filter's rules. No DOM, so test_labels.py can run it in Node.
const Labels=(()=>{
 const PAD=6,SAME_DOT=8;
 const LEVEL={stopped:5,heavy:4,slow:3,moving:2};
 // A measured flow without a congestion level comes after the known levels, no flow or no rate last.
 const priority=(level,rate)=>LEVEL[level]||(rate>0?1:0);
 const hits=(a,b,pad)=>a.l-pad<b.r&&a.r+pad>b.l&&a.t-pad<b.b&&a.b+pad>b.t;
 function spots({x,y,w,h,gap=12,from}){
  const around=[[x-w/2,y-h-gap],[x+gap,y-h/2],[x-w/2,y+gap],[x-w-gap,y-h/2]];
  if(!from)return around;
  // The pointer is on this label: grow its card over the old box, so it stays under the pointer.
  const l=x+from.l,t=y+from.t,r=l+from.w-w,b=t+from.h-h;
  return [[l,b],[l,t],[r,b],[r,t],...around]
 }
 // items: {i,x,y,w,h,focus,priority,observed}. Returns those that fit, with their left and top (l,t).
 // Cameras whose dots coincide read as one dot, so only the first of them gets a label.
 function place(items,panels,width,height){
  const placed=[];
  const order=[...items].sort((a,b)=>(b.focus||0)-(a.focus||0)||b.priority-a.priority||b.observed-a.observed);
  for(const it of order){
   if(placed.some(p=>Math.hypot(p.x-it.x,p.y-it.y)<SAME_DOT))continue;
   for(const [left,top] of spots(it)){
    const l=Math.round(left),t=Math.round(top),box={l,t,r:l+it.w,b:t+it.h};
    if(l<2||t<2||box.r>width-2||box.b>height-2)continue;
    if(panels.some(p=>!(p.model&&it.focus===2)&&hits(box,p,PAD))||placed.some(p=>hits(box,p,PAD)))continue;
    placed.push({...it,...box});break
   }
  }
  return placed
 }
 // The congestion filter is a list of levels. An empty list shows everything.
 const passes=(active,level)=>!active.length||active.includes(level);
 const toggle=(active,level)=>active.includes(level)?active.filter(l=>l!==level):[...active,level];
 return {place,priority,passes,toggle}
})();
if(typeof module!=='undefined')module.exports=Labels;

'use strict';
// Daily traffic: the service's estimate of vehicle crossings per day and roads ranked by congestion.
(()=>{
const box=document.querySelector('#daily'),pick=box.querySelector('#dailyDay');
const COLOR={moving:'#37de89',slow:'#ffb32c',heavy:'#ff4d48',stopped:'#bb1744'};
const NAME={moving:'Moving',slow:'Slow',heavy:'Heavy',stopped:'Stopped'};
const TYPES={twoWheelers:'Two-wheelers',cars:'Cars',trucks:'Trucks',buses:'Buses'};
const fmt=n=>n==null?'—':n.toLocaleString('en-US');
let report=null,order='worst';
const hours=list=>{
 if(!list.length)return 'no hours';
 const spans=[];let start=list[0],prev=list[0];
 for(const h of list.slice(1).concat(99)){if(h!==prev+1){spans.push(start===prev?`${String(start).padStart(2,'0')}:00`:`${String(start).padStart(2,'0')}:00–${String(prev+1).padStart(2,'0')}:00`);start=h}prev=h}
 return spans.join(', ');
};
function show(){
 const empty=!report||(!report.cameras&&!report.roads.length);
 box.querySelector('#dailyEmpty').hidden=!empty;box.querySelector('#dailyBody').hidden=empty;
 if(empty){box.querySelector('#dailyEmpty').textContent=report?`No counted traffic saved for ${report.day} yet.`:'Connect Python to see daily estimates from the saved history.';return}
 box.querySelector('#dailyVehicles').textContent=fmt(report.vehicles);
 box.querySelector('#dailyScope').textContent=`${report.cameras} cameras · covers ${report.hours.length} of 24 hours (${hours(report.hours)} WIB) · ${fmt(report.congestionReadings)} congestion readings`;
 box.querySelector('#dailyTypes').innerHTML=Object.entries(report.byType).map(([k,v])=>`<span>${TYPES[k]}<b>${fmt(v)}</b></span>`).join('');
 const rated=report.roads.filter(r=>r.score!=null),rest=report.roads.filter(r=>r.score==null);
 const roads=order==='worst'?report.roads:[...rated].reverse().concat(rest);
 const list=box.querySelector('#dailyRoads');list.replaceChildren();
 for(const r of roads){
  const li=document.createElement('li');
  const bar=r.share?`<span class="bar">${Object.keys(COLOR).map(l=>`<i style="width:${r.share[l]}%;background:${COLOR[l]}"></i>`).join('')}</span>`:'';
  li.innerHTML=`<span class="rank">${r.rank}</span><span class="name"></span><span class="volume">${r.vehicles==null?'—':fmt(r.vehicles)+'/day'}</span><span class="detail">${r.level?`<span class="level" style="--road:${COLOR[r.level]}">${NAME[r.level]}</span>${bar}<span>${r.readings} reading${r.readings===1?'':'s'}</span>`:'<span>No congestion reading</span>'}<span>${r.cameras.length} camera${r.cameras.length>1?'s':''}</span></span>`;
  li.querySelector('.name').textContent=r.road;
  list.append(li);
 }
}
async function load(day){
 try{
  const r=await call('/daily'+(day?`?day=${encodeURIComponent(day)}`:''));
  report=await r.json();
  pick.replaceChildren(...(report.days.length?report.days:[report.day]).map(d=>new Option(new Date(d+'T00:00:00+07:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Jakarta'}),d)));
  pick.value=report.day;
 }catch{report=null;pick.replaceChildren()}
 show();
}
document.querySelector('#dailyOpen').onclick=()=>{box.showModal();load(pick.value||'')};
box.querySelector('#dailyClose').onclick=()=>box.close();
pick.onchange=()=>load(pick.value);
box.querySelectorAll('[data-order]').forEach(b=>b.onclick=()=>{order=b.dataset.order;box.querySelectorAll('[data-order]').forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',x===b)});show()});
})();

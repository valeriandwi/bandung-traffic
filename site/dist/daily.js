'use strict';
// Daily traffic: the service's estimate of vehicle crossings per day and roads ranked by congestion.
(()=>{
const box=document.querySelector('#daily'),pick=box.querySelector('#dailyDay'),csv=box.querySelector('#dailyCsv');
const COLOR={moving:'#37de89',slow:'#ffb32c',heavy:'#ff4d48',stopped:'#bb1744'};
const NAME={moving:tr('road.moving'),slow:tr('road.slow'),heavy:tr('road.heavy'),stopped:tr('road.stopped')};
const TYPES={twoWheelers:tr('type.twoWheelers'),cars:tr('type.cars'),trucks:tr('type.trucks'),buses:tr('type.buses')};
const locale=lang==='id'?'id-ID':'en-GB',fmt=n=>n==null?'—':n.toLocaleString(lang==='id'?'id-ID':'en-US');
let report=null,order='worst',selection=0,calendarDay='',refreshAfter=0;
const saved=new Map(),pending=new Map();
const dateLabel=new Intl.DateTimeFormat(locale,{weekday:'short',day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Jakarta'});
const wibDay=()=>new Date(Date.now()+7*3600000).toISOString().slice(0,10);
const hours=list=>{
 if(!list.length)return tr('hours.none');
 const spans=[];let start=list[0],prev=list[0];
 for(const h of list.slice(1).concat(99)){if(h!==prev+1){spans.push(start===prev?`${String(start).padStart(2,'0')}:00`:`${String(start).padStart(2,'0')}:00–${String(prev+1).padStart(2,'0')}:00`);start=h}prev=h}
 return spans.join(', ');
};
const link=()=>csv.href='/export.csv?day='+encodeURIComponent(pick.value);
function show(){
 const empty=!report||(!report.cameras&&!report.sampledCameras&&!report.roads.length);
 csv.hidden=empty;box.querySelector('#dailyEmpty').hidden=!empty;box.querySelector('#dailyBody').hidden=empty;
 if(empty){box.querySelector('#dailyEmpty').textContent=report?tr('daily.none',{day:dateLabel.format(new Date(report.day+'T00:00:00+07:00'))}):tr('daily.err');return}
 link();
 const partial=report.hours.length<24||report.day===report.today;
 box.querySelector('#dailyVehicles').textContent=report.cameras?fmt(report.vehicles):'—';
 box.querySelector('.dailyTotal span').textContent=tr(partial?'daily.partial':'daily.est');
 const observed=box.querySelector('#dailyObserved');
 observed.hidden=!Number.isFinite(report.observed);
 if(!observed.hidden){
  box.querySelector('#dailyCount').textContent=tr('daily.count',{n:fmt(report.observed)});
  box.querySelector('#dailySample').textContent=tr('daily.sample',{minutes:fmt(Math.round(report.sampledSeconds/6)/10),
    cameras:report.sampledCameras,total:report.eligibleCameras});
 }
 box.querySelector('#dailyScope').textContent=tr('daily.scope',{cams:report.cameras,h:report.hours.length,hours:hours(report.hours),n:fmt(report.congestionReadings)});
 if(report.eligibleCameras&&report.hours.length){
  box.querySelector('#dailyScope').textContent+=' · '+tr('daily.coverage',{
   actual:fmt(report.measuredCameraHours),possible:fmt(report.eligibleCameras*report.hours.length)});
 }
 box.querySelector('#dailyTypes').hidden=!report.cameras;
 box.querySelector('#dailyTypes').innerHTML=Object.entries(report.byType).map(([k,v])=>`<span>${TYPES[k]}<b>${fmt(v)}</b></span>`).join('');
 const rated=report.roads.filter(r=>r.rank!=null),rest=report.roads.filter(r=>r.rank==null);
 const roads=order==='worst'?report.roads:[...rated].reverse().concat(rest);
 const list=document.createDocumentFragment();
 for(const r of roads){
  const li=document.createElement('li');
  const bar=r.share?`<span class="bar">${Object.keys(COLOR).map(l=>`<i style="width:${r.share[l]}%;background:${COLOR[l]}"></i>`).join('')}</span>`:'';
  li.innerHTML=`<span class="rank">${r.rank??'—'}</span><span class="name"></span><span class="volume">${r.vehicles==null?'—':tr(partial?'daily.partialRate':'per.day',{n:fmt(r.vehicles)})}</span><span class="detail">${r.level?`<span class="level" style="--road:${COLOR[r.level]}">${NAME[r.level]}</span>${bar}<span>${tr(r.readings===1?'readings.1':'readings.n',{n:r.readings})}${r.rank==null?tr('too.few'):''}</span>`:'<span>'+tr('no.reading')+'</span>'}<span>${tr(r.cameras.length>1?'cameras.n':'cameras.1',{n:r.cameras.length})}</span></span>`;
  li.querySelector('.name').textContent=r.road;
  list.append(li);
 }
 box.querySelector('#dailyRoads').replaceChildren(list);
}
function request(day,withDays){
 const path='/daily'+(day?'?day='+encodeURIComponent(day)+(withDays?'':'&days=0'):'');
 if(!pending.has(path)){
  const result=call(path).then(r=>r.json()).then(data=>{
   // Today's totals keep changing. Only reuse completed days, within this tab.
   if(data.day<(data.today||wibDay())){
    saved.set(data.day,data);
    if(saved.size>12)saved.delete(saved.keys().next().value);
   }
   return data;
  }).finally(()=>pending.delete(path));
  pending.set(path,result);
 }
 return pending.get(path);
}
async function load(day,opening=false){
 const id=++selection,today=wibDay();
 const withDays=!pick.options.length||calendarDay!==today||(opening&&Date.now()>=refreshAfter);
 if(withDays&&day===calendarDay&&today!==calendarDay)day='';
 const cached=!withDays&&saved.get(day);
 if(cached){box.removeAttribute('aria-busy');report=cached;show();return}
 box.setAttribute('aria-busy','true');
 report=null;
 csv.hidden=true;
 box.querySelector('#dailyBody').hidden=true;
 box.querySelector('#dailyEmpty').hidden=false;
 box.querySelector('#dailyEmpty').textContent=tr('daily.loading');
 try{
  const data=await request(day,withDays);
  if(id!==selection)return;
  if(withDays){
   const days=data.days.length?data.days:[data.day];
   pick.replaceChildren(...days.map(d=>new Option(dateLabel.format(new Date(d+'T00:00:00+07:00')),d)));
   calendarDay=today;
   // If today's first sample has not arrived yet, check again on a later open.
   refreshAfter=days[0]===today&&data.days.length?Infinity:Date.now()+60000;
  }
  pick.value=data.day;
  report=data;
 }catch{
  if(id!==selection)return;
  report=null;
 }finally{
  if(id===selection)box.removeAttribute('aria-busy');
 }
 show();
}
document.querySelector('#dailyOpen').onclick=()=>{box.showModal();load(pick.value,true)};
box.querySelector('#dailyClose').onclick=()=>box.close();
pick.onchange=()=>{link();load(pick.value)};
box.querySelectorAll('[data-order]').forEach(b=>b.onclick=()=>{order=b.dataset.order;box.querySelectorAll('[data-order]').forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',x===b)});if(report)show()});
})();

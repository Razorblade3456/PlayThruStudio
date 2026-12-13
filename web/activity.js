'use strict';
const monitor=$('activityMonitor'), monitorLog=$('activityLog'), monitorHighlights=$('activityHighlights');
let monitorJob=null,monitorCursor=0,monitorPolling=false,monitorFinished=false,monitorTimer=null,resourceTimer=null,monitorCleaner=false;
const monitorClock=new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit',second:'2-digit'});
const activitySize=value=>value==null?'—':(value/1073741824).toFixed(1)+' GiB';

function followActivity(id,kind){
  monitorJob=id;
  monitorCleaner=kind==='cleaner';
  monitorCursor=0;
  monitorFinished=false;
  for(const key of ['activityLog','activityHighlights','activityImages','activityPrompt','activityResponse'])$(key).replaceChildren();
  $('activitySummary').textContent=$('activityTask').textContent='Starting';
  $('activityShots').hidden=true;
  $('activitySearch').hidden=true;
  $('activityExport').hidden=true;
  $('activityRegions').hidden=true;
  $('activityCache').textContent='0';
  $('activityTool').textContent='Python';
  $('activityTiming').textContent='—';
  if(monitor.open)pollActivity();
}
function activityJobStatus(state){
  if(!monitor.open)$('activitySummary').textContent=state.message+(state.state==='running'?' · '+state.progress+'%':'');
}
function addActivityRow(parent,event,text=event.message){
  const line=document.createElement('li'),stamp=document.createElement('time'),message=document.createElement('span');
  stamp.textContent=monitorClock.format(new Date(event.time*1000));
  message.textContent=event.tool+' · '+text;
  line.dataset.kind=event.kind;
  line.append(stamp,message);
  parent.append(line);
  while(parent.childElementCount>100)parent.firstElementChild.remove();
}
function updateActivity(data){
  $('activitySummary').textContent=data.task+(data.status==='running'?' · '+data.progress+'%':'');
  $('activityTool').textContent=data.tool;
  $('activityTask').textContent=data.task+' · '+data.progress+'%';
  $('activityCache').textContent=String(data.cache_hits);
  const regions=data.regions;
  $('activityRegions').hidden=!regions;
  if(regions)paintRegions($('activityRegions'),regions.regions,regions.duration);
  const s=data.search;
  $('activitySearch').hidden=!s;
  if(s){
    $('activitySearchTotals').textContent=`${s.requested} requested · ${s.discovered} discovered · ${s.analyzed} analyzed · ${s.rejected} rejected · ${s.accepted} accepted${s.failed?' · '+s.failed+' incomplete':''} · ${s.additional} reviewed in additional search${s.remaining?' · '+s.remaining+' remaining':''}`;
    $('activitySearchReasons').textContent=Object.entries(s.reasons).map(([reason,count])=>`${count} × ${reason}`).join(' · ');
  }
  const remaining=data.status!=='running'?'':data.remaining==null?' · estimating remaining time':' · about '+fmt(data.remaining)+' remaining';
  $('activityTiming').textContent=fmt(data.elapsed)+' elapsed'+remaining;
  const cleanerExport=data.cleaner_export;
  $('activityExport').hidden=!cleanerExport;
  if(cleanerExport)$('activityExport').textContent=cleanerExport.method+' · '+cleanerExport.path;
  const logBottom=monitorLog.scrollHeight-monitorLog.clientHeight-monitorLog.scrollTop<28;
  for(const e of data.events){
    if(e.kind==='highlight')addActivityRow(monitorHighlights,e);
    if(e.kind==='prompt'){
      $('activityPrompt').textContent=e.message;
      $('activityResponse').textContent='';
      addActivityRow(monitorLog,e,'Sent prompt to '+e.model);
    }else if(e.kind==='response'){
      const output=$('activityResponse');
      output.textContent=(output.textContent+e.message).slice(-8192);
      output.scrollTop=output.scrollHeight;
    }else addActivityRow(monitorLog,e);
  }
  if(logBottom)monitorLog.scrollTop=monitorLog.scrollHeight;
  const gallery=$('activityImages');
  for(const item of data.images){
    $('activityShots').hidden=false;
    const img=document.createElement('img');
    img.alt='Frame examined by the active tool';
    img.title=monitorClock.format(new Date(item.time*1000));
    img.src='data:image/'+(item.image.startsWith('iVBOR')?'png':'jpeg')+';base64,'+item.image;
    const examined=item.cleaner_frame;
    if(examined){
      const button=document.createElement('button');
      button.className='secondary';
      button.title='Inspect examined frame at '+fmt(examined.time,true);
      button.setAttribute('aria-label',button.title);
      button.onclick=()=>window.inspectCleanerFrame?.(examined,img.src);
      button.append(img);gallery.append(button);
    }else gallery.append(img);
    while(gallery.childElementCount>3)gallery.firstElementChild.remove();
  }
}
async function pollActivity(){
  if(!monitor.open||!monitorJob||monitorPolling||monitorFinished)return;
  monitorPolling=true;
  const id=monitorJob;
  try{
    const data=await api('activity/'+id+'?after='+monitorCursor);
    if(monitorJob!==id)return;
    monitorCursor=data.cursor;
    updateActivity(data);
    monitorFinished=data.status!=='running';
  }catch(e){
    if(monitorJob===id)$('activitySummary').textContent=monitorCleaner?'Cleaner activity connection interrupted. Reconnecting…':e.message;
  }finally{monitorPolling=false;}
}
async function pollActivityResources(){
  if(!monitor.open)return;
  try{
    const data=await api('activity-resources');
    const usage=[
      data.total!=null?'RAM '+activitySize(data.total-data.available)+' / '+activitySize(data.total):'RAM —',
      data.cpu==null?'CPU —':'CPU '+data.cpu+'%',
      data.gpu_busy==null?'GPU engine —':'GPU engine '+data.gpu_busy+'%',
      data.gpu_used==null?'VRAM —':'VRAM '+activitySize(data.gpu_used),
    ];
    $('activityResources').textContent=usage.join(' · ');
    $('activityModel').textContent=data.loaded?.map(m=>m.name+(m.vram!=null?' · '+(m.vram>0?activitySize(m.vram)+' model VRAM':'CPU'):'')).join(', ')||(data.ollama?'No model loaded':'Ollama unavailable');
  }catch(e){$('activityResources').textContent='Resource readings unavailable';}
}
monitor.addEventListener('toggle',()=>{
  clearInterval(monitorTimer);clearInterval(resourceTimer);
  if(!monitor.open)return;
  pollActivity();pollActivityResources();
  monitorTimer=setInterval(pollActivity,500);
  resourceTimer=setInterval(pollActivityResources,2000);
});


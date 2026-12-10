'use strict';
(()=>{
 const panel=document.createElement('details');panel.className='feature-panel';panel.hidden=true;
 panel.innerHTML='<summary data-icon="⊘">Unwanted footage</summary><label class="subtitle-toggle"><input type="checkbox" id="excludeNegative"> Exclude confirmed regions on the next scan</label><div id="negativeResults"></div>';
 $('timeline').after(panel);
 const markers=document.createElement('div');markers.id='negativeMarkers';$('timeline').append(markers);
 let regions=[],cuts=[];
 window.editCuts=()=>structuredClone(cuts);
 window.restoreCuts=value=>{cuts=Array.isArray(value)?value:[];draw();};
 window.excludedRegions=()=>$('excludeNegative').checked?regions.filter(r=>r.confirmed).map(r=>[r.start,r.end]):[];
 window.showNegativeRegions=found=>{
  regions=found.map(e=>regions.find(r=>r.label===e.label&&r.detected===e.t)||
    {label:e.label,detected:e.t,start:e.t,end:e.end,score:e.score,confirmed:false});
  draw();
 };
 document.addEventListener('recordingchange',()=>{regions=[];cuts=[];draw();});
 function draw(){
  markers.replaceChildren();$('negativeResults').replaceChildren();
  panel.hidden=!regions.length;
  if(!source)return;
  for(const region of regions){
   const marker=document.createElement('i');
   marker.className=region.score<.72&&!region.confirmed?'uncertain':'negative';
   marker.style.left=100*region.start/source.duration+'%';
   marker.style.width=100*(region.end-region.start)/source.duration+'%';
   marker.title=region.label+' · '+fmt(region.start,true)+' → '+fmt(region.end,true);
   markers.append(marker);
   const row=document.createElement('div');row.className='cinema-tools negative-row';
   const go=document.createElement('button');go.textContent=region.label;
   go.onclick=()=>{scope(false);nativePlayback(region.start,false);editVideo.pause();};
   const duration=document.createElement('span');duration.textContent=fmt(region.end-region.start,true);
   row.append(go);
   for(const edge of ['start','end']){
    const label=document.createElement('label'),input=document.createElement('input');
    label.textContent=edge==='start'?'Start (s)':'End (s)';
    input.type='number';input.step='.001';input.min='0';input.max=source.duration;input.value=region[edge];
    input.onchange=()=>{
     const value=input.valueAsNumber;
     if(Number.isFinite(value)&&value>=0&&value<=source.duration&&(edge==='start'?value<region.end:value>region.start))region[edge]=value;
     draw();
    };
    label.append(input);row.append(label);
   }
   const confirm=document.createElement('label'),check=document.createElement('input');confirm.className='subtitle-toggle';check.type='checkbox';check.checked=region.confirmed;
   check.onchange=()=>{region.confirmed=check.checked;draw();};confirm.append(check,'Confirmed');
   const remove=document.createElement('button'),index=cuts.findIndex(c=>c[0]===region.start&&c[1]===region.end);
   remove.textContent=index>=0?'Restore footage':'Remove from edit';
   remove.onclick=()=>{
    checkpoint();
    if(index>=0)cuts.splice(index,1);
    else if(cuts.length<40){cuts.push([region.start,region.end]);region.confirmed=true;}
    checkpoint();draw();
   };
   row.append(duration,confirm,remove);$('negativeResults').append(row);
  }
 }
 function skipRemoved(){
  if(!highlight||original||editVideo.paused||!cuts.length)return;
  const t=absoluteClock(),cut=cuts.find(([a,b])=>a<=t&&t<b);
  if(!cut)return;
  if(cut[1]>=settings().end)editVideo.pause();
  seekAbsolute(cut[1]);
 }
 for(const event of ['play','timeupdate'])editVideo.addEventListener(event,skipRemoved);
})();

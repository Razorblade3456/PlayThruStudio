'use strict';
(()=>{
 const markers=document.createElement('div');markers.id='negativeMarkers';$('timeline').append(markers);
 let regions=[],cuts=[],history=[],reviewEnd=null,profile='',diagnostics=[],elapsed=null;
 const referenceImages=new Map();
 window.editCuts=()=>structuredClone(cuts);
 window.restoreCuts=value=>{cuts=Array.isArray(value)?value:[];draw();};
 window.excludedRegions=()=>$('excludeNegative').checked?regions.filter(r=>r.confirmed).map(r=>[r.start,r.end]):[];
 window.cleanerProfiles=state=>{
  referenceImages.clear();
  const select=$('cleanerProfile'),previous=select.value;
  const games=state.games.filter(g=>g.refs.some(r=>r.kind==='negative'));
  select.replaceChildren(...games.map(g=>new Option(g.name,g.id)));
  if(games.some(g=>g.id===previous))select.value=previous;
  else if(games.some(g=>g.id===state.active))select.value=state.active;
  window.cleanerControls();
 };
 window.cleanerControls=()=>{
  const blocked=busy||!source;
  $('cleanerScan').disabled=blocked||!$('cleanerProfile').value;
  $('cleanerForce').disabled=$('cleanerScan').disabled;
  $('cleanerProfile').disabled=$('cleanerPreset').disabled=$('cleanerSensitivity').disabled=busy;
  for(const id of ['negativeAdd','negativeCopy','negativeUndo','negativeAll','cleanerExport'])$(id).disabled=blocked;
  $('negativeAdd').disabled||=!valid();$('negativeCopy').disabled||=!regions.length;
  $('negativeUndo').disabled||=!history.length;$('negativeAll').disabled||=!regions.length;
  $('cleanerExport').disabled||=!cuts.length;$('negativeResults').inert=blocked;
 };
 function remember(){
  history.push({regions:regions.map(r=>({...r})),cuts:structuredClone(cuts),profile});
  if(history.length>20)history.shift();
 }
 function review(start,end=null){
  reviewEnd=end;scope(false);nativePlayback(start,!!end);
 }
 function applyCuts(next){checkpoint();cuts=next;checkpoint();draw();}
 function scan(reuse){
  reviewEnd=null;
  const game=$('cleanerProfile').value;
  job('cleaner',{source:source.id,profile:game,reuse,preset:$('cleanerPreset').value,sensitivity:Number($('cleanerSensitivity').value)},r=>{
   remember();
   const prior=profile===game?regions:[];
   regions=r.negative_regions.map(e=>{
    const previous=prior.find(p=>p.label===e.label&&p.detected===e.t);
    return {...(previous||{label:e.label,detected:e.t,start:e.t,end:e.end,confirmed:false}),
            reference:e.reference,score:e.score,image:e.image};
   });
   profile=game;diagnostics=r.diagnostics||[];elapsed=r.elapsed;draw();
   notice(r.cached?'Loaded cached unwanted footage.':regions.length+' unwanted sections detected.');
  });
 }
 $('cleanerScan').onclick=()=>scan($('cleanerReuse').checked);
 $('cleanerForce').onclick=()=>scan(false);
 $('negativeAdd').onclick=()=>{remember();const s=settings();regions.push({label:'Manual section',start:s.start,end:s.end,confirmed:true});draw();};
 $('negativeUndo').onclick=()=>{const last=history.pop();if(!last)return;regions=last.regions;profile=last.profile;applyCuts(last.cuts);};
 $('negativeCopy').onclick=async()=>{
  const text=regions.map(r=>fmt(r.start,true)+' → '+fmt(r.end,true)+'  '+r.label).join('\n');
  try{await navigator.clipboard.writeText(text);notice('Timestamps copied.');}
  catch{const box=document.createElement('textarea');box.value=text;$('cleanerStatus').after(box);box.select();}
 };
 $('negativeAll').onclick=()=>{
  if(regions.length>40){notice('Select up to 40 sections for one export.',true);return;}
  remember();for(const r of regions)r.confirmed=true;
  applyCuts(regions.map(r=>[r.start,r.end]));
 };
 $('cleanerExport').onclick=()=>job('cleaner-export',{source:source.id,audio:$('audio').value,cuts:window.editCuts()},displayExport);
 document.addEventListener('recordingchange',()=>{regions=[];cuts=[];history=[];reviewEnd=null;profile='';diagnostics=[];elapsed=null;draw();});
 function selected(r){return cuts.findIndex(c=>c[0]===r.start&&c[1]===r.end);}
 function setEdge(r,edge,value,commit=true){
  if(!Number.isFinite(value)||value<0||value>source.duration||(edge==='start'?value>=r.end:value<=r.start))return;
  const index=selected(r);
  if(commit)remember();
  r[edge]=value;
  if(index>=0)cuts[index]=[r.start,r.end];
  if(commit){checkpoint();draw();}
 }
 function draw(){
  markers.replaceChildren();$('negativeResults').replaceChildren();
  if(!source){$('cleanerStatus').textContent='Import a recording to get started.';window.cleanerControls();return;}
  let covered=0,end=0;
  for(const [a,b] of [...cuts].sort((x,y)=>x[0]-y[0])){covered+=Math.max(0,b-Math.max(a,end));end=Math.max(end,b);}
  $('cleanerStatus').textContent='Original '+fmt(source.duration,true)+' · Cleaned '+fmt(source.duration-covered,true)+' · '+cuts.length+' selected';
  const union=[...regions].sort((a,b)=>a.start-b.start);
  let total=0,priorEnd=0;
  for(const r of union){total+=Math.max(0,r.end-Math.max(priorEnd,r.start));priorEnd=Math.max(priorEnd,r.end);}
  if(elapsed!=null)$('cleanerStatus').textContent+=' · Detected '+fmt(total,true)+' · '+elapsed.toFixed(2)+'s elapsed';
  if(!regions.length&&elapsed!=null){
   const message=document.createElement('p');message.className='hint';
   message.textContent=diagnostics.length?'Highest scores: '+diagnostics.map(d=>d.label+' '+Math.round(d.score*100)+'% at '+fmt(d.time,true)+' (threshold '+Math.round(d.threshold*100)+'%)').join(' · '):'No reference fit the scan region at this resolution. Check the crop and scan region.';
   $('negativeResults').append(message);
  }
  for(const region of regions){
   const marker=document.createElement('i');marker.className='negative';
   marker.style.left=100*region.start/source.duration+'%';marker.style.width=100*(region.end-region.start)/source.duration+'%';
   marker.title=region.label+' · '+fmt(region.start,true)+' → '+fmt(region.end,true);markers.append(marker);
   const row=document.createElement('div');row.className='cinema-tools negative-row';
   if(region.image){const image=new Image();image.src='data:image/jpeg;base64,'+region.image;image.alt='';image.loading='lazy';row.append(image);}
   if(region.reference){
    const ref=new Image();ref.alt='Matching reference crop';ref.loading='lazy';row.append(ref);
    if(!referenceImages.has(region.reference)){
     if(referenceImages.size>=32)referenceImages.delete(referenceImages.keys().next().value);
     referenceImages.set(region.reference,api('reference/'+region.reference+'/thumb').then(r=>imageURL(r.image)).catch(()=>null));
    }
    referenceImages.get(region.reference).then(url=>{if(url)ref.src=url;});
   }
   const go=document.createElement('button');go.textContent=region.label;
   go.onclick=()=>review(region.start,region.end);
   const after=document.createElement('button');after.textContent='After section';after.onclick=()=>review(region.end);
   const duration=document.createElement('span');duration.textContent=fmt(region.end-region.start,true)+(region.score!=null?' · '+Math.round(region.score*100)+'% match':'');
   row.append(go);
   for(const edge of ['start','end']){
    const label=document.createElement('label'),input=document.createElement('input');
    label.textContent=edge==='start'?'Start (s)':'End (s)';
    input.type='number';input.step='.001';input.min='0';input.max=source.duration;input.value=region[edge];
    input.onchange=()=>setEdge(region,edge,input.valueAsNumber);
    label.append(input);row.append(label);
   }
   const confirm=document.createElement('label'),check=document.createElement('input');confirm.className='subtitle-toggle';check.type='checkbox';check.checked=region.confirmed;
   check.onchange=()=>{remember();region.confirmed=check.checked;draw();};confirm.append(check,'Confirmed');
   const remove=document.createElement('button'),index=selected(region);
   remove.textContent=index>=0?'Restore footage':'Remove from edit';
   remove.onclick=()=>{
    if(index<0&&cuts.length>=40){notice('Select up to 40 sections for one export.',true);return;}
    remember();
    if(index>=0)applyCuts(cuts.filter((_,i)=>i!==index));
    else {region.confirmed=true;applyCuts([...cuts,[region.start,region.end]]);}
   };
   const discard=document.createElement('button');discard.textContent='Delete section';
   discard.onclick=()=>{remember();regions=regions.filter(r=>r!==region);applyCuts(cuts.filter((_,i)=>i!==index));};
   const before=document.createElement('button');before.textContent='Before section';before.onclick=()=>review(Math.max(0,region.start-1));
   row.append(duration,confirm,remove,before,after,discard);$('negativeResults').append(row);
  }
  window.cleanerControls();tracks();
 }
 window.paintCleanerTimeline=(bar,origin,span)=>{
  if(!$('cleanerPanel').open)return;
  for(const r of regions){
   const left=Math.max(0,(r.start-origin)/span),right=Math.min(1,(r.end-origin)/span);
   if(right<=left)continue;
   const region=document.createElement('div');region.className='cleaner-timeline-range';
   region.style.left=left*100+'%';region.style.width=(right-left)*100+'%';region.title=r.label;
   region.onclick=()=>review(r.start,r.end);
   region.onpointerdown=e=>e.stopPropagation();
   for(const edge of ['start','end']){
    const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.title='Adjust unwanted section '+edge;
    handle.onclick=e=>e.stopPropagation();
    handle.onpointerdown=e=>{
     if(busy||e.button!==0)return;
     e.preventDefault();e.stopPropagation();handle.setPointerCapture(e.pointerId);
     const x=e.clientX,old=r[edge],rect=bar.getBoundingClientRect();
     let pending=old,frame=0;
     reviewEnd=null;review(old);
     function showBoundary(){
      frame=0;
      if(editVideo.readyState)seekAbsolute(pending);
      else frame=requestAnimationFrame(showBoundary);
     }
     handle.onpointermove=v=>{
      pending=Math.max(edge==='start'?0:r.start+.04,Math.min(edge==='end'?source.duration:r.end-.04,old+(v.clientX-x)*span/rect.width));
      if(!frame)frame=requestAnimationFrame(showBoundary);
      const a=edge==='start'?pending:r.start,b=edge==='end'?pending:r.end;
      const l=Math.max(0,(a-origin)/span),k=Math.min(1,(b-origin)/span);
      region.style.left=l*100+'%';region.style.width=Math.max(0,k-l)*100+'%';
     };
     handle.onpointerup=v=>{
      v.stopPropagation();cancelAnimationFrame(frame);handle.onpointermove=null;
      if(Math.abs(pending-old)>.001){restoreMedia(pending,false);setEdge(r,edge,Math.round(pending*1000)/1000);}
     };
     handle.onpointercancel=()=>{cancelAnimationFrame(frame);handle.onpointermove=null;draw();};
    };
    region.append(handle);
   }
   bar.append(region);
  }
 };
 $('cleanerPanel').ontoggle=()=>tracks();
 function skipRemoved(){
  if(reviewEnd!=null&&absoluteClock()>=reviewEnd){reviewEnd=null;editVideo.pause();}
  if(!highlight||original||editVideo.paused||!cuts.length)return;
  const t=absoluteClock(),cut=cuts.find(([a,b])=>a<=t&&t<b);
  if(!cut)return;
  if(cut[1]>=settings().end)editVideo.pause();
  seekAbsolute(cut[1]);
 }
 for(const event of ['play','timeupdate'])editVideo.addEventListener(event,skipRemoved);
})();

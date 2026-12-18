'use strict';
(()=>{
 const markers=document.createElement('div');markers.id='negativeMarkers';$('timeline').append(markers);
 let regions=[],cuts=[],history=[],reviewEnd=null,profile='',diagnostics=[],elapsed=null,cleanerLibrary=[];
 let cleanerTask=null,activeMatch=null,boundaryDragging=false,listReturn=null;
 window.cleanerBoundaryDragging=()=>boundaryDragging;
 const reviewTools=document.createElement('div');
 reviewTools.className='cinema-tools cleaner-review-tools';reviewTools.hidden=true;
 reviewTools.setAttribute('aria-label','Review detections');
 reviewTools.innerHTML=`<div class="cleaner-review-summary">
  <strong id="cleanerMatchPosition" tabindex="-1"></strong><span id="cleanerMatchDetails"></span>
  <span id="cleanerReviewProgress" class="hint" role="status"></span>
  <span id="cleanerRemovedDuration" class="hint"></span>
 </div><div class="cinema-tools">
  <button type="button" id="cleanerPrevious">‹ Previous Match</button>
  <button type="button" id="cleanerNext">Next Match ›</button>
  <button type="button" id="cleanerStart" title="Ctrl + Left">Go to Start</button>
  <button type="button" id="cleanerEnd" title="Ctrl + Right">Go to End</button>
  <button type="button" id="cleanerReplay">↻ Replay Section</button>
  <button type="button" id="cleanerConfirm" class="primary">✓ Confirm Removal</button>
  <button type="button" id="cleanerKeep">Keep Footage</button>
  <span id="cleanerUndoSlot"></span>
  <button type="button" id="cleanerReturn">↑ Return to Detection List</button>
  <label class="subtitle-toggle"><input type="checkbox" id="cleanerAutoAdvance" checked> Auto-advance</label>
 </div>`;
 $('editTransport').before(reviewTools);
 const exportBox=$('cleanerExportBox'),exportHome=document.createComment('Full recording export');
 exportBox.before(exportHome);
 $('negativeUndo').textContent='↶ Undo';$('cleanerUndoSlot').replaceWith($('negativeUndo'));
 const {type,palette,merge,reconcile}=CleanerRanges;
 const legend=document.createElement('div');legend.className='cleaner-legend';
 const names={Loading:'Loading screen',Outro:'Outro / credits'};
 for(const [key,color] of Object.entries(palette)){
  const tag=document.createElement('span');tag.style.setProperty('--category',color);
  tag.textContent=names[key]||key;legend.append(tag);
 }
 $('negativeAdd').parentElement.before(legend);
 let manualStart=null;
 const cancel=document.createElement('button');cancel.textContent='Cancel';cancel.hidden=true;
 $('negativeAdd').after(cancel);
 function markStart(time){
  manualStart=time;cancel.hidden=time==null;
  $('negativeAdd').textContent=time==null?'Add Manual Removal':'Set end at playhead · Start '+cleanerTime(time);
 }
 cancel.onclick=()=>markStart(null);
 const reviewOrder=()=>[...regions].sort((a,b)=>a.start-b.start||a.end-b.end);
 const stateFor=region=>selected(region)>=0?'confirmed':region.rejected?'rejected':'unreviewed';
 const stateLabel={confirmed:'Confirmed',rejected:'Rejected · Keep footage',unreviewed:'Unreviewed'};
 function updateReview(){
  const ordered=reviewOrder(),index=ordered.indexOf(activeMatch);
  reviewTools.hidden=!ordered.length&&!history.length&&!cuts.length;
  if(reviewTools.hidden){if(exportBox.parentElement===reviewTools)exportHome.after(exportBox);}
  else if(exportBox.parentElement!==reviewTools)reviewTools.append(exportBox);
  $('cleanerMatchPosition').textContent=index<0?ordered.length+' matches':'Match '+(index+1)+' of '+ordered.length;
  $('cleanerMatchDetails').textContent=index<0?'':[
   activeMatch.label,activeMatch.score==null?'':Math.round(activeMatch.score*100)+'% match',
   cleanerTime(activeMatch.start)+' → '+cleanerTime(activeMatch.end),stateLabel[stateFor(activeMatch)]
  ].filter(Boolean).join(' · ');
  const reviewed=ordered.filter(region=>stateFor(region)!=='unreviewed').length;
  $('cleanerReviewProgress').textContent=reviewed+' reviewed · '+(ordered.length-reviewed)+' remaining';
  $('cleanerPrevious').disabled=busy||index<=0;
  $('cleanerNext').disabled=busy||index>=ordered.length-1;
  $('cleanerStart').disabled=$('cleanerEnd').disabled=$('cleanerReplay').disabled=$('cleanerConfirm').disabled=$('cleanerKeep').disabled=busy||index<0;
  $('negativeResults').querySelectorAll('.negative-row').forEach(row=>row.classList.toggle('active-match',row.match===activeMatch));
 }
 function selectMatch(region,from=null){
  if(!region||busy)return;
  if(from){
   const row=from.closest('.negative-row');
   listReturn={region,offset:row.getBoundingClientRect().top,scrollY:window.scrollY,
    control:from.classList.contains('cleaner-thumbnail')?'.cleaner-thumbnail':'.cleaner-match-jump'};
  }
  activeMatch=region;
  for(const marker of markers.children)markerState(marker,marker.match);
  review(region.start);updateReview();
  window.centerTimeline?.(region.start);
  if(from){
   $('cleanerMatchPosition').focus({preventScroll:true});
   $('player').scrollIntoView({block:'start',behavior:'instant'});
  }
 }
 function jump(edge){
  if(!activeMatch||busy)return;
  const t=activeMatch[edge];review(t);window.centerTimeline?.(t);
 }
 $('cleanerStart').onclick=()=>jump('start');
 $('cleanerEnd').onclick=()=>jump('end');
 document.addEventListener('keydown',e=>{
  if(!activeMatch||busy||!e.ctrlKey||e.altKey||e.shiftKey||!['ArrowLeft','ArrowRight'].includes(e.key)||
    e.target.closest('input,select,textarea,dialog,[contenteditable]'))return;
  e.preventDefault();e.stopPropagation();jump(e.key==='ArrowLeft'?'start':'end');
 },true);
 $('cleanerPrevious').onclick=()=>selectMatch(reviewOrder()[reviewOrder().indexOf(activeMatch)-1]);
 $('cleanerNext').onclick=()=>selectMatch(reviewOrder()[reviewOrder().indexOf(activeMatch)+1]);
 $('cleanerReplay').onclick=()=>{
  if(activeMatch)review(Math.max(0,activeMatch.start-1),activeMatch.end);
 };
 $('cleanerReturn').onclick=()=>{
  $('cleanerPanel').open=true;
  const row=[...$('negativeResults').children].find(row=>row.match===(listReturn?.region??activeMatch));
  if(row&&listReturn){
   row.querySelector(listReturn.control)?.focus({preventScroll:true});
   window.scrollTo({top:window.scrollY+row.getBoundingClientRect().top-listReturn.offset,behavior:'instant'});
  }else if(row){
   row.querySelector('.cleaner-match-jump')?.focus({preventScroll:true});
   row.scrollIntoView({block:'center',behavior:'instant'});
  }else if(listReturn)window.scrollTo({top:listReturn.scrollY,behavior:'instant'});
  else $('negativeResults').scrollIntoView({block:'start',behavior:'instant'});
 };
 $('cleanerConfirm').onclick=()=>decide(activeMatch,true,$('cleanerAutoAdvance').checked);
 $('cleanerKeep').onclick=()=>decide(activeMatch,false,$('cleanerAutoAdvance').checked);
 function decide(region,remove,advance=false){
  if(!region||busy)return;
  const index=selected(region);
  if(remove&&index<0&&cuts.length>=40){notice('Select up to 40 sections for one export.',true);return;}
  const ordered=reviewOrder(),indexInOrder=ordered.indexOf(region);
  const next=advance&&[...ordered.slice(indexInOrder+1),...ordered.slice(0,indexInOrder)]
   .find(match=>stateFor(match)==='unreviewed');
  remember();region.rejected=!remove;
  if(remove&&index<0)applyCuts([...cuts,[region.start,region.end]]);
  else if(!remove&&index>=0)applyCuts(cuts.filter((_,i)=>i!==index));
  else draw();
  if(advance&&next)selectMatch(next);
 }
 function markerState(node,region){
  node.style.setProperty('--category',palette[type(region)]);
  node.dataset.reviewState=stateFor(region);
  node.classList.toggle('active-match',region===activeMatch);
  node.title=region.label+' · '+cleanerTime(region.start)+' → '+cleanerTime(region.end)+' · '+stateLabel[node.dataset.reviewState];
 }

 const cleanerSession='playthru.cleaner.job', exportSession='playthru.cleaner.export';
 const referenceImages=new Map();
 const cleanerMinimum=$('cleanerMinimum');
 const minimumSimilarity=()=>cleanerMinimum.valueAsNumber/100;
 cleanerMinimum.oninput=()=>window.cleanerControls();
 $('cleanerSort').onchange=()=>draw();
 window.inspectCleanerFrame=(frame,image=null)=>{
  const root=$('cleanerInspection');
  root.hidden=false;root.replaceChildren();
  const summary=document.createElement('strong');
  const matches=[...frame.matches].sort((a,b)=>(b.score??-1)-(a.score??-1));
  summary.textContent='Examined at '+fmt(frame.time,true)+(matches.length?' · Closest reference '+matches[0].label:'');
  root.append(summary);
  if(image){
   const preview=new Image();preview.src=image;preview.alt='Examined recording frame and reference crop';root.append(preview);
  }
  for(const m of matches){
   const line=document.createElement('div');
   line.textContent=m.label+' · '+(m.confidence||m.state)+' · '+(m.score==null?'no comparable image':(m.score*100).toFixed(1)+'%')+
    ' / '+(m.threshold*100).toFixed(0)+'% required'+(m.secondary==null?'':' · visual check '+(m.secondary*100).toFixed(1)+'%')+' · '+m.reason;
   root.append(line);
  }
  $('cleanerPanel').open=true;
  root.scrollIntoView({block:'nearest'});
 };
 $('cleanerTest').onclick=async()=>{
  $('cleanerTest').disabled=true;
  try{
   const result=await cleanerRequest('cleaner-test',{source:source.id,profile:$('cleanerProfile').value,
    preset:$('cleanerPreset').value,sensitivity:Number($('cleanerSensitivity').value),minimum:minimumSimilarity(),time:absoluteClock()});
   window.inspectCleanerFrame(result,result.image?'data:image/jpeg;base64,'+result.image:null);
  }catch(error){notice('Could not test the current frame. '+error.message,true);}
  finally{window.cleanerControls();}
 };
 window.thumbnailAvoid=()=>regions.filter(r=>!r.possible&&!r.rejected).map(r=>[r.start,r.end]);
 window.inspectRemoval=(a,b)=>{
  const match=regions.find(r=>r.start===a&&r.end===b);
  if(match){activeMatch=match;updateReview();$('negativeResults').querySelector('.active-match input')?.focus();}
 };
 window.editCuts=()=>structuredClone(cuts);
 window.cleanerCategory=(a,b)=>palette[type(regions.find(r=>r.start===a&&r.end===b)||{})];
 window.cleanerDraft=()=>({profile,regions:regions.filter(r=>r.manual||selected(r)>=0)
  .map(({image,aiOpinion,...row})=>row)});
 window.restoreCuts=(value,draft)=>{
  const saved=draft?.regions||[];
  const confirmed=merge((value||[]).map(([start,end])=>
   saved.find(r=>r.start===start&&r.end===end)||{start,end,label:'Saved removal',savedOnly:true}));
  cuts=confirmed.map(r=>[r.start,r.end]);
  const manual=saved.filter(r=>r.manual&&selected(r)<0);
  regions=reconcile(regions.filter(r=>!r.manual&&!r.savedOnly),reconcile(manual,confirmed));
  profile=draft?.profile||profile;activeMatch=null;markStart(null);draw();
 };
 window.excludedRegions=()=>$('excludeNegative').checked?regions.filter(r=>selected(r)>=0).map(r=>[r.start,r.end]):[];
 window.cleanerProfiles=state=>{
  referenceImages.clear();
  const select=$('cleanerProfile'),previous=cleanerTask?.data?.profile||select.value;
  const games=state.games.filter(g=>g.videos.length||g.refs.some(r=>r.kind==='negative'));
  cleanerLibrary=games;
  select.replaceChildren(...games.map(g=>new Option(g.name,g.id)));
  if(games.some(g=>g.id===previous))select.value=previous;
  else if(games.some(g=>g.id===state.active))select.value=state.active;
  window.cleanerControls();
 };
 $('cleanerProfile').onchange=()=>window.cleanerControls();
 window.cleanerControls=()=>{
  const blocked=busy||!source;
  $('cleanerScan').disabled=blocked||!$('cleanerProfile').value||!cleanerMinimum.validity.valid;
  $('cleanerForce').disabled=$('cleanerScan').disabled;
  $('cleanerExportMode').disabled=busy;
  $('cleanerTest').disabled=!source||!$('cleanerProfile').value||editVideo.hidden||!cleanerMinimum.validity.valid;
  const game=cleanerLibrary.find(g=>g.id===$('cleanerProfile').value);
  const refs=game?.refs.filter(r=>r.kind==='negative')||[];
  $('cleanerTest').disabled||=!refs.length;
  for(const v of game?.videos||[])refs.push({label:v.label});
  $('cleanerReferences').textContent=refs.length?refs.length+' active reference'+(refs.length===1?'':'s')+' · '+refs.map(r=>r.label).join(', '):'No active negative references.';
  $('cleanerProfile').disabled=$('cleanerPreset').disabled=$('cleanerSensitivity').disabled=busy;
  cleanerMinimum.disabled=busy;
  for(const id of ['negativeAdd','negativeCopy','negativeUndo','negativeAll','cleanerExport'])$(id).disabled=blocked;
  cancel.disabled=blocked;$('negativeCopy').disabled||=!cuts.length;
  $('negativeUndo').disabled||=!history.length;$('negativeAll').disabled||=!regions.some(r=>!r.rejected&&(!r.possible||selected(r)>=0));
  $('cleanerExport').disabled||=!source||exportPlan().remaining<=0;$('negativeResults').inert=blocked;updateReview();exportHint();
 };
 function remember(){
  history.push({regions:regions.map(r=>({...r})),cuts:structuredClone(cuts),profile,active:regions.indexOf(activeMatch)});
  if(history.length>20)history.shift();
 }
 function review(start,end=null){
  if(previewLocked&&(start<settings().start||start>=settings().end)){
   notice('Choose Full Recording to review sections outside the locked clip.');return;
  }
  reviewEnd=end;scope(false);nativePlayback(start,!!end);
  if(!end)editVideo.pause();
 }
 window.restoreConfirmedRemoval=index=>{
  remember();applyCuts(cuts.filter((_,i)=>i!==index));
 };
 function applyCuts(next){checkpoint();cuts=next;checkpoint();draw();}
 function showResult(r,game){
   remember();
   const prior=profile===game?regions:[];
   const fixed=regions.filter(p=>p.manual||selected(p)>=0);
   const key=(r,t)=>JSON.stringify([r.reference,r.label,t]);
   const previousRows=new Map(prior.filter(p=>!p.manual&&(p.adjusted||p.rejected)).map(p=>[key(p,p.detected),p]));
   const detected=r.negative_regions.map(e=>{
    const previous=previousRows.get(key(e,e.t));
    return {...(previous||{label:e.label,detected:e.t,start:e.t,end:e.end}),
            reference:e.reference,video:e.video,score:e.score,image:e.image,possible:e.possible,reason:e.reason,
            confidence:e.confidence||(e.possible?'possible':'strong')};
   });
   regions=reconcile(detected,fixed);
   listReturn=null;activeMatch=null;profile=game;diagnostics=r.diagnostics||[];elapsed=r.elapsed;draw();
   $('cleanerStats').replaceChildren(...diagnostics.map(d=>{
    const row=document.createElement('div');
    row.textContent=d.label+' · '+d.sections+' detected sections · frames '+(d.accepted||0)+' accepted, '+(d.borderline||0)+' borderline, '+(d.rejected||0)+' rejected'+
     (d.score==null?' · no comparable frame':' · best '+(100*d.score).toFixed(1)+'% / '+(100*d.threshold).toFixed(0)+'% required');
    return row;
   }));
   const hits=regions.filter(r=>!r.manual&&!r.savedOnly);
   const possible=hits.filter(r=>r.possible&&stateFor(r)==='unreviewed').length;
   const summary=r.cached?'Loaded cached unwanted footage':(hits.length-possible)+' unwanted sections detected';
   notice(summary+(possible?' · '+possible+' matches to review':'')+'.');
 }
 async function cleanerRequest(path,data){
  const res=await fetch('/api/'+path,{signal:AbortSignal.timeout(10000),
   method:data?'POST':'GET',headers:{'X-Studio-Token':token,'Content-Type':'application/json'},
   ...(data?{body:JSON.stringify(data)}:{})});
  const payload=await res.json().catch(()=>null);
  if(!res.ok)throw Object.assign(Error(payload?.error||'Cleaner request failed (HTTP '+res.status+').'),{status:res.status});
  if(!payload)throw Error('The Cleaner response was interrupted.');
  return payload;
 }
 async function reconnect(path,data){
  let delay=500;
  for(;;){
   try{
    const result=await cleanerRequest(path,data);
    $('cleanerConnection').textContent='';
    return result;
   }catch(error){
    if(error.status&&error.status<500&&error.status!==408&&error.status!==429)throw error;
    $('cleanerConnection').textContent='Connection interrupted. Reconnecting to Footage Cleaner…';
    await new Promise(resolve=>setTimeout(resolve,delay));
    delay=Math.min(5000,delay*2);
   }
  }
 }
 async function followCleaner(task){
  if(busy)return;
  const isExport=task.kind==='cleaner-export',kind=isExport?'cleaner-export':'cleaner';
  const session=isExport?exportSession:cleanerSession;
  const began=performance.now();
  cleanerTask=task;busy=true;activeJobKind=kind;reviewEnd=null;controls();
  notice('');$('progress').hidden=false;$('aiTiming').hidden=true;
  $('progressBar').value=0;$('percent').textContent='0%';$('jobMessage').textContent=isExport?'Connecting to Cleaner export':'Connecting to Cleaner scan';
  $('cleanerPanel').open=true;
  if(isExport)$('cleanerExportResult').hidden=true;
  try{
   if(!task.job){
    await Promise.all([window.finishTimelineSampling?.(),window.finishTextSampling?.()]);
    task.job=(await reconnect(kind,task.data)).job;
    sessionStorage.setItem(session,JSON.stringify(task));
   }
   activeJobId=task.job;followActivity(task.job,kind);
   $('cleanerCancel').textContent=isExport?'Cancel export':'Cancel scan';
   $('cleanerCancel').hidden=false;$('cleanerCancel').disabled=false;
   for(;;){
    const state=await reconnect('cleaner-job/'+task.job);
    if(!source&&!task.data.saveSequence){
     importResult(state.source);
     if(task.draft)window.restoreCuts(task.draft.cuts,task.draft.cleaner);
     else if(isExport)window.restoreCuts(task.data.cuts);
     if(isExport){window.restoreSegments({cuts:task.data.manual_cuts});tracks();}
    }
    if(!isExport&&!task.data.sequence)$('cleanerProfile').value=state.profile;
    $('progressBar').value=state.progress;$('percent').textContent=state.progress+'%';
    $('jobMessage').textContent=state.message;activityJobStatus(state);if(isExport)window.exportTiming(began,state.progress);
    if(state.state==='cancelled'){notice(state.message);sessionStorage.removeItem(session);break;}
    if(state.state==='error')throw Error(state.message);
    if(state.state==='done'){
     $('cleanerCancel').hidden=true;
     if(isExport){sessionStorage.removeItem(session);showExportResult(state.result);break;}
     const page=await reconnect('cleaner-result/'+task.job);
     for(let next=page.next;next!==null;){
      const more=await reconnect('cleaner-result/'+task.job+'?offset='+next);
      page.negative_regions.push(...more.negative_regions);next=more.next;
     }
     if(page.savedSequence){
      sessionStorage.removeItem(session);
      await display(await api('library'));$('cleanerProfile').value=state.profile;notice('Video reference saved.');
     }else{
      $('episodeResults').replaceChildren();
      if(page.episodes){season.open=true;seasonResults(page,state.profile);}
      showResult(page,state.profile);
     }
     break;
    }
    await new Promise(resolve=>setTimeout(resolve,650));
   }
  }catch(error){
   sessionStorage.removeItem(session);notice('Footage Cleaner · '+error.message,true);
  }finally{
   cleanerTask=null;busy=false;activeJobKind=activeJobId=null;$('progress').hidden=true;
   $('cleanerCancel').hidden=true;refresh();
  }
 }
 const season=document.createElement('details');
 season.innerHTML=`<summary>Scan a season</summary><label>Additional episode paths, one per line<textarea id="episodePaths" rows="3"></textarea></label><div id="episodeResults"></div>`;
 $('cleanerAdvanced').before(season);
 function seasonResults(page,game){
  const box=$('episodeResults');box.replaceChildren();
  const reviews=new Map();
  for(const episode of page.episodes){
   const button=document.createElement('button');
   button.textContent=episode.path.split(/[\\/]/).pop()+' · '+episode.regions.length;
   button.onclick=async()=>{
    if(busy)return;
    try{
     if(source?.path!==episode.path){
      if(!confirm('Open this episode? Current Cleaner decisions will be kept during this season review.'))return;
      if(source)reviews.set(source.path,structuredClone({regions,cuts}));
      const recording=await api('import',{path:episode.path});
      if(String(recording.revision)!==String(episode.revision))throw Error('Recording changed. Run the scan again.');
      importResult(recording);
      const prior=reviews.get(episode.path);
      if(prior){regions=prior.regions;cuts=prior.cuts;profile=game;}
     }
     showResult({negative_regions:episode.regions,elapsed:page.elapsed,diagnostics:episode.diagnostics},game);
    }catch(error){notice(error.message,true);}
   };
   box.append(button);
  }
 }
 async function saveVideo(external){
  if(busy)return;
  const profile=currentGame().id;
  let videoPath='';
  if(external){
   try{[videoPath]=await api('choose-media',{kind:'video'});}
   catch(e){$('libraryError').textContent=e.message;return;}
   if(!videoPath)return;
  }
  if(!external&&(!source||!valid()))return $('libraryError').textContent='Select a recording range first.';
  try{
   const id=source?.id||(await api('import',{path:videoPath})).id;
   const {start,end}=external?{}:settings();
   $('closeLibrary').click();
   scan(true,{profile,source:id,saveSequence:true,videoPath,start,end,name:$('sequenceName').value,episodes:''});
  }catch(error){$('libraryError').textContent=error.message;}
 }
 $('saveRange').onclick=()=>saveVideo(false);
 $('saveVideo').onclick=()=>saveVideo(true);
 function scan(reuse,extra={}){
  if(busy||(!source&&!extra.source))return;
  const request=crypto.randomUUID().replaceAll('-','');
  const task={data:{request,source:source?.id,episodes:$('episodePaths').value,profile:$('cleanerProfile').value,reuse,
                   preset:$('cleanerPreset').value,sensitivity:Number($('cleanerSensitivity').value),minimum:minimumSimilarity(),...extra}};
  if(!extra.saveSequence)task.draft={cuts:window.editCuts(),cleaner:window.cleanerDraft()};
  sessionStorage.removeItem(exportSession);
  sessionStorage.setItem(cleanerSession,JSON.stringify(task));
  followCleaner(task);
 }
 $('cleanerCancel').onclick=async()=>{
  if(!cleanerTask?.job)return;
  $('cleanerCancel').disabled=true;
  try{await cleanerRequest('cleaner-cancel',{job:cleanerTask.job});}
  catch(error){$('cleanerConnection').textContent='Cancel could not be sent. Try again when connected.';$('cleanerCancel').disabled=false;}
 };
 const resumeSession=sessionStorage.getItem(exportSession)?exportSession:cleanerSession;
 const savedTask=sessionStorage.getItem(resumeSession);
 if(savedTask)setTimeout(()=>{try{followCleaner(JSON.parse(savedTask));}catch{sessionStorage.removeItem(resumeSession);}},0);
 $('cleanerScan').onclick=()=>scan($('cleanerReuse').checked);
 $('cleanerForce').onclick=()=>scan(false);
 $('negativeAdd').onclick=()=>{
  if(!source||busy)return;
  const t=Math.min(source.duration,Math.max(0,timelineClock()));
  if(manualStart==null){
   markStart(t);notice('Move the playhead to the end, then click Set end at playhead.');return;
  }
  if(t<=manualStart)return notice('Choose an end after the start.',true);
  const row={manual:true,label:'Manual removal',start:manualStart,end:t,possible:true};
  if(regions.some(r=>r.start<t&&r.end>row.start&&(r.manual||selected(r)>=0)))
   return notice('This overlaps a manual or confirmed removal. Adjust that section or choose another range.',true);
  remember();markStart(null);notice('');
  regions=reconcile(regions,[row]);activeMatch=row;checkpoint();draw();selectMatch(row);
 };
 $('negativeUndo').onclick=()=>{const last=history.pop();if(!last)return;const returned=regions.indexOf(listReturn?.region);regions=last.regions;if(returned>=0&&regions[returned])listReturn.region=regions[returned];activeMatch=regions[last.active]??null;profile=last.profile;applyCuts(last.cuts);};
 function cleanerTime(seconds,clipchamp=false){
  const units=clipchamp?100:1000;
  const ticks=Math.round(seconds*units);
  const full=Math.floor(ticks/units);
  const pad=(n,size=2)=>String(n).padStart(size,'0');
  const clock=clipchamp?pad(Math.floor(full/60)):pad(Math.floor(full/3600))+':'+pad(Math.floor(full/60)%60);
  return clock+':'+pad(full%60)+'.'+pad(ticks%units,clipchamp?2:3);
 }
 const clipchampTime=()=>$('negativeTimeFormat').value==='clipchamp';
 $('negativeTimeFormat').onchange=()=>draw();
 async function copyTimes(text){
  try{await navigator.clipboard.writeText(text);$('cleanerClipboardFallback')?.remove();notice('Timestamps copied.');}
  catch{
   let box=$('cleanerClipboardFallback');
   if(!box){
    box=document.createElement('textarea');box.id='cleanerClipboardFallback';box.readOnly=true;
    box.setAttribute('aria-label','Timestamps ready to copy');$('cleanerStatus').after(box);
   }
   box.value=text;box.select();notice('Use your browser’s copy command to copy the selected timestamps.');
  }
 }
 $('negativeCopy').onclick=()=>{
  const reverse=$('negativeCopyOrder').value==='reverse';
  const sorted=[...cuts].sort((a,b)=>(reverse?-1:1)*(a[0]-b[0]||a[1]-b[1]));
  const format=clipchampTime();
  const rows=sorted.map(([a,b],i)=>{
   const label=regions.find(r=>r.start===a&&r.end===b)?.label||'Selected section';
   return (i+1)+'. '+cleanerTime(a,format)+' → '+cleanerTime(b,format)+'  '+label;
  });
  copyTimes(source.name+' · Original recording · '+(reverse?'latest first':'earliest first')+'\n'+rows.join('\n'));
 };
 $('negativeAll').onclick=()=>{
  const eligible=regions.filter(r=>!r.rejected&&(!r.possible||selected(r)>=0));
  const next=[...cuts];
  for(const r of eligible)if(!next.some(([start,end])=>start===r.start&&end===r.end))next.push([r.start,r.end]);
  if(next.length>40){notice('Select up to 40 sections for one export.',true);return;}
  remember();
  applyCuts(next);
 };
 const cleanerExportMode=$('cleanerExportMode');
 function exportPlan(){
  const ranges=window.removalPlan({manual_cuts:window.manualCuts(),cuts});
  const covered=ranges.reduce((n,[a,b])=>n+b-a,0);
  return {covered,remaining:Math.max(0,source.duration-covered),ranges};
 }
 function requiresRender(s){
  return s.layout==='vertical'||s.framing!=='fit'||s.picture_zoom!==1||s.volume!==1||
    (s.audio==='none'&&source.audio.length>0)||s.sound||s.sounds.length||s.reveal||
    $('subtitleEnabled').checked||window.mascotEdit?.active()||
    window.textOverlays?.().length||window.imageReveals?.().length;
 }
 let detectionSummary='';
 function exportHint(){
  const label=$('fullDuration');
  if(!source){
   $('cleanerExportPlan').textContent='Import a recording to see the export plan.';
   if(label)label.textContent='Import a recording to begin.';
   return;
  }
  const {covered,remaining,ranges}=exportPlan();
  const status='Original '+fmt(source.duration,true)+' · Cleaned '+fmt(remaining,true)+' · '+cuts.length+' selected · '+fmt(covered,true)+' to remove'+detectionSummary;
  if($('cleanerStatus').textContent!==status){
   $('cleanerStatus').textContent=status;
   $('cleanerRemovedDuration').textContent=fmt(covered,true)+' to remove';
  }
  const s=settings(),render=requiresRender(s);
  const full={...s,start:0,end:source.duration,reveal:s.reveal?{...s.reveal,time:s.start+s.reveal.time}:null};
  const expected=render?window.segmentDuration(full):remaining;
  const mode=render?'Render edits with selected audio':ranges.some(r=>r[2])||cleanerExportMode.value==='precise'?
    'Precise export with all audio tracks':'Stream copy when compatible, otherwise precise';
  $('cleanerExportHint').textContent=mode;
  const detail='Original '+cleanerTime(source.duration)+' / Removed '+cleanerTime(covered)+' / Remaining '+cleanerTime(remaining);
  $('cleanerExportPlan').textContent=detail;
  if(label){
   label.textContent=detail;
   const clipDuration=valid()?window.segmentDuration(s):0;
   $('highlightDuration').textContent=valid()?cleanerTime(clipDuration):'Select a range';
   $('export').disabled=busy||clipDuration<.25;
   $('fullExpected').textContent=cleanerTime(expected);
   $('fullMethod').textContent=mode;
   $('cleanerExport').disabled=busy||expected<.25||(!valid()&&!!render);
   $('editSave').disabled=busy||!valid();
  }
 }
 window.updateExportPlan=exportHint;
 window.exportTiming=(started,progress)=>{
  const seconds=(performance.now()-started)/1000;
  $('aiTiming').hidden=false;
  $('aiTiming').textContent='Elapsed '+fmt(seconds)+(progress>1&&progress<100?' / About '+fmt(seconds*(100-progress)/progress)+' left':'');
 };
 cleanerExportMode.onchange=exportHint;
 $('cleanerExport').onclick=()=>{
  if(!source||busy)return;
  if(requiresRender(settings()))return exportEdited(true);
  const task={kind:'cleaner-export',draft:{cuts:window.editCuts(),cleaner:window.cleanerDraft()},data:{request:crypto.randomUUID().replaceAll('-',''),source:source.id,
   mode:cleanerExportMode.value,cuts:window.editCuts(),manual_cuts:window.manualCuts()}};
  sessionStorage.setItem(exportSession,JSON.stringify(task));followCleaner(task);
 };
 function showExportResult(r){
  const root=$('cleanerExportResult'),title=document.createElement('strong'),details=document.createElement('div');
  title.textContent='Full recording export validated';
  details.textContent=cleanerTime(r.duration)+' exported · '+cleanerTime(r.expected_duration)+' expected · '+r.audio_tracks+' audio tracks verified';
  const file=document.createElement('div');file.textContent=r.path;
  const method=document.createElement('div');method.textContent=r.method+(r.fallback?' · '+r.fallback:'');
  const actions=document.createElement('div');actions.className='cinema-tools';
  const folder=document.createElement('button');folder.textContent='Open Folder';
  folder.onclick=async()=>{try{await api('open-folder',{});}catch(error){notice(error.message,true);}};
  const download=document.createElement('a');download.href='/download/'+r.media;download.download=r.name;download.textContent='Save another copy';
  actions.append(folder,download);root.replaceChildren(title,details,method,file,actions);root.hidden=false;
  notice('Full recording exported · '+cleanerTime(r.duration)+(r.audio_tracks?' · playable audio verified':''));
 }
 document.addEventListener('recordingchange',()=>{
  if(!cleanerTask){sessionStorage.removeItem(cleanerSession);sessionStorage.removeItem(exportSession);}
  $('cleanerExportResult').hidden=true;
  markStart(null);regions=[];cuts=[];history=[];activeMatch=null;listReturn=null;boundaryDragging=false;reviewEnd=null;profile='';diagnostics=[];elapsed=null;
  $('cleanerStats').replaceChildren();$('cleanerInspection').hidden=true;$('cleanerClipboardFallback')?.remove();draw();
 });
 function selected(r){return cuts.findIndex(c=>c[0]===r.start&&c[1]===r.end);}
 function limits(r){
  let low=0,high=source.duration;
  const i=regions.indexOf(r);
  if(i>0)low=regions[i-1].end;
  if(i>=0&&i+1<regions.length)high=regions[i+1].start;
  return [low,high];
 }
 function validEdge(r,edge,value){
  const [low,high]=limits(r);
  return Number.isFinite(value)&&value>=low&&value<=high&&(edge==='start'?value<r.end:value>r.start);
 }
 function setEdge(r,edge,value,commit=true){
  if(!validEdge(r,edge,value))return;
  const index=selected(r);
  if(commit)remember();
  r[edge]=value;r.adjusted=true;
  if(index>=0)cuts[index]=[r.start,r.end];
  if(commit){checkpoint();draw();}
 }
 function draw(){
  markers.replaceChildren();$('negativeResults').replaceChildren();
  window.drawOverview?.();
  if(!source){$('cleanerStatus').textContent='Import a recording to get started.';window.cleanerControls();return;}
  // A reload can reattach to a completed scan. Restore the latest reviewed boundaries.
  if(!cleanerTask&&sessionStorage.getItem(cleanerSession)){
   try{
    const task=JSON.parse(sessionStorage.getItem(cleanerSession));
    if(task.data.source===source.id){
     task.draft={cuts:window.editCuts(),cleaner:window.cleanerDraft()};
     sessionStorage.setItem(cleanerSession,JSON.stringify(task));
    }
   }catch{ /* Project saves remain available when session storage is full. */ }
  }
  const detections=regions.filter(r=>!r.manual&&!r.savedOnly);
  detectionSummary=elapsed==null?'':' · '+detections.length+' detected · '+elapsed.toFixed(2)+'s elapsed';
  exportHint();
  if(!regions.length&&elapsed!=null){
   const message=document.createElement('p');message.className='hint';
   message.textContent=profile==='sequence'?'No complete sequence matched.':diagnostics.some(d=>d.score!=null)?'No sections passed verification. See the individual reference scores above.':'No reference fit the scan region at this resolution. Check the area to recognize and where Cleaner should look.';
   $('negativeResults').append(message);
  }
  const ordered=[...regions].sort((a,b)=>$('cleanerSort').value==='score'
    ?(b.score??-1)-(a.score??-1)||a.start-b.start:a.start-b.start);
  for(const region of ordered){
   const marker=document.createElement('i');
   marker.onpointerdown=e=>{if(!e.shiftKey)e.stopPropagation();};
   marker.onclick=e=>{if(!e.shiftKey){e.stopPropagation();selectMatch(region);}};marker.className='negative';
   marker.style.left=100*region.start/source.duration+'%';marker.style.width=100*(region.end-region.start)/source.duration+'%';
   marker.match=region;markerState(marker,region);markers.append(marker);
   const row=document.createElement('div');row.className='cinema-tools negative-row';row.match=region;
   if(region.image){const image=new Image();image.src='data:image/jpeg;base64,'+region.image;image.alt='Frame from the recording';image.loading='lazy';image.draggable=false;const jump=document.createElement('button');jump.type='button';jump.className='cleaner-thumbnail';jump.setAttribute('aria-label','Review '+region.label+' at '+cleanerTime(region.start));jump.onclick=()=>selectMatch(region,jump);jump.append(image);row.append(jump);}
   if(region.reference&&!region.video){
    const ref=new Image();ref.alt='Matching reference crop';ref.loading='lazy';row.append(ref);
    if(!referenceImages.has(region.reference)){
     if(referenceImages.size>=32)referenceImages.delete(referenceImages.keys().next().value);
     referenceImages.set(region.reference,api('reference/'+region.reference+'/thumb').then(r=>imageURL(r.image)).catch(()=>null));
    }
    referenceImages.get(region.reference).then(url=>{if(url)ref.src=url;});
   }
   if(region.reference&&!region.video){
    const opinion=document.createElement('button');opinion.type='button';opinion.textContent='AI Second Opinion';opinion.title='Compare this frame with its reference. Review the cut yourself.'
    const result=document.createElement('small');result.setAttribute('role','status');result.textContent=region.aiOpinion||'';
    opinion.onclick=()=>{
     const time=region.start+(region.end-region.start)/2;
     job('verify-match-ai',{source:source.id,time,reference:region.reference},rating=>{
      region.aiOpinion=rating.score.toFixed(1)+' / 10 visual similarity · '+rating.reason;
      result.textContent=region.aiOpinion;
     });
    };
    row.append(opinion,result);
   }
   const go=document.createElement('button');go.textContent=region.label;go.className='cleaner-match-jump';
   go.onclick=()=>selectMatch(region,go);
   const after=document.createElement('button');after.textContent='After section';after.onclick=()=>review(region.end);
   const duration=document.createElement('span');duration.textContent=fmt(region.end-region.start,true)+(region.score!=null?' · '+Math.round(region.score*100)+'% match':'');
   if(region.reason)duration.title=region.reason;
   const category=document.createElement('strong');category.className='cleaner-category';
   row.style.setProperty('--category',palette[type(region)]);
   category.textContent=names[type(region)]||type(region);
   row.append(category,go);
   const state=document.createElement('span');state.className='cleaner-decision';
   state.dataset.reviewState=stateFor(region);state.textContent=stateLabel[state.dataset.reviewState];row.append(state);
   if(region.confidence){
    const badge=document.createElement('span');
    badge.className='chip';badge.dataset.confidence=region.confidence;
    badge.textContent=region.confidence[0].toUpperCase()+region.confidence.slice(1);
    row.append(badge);
   }
   for(const edge of ['start','end']){
    const label=document.createElement('label'),input=document.createElement('input');
    const cell=document.createElement('div'),readout=document.createElement('code'),copy=document.createElement('button');
    cell.className='cleaner-time';copy.className='secondary';copy.type='button';
    copy.textContent=edge==='start'?'Copy start':'Copy end';
    label.textContent=edge==='start'?'Start (s)':'End (s)';
    input.type='number';input.step='.001';input.min='0';input.max=source.duration;input.value=region[edge];
    function renderTime(){
     const valid=validEdge(region,edge,input.valueAsNumber);
     const value=valid?input.valueAsNumber:region[edge];
     readout.textContent=cleanerTime(value)+(clipchampTime()?' · '+cleanerTime(value,true):'');
     copy.disabled=!valid;
    }
    input.oninput=renderTime;
    input.onchange=()=>{
     if(validEdge(region,edge,input.valueAsNumber))setEdge(region,edge,input.valueAsNumber);
     else{input.value=region[edge];renderTime();notice('Keep the start before the end and outside neighboring sections.',true);}
    };
    copy.onpointerdown=e=>{if(document.activeElement===input)e.preventDefault();};
    copy.onclick=()=>copyTimes(cleanerTime(input.valueAsNumber,clipchampTime()));
    renderTime();label.append(input);cell.append(label,readout,copy);row.append(cell);
   }
   const confirm=document.createElement('label'),check=document.createElement('input');confirm.className='subtitle-toggle';check.type='checkbox';check.checked=selected(region)>=0;
   check.onchange=()=>decide(region,check.checked);confirm.append(check,'Confirmed');
   const remove=document.createElement('button'),index=selected(region);
   remove.textContent=index>=0?'Restore footage':'Remove from edit';
   remove.onclick=()=>decide(region,index<0);
   const discard=document.createElement('button');discard.textContent='Delete section';
   discard.onclick=()=>{remember();if(activeMatch===region)activeMatch=null;regions=regions.filter(r=>r!==region);applyCuts(cuts.filter((_,i)=>i!==index));};
   const before=document.createElement('button');before.textContent='Before section';before.onclick=()=>review(Math.max(0,region.start-1));
   row.append(duration,confirm,remove,before,after,discard);$('negativeResults').append(row);
  }
  window.cleanerControls();tracks();
 }
 window.paintCleanerTimeline=(bar,origin,span)=>{
  if(!$('cleanerPanel').open&&!activeMatch)return;
  for(const r of regions){
   const left=Math.max(0,(r.start-origin)/span),right=Math.min(1,(r.end-origin)/span);
   if(right<=left)continue;
   const region=document.createElement('div');region.className='cleaner-timeline-range';
   region.style.left=left*100+'%';region.style.width=(right-left)*100+'%';
   markerState(region,r);region.tabIndex=0;region.setAttribute('role','button');
   region.setAttribute('aria-label','Review '+r.label+' at '+cleanerTime(r.start));
   region.onclick=e=>{e.stopPropagation();selectMatch(r);};
   region.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();selectMatch(r);}};
   region.onpointerdown=e=>e.stopPropagation();
   for(const edge of ['start','end']){
    if(r[edge]<origin||r[edge]>origin+span)continue;
    const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.title='Adjust unwanted section '+edge;
    handle.onclick=e=>e.stopPropagation();
    handle.onpointerdown=e=>{
     if(busy||e.button!==0)return;
     e.preventDefault();e.stopPropagation();
     const pointer=e.pointerId,events=new AbortController();
     const listener={signal:events.signal};
     bar.setPointerCapture(pointer);boundaryDragging=true;
     const x=e.clientX,old=r[edge],rect=bar.getBoundingClientRect();
     let pending=old,frame=0;
     activeMatch=r;updateReview();reviewEnd=null;review(old);
     function showBoundary(){
      frame=0;
      if(editVideo.readyState)seekAbsolute(pending);
      else frame=requestAnimationFrame(showBoundary);
     }
     const [low,high]=limits(r);
     const timeAt=clientX=>Math.max(edge==='start'?low:r.start+.001,
      Math.min(edge==='end'?high:r.end-.001,old+(clientX-x)*span/rect.width));
     bar.addEventListener('pointermove',v=>{
      if(v.pointerId!==pointer)return;
      pending=timeAt(v.clientX);
      if(!frame)frame=requestAnimationFrame(showBoundary);
      const a=edge==='start'?pending:r.start,b=edge==='end'?pending:r.end;
      const l=Math.max(0,(a-origin)/span),k=Math.min(1,(b-origin)/span);
      region.style.left=l*100+'%';region.style.width=Math.max(0,k-l)*100+'%';
     },listener);
     bar.addEventListener('pointerup',v=>{
      if(v.pointerId!==pointer)return;
      v.stopPropagation();boundaryDragging=false;events.abort();cancelAnimationFrame(frame);
      if(v.clientX!==x||pending!==old)pending=timeAt(v.clientX);
      if(Math.abs(pending-old)>=.001){
       const value=Math.max(low,Math.min(high,Math.round(pending*1000)/1000));
       restoreMedia(value,false);setEdge(r,edge,value);
      }else draw();
     },listener);
     function cancel(v){
      if(v.pointerId!==pointer)return;
      boundaryDragging=false;events.abort();cancelAnimationFrame(frame);draw();
     }
     bar.addEventListener('pointercancel',cancel,listener);
     bar.addEventListener('lostpointercapture',cancel,listener);
    };
    region.append(handle);
   }
   bar.append(region);
  }
 };
 $('cleanerPanel').ontoggle=()=>{tracks();updateReview();};
 function skipRemoved(){
  if(reviewEnd!=null&&absoluteClock()>=reviewEnd){const end=reviewEnd;reviewEnd=null;editVideo.pause();seekAbsolute(end);}
  if(cuts.length)window.skipDeletedSegment?.();
 }
 for(const event of ['play','timeupdate'])editVideo.addEventListener(event,skipRemoved);
})();

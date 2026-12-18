'use strict';
(()=>{
 const toolbar=document.createElement('div');
 toolbar.className='preview-actions edit-actions';
 toolbar.setAttribute('aria-label','Editing actions');
 toolbar.innerHTML='<button id="createHighlight" class="primary">＋ Create Highlight</button><button id="segmentDelete">✕ Delete Section</button>';
 $('editTransport').before(toolbar);
 const create=$('createHighlight'),remove=$('segmentDelete');
 const actions=[['editIn','Set Start','I'],['editOut','Set End','O'],['editSplit','✂ Split','S'],
  ['segmentDelete','✕ Delete Section','Delete'],['editUndo','↶ Undo','Ctrl+Z'],['editRedo','↷ Redo','Ctrl+Shift+Z'],['export','↓ Export','']];
 for(const [id,label,shortcut] of actions){
  const button=$(id);
  button.textContent=label;button.classList.remove('wide');
  if(shortcut){
   const key=document.createElement('kbd');key.textContent=shortcut;key.setAttribute('aria-hidden','true');button.append(key);
   button.title=label+' ('+shortcut+')';
  }
  toolbar.append(button);
 }
 $('editTransport').before($('preview').parentElement);
 const lane=document.createElement('section');
 lane.id='editedLane';lane.hidden=true;
 lane.innerHTML='<div class="edited-head"><strong>Edited timeline</strong><output id="editedPosition"></output><small>Shift-drag the filmstrip to set a range</small><button type="button" id="segmentWhole">Use entire recording</button></div><div id="segmentTrack" aria-label="Edited video segments" tabindex="0"></div><div class="join-tools"><label><input id="segmentRipple" type="checkbox" checked> Close gaps automatically</label><label>Removed section<select id="segmentJoin"></select></label><button id="restoreRemoval" type="button">Restore Section</button><label>Transition<select id="segmentFade"><option value="instant">No transition</option><option value="fade">Fade to black</option></select></label><label id="segmentFadeTime">Total fade (s)<input id="segmentFadeLength" type="number" min=".1" max="4" step=".1" value=".5"></label></div>';
 $('previewFilmstrip').after(lane);
 const cards=document.createElement('div');cards.className='section-cards';
 $('segmentTrack').after(cards);
 const track=$('segmentTrack'),head=document.createElement('i'),black=document.createElement('div');
 head.className='filmstrip-playhead';
 black.className='segment-black';black.hidden=true;editPlayer.append(black);
 let splits=[],cuts=[],selected=null,ripple=true,previewFades=[],playbackCuts=[];
 const epsilon=.001;
 const minLength=()=>Math.max(.04,1/Math.max(1,source?.fps||30));
 // Zoom affects layout only. A pending frame lookup cannot move a committed split.
 const clipClock=t=>Math.round(t*1000)/1000;
 const splitClock=()=>{
  const now=timelineClock();
  ++frameProbeRevision;
  return frameTime!=null&&Math.abs(frameTime-now)<.001?frameTime:now;
 };
 const same=(a,b)=>Math.abs(a-b)<epsilon;
 const touches=(a,b,range)=>range[0]<b-epsilon&&range[1]>a+epsilon;
 // Keep the editable lists separate for undo, but use their union for playback and export.
 window.removalPlan=(s=settings())=>{
  const merged=[];
  for(const [a,b,fade=0] of [...(s.manual_cuts||[]),...(s.cuts||[])].sort((x,y)=>x[0]-y[0])){
   const last=merged.at(-1);
   if(last&&a<=last[1]){
    last[1]=Math.max(last[1],b);
    last[2]=Math.max(last[2],fade);
   }else merged.push([a,b,fade]);
  }
  return merged;
 };
 function segments(s){
  const removed=window.removalPlan(s);
  const bounds=[s.start,...splits,...removed.flatMap(cut=>cut.slice(0,2)),s.end];
  const points=[...new Set(bounds.filter(t=>t>=s.start&&t<=s.end))].sort((a,b)=>a-b);
  return points.slice(1).map((end,i)=>{
   const start=points[i];
   return {start,end,deleted:removed.some(cut=>touches(start,end,cut))};
  });
 }
 function retained(s){
  const kept=[];
  for(const part of segments(s)){
   if(part.deleted)continue;
   const last=kept.at(-1);
   if(last&&same(last.end,part.start))last.end=part.end;
   else kept.push({...part});
  }
  return kept;
 }
 function editedLength(s){return segments(s).reduce((total,p)=>total+(p.deleted?0:p.end-p.start),0);}
 function outputLength(s){
  const end=window.imageRevealEnd?.(s)??s.end;
  const r=s.reveal,at=s.start+(r?.time||0);
  const hold=r?.freeze&&at<end&&!window.removalPlan(s).some(([a,b])=>at>=a&&at<b)?r.freeze_duration:0;
  return editedLength({...s,end})+hold;
 }
 function chosen(s){return segments(s).find(p=>!p.deleted&&selected&&same(selected.start,p.start)&&same(selected.end,p.end));}
 function joinRow(){return cuts.find(c=>String(c[0])===$('segmentJoin').value);}
 function removalChoices(s){
  return [...cuts.map(c=>[c,String(c[0]),'Manual']),...s.cuts.map((c,i)=>[c,'cleaner-'+i,'Cleaner'])]
   .sort(([a],[b])=>a[0]-b[0]);
 }
 function joinControls(){
  $('restoreRemoval').disabled=busy||!$('segmentJoin').value;
  const cut=joinRow();
  const row=cut&&cut[0]>0&&cut[1]<source.duration?cut:null;
  $('segmentFade').disabled=busy||!row;$('segmentFade').value=row?.[2]?'fade':'instant';
  $('segmentFadeTime').hidden=!row?.[2];
  if(row?.[2])$('segmentFadeLength').value=row[2];
 }
 window.editedClock=(t,s,live=false)=>{
  const spans=s.removalRanges??=window.removalPlan(s);
  let elapsed=0,cursor=s.start;
  for(const [a,b] of spans){
   if(a>=t)break;
   elapsed+=Math.max(0,a-cursor);
   cursor=Math.max(cursor,b);
  }
  elapsed+=Math.max(0,t-cursor);
  const reveal=s.reveal;
  if(reveal?.freeze){
   const at=s.start+reveal.time;
   if(t>=at&&!spans.some(([a,b])=>a<=at&&at<b)){
    const held=live?window.revealElapsed?.():null;
    elapsed+=held==null?(t>at?reveal.freeze_duration:0):Math.min(reveal.freeze_duration,Math.max(0,held));
   }
  }
  return elapsed;
 };
 window.updateEditedClock=updateClock;
 window.selectSegmentAt=t=>{
  selected=segments(settings()).find(p=>!p.deleted&&same(p.start,t))||null;
  paint();cards.querySelector('[aria-pressed=true]')?.focus();
 };
 function updateClock(){
  if(!source||lane.hidden)return;
  const s=settings(),t=timelineClock();
  const elapsed=ripple?retained(s).reduce((n,p)=>n+Math.max(0,Math.min(t,p.end)-p.start),0):Math.max(0,t-s.start);
  const length=ripple?editedLength(s):s.end-s.start;
  head.style.left=Math.min(100,elapsed/Math.max(length,epsilon)*100)+'%';
  const outputEnd=window.imageRevealEnd?.(s)??s.end;
  $('editedPosition').textContent=fmt(window.editedClock(Math.min(t,outputEnd),s,true),true)+' / '+fmt(window.editedClock(outputEnd,s),true)+' · source '+fmt(t,true);
 }
 function controls(){
  const ready=!!source&&valid()&&!busy;
  for(const id of ['createHighlight','editIn','editOut','editSplit'])$(id).disabled=!ready;
  $('editUndo').disabled=busy||!past.length;$('editRedo').disabled=busy||!future.length;
  remove.disabled=!ready||!chosen(settings());
  $('segmentRipple').disabled=busy;$('segmentWhole').disabled=!source||busy;
  joinControls();
 }
 function paint(){
  lane.hidden=!source||!valid();
  if(lane.hidden)return;
  window.updateExportPlan?.();
  const s=settings(),parts=segments(s),removed=removalChoices(s),old=$('segmentJoin').value,length=ripple?editedLength(s):s.end-s.start;
  const kept=retained(s);
  playbackCuts=window.removalPlan(s);
  previewFades=playbackCuts.flatMap(([a,b,fade])=>{
   const left=kept.find(p=>same(p.end,a)),right=kept.find(p=>same(p.start,b));
   return fade&&left&&right?[[a,b,Math.min(fade/2,(a-left.start)/2),Math.min(fade/2,(right.end-b)/2)]]:[];
  });
  const offset=cards.scrollLeft;
  track.replaceChildren();cards.replaceChildren();
  for(const [i,part] of parts.entries()){
   if(part.deleted&&ripple)continue;
   const block=document.createElement('span'),current=selected&&same(part.start,selected.start)&&same(part.end,selected.end);
   block.className='edit-segment'+(part.deleted?' deleted':'');
   block.style.flexBasis=(part.end-part.start)/Math.max(length,epsilon)*100+'%';
   block.title=fmt(part.start,true)+' – '+fmt(part.end,true)+' source';
   if(!part.deleted){
    block.setAttribute('aria-pressed',String(!!current));
    const card=document.createElement('button'),img=new Image(),caption=document.createElement('span');
    card.type='button';card.setAttribute('aria-pressed',String(!!current));
    img.alt='';img.draggable=false;img.dataset.at=String(+(part.start+(part.end-part.start)/2).toFixed(5));
    caption.textContent=fmt(part.start,true)+' – '+fmt(part.end,true);
    const duration=document.createElement('small');duration.textContent=fmt(part.end-part.start,true);
    caption.append(duration);card.append(img,caption);cards.append(card);
    block.onclick=card.onclick=()=>{
     selected=part;editVideo.pause();
     if(!highlight)scope(true);
     seekTimeline(part.start);window.centerTimeline?.(part.start);
     cards.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
    };
   }
   track.append(block);
  }
  track.append(head);cards.scrollLeft=offset;
  window.sampleSections?.();
  $('segmentJoin').replaceChildren(...removed.map(([c,key,label])=>new Option(label+' '+fmt(c[0],true)+' → '+fmt(c[1],true),key)));
  if(removed.some(([,key])=>key===old))$('segmentJoin').value=old;
  $('segmentJoin').disabled=busy||!removed.length;
  $('segmentRipple').checked=ripple;
  controls();updateClock();paintFade();
 }
 function changed(){
  checkpoint();refresh();tracks();
 }
 create.onclick=()=>{
  if(!valid()||busy)return;
  const {start,end}=settings(),count=candidates.filter(c=>c.manual).length+1;
  candidates.push({id:crypto.randomUUID(),manual:true,start,end,title:'Manual highlight '+count,reasons:['Manually selected']});
  active=candidates.length-1;renderClips();
  scope(true);nativePlayback(start,false);window.centerTimeline?.(start);
  checkpoint();notice('Highlight created.');
 };
 window.selectHighlightRange=(a,b)=>{
  const start=clipClock(Math.min(a,b)),end=clipClock(Math.max(a,b));
  if(end-start<.25){notice('Select at least 0.25 seconds.',true);return;}
  active=-1;renderClips();scope(true);trim(start,Math.min(source.duration,end));nativePlayback(start,false);
 };
 $('segmentWhole').onclick=()=>{if(source&&!busy)window.selectHighlightRange(0,source.duration);};
 $('editSplit').onclick=()=>{
  if(!valid()||busy)return;
  editVideo.pause();
  const s=settings(),t=splitClock();
  const part=segments(s).find(p=>!p.deleted&&t-p.start>=minLength()&&p.end-t>=minLength());
  if(!part){notice('Place the playhead inside a kept segment to split it.',true);return;}
  splits=[...splits,t].sort((a,b)=>a-b);
  selected={start:t,end:part.end};changed();
 };
 remove.onclick=()=>{
  if(!valid()||busy)return;
  const s=settings(),part=chosen(s);
  if(!part)return;
  if(cuts.length>=40){notice('Use up to 40 manual removals per recording.',true);return;}
  if(editedLength(s)-(part.end-part.start)<.25){notice('Keep at least 0.25 seconds in the clip.',true);return;}
  let merged=[part.start,part.end,0];
  cuts=cuts.filter(cut=>{
   if(cut[0]>merged[1]+epsilon||cut[1]<merged[0]-epsilon)return true;
   merged=[Math.min(cut[0],merged[0]),Math.max(cut[1],merged[1]),Math.max(merged[2],cut[2]||0)];return false;
  });
  cuts=[...cuts,merged].sort((a,b)=>a[0]-b[0]);
  selected=null;changed();$('segmentJoin').value=String(merged[0]);joinControls();
  if(highlight&&!original)seekAbsolute(merged[1]<s.end?merged[1]:Math.max(s.start,merged[0]-minLength()));
  notice(ripple?'Section removed. The remaining clips now meet.':'Section removed. The source gap stays visible on the timeline.');
 };
 $('segmentRipple').onchange=()=>{ripple=$('segmentRipple').checked;changed();};
 $('segmentJoin').onchange=joinControls;
 $('restoreRemoval').onclick=()=>{
  if(busy||!source)return;
  const row=joinRow(),key=$('segmentJoin').value;
  if(row)cuts=cuts.filter(item=>item!==row);
  else if(key.startsWith('cleaner-'))window.restoreConfirmedRemoval(Number(key.slice(8)));
  else return;
  selected=null;changed();
 };
 $('segmentFade').onchange=()=>{const row=joinRow();if(row){row[2]=$('segmentFade').value==='fade'?.5:0;changed();}};
 $('segmentFadeLength').onchange=e=>{const row=joinRow();if(row&&e.target.validity.valid&&e.target.value){row[2]=e.target.valueAsNumber;changed();}else joinControls();};
 function paintFade(){
  let opacity=0;
  if(source&&highlight&&!original&&previewFades.length){
   const t=timelineClock();
   for(const [a,b,out,incoming] of previewFades){
    if(t>=a&&t<b){opacity=1;break;}
    if(t>=a-out&&t<a)opacity=Math.max(opacity,1-(a-t)/out);
    if(t>=b&&t<b+incoming)opacity=Math.max(opacity,1-(t-b)/incoming);
   }
  }
  black.hidden=opacity<=0;black.style.opacity=opacity;
 }
 window.skipDeletedSegment=(starting=false)=>{
  if(!source||!highlight||original||(!starting&&editVideo.paused)||editVideo.seeking)return;
  const t=absoluteClock(),row=playbackCuts.find(([a,b])=>t>=a-epsilon&&t<b-epsilon);
  if(!row)return;
  const s=settings();
  if(row[1]>=s.end-epsilon){editVideo.pause();seekAbsolute(s.end);return true;}
  seekAbsolute(row[1]);return false;
 };
 function frame(){window.skipDeletedSegment();paintFade();}
 for(const event of ['timeupdate','seeking','seeked','loadeddata','pause']){
  editVideo.addEventListener(event,()=>{frame();updateClock();});
 }
 if(editVideo.requestVideoFrameCallback){
  const videoFrame=()=>{frame();editVideo.requestVideoFrameCallback(videoFrame);};
  editVideo.requestVideoFrameCallback(videoFrame);
 }
 document.addEventListener('click',event=>{
  if(event.target.closest('#editOriginal,#returnFull,#preview'))paintFade();
 });
 document.addEventListener('recordingchange',()=>{splits=[];cuts=[];selected=null;ripple=true;previewFades=[];playbackCuts=[];black.hidden=true;});
 window.paintSegments=paint;window.segmentControls=controls;window.segmentDuration=outputLength;
 window.segmentIsDeleted=time=>[...cuts,...(window.editCuts?.()||[])].some(([a,b])=>time>=a&&time<b);
 window.manualCuts=()=>cuts.map(c=>c.slice());
 window.segmentPoints=()=>[timelineClock(),...splits,...cuts.flatMap(c=>c.slice(0,2))];
 window.segmentState=()=>({splits:splits.slice(),cuts:window.manualCuts(),ripple});
 window.restoreSegments=state=>{
  splits=state?.splits?.slice()||[];cuts=state?.cuts?.map(row=>row.slice())||[];
  ripple=state?.ripple!==false;selected=null;
 };
})();

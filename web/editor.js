'use strict';
const editVideo=$('video'),editPlayer=$('player');
let sound=null,soundCtx=null,tone=null;
const recentMedia=new Map();let bakedStart=0;
let direct=false,original=false,revisionKey='',past=[],future=[],saved='',writeTimer,restoring=false,zoom=1,bookmarks=[],savedEdits={},windowTicket=0;
let previewLocked=false;
let highlight=false,liveProxy=false,mediaVersion=0,proxyEnd=0,pendingMediaTime=null;
const samples=new Map();let visibleSample=null;
$('editTransport').innerHTML='<label>Clip preview quality<select id="editQuality"><option value="native">Original</option><option>360</option><option selected>480</option><option>720</option></select></label><label>Speed<select id="editSpeed"><option>0.5</option><option selected>1</option><option>1.5</option><option>2</option></select></label><button id="editFull" class="secondary">Fullscreen</button><button id="editPrev" title="Previous frame (,)">−1 frame</button><button id="editNext" title="Next frame (.)">+1 frame</button>';
$('editTools').innerHTML='<div class="cinema-tools"><button id="editUndo">Undo</button><button id="editRedo">Redo</button><button id="editSplit">Split at playhead</button><button id="editIn">Set in</button><button id="editOut">Set out</button><button id="editBack">Previous highlight</button><button id="editForward">Next highlight</button></div><label>Timeline zoom<input type="range" id="editZoom" min="0" max="1000" step="1" value="0"></label><label><input type="checkbox" id="editSnap" checked> Snap playhead and tracks</label><div id="editTracksView"></div><button id="editSample">Sample visible footage</button><details id="audioSettings"><summary>Audio and Sound Effects</summary><div class="cinema-tools"><label>Sound effect<select id="editSound"><option>Chime</option><option>Tap</option></select></label><button id="editSoundSet">Place at playhead</button><button id="editSoundClear">Clear sound</button></div><label>Audio volume<input type="range" id="editVolume" min="0" max="1" step=".01" value="1"></label></details><label>Picture zoom<input type="range" id="editPictureZoom" min="1" max="2" step=".05" value="1"></label><details><summary>Panel widths</summary><label>Library width<input id="editWidth" type="range" min="18" max="38" value="24"></label><label>Properties width<input id="editInspector" type="range" min="17" max="30" value="22"></label></details><details id="projectSettings"><summary>Project Settings</summary><div class="cinema-tools"><select aria-label="Saved projects" id="editProjects"></select><button id="editOpen">Reopen project</button><button id="editSave">Save named project</button><button id="editPreset">Save view preset</button><select id="editPresets" aria-label="View presets"></select><button id="editApply">Apply view preset</button></div><p class="hint" id="editStatus"></p></details>';
$('editTransport').insertAdjacentHTML('afterbegin','<span id="playScope" class="chip">Full recording</span><button id="skipBack" title="Back 5 seconds (←)" aria-label="Back 5 seconds">−5 s</button><button id="playToggle" title="Play or pause (Space)" aria-label="Play">▶ Play</button><button id="skipAhead" title="Forward 5 seconds (→)" aria-label="Forward 5 seconds">+5 s</button>');
function scope(on){
 if(!on&&previewLocked)return;
 highlight=on;
 $('playScope').textContent=original?'Original':previewLocked?'Edited preview · locked':on?'Highlight preview':'Full recording';
 $('returnFull').hidden=!on;
}
function bounds(){if(!highlight||!valid())return [0,source?.duration||0];const s=settings();return [s.start,s.end];}
function bounded(t){const [a,b]=bounds();return Math.max(a,Math.min(b,t));}
function relativeClock(){return Math.max(0,absoluteClock()-settings().start);}
function absoluteClock(){return direct?editVideo.currentTime:bakedStart+editVideo.currentTime;}
function timelineClock(){return pendingMediaTime??absoluteClock();}
function seekAbsolute(t){if(!source)return;window.cancelRevealHold?.();t=bounded(t);if(!editVideo.readyState){pendingMediaTime=t;return;}editVideo.currentTime=direct?t:Math.max(0,Math.min(editVideo.duration,t-bakedStart));}
function restoreMedia(t,playing){
 const version=++mediaVersion;
 pendingMediaTime=bounded(t);
 function restore(){if(version!==mediaVersion)return;const latest=pendingMediaTime??t;pendingMediaTime=null;seekAbsolute(latest);editVideo.playbackRate=+$('editSpeed').value;geometry();if(playing)editVideo.play().catch(()=>{});}
 if(editVideo.readyState)restore();else editVideo.addEventListener('loadedmetadata',restore,{once:true});
 frameCaptureControls();
}
function editorBaked(s){original=false;scope(true);++mediaVersion;pendingMediaTime=null;bakedStart=s.start;proxyEnd=s.end;direct=false;liveProxy=false;editVideo.style.cssText='';editPlayer.style.aspectRatio='';$('editOriginal').textContent='◉ Show Original';}
function geometry(){window.paintShortText?.();window.paintImageReveal?.();window.repaintMascot?.();if((!direct&&!liveProxy)||!source)return;const s=settings(),ratio=original?source.width/source.height:layout==='vertical'?9/16:16/9;
 const h=Math.min(editPlayer.clientHeight,editPlayer.clientWidth/ratio);editVideo.style.width=h*ratio+'px';editVideo.style.height=h+'px';editVideo.style.objectFit=original?'contain':s.framing==='crop'?'cover':'contain';
 editVideo.style.transformOrigin='';const z=original?1:s.picture_zoom;editVideo.style.transform='scale('+z+')';editVideo.style.clipPath='inset('+((1-1/z)*50)+'%)';editVideo.volume=original?1:s.volume;editVideo.muted=s.audio==='none';window.paintReveal?.();window.paintBlur?.();}
function nativePlayback(t,playing=!editVideo.paused,trimPreview=false){
 if(!source)return;
 if(!trimPreview&&highlight&&!original&&settings().end-settings().start<=300&&source.audio.length&&settings().audio!=='none'&&Number(settings().audio)!==source.audio[0].index){$('editQuality').value='480';proxy(t,playing);return;}
 direct=true;liveProxy=false;const url='/media/'+source.id;
 if(editVideo.getAttribute('src')!==url)editVideo.src=url;
 editVideo.hidden=false;restoreMedia(t,playing);$('placeholder').hidden=true;lastPreview=JSON.stringify(settings());markSubtitlePreview(settings());geometry();if(!trimPreview)refresh();
}
$('returnFull').onclick=()=>{if(busy)return;previewLocked=false;const t=absoluteClock();scope(false);nativePlayback(t);};
function playToggle(){if(!source||window.toggleRevealHold?.())return;if(!editVideo.paused){editVideo.pause();return;}const end=highlight&&!original?window.imageRevealEnd?.(settings())??bounds()[1]:bounds()[1];if(absoluteClock()>=end-.015)seekAbsolute(bounds()[0]);if(window.skipDeletedSegment?.(true))return;editVideo.play().catch(()=>{});}
function updatePlayButton(){const b=$('playToggle'),paused=editVideo.paused&&!window.revealPlaying?.();b.textContent=paused?'▶ Play':'Ⅱ Pause';b.setAttribute('aria-label',paused?'Play':'Pause');}
for(const event of ['play','pause','emptied','ended'])editVideo.addEventListener(event,updatePlayButton);
$('playToggle').onclick=playToggle;
$('skipBack').onclick=()=>seekAbsolute(absoluteClock()-5);
$('skipAhead').onclick=()=>seekAbsolute(absoluteClock()+5);
$('skipBack').title='Back 5 seconds';
$('skipAhead').title='Forward 5 seconds';
function editorImport(){
 flushQueuedSave();
 windowTicket++;recentMedia.delete(source.path);recentMedia.set(source.path,source);
 if(recentMedia.size>12)recentMedia.delete(recentMedia.keys().next().value);
 const list=$('editMedia');list.replaceChildren(...Array.from(recentMedia.values(),m=>new Option(m.name,m.path)));list.value=source.path;
 previewLocked=false;original=false;scope(false);zoom=1;past=[];future=[];bookmarks=[];sound=null;samples.clear();visibleSample=null;revisionKey=source.id;nativePlayback(0);saved=snapshot();tracks();}
function proxy(t,playing=!editVideo.paused,automatic=false){
 if(!valid()||busy)return;
 const s=settings();if(!Number.isFinite(t))t=highlight?absoluteClock():s.start;
 scope(true);t=bounded(t);
 if($('editQuality').value==='native'||s.end-s.start>300){nativePlayback(t,playing);return;}
 $('previewState').textContent='GENERATING PREVIEW';
 job('preview',{...s,layout:'horizontal',framing:'fit',picture_zoom:1,source_proxy:true,quality:Number($('editQuality').value)},r=>{
   if(automatic&&(!editVideo.paused||!highlight||original||Math.abs(timelineClock()-t)>.04))return;
   displayPreview(r,s);liveProxy=true;geometry();restoreMedia(t,playing);
 });
}
let highlightRequest=0,queuedHighlight=false;
window.hasQueuedHighlight=()=>queuedHighlight;
window.runQueuedHighlight=()=>{
 if(!queuedHighlight)return;
 queuedHighlight=false;openHighlight();
};
function selectHighlight(){
 if(!busy){openHighlight();return;}
 if(activeJobKind==='preview'){
  queuedHighlight=true;highlightRequest++;
  if(activeJobId)api('ai-cancel',{job:activeJobId}).catch(()=>{});
 }
}
async function openHighlight(){
 const request=++highlightRequest,s=settings(),quality=Number($('editQuality').value);
 previewLocked=false;original=false;editVideo.pause();
 $('editOriginal').textContent='◉ Show Original';
 scope(true);nativePlayback(s.start,false);
 if(!quality||busy||s.end-s.start>300)return;
 try{
  const r=await api('existing-preview',{...s,layout:'horizontal',framing:'fit',picture_zoom:1,source_proxy:true,quality});
  const now=settings();
  if(request!==highlightRequest||!highlight||!direct||original||busy||!editVideo.paused||
     now.source!==s.source||now.start!==s.start||now.end!==s.end||now.audio!==s.audio||Math.abs(timelineClock()-s.start)>.04)return;
  if(!r.media){proxy(s.start,false,true);return;}
  displayPreview(r,now);liveProxy=true;geometry();restoreMedia(s.start,false);
 }catch{}
}
$('preview').onclick=()=>{
 if(!valid()||busy)return;
 original=false;previewLocked=true;scope(true);
 $('editOriginal').textContent='◉ Show Original';
 proxy(bounded(timelineClock()));
};
let frameSaving=false;
function frameCaptureControls(){
 const available=source&&!editVideo.hidden;
 const baked=available&&!direct&&!liveProxy;
 $('editOriginal').disabled=!available;
 $('captureFrame').disabled=!available||frameSaving;
 for(const id of ['editPrev','editNext','skipBack','skipAhead','playToggle'])$(id).disabled=!available;
 $('captureEditedFrame').hidden=!baked;
 $('captureEditedFrame').disabled=frameSaving||editVideo.readyState<2;
}
function frameFeedback(message,error=false){
 $('frameFeedback').hidden=false;
 $('frameStatus').textContent=message;
 $('frameStatus').classList.toggle('error',error);
}
async function captureFrame(edited=false){
 const button=$(edited?'captureEditedFrame':'captureFrame');
 if(button.disabled)return;
 const previewTime=editVideo.currentTime;
 const time=frameTime!=null&&Math.abs(timelineClock()-frameTime)<.001?frameTime:timelineClock();
 const media=editVideo.getAttribute('src')?.split('/').pop();
 frameSaving=true;frameCaptureControls();frameFeedback('Saving frame…');
 try{
  const result=await api('save-frame',{source:source.id,time,...(edited?{edited,media,preview_time:previewTime}:{})});
  frameFeedback('Saved '+result.name);$('frameFolder').hidden=false;
 }catch(error){frameFeedback('Could not save frame. '+error.message,true);}
 finally{frameSaving=false;frameCaptureControls();}
}
$('captureFrame').onclick=()=>captureFrame();
$('captureEditedFrame').onclick=()=>captureFrame(true);
$('frameFolder').onclick=async()=>{
 try{await api('open-folder',{screenshots:true});}
 catch(error){frameFeedback('Could not open screenshots folder. '+error.message,true);}
};
for(const event of ['emptied','loadeddata'])editVideo.addEventListener(event,frameCaptureControls);
$('editQuality').onchange=()=>proxy(timelineClock());
$('editOriginal').onclick=()=>{original=!original;scope(highlight);if(!direct&&!liveProxy)nativePlayback(absoluteClock());else geometry();$('editOriginal').textContent=original?'◉ Show Edited':'◉ Show Original';markSubtitlePreview(settings());};
editVideo.addEventListener('error',()=>{if(direct&&source&&valid()&&!busy){$('editQuality').value='480';proxy();}});
$('editSpeed').onchange=()=>editVideo.playbackRate=+$('editSpeed').value;
$('editFull').onclick=()=>document.fullscreenElement?document.exitFullscreen():editPlayer.closest('.sticky-preview').requestFullscreen();
let stepQueue=Promise.resolve(),frameWindow=null,frameTime=null;
let timelineSeekRevision=0,frameProbeRevision=0;
function sourceFrameAt(at){
 const [lower,upper]=bounds(),w=frameWindow;
 if(w?.recording!==source||w.lower!==lower||w.upper!==upper||at<w.from_time||at>w.until)return;
 return w.frames.findLast(t=>t<=at+.000003);
}
function seekTimeline(t,precise=false,resolveFrame=false){
 ++timelineSeekRevision;
 const revision=++frameProbeRevision,recording=source;
 if(!recording)return;
 t=previewLocked?bounded(t):Math.max(0,Math.min(recording.duration,t));
 if(t<bounds()[0]||t>bounds()[1]){
  scope(false);
  nativePlayback(t,false,true);
 }else if(!direct&&(t<bakedStart||t>proxyEnd||(precise&&!previewLocked))){
  nativePlayback(t,false,true);
 }else seekAbsolute((precise?sourceFrameAt(t)??t:t)+.000004);
 frameTime=precise?sourceFrameAt(t)??null:null;
 if(!precise||!resolveFrame||frameTime!==null)return;
 const [lower,upper]=bounds();
 api('frame-step',{source:recording.id,time:bounded(t),direction:0,lower,upper}).then(result=>{
  if(revision!==frameProbeRevision||source!==recording||!editVideo.paused||Math.abs(timelineClock()-t)>.01)return;
  frameWindow={...result,recording,lower,upper};
  seekAbsolute(result.time+.000004);
  frameTime=result.time;
  window.updateFilmstripHead?.();
 }).catch(()=>{}); // Native seeking remains available if probing an exact frame fails.
}
function step(direction){
 if(!source||editVideo.hidden)return;
 const recording=source;
 ++frameProbeRevision;
 const revision=timelineSeekRevision;
 editVideo.pause();
 stepQueue=stepQueue.catch(()=>{}).then(async()=>{
  if(source!==recording||revision!==timelineSeekRevision)return;
  const at=frameTime??timelineClock(),[lower,upper]=bounds();
  let time;
  if(frameWindow?.recording===recording&&frameWindow.lower===lower&&frameWindow.upper===upper
      &&at>frameWindow.from_time+.1&&at<frameWindow.until-.1){
   const frames=frameWindow.frames;
   const index=frames.findLastIndex(value=>value<=at+.000003);
   time=frames[Math.max(0,Math.min(frames.length-1,index+direction))];
  }else{
   const result=await api('frame-step',{source:recording.id,time:bounded(at),direction,lower,upper});
   if(source!==recording||revision!==timelineSeekRevision||!editVideo.paused||Math.abs(timelineClock()-at)>.002)return;
   frameWindow={...result,recording,lower,upper};time=result.time;
  }
  if(time===undefined)return;
  if(!direct&&!previewLocked)nativePlayback(time,false,true);
  else seekAbsolute(time+.000004);
  frameTime=time;
 }).catch(error=>frameFeedback(error.message,true));
}
for(const event of ['play','seeking']){
 editVideo.addEventListener(event,()=>{
  if(event==='play'||frameTime!==null&&Math.abs(timelineClock()-frameTime)>.001)frameTime=null;
 });
}
document.addEventListener('recordingchange',()=>{frameWindow=null;frameTime=null;});

$('editPrev').onclick=()=>step(-1);$('editNext').onclick=()=>step(1);
const frameTools=document.createElement('div');frameTools.className='preview-actions preview-frame-tools';
$('editTransport').before(frameTools);
for(const id of ['skipBack','editPrev','playToggle','editNext','skipAhead','captureFrame'])frameTools.append($(id));
frameCaptureControls();

function trim(a,b){if(!source||b-a<.25||a<0||b>source.duration+.001)return;setTimes(a,b);syncRange();checkpoint();tracks();}
$('editIn').onclick=()=>{
 const at=timelineClock(),end=settings().end;
 trim(at,end-at>=.25?end:Math.min(source.duration,at+clipLength()));
};
$('editOut').onclick=()=>{
 const at=timelineClock(),start=settings().start;
 trim(at-start>=.25?start:Math.max(0,at-clipLength()),at);
};

function navigate(delta){const all=[...candidates,...bookmarks].sort((a,b)=>a.start-b.start);if(!all.length)return;const t=settings().start;const c=delta>0?all.find(c=>c.start>t+.001)||all[0]:all.findLast(c=>c.start<t-.001)||all.at(-1);trim(c.start,c.end);nativePlayback(c.start);}
$('editBack').onclick=()=>navigate(-1);$('editForward').onclick=()=>navigate(1);
function snapshot(){if(!source)return '';const s=settings();return JSON.stringify({path:source.path,revision:source.revision,start:s.start,end:s.end,layout,framing:s.framing,blur:s.blur,audio:s.audio,volume:s.volume,picture_zoom:s.picture_zoom,sound,sounds:s.sounds,cuts:s.cuts,cleaner:window.cleanerDraft?.(),segments:window.segmentState?.(),text_overlays:window.textOverlays?.()||[],image_reveals:window.imageReveals?.()||[],bookmarks,footage:s.footage,reveal:window.revealDraft?.(),captions:$('subtitleEnabled').checked&&subtitleKey===clipSubtitleKey(s)?subtitleDoc:null,mascot:window.mascotEdit?.get(),selectedClip:active,clips:candidates.map(({thumbnail,...rest})=>rest)});}
let pending=Promise.resolve(), queuedSave=null;
function save(name,state){
 pending=pending.catch(()=>{}).then(async()=>{
  savedEdits=await api('editor-projects',{name,edit:JSON.parse(state)});
  projectList();$('editStatus').textContent='Project saved locally.';
 }).catch(error=>{$('editStatus').textContent=error.message;throw error;});
 const operation=pending;
 operation.catch(()=>{});
 return operation;
}
function checkpoint(){if(restoring||!source||!valid())return;if(candidates[active]?.manual){const {start,end}=settings();Object.assign(candidates[active],{start,end});}const state=snapshot();if(state===saved)return;if(saved){past.push(saved);if(past.length>32)past.shift();}future=[];saved=state;autoSave();}
function flushQueuedSave(){
 clearTimeout(writeTimer);
 if(!queuedSave)return;
 const {name,state}=queuedSave;queuedSave=null;
 save(name,state);
}
function autoSave(){
 const name='Last edit · '+source.path;
 if(queuedSave&&queuedSave.name!==name)flushQueuedSave();
 clearTimeout(writeTimer);
 queuedSave={name,state:saved};
 writeTimer=setTimeout(flushQueuedSave,400);
}
window.flushStudioProject=async()=>{
 if(restoring||window.clipBlockDragging?.()||window.cleanerBoundaryDragging?.()||window.textEditRunning?.()||window.imageEditRunning?.())throw Error('Finish the active edit before updating.');
 if(source&&!valid())throw Error('Finish editing the clip timestamps before updating.');
 if(source&&snapshot()!==saved)checkpoint();
 await window.flushSubtitlesForRestart?.();
 flushQueuedSave();
 try{await pending;}catch{
  if(!source||!valid())throw Error('The project must save successfully before updating.');
  await save('Last edit · '+source.path,snapshot());
 }
};
function projectList(){const el=$('editProjects'),last=el.value;el.replaceChildren(...Object.keys(savedEdits).filter(n=>!n.startsWith('View preset · ')).map(n=>new Option(n,n)));if(savedEdits[last])el.value=last;const presets=$('editPresets'),prior=presets.value;presets.replaceChildren(...Object.keys(savedEdits).filter(n=>n.startsWith('View preset · ')).map(n=>new Option(n.slice(14),n)));if(savedEdits[prior])presets.value=prior;}
async function apply(d){const sameSource=source?.path===d.path,t=timelineClock(),selected=active,playing=!editVideo.paused;restoring=true;try{if(!source||d.path!==source.path)importResult(await api('import',{path:d.path}));if(JSON.stringify(d.revision)!==JSON.stringify(source.revision))throw Error('The source changed. Import it as a new edit.');
 layout=d.layout;document.querySelectorAll('.ratio-option').forEach(b=>{b.classList.toggle('active',b.dataset.layout===layout);b.setAttribute('aria-pressed',b.dataset.layout===layout);});$('framing').value=d.framing;$('blurStrength').value=d.blur??15;$('audio').value=d.audio;$('editVolume').value=d.volume;$('editPictureZoom').value=d.picture_zoom||1;sound=d.sound||null;window.restoreSounds?.(d.sounds);window.restoreCuts?.(d.cuts,d.cleaner);window.restoreSegments?.(d.segments??{cuts:d.manual_cuts||[]});bookmarks=d.bookmarks||[];candidates=d.clips||[];active=Number.isInteger(d.selectedClip)&&candidates[d.selectedClip]?d.selectedClip:-1;renderClips();setTimes(d.start,d.end);window.restoreTextOverlays?.(d.text_overlays);window.restoreImageReveals?.(d.image_reveals);$('footage').value=$('cinemaPanel').hidden?'entire':d.footage||'entire';
 const clipKey=clipSubtitleKey(settings());$('subtitleEnabled').checked=!!d.captions;
 if(d.captions)subtitleDocuments.set(clipKey,d.captions);
 subtitleKey=null;await updateSubtitleSelection();subtitleControls();
 window.restoreReveal?.(d.reveal);window.mascotEdit?.set(d.mascot);if(sameSource&&highlight){active=Number.isInteger(d.selectedClip)?d.selectedClip:selected<candidates.length?selected:-1;renderClips();syncRange();seekAbsolute(t);}else nativePlayback(sameSource?t:d.start,sameSource&&playing);saved=snapshot();tracks();}finally{restoring=false;}}
async function historyMove(from,to){
 if(!from.length||busy||restoring)return;
 const before=saved,target=from.at(-1);
 try{
  await apply(JSON.parse(target));
  from.pop();to.push(before);autoSave();controls();
 }catch(error){notice(error.message,true);}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)flushQueuedSave();});
window.addEventListener('pagehide',flushQueuedSave);
$('editUndo').onclick=()=>historyMove(past,future);$('editRedo').onclick=()=>historyMove(future,past);
$('editOpen').onclick=async()=>{if(busy)return;const d=savedEdits[$('editProjects').value];if(d)try{await apply(d);past=[];future=[];controls();}catch(e){notice(e.message,true);}};
const projectDialog=$('projectDialog'),projectName=$('projectName');
function projectInfo(){
 const name=projectName.value.trim(),exists=Object.hasOwn(savedEdits,name);
 $('projectConfirm').textContent=exists?'Update project':'Save';
 $('projectConfirm').disabled=!name||/^(Last edit|View preset) /i.test(name);
 $('projectInfo').textContent=exists?'This will replace the saved edits in this project.':'Your original video stays unchanged.';
}
projectName.oninput=projectInfo;
$('projectCancel').onclick=()=>projectDialog.close();
$('editSave').onclick=()=>{
 if(!source||busy||!valid())return;
 const choice=$('editProjects').value;
 projectName.value=savedEdits[choice]?.path===source.path&&!choice.startsWith('Last edit ')?choice:source.name;
 projectInfo();projectDialog.showModal();projectName.select();
};
$('projectForm').onsubmit=async event=>{
 event.preventDefault();
 const name=projectName.value.trim();
 if(!name||busy||$('projectConfirm').disabled)return;
 $('projectConfirm').disabled=true;
 try{
  await save(name,snapshot());
  $('editProjects').value=name;
  projectDialog.close();notice('Project saved: '+name);
 }catch(error){$('projectInfo').textContent=error.message;}
 finally{$('projectConfirm').disabled=false;}
};
$('editPreset').onclick=()=>{if(!source)return;const name=prompt('View preset name');if(name)save('View preset · '+name,snapshot());};
$('editApply').onclick=()=>{const v=savedEdits[$('editPresets').value];if(v&&source)apply({...JSON.parse(snapshot()),layout:v.layout,framing:v.framing,blur:v.blur,volume:v.volume,picture_zoom:v.picture_zoom}).then(autoSave);};
api('editor-projects',{}).then(d=>{savedEdits=d;projectList();}).catch(e=>$('editStatus').textContent=e.message);
const trackView=$('editTracksView');let visibleStart=0,visibleSpan=0;
let scrubbing=false;
window.timelineScrubbing=()=>scrubbing;
function bindScrub(bar,range,snap){
 bar.style.touchAction='none';
 bar.onpointerdown=e=>{
   if(!source||busy||e.button!==0)return;
   const overview=bar===$('timeline');
   if(overview)window.resetOverviewZoom();
   const limit=t=>overview?Math.max(0,Math.min(t,source.duration)):bounded(t);
   const [a,b]=range(),rect=bar.getBoundingClientRect(),unit=(b-a)/Math.max(1,rect.width);
   if(e.shiftKey&&bar.id==='previewFilmstrip'){
     const point=x=>Math.max(0,Math.min(source.duration,a+(x-rect.left)*unit));
     const marker=document.createElement('span');marker.className='manual-selection';bar.append(marker);
     const draw=v=>{const x=Math.min(e.clientX,v.clientX),y=Math.max(e.clientX,v.clientX);
       marker.style.left=Math.max(0,(x-rect.left)/rect.width*100)+'%';
       marker.style.width=Math.min(100,(y-x)/rect.width*100)+'%';};
     bar.setPointerCapture(e.pointerId);
     bar.onpointermove=draw;
     bar.onpointerup=bar.onpointercancel=bar.onlostpointercapture=v=>{
      marker.remove();bar.onpointermove=bar.onpointerup=bar.onpointercancel=bar.onlostpointercapture=null;
      if(v.type==='pointerup')window.selectHighlightRange?.(point(e.clientX),point(v.clientX));
     };
     return;
   }
   if(e.shiftKey&&bar===$('timeline')){shiftTo(a+(e.clientX-rect.left)*unit);syncRange();return;}
   const playing=!editVideo.paused;
   let lastX=e.clientX,target=limit(a+(lastX-rect.left)*unit),frame=0,factor=1;
   let scrubSeek=null;
   function flush(){
     frame=0;
     let t=target;
     if(snap&&$('editSnap').checked&&factor===1){
       const points=[settings().start,settings().end,...candidates.flatMap(c=>[c.start,c.end]),...(window.segmentPoints?.()||[])];
       t=points.find(p=>Math.abs(p-t)<4*unit)??t;
     }
     if(overview&&previewLocked&&bounded(t)!==t){
       if(scrubSeek===null)notice('Preview locked to this highlight. Choose Full Recording to seek outside it.');
       t=bounded(t);
     }
     if(scrubSeek!==t&&Math.abs(timelineClock()-t)>.000005){
      scrubSeek=t;seekTimeline(t);
     }
     window.updateFilmstripHead?.();window.overviewHead?.();
     $('totalTime').textContent=fmt(bounded(t),true)+' · '+Math.round(factor*100)+'% scrub speed';
   }
   function move(v){
     factor=Math.max(.01,Math.pow(.5,Math.max(0,v.clientY-rect.bottom)/40));
     target=limit(target+(v.clientX-lastX)*unit*factor);lastX=v.clientX;
     if(!frame)frame=requestAnimationFrame(flush);
   }
   function end(v){
     if(v.type==='pointerup')move(v);
     cancelAnimationFrame(frame);flush();scrubbing=false;
     bar.onpointermove=bar.onpointerup=bar.onpointercancel=bar.onlostpointercapture=null;
     if(overview)window.centerTimeline?.(timelineClock());
     if(playing&&target<bounds()[1])editVideo.play().catch(()=>{});
   }
   scrubbing=true;editVideo.pause();bar.setPointerCapture(e.pointerId);flush();bar.onpointermove=move;
   bar.onpointerup=bar.onpointercancel=bar.onlostpointercapture=end;
 };
}
bindScrub($('timeline'),()=>[0,source.duration],false);
function tracks(){if(window.clipBlockDragging?.()||window.cleanerBoundaryDragging?.()||!source)return;window.drawOverview?.();showTimelineZoom();visibleSpan=source.duration/zoom;visibleStart=Math.max(0,Math.min(settings().start-visibleSpan/4,source.duration-visibleSpan));visibleStart=window.timelineOrigin?.(visibleStart,visibleSpan)??visibleStart;window.drawPreviewTimeline?.(visibleStart,visibleSpan);window.drawShortTrack?.(visibleStart,visibleSpan);window.drawImageRevealTrack?.(visibleStart,visibleSpan);window.drawSoundTrack?.(visibleStart,visibleSpan);window.paintSegments?.();if(!$('editTracks').open)return;trackView.replaceChildren();
 const s=settings(),captions=typeof subtitleDoc==='object'?subtitleDoc?.words||[]:[],cues=window.mascotEdit?.active()?window.mascotEdit.visibleEvents():[];
 const lanes=[['Video',[...candidates.filter(c=>c.start!==s.start||c.end!==s.end),...bookmarks,...(hasHighlightRange(s)?[{start:s.start,end:s.end,title:'Selected range'}]:[])]],['Effects',[{start:s.start,end:s.end,title:layout+' · '+s.framing},...(s.reveal?[{start:s.start+s.reveal.time,end:Math.min(s.end,s.start+s.reveal.time+s.reveal.duration),title:s.reveal.freeze?'Reveal · freeze '+s.reveal.freeze_duration+' s':'Reveal'}]:[])]],['Subtitles',captions.map(w=>({start:s.start+w.start,end:s.start+w.end,title:w.text}))],['Mascot',cues.map(({event:c,i})=>({start:s.start+c.t,end:s.start+c.t+(c.actorId==='flick'?window.flickMascot.duration(c.pose):1),i}))],['Audio',[]],['Sound FX',[...(sound?[{start:s.start+sound.time,end:s.start+sound.time+.18,title:sound.type}]:[]),...s.sounds.map(c=>({start:s.start+c.time,end:s.start+c.time+.3,title:c.name}))]]];
 for(const [label,items] of lanes){const line=document.createElement('div'),name=document.createElement('span'),bar=document.createElement('div');line.className='edit-lane';name.textContent=label;line.append(name,bar);trackView.append(line);
 const time=e=>visibleStart+Math.max(0,Math.min(1,(e.clientX-bar.getBoundingClientRect().left)/bar.clientWidth))*visibleSpan;
 bindScrub(bar,()=>[visibleStart,visibleStart+visibleSpan],true);
 // Original-time items can legitimately coincide. Give each a separate visible row.
 const rowEnds=[];
 for(const item of items.slice().sort((a,b)=>a.start-b.start)){const l=Math.max(0,(item.start-visibleStart)/visibleSpan),r=Math.min(1,(item.end-visibleStart)/visibleSpan);if(r<=l)continue;const mark=document.createElement('i');mark.style.left=l*100+'%';mark.style.width=(r-l)*100+'%';mark.title=item.title||fmt(item.start);
 let row=rowEnds.findIndex(end=>end<=l);
 if(row<0)row=rowEnds.length;
 rowEnds[row]=r;
 mark.style.top=(row*24)+'px';mark.style.height='23px';mark.style.minWidth='0';
 if(item.title==='Selected range')mark.style.background='var(--accent)';
 bar.style.height=Math.max(28,rowEnds.length*24)+'px';bar.append(mark);
 if(label==='Mascot')mark.onpointerdown=e=>{
  e.stopPropagation();mark.setPointerCapture(e.pointerId);
  const points=window.timelineSnapPoints?.()||[],length=item.end-item.start;
  let at=item.start;
  const update=v=>{
   const next=Math.max(s.start,Math.min(s.end-length,time(v)));
   [at]=window.snapTimelineRange?.(next,next+length,null,visibleSpan/bar.clientWidth,points,s.start,s.end)||[next];
   mark.style.left=(at-visibleStart)/visibleSpan*100+'%';
  };
  mark.onpointermove=update;
  mark.onpointerup=v=>{update(v);window.clearTimelineSnap?.();window.mascotEdit.move(item.i,at-s.start);checkpoint();tracks();};
  mark.onpointercancel=()=>{window.clearTimelineSnap?.();tracks();};
 } ;}
 } if(visibleSample)drawWindowSample(visibleSample); }
function maxTimelineZoom(){return Math.max(1,(source?.duration||0)/2);}
function showTimelineZoom(){
 const control=$('editZoom'),max=maxTimelineZoom();
 control.value=max===1?0:Math.round(1000*Math.log(zoom)/Math.log(max));
 control.setAttribute('aria-valuetext',fmt(source.duration/zoom,true)+' visible');
}
$('editTracks').ontoggle=tracks;
$('editZoom').oninput=()=>{if(!source)return;zoom=maxTimelineZoom()**(Number($('editZoom').value)/1000);window.centerTimeline?.(timelineClock());};
function drawWindowSample({at,d}){
 const lanes=trackView.querySelectorAll('.edit-lane>div');
 if(!lanes.length||at<visibleStart||at>visibleStart+visibleSpan)return;
 const img=new Image();img.src='data:image/jpeg;base64,'+d.image;img.style.left=(at-visibleStart)/visibleSpan*100+'%';lanes[0].append(img);
 const wave=document.createElement('canvas');wave.width=192;wave.height=28;const ctx=wave.getContext('2d');
 ctx.fillStyle='#78cab5';d.levels.forEach((v,i)=>ctx.fillRect(i*2,14-v*14,2,Math.max(1,28*v)));
 wave.style.left=(at-visibleStart)/visibleSpan*100+'%';wave.style.width=(d.end-d.start)/visibleSpan*100+'%';lanes[4].append(wave);
}
$('editSample').onclick=async()=>{
 if(!source||busy)return;
 const at=Math.floor(absoluteClock()),k=[source.id,at,settings().audio].join('/'),ticket=++windowTicket;
 try{
  let d=samples.get(k);
  if(!d){await window.finishTimelineSampling?.();if(busy)return;d=await api('editor-window',{source:source.id,at,audio:settings().audio});if(ticket!==windowTicket)return;samples.set(k,d);if(samples.size>12)samples.delete(samples.keys().next().value);}
  visibleSample={at,d};tracks();
 }catch(e){notice(e.message,true);}
};
document.addEventListener('change',()=>{if(source&&(direct||liveProxy)){geometry();markSubtitlePreview(settings());lastPreview=JSON.stringify(settings());}checkpoint();tracks();});
function syncRange(){
 if(!source||!valid())return;
 const t=bounded(absoluteClock());
 if(highlight&&!direct&&(bakedStart!==settings().start||proxyEnd!==settings().end))nativePlayback(t);
 else if(Math.abs(t-absoluteClock())>.01)seekAbsolute(t);
 lastPreview=JSON.stringify(settings());markSubtitlePreview(settings());geometry();refresh();
}
document.addEventListener('click',e=>{
 if(e.target.closest('.clip')){selectHighlight();checkpoint();tracks();}
 else if(e.target.closest('.ratio-option,.adjust-btn')){syncRange();checkpoint();tracks();}
});
 for(const id of ['start','end'])$(id).addEventListener('change',()=>{syncRange();checkpoint();tracks();});
$('editVolume').oninput=()=>editVideo.volume=+$('editVolume').value;
document.addEventListener('keydown',e=>{if(e.defaultPrevented||!source||busy||e.target.closest('input,select,textarea,dialog,[contenteditable]'))return;if(e.code==='Space'&&!e.target.closest('a,.preview-actions button,#frameFolder')){e.preventDefault();playToggle();}if(['ArrowLeft','ArrowRight'].includes(e.key)&&e.target.closest('.editor')){e.preventDefault();step(e.key==='ArrowLeft'?-1:1);}if(e.key===',')step(-1);if(e.key==='.')step(1);if(e.ctrlKey&&e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?$('editRedo').click():$('editUndo').click();}});
new ResizeObserver(geometry).observe(editPlayer);
window.editorOriginal=()=>original;

editVideo.addEventListener('timeupdate',()=>{if(direct&&highlight&&!editVideo.paused&&editVideo.currentTime>=settings().end){editVideo.pause();seekAbsolute(settings().end);}});
$('audio').addEventListener('change',()=>{if(source){if(highlight)proxy(absoluteClock());else nativePlayback(absoluteClock());}});

function editorRatio(v){return (direct||liveProxy)&&!original?(layout==='vertical'?9/16:16/9):(v.videoWidth/v.videoHeight||16/9);}
$('editWidth').oninput=()=>document.querySelector('.workspace').style.setProperty('--library-width',$('editWidth').value+'%');
$('editPictureZoom').oninput=()=>{if(!source)return;if(!direct&&!liveProxy)nativePlayback(absoluteClock());geometry();};
$('framing').addEventListener('change',()=>{if(source)syncRange();});

function scheduleSound(){
 if(tone){try{tone.stop();}catch{}tone=null;}
 if(!sound||!soundCtx||original||editVideo.paused)return;
 const delay=(sound.time-relativeClock())/editVideo.playbackRate;
 if(delay<0)return;
 const start=soundCtx.currentTime+delay,end=start+.18/editVideo.playbackRate;
 tone=soundCtx.createOscillator();const gain=soundCtx.createGain();
 tone.frequency.value=sound.type==='Chime'?880:330;
 gain.gain.setValueAtTime(.125,start);gain.gain.setValueAtTime(.125,start+.04/editVideo.playbackRate);gain.gain.linearRampToValueAtTime(0,end);
 tone.connect(gain);gain.connect(soundCtx.destination);tone.start(start);tone.stop(end);
}
$('editSoundSet').onclick=()=>{if(!valid())return;soundCtx??=new AudioContext();if(!editVideo.paused)soundCtx.resume();sound={type:$('editSound').value,time:Math.min(settings().end-settings().start-.01,Math.max(0,relativeClock()))};checkpoint();tracks();scheduleSound();};
$('editSoundClear').onclick=()=>{sound=null;checkpoint();tracks();scheduleSound();};
for(const event of ['playing','pause','seeking','seeked','ratechange','waiting','emptied'])editVideo.addEventListener(event,()=>{if(sound&&!soundCtx)soundCtx=new AudioContext();if(event==='playing')soundCtx?.resume();else if(event==='pause'||event==='emptied')soundCtx?.suspend();scheduleSound();});
window.editorSound=()=>sound;

const mediaLabel=document.createElement('label');mediaLabel.textContent='Media library';
const mediaSelect=document.createElement('select');mediaSelect.id='editMedia';mediaLabel.append(mediaSelect);
$('clips').before(mediaLabel);mediaSelect.onchange=()=>{if(!busy&&recentMedia.has(mediaSelect.value))importResult(recentMedia.get(mediaSelect.value));};

document.addEventListener('keydown',e=>{
 if(e.defaultPrevented||!source||busy||e.ctrlKey||e.metaKey||e.altKey||e.target.closest('input,select,textarea,dialog,[contenteditable]'))return;
 const id={i:'editIn',o:'editOut',s:'editSplit',f:'editFull',delete:'segmentDelete'}[e.key.toLowerCase()];
 if(id&&$(id)&&!$(id).disabled){e.preventDefault();$(id).click();}
});

$('editInspector').oninput=()=>document.querySelector('.workspace').style.setProperty('--properties-width',$('editInspector').value+'%');
editVideo.addEventListener('play',()=>{if(direct&&highlight&&source&&(editVideo.currentTime<settings().start||editVideo.currentTime>=settings().end))seekAbsolute(settings().start);});

editVideo.addEventListener('seeking',()=>{if(direct&&highlight&&valid()){const t=editVideo.currentTime,clamped=bounded(t);if(Math.abs(t-clamped)>.001)seekAbsolute(clamped);}});

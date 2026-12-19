'use strict';
const $=id=>document.getElementById(id), token=document.querySelector('meta[name=studio-token]').content;
let libraryState=null, libraryPending=false, aiRetryJob=null, aiMoreJob=null;
let source=null, busy=false, ready=false, layout='horizontal', candidates=[], active=-1, lastPreview=null;
const api=async(path,data,signal)=>{
 const r=await fetch('/api/'+path,{signal,method:data===undefined?'GET':'POST',
  headers:{'X-Studio-Token':token,'Content-Type':'application/json'},...(data===undefined?{}:{body:JSON.stringify(data)})});
 const payload=await r.json().catch(()=>null);
 if(!r.ok||!payload)throw Object.assign(Error(payload?.error||'Studio could not read the response.'),{status:r.status});
 return payload;
};
async function readJobStatus(id){
 const deadline=Date.now()+90000;
 let delay=450;
 for(;;){
  try{return await api('job/'+id,undefined,AbortSignal.timeout(8000));}
  catch(error){
   if(Date.now()>=deadline||error.status>=400&&error.status<500&&error.status!==408&&error.status!==429)throw error;
   $('jobMessage').textContent='Connection interrupted. Reconnecting to this job…';
   await new Promise(resolve=>setTimeout(resolve,delay));delay=Math.min(4000,delay*2);
  }
 }
}
function notice(text,error=false){$('notice').textContent=text;$('notice').className='notice'+(error?' error':'');$('notice').hidden=!text;}
function fmt(t,ms=false){t=Math.max(0,Number(t)||0);let v=Math.round(t*(ms?1000:1)),seconds=Math.floor(v/(ms?1000:1));let h=Math.floor(seconds/3600),m=Math.floor(seconds/60)%60,s=seconds%60;return (h?String(h).padStart(2,'0')+':':'')+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0')+(ms?'.'+String(v%1000).padStart(3,'0'):'');}
function parse(t){const parts=t.trim().split(':');if(parts.length>3||parts.some(x=>!/^\d+(\.\d+)?$/.test(x)))return NaN;return parts.reduce((a,b)=>a*60+Number(b),0);}
function settings(){return {sounds:window.placedSounds?.()||[],cuts:window.editCuts?.()||[],manual_cuts:window.manualCuts?.()||[],manual_edit:parse($('end').value)-parse($('start').value)>300||candidates[active]?.manual===true,blur:Number($('blurStrength').value),reveal:window.revealConfig?.()||null,sound:window.editorSound?.()||null,picture_zoom:Number($('editPictureZoom')?.value??1),volume:Number($('editVolume')?.value??1),source:source?.id,start:parse($('start').value),end:parse($('end').value),layout,framing:$('framing').value,audio:$('audio').value,footage:$('cinemaPanel').hidden?'entire':$('footage').value};}
function clipLength(){return Number($('length').value==='custom'?$('customLength').value:$('length').value);}
$('length').onchange=()=>{$('customLengthField').hidden=$('length').value!=='custom';};
// The full recording is a usable editing range, even before a highlight exists.
function hasHighlightRange(s=settings()){
 return !!source&&(!!candidates[active]||s.start>0||s.end<source.duration-.0006);
}
function valid(){const s=settings();return source&&Number.isFinite(s.start)&&Number.isFinite(s.end)&&s.start>=0&&s.end<=source.duration+.0006&&s.end-s.start>=.25;}
let activeJobKind=null,activeJobId=null;
function controls(){if(typeof subtitleControls==='function')subtitleControls();$('aiRetry').disabled=busy||!aiRetryJob;$('aiMoreButton').disabled=busy||!aiMoreJob;$('aiFields').disabled=busy;$('aiSetup').disabled=busy;$('profile').disabled=busy||libraryPending||!libraryState;$('libraryOpen').disabled=busy||libraryPending||!libraryState;$('general').disabled=busy||libraryPending;for(const id of ['pick','importPath','path'])$(id).disabled=busy||!ready;for(const id of ['scan','start','end','framing','audio','length','count'])$(id).disabled=busy||!source;$('scan').disabled ||= !libraryState||libraryPending;document.querySelectorAll('.ratio-option,.adjust-btn,.clip').forEach(b=>b.disabled=!source||(busy&&(!b.classList.contains('clip')||activeJobKind!=='preview')));for(const id of ['preview','export'])$(id).disabled=busy||!valid();if(typeof cinemaControls==='function')cinemaControls();window.cleanerControls?.();window.assistantControls?.();window.shortTextControls?.();window.imageRevealControls?.();window.segmentControls?.();}
function refresh(){if(typeof updateSubtitleSelection==='function')updateSubtitleSelection();const s=settings(),ok=valid();$('duration').textContent=ok?fmt(window.segmentDuration?.(s)??s.end-s.start,true):'—';$('totalTime').textContent=source?fmt(s.start)+' / '+fmt(source.duration):'00:00 / 00:00';$('timeline').setAttribute('aria-valuemax',source?source.duration:0);$('timeline').setAttribute('aria-valuenow',ok?s.start:0);$('selection').hidden=!ok||!hasHighlightRange(s);$('selection').style.left=ok?(s.start/source.duration*100)+'%':'0';$('selection').style.width=ok?((s.end-s.start)/source.duration*100)+'%':'0';$('resolution').textContent=layout==='vertical'?'1080 × 1920':'1920 × 1080';$('framing').querySelector('[value=blur]').disabled=layout!=='vertical';$('blurField').hidden=layout!=='vertical'||s.framing!=='blur';$('frameHint').textContent=s.framing==='blur'&&layout==='vertical'?'Sharp footage over a blurred copy of the same frame.':s.framing!=='crop'?'Keeps the entire recording visible with black padding if needed.':'Fills the frame by cropping the edges. Check your HUD in preview.';$('previewState').textContent=lastPreview?(JSON.stringify(s)===lastPreview?'PREVIEW READY':'PREVIEW OUTDATED'):'NO PREVIEW';controls();}
function setTimes(a,b){$('start').value=fmt(a,true);$('end').value=fmt(b,true);refresh();}
function clearPreview(){const v=$('video');v.pause();v.removeAttribute('src');v.load();v.hidden=true;$('placeholder').hidden=false;lastPreview=null;}
function renderClips(){const root=$('clips');root.replaceChildren();$('candidateCount').textContent=candidates.length+' CLIPS';if(!candidates.length){const e=document.createElement('div');e.className='empty';e.textContent='No candidate clips. You can set timestamps manually.';root.append(e);return;}(window.assistantClipOrder?.(candidates)||candidates.map((clip,index)=>({clip,index}))).forEach(({clip:c,index:i})=>{const b=document.createElement('button');b.className='clip'+(active===i?' active':'');const top=document.createElement('div');top.className='clip-top';const title=document.createElement('strong');title.textContent=c.general_fallback?'General Mode suggestion':c.title||'Highlight '+String(i+1).padStart(2,'0');const score=document.createElement('span');score.className='score';score.textContent=(c.ai?'Relevance ':'')+c.score+' / 100';top.append(title);if(!c.manual)top.append(score);const time=document.createElement('small');time.textContent=fmt(c.start)+' → '+fmt(c.end);const why=document.createElement('small');why.textContent=c.reasons.join(' · ');b.append(top,time,why);const aiRating=window.assistantClipRating?.(c);if(aiRating)b.append(aiRating);if(c.ai)aiClipDetails(b,c);b.onclick=()=>{if(busy&&activeJobKind!=='preview')return;active=i;setTimes(c.start,c.end);renderClips();notice('');};root.append(b);if(c.ai)root.append(voteControls(c));});controls();}
function importResult(s){if(s.cancelled)return;source=s;document.dispatchEvent(new Event('recordingchange'));clearRecovery();if(typeof loadCinematics==='function'&&!$('cinemaPanel').hidden)loadCinematics();$('markers').replaceChildren();candidates=[];active=-1;clearPreview();$('output').hidden=true;$('bars').replaceChildren();$('filename').textContent=s.name;$('metadata').textContent=fmt(s.duration)+'  ·  '+s.width+' × '+s.height+'  ·  '+s.fps+' fps  ·  '+s.audio.length+' audio track(s)';$('audio').replaceChildren();s.audio.forEach((a,i)=>{const o=document.createElement('option');o.value=a.index;o.textContent='Track '+(i+1)+(a.title?' · '+a.title:'')+' ('+[a.language,a.channels+' ch',a.default?'default':''].filter(Boolean).join(', ')+')';$('audio').append(o);});const none=document.createElement('option');none.value='none';none.textContent='No audio';$('audio').append(none);const preferred=s.audio.find(a=>a.default);if(preferred)$('audio').value=preferred.index;setTimes(0,s.duration);renderClips();notice('Recording imported. Scan for highlights or set your own clip.');if(typeof editorImport==='function')editorImport();}
async function importFile(usePicker){if(busy)return;busy=true;controls();notice('');try{importResult(await api(usePicker?'pick':'import',usePicker?{}:{path:$('path').value.trim().replace(/^"|"$/g,'')}));}catch(e){notice(e.message,true);}finally{busy=false;refresh();}}
function showTiming(state,start,measure){
  const now=performance.now();
  const match=state.message.match(/(Evaluating|Additional search|Inspecting scene group|Reviewing candidate) (\d+)\s*\/\s*(\d+)/);
  if(match&&measure.phase!==match[1]){measure.phase=match[1];measure.start=now;measure.index=Number(match[2]);}
  const completed=match?Number(match[2])-measure.index:0;
  const left=completed>0&&state.state==='running'?(now-measure.start)*(Number(match[3])-Number(match[2])+1)/completed:null;
  const scope=measure.phase==='Inspecting scene group'?' in scene pass':'';
  $('aiTiming').textContent=`Elapsed ${fmt((now-start)/1000)} · ${left==null?'Estimating remaining time':`About ${fmt(left/1000)} remaining${scope}`}`;
}
async function job(kind,data,done){
 if(busy)return;
 busy=true;activeJobKind=kind;controls();notice('');
 $('progress').hidden=false;$('progressBar').value=0;
 $('percent').textContent='0%';$('jobMessage').textContent='Starting';
 const started=performance.now(),measure={};
 const assistant=['thumbnail-ai','rank-ai','compare-ai','verify-match-ai'].includes(kind);
 const aiJob=assistant||['ai','ai-retry','ai-more'].includes(kind);
 const exportJob=['export','mascot','cleaner-export'].includes(kind);
 $('aiTiming').hidden=!aiJob&&!exportJob;
 const timing=state=>{
  if(exportJob)window.exportTiming?.(started,state.progress);
  else if(assistant)$('aiTiming').textContent='Elapsed '+fmt((performance.now()-started)/1000);
  else if(aiJob)showTiming(state,started,measure);
 };
 timing({message:''});
 try{
  await Promise.all([window.finishTimelineSampling?.(),window.finishTextSampling?.()]);
  const {job:id}=await api(kind,data);
  activeJobId=id;
  if(kind==='preview'&&window.hasQueuedHighlight?.())await api('ai-cancel',{job:id});
  if(typeof followActivity==='function')followActivity(id);
  if(aiJob||exportJob||(kind==='preview'&&data.quality)){
   const cancel=$('aiCancel');
   cancel.hidden=false;cancel.textContent=exportJob?'Cancel export':kind==='preview'?'Cancel preview':'Cancel analysis';cancel.disabled=false;
   cancel.onclick=async()=>{
    try{cancel.disabled=true;await api(kind==='cleaner-export'?'cleaner-cancel':'ai-cancel',{job:id});}
    catch(error){notice(error.message,true);cancel.disabled=false;}
   };
  }
  let state;
  do{
   await new Promise(resolve=>setTimeout(resolve,400));
   state=await readJobStatus(id);
   if(typeof activityJobStatus==='function')activityJobStatus(state);
   $('progressBar').value=state.progress;$('percent').textContent=state.progress+'%';
   $('jobMessage').textContent=state.message;timing(state);
  }while(state.state==='running');
  if(state.state==='cancelled'){notice(state.message);return;}
  if(state.state!=='done')throw Error(state.message);
  if(kind!=='preview'||!window.hasQueuedHighlight?.())done(state.result,id);
 }catch(error){notice(error.message,true);}
 finally{
  busy=false;activeJobKind=null;activeJobId=null;
  $('aiCancel').hidden=true;$('progress').hidden=true;refresh();
  if(kind==='preview')window.runQueuedHighlight?.();
 }
}
$('studioClose').onclick=async()=>{
  if(busy&&!confirm('Close Studio and stop the current job?'))return;
  try{await api('shutdown',{});ready=false;$('studioClose').disabled=true;controls();notice('Studio closed. You can close this tab.');}
  catch(error){notice(error.message,true);}
};
$('pick').onclick=()=>importFile(true);$('importPath').onclick=()=>importFile(false);$('path').onkeydown=e=>{if(e.key==='Enter'&&!busy&&ready)importFile(false);};$('folder').onclick=async()=>{try{await api('open-folder',{});}catch(e){notice(e.message,true);}};
$('scan').onclick=()=>{clearRecovery();job(libraryState.active==='ai'?'ai':'analyze',{source:source.id,profile:currentGame()?.refs.some(r=>r.kind==='positive')?libraryState.active:'general',seconds:clipLength(),natural_ending:$('naturalEnding').checked,excluded_regions:window.excludedRegions?.()||[],count:Number($('count').value),footage:$('cinemaPanel').hidden?'entire':$('footage').value,audio:$('audio').value,...(libraryState.active==='ai'?aiInputs():{})},showResults);};
function clearRecovery(){aiRetryJob=null;aiMoreJob=null;$('aiRecovery').hidden=true;$('aiMore').hidden=true;}
$('aiMoreButton').onclick=()=>job('ai-more',{job:aiMoreJob},(r,id)=>showResults(r,id,true));
$('aiRetry').onclick=()=>job('ai-retry',{job:aiRetryJob},showResults);
function showResults(r,id,continuing=false){const preserve=continuing&&candidates.some(c=>c.ai),selected=preserve?candidates[active]?.id:null;candidates=[...r.clips,...(r.fallback_clips||[]),...candidates.filter(c=>c.manual)];active=preserve?candidates.findIndex(c=>c.ai&&c.id===selected):candidates.length?0:-1;$('bars').replaceChildren();drawEvents(r.events||[]);r.timeline.forEach(p=>{const i=document.createElement('i');i.style.height=Math.max(3,p.score)+'%';$('bars').append(i);});if(active>=0&&!preserve)setTimes(candidates[active].start,candidates[active].end);renderClips();notice(r.ai?`${r.clips.filter(c=>c.ai).length} AI suggestions · ${r.model||'General Mode fallback'} · ${r.cache_hits} cached items reused${r.shortlisted!=null?' · '+r.shortlisted+' shortlisted · '+r.screenshots+' screenshots sent':''}${r.fallback?' · '+r.fallback:''}`:r.events?`${r.events.length} detected event(s) · ${candidates.length} suggested clip(s).`:r.low_signal?'Low activity detected. These are weak candidates; review manually.':`Found ${candidates.length} candidate clip(s). Select a clip and preview it.`);
  if(active>=0&&!preserve){checkpoint();tracks();}
  clearRecovery();
  if(r.shortfall){
    aiMoreJob=r.search?.can_continue?id:null;
    $('aiShortfall').textContent=r.shortfall;
    $('aiMoreButton').hidden=!aiMoreJob;
    $('aiMore').hidden=false;
  }
  if(r.failed?.length||r.analysis_error){
    aiRetryJob=id;
    $('aiRecoverySummary').textContent=r.analysis_error||`${r.failed.length} AI evaluations could not be completed. Available highlights are shown below.`;
    $('aiFailures').replaceChildren(...(r.failed||[]).map(f=>{const li=document.createElement('li');li.textContent=`${f.stage} ${f.index} · ${fmt(f.start,true)}–${fmt(f.end,true)}`;return li;}));
    $('aiRecovery').hidden=false;
  }
}
for(const id of ['start','end'])$(id).oninput=()=>{active=-1;renderClips();refresh();};
$('audio').onchange=()=>{refresh();if(candidates.length)notice('Audio track changed. Rescan to rank highlights using this track.');};$('framing').onchange=refresh;
document.querySelectorAll('.ratio-option').forEach(b=>b.onclick=()=>{layout=b.dataset.layout;document.querySelectorAll('.ratio-option').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b));});refresh();});
function shiftTo(t){if(!source||busy)return;const s=settings(),len=valid()&&hasHighlightRange(s)?s.end-s.start:Math.min(source.duration,clipLength());let start=Math.max(0,Math.min(source.duration-len,t));active=-1;setTimes(start,start+len);renderClips();}
document.querySelectorAll('.adjust-btn').forEach(b=>b.onclick=()=>shiftTo((parse($('start').value)||0)+Number(b.dataset.offset)));
$('preview').onclick=()=>{if(!valid())return;const s=settings();job('preview',s,r=>displayPreview(r,s));};
function displayPreview(r,s){if(typeof editorBaked==='function')editorBaked(s);const v=$('video');v.src='/media/'+r.media;if(typeof markSubtitlePreview==='function')markSubtitlePreview(s);v.hidden=false;$('placeholder').hidden=true;lastPreview=JSON.stringify(s);frameCaptureControls();notice('Preview ready. Adjust timestamps or export when satisfied.');}
async function exportEdited(full=false){
 if(!valid()||busy)return;
 const s=settings();
 try{
  s.subtitle_enabled=await prepareSubtitleExport(s);
  s.text_overlays=window.textOverlays?.()||[];
  s.image_reveals=window.imageReveals?.()||[];
  if(full){
   const offset=s.start;
   s.subtitle_range=[s.start,s.end];
   s.start=0;s.end=source.duration;s.manual_edit=true;s.footage='entire';
   if(s.sound)s.sound={...s.sound,time:s.sound.time+offset};
   if(s.reveal)s.reveal={...s.reveal,time:s.reveal.time+offset};
   s.sounds=s.sounds.map(c=>({...c,time:c.time+offset}));
   s.text_overlays=s.text_overlays.map(layer=>layer.whole?{...layer,whole:false,start:offset,end:s.subtitle_range[1]}:layer);
  }
  if(window.mascotEdit?.active())await window.mascotEdit.export(s);
  else await job('export',s,displayExport);
 }catch(e){notice(e.message,true);}
}
$('export').onclick=()=>exportEdited();
function displayExport(r){const root=$('output');root.replaceChildren();const title=document.createElement('strong');title.textContent='Export complete ✓';const info=document.createElement('div');info.textContent=r.name+' · '+(r.size/1048576).toFixed(1)+' MB';const a=document.createElement('a');a.href='/download/'+r.media;a.download=r.name;a.textContent='Save another copy';root.append(title,info,a);root.hidden=false;notice('Saved to '+r.path);}
api('status').then(r=>{ready=r.ready;$('studioVersion').textContent='V'+r.version+' / LOCAL';$('dependencyNotice').textContent=r.dependency_message||'';$('dependencyNotice').hidden=!r.dependency_message;$('engine').textContent='';const i=document.createElement('i');$('engine').append(i,document.createTextNode(r.ready?'Engine ready':'FFmpeg missing'));$('engine').classList.toggle('ready',r.ready);if(!r.ready)notice(r.message,true);controls();}).catch(e=>notice(e.message,true));

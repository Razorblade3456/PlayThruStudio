'use strict';

let cinematicRows=[],reviewDirty=false,cinemaLoading=false;

function syncCinemaReference(state){
  const select=$('cinemaReference'),current=select.value;
  select.replaceChildren(new Option('No game profile',''),...state.games.filter(g=>g.refs.length).map(g=>new Option(g.name,g.id)));
  if([...select.options].some(o=>o.value===current))select.value=current;
}

function paintRegions(root,rows,duration){
  root.replaceChildren();
  for(const row of rows){
    const marker=document.createElement('i');
    marker.className=row.approved?'region approved':'region proposed';
    marker.style.left=100*row.start/duration+'%';
    marker.style.width=100*(row.end-row.start)/duration+'%';
    marker.title=(row.approved?'Approved':'Suggested')+' · '+fmt(row.start)+'–'+fmt(row.end);
    root.append(marker);
  }
}

function refreshReview(){
  const count=cinematicRows.filter(r=>r.approved).length;
  $('cinemaSummary').textContent=source?cinematicRows.length+' regions · '+count+' approved'+(reviewDirty?' · unsaved':''):'Import a recording';
  if(source)paintRegions($('cinemaTimeline'),cinematicRows,source.duration);
  cinemaControls();
}

function cinemaControls(){
  const blocked=busy||!source||cinemaLoading;
  for(const id of ['cinemaDetect','cinemaReference','footage'])$(id).disabled=blocked;
  $('cinemaAdd').disabled=blocked||!valid();
  $('cinemaSave').disabled=blocked||!reviewDirty;
  $('cinemaCombine').disabled=blocked||reviewDirty||!cinematicRows.some(r=>r.approved);
  $('cinemaRows').inert=blocked;
  $('captureFrame').disabled=busy||$('video').hidden||$('video').readyState<2;
  if(reviewDirty&&$('footage').value!=='entire')$('scan').disabled=true;
}

function paintCinemaRows(){
  const root=$('cinemaRows');
  root.replaceChildren();
  cinematicRows.forEach((row,index)=>{
    const line=document.createElement('article');
    const approved=document.createElement('input');
    approved.type='checkbox';approved.checked=row.approved;approved.setAttribute('aria-label','Approve cinematic '+(index+1));
    approved.onchange=()=>{row.approved=approved.checked;reviewDirty=true;refreshReview();};
    line.append(approved);
    const times={};
    for(const key of ['start','end']){
      const input=document.createElement('input');
      input.type='text';input.inputMode='decimal';input.value=fmt(row[key],true);
      input.setAttribute('aria-label',key+' cinematic '+(index+1));
      input.onchange=()=>{
        const value=parse(input.value);
        if(!Number.isFinite(value)){ $('cinemaMessage').textContent='Enter a timestamp such as 00:25.500.';input.value=fmt(row[key],true);return;}
        row[key]=value;reviewDirty=true;refreshReview();
      };
      times[key]=input;line.append(input);
    }
    const preview=document.createElement('button');
    preview.className='secondary';preview.textContent='Preview';
    preview.onclick=()=>{
      const s={...settings(),start:row.start,end:row.end,footage:'entire',cinematic_preview:true};
      if(s.start<0||s.end-s.start<.25||s.end>source.duration+.0006){$('cinemaMessage').textContent='Correct the start and end times before previewing.';return;}
      job('preview',s,(result)=>{setTimes(s.start,s.end);displayPreview(result,settings());});
    };
    const remove=document.createElement('button');
    remove.className='secondary';remove.textContent='Remove';
    remove.onclick=()=>{cinematicRows.splice(index,1);reviewDirty=true;paintCinemaRows();};
    const reason=document.createElement('small');reason.textContent=row.reason;
    line.append(preview,remove,reason);root.append(line);
  });
  refreshReview();
}

async function loadCinematics(){
  cinematicRows=[];reviewDirty=false;$('footage').value='entire';paintCinemaRows();
  const id=source.id;cinemaLoading=true;cinemaControls();
  try{
    const result=await api('cinematics-load',{source:id});
    if(source.id!==id)return;
    cinematicRows=result.regions;paintCinemaRows();
    $('cinemaMessage').textContent=result.saved?'Saved cinematic review loaded.':'Detect cutscenes or add a range from the editor.';
  }catch(error){if(source.id===id)$('cinemaMessage').textContent=error.message;}
  finally{if(source.id===id){cinemaLoading=false;controls();}}
}

$('cinemaDetect').onclick=()=>{
  if(cinematicRows.length&&!confirm('Replace the open cinematic review with new suggestions? Your saved review stays until you save again.'))return;
  job('cinematics',{source:source.id,audio:$('audio').value,reference:$('cinemaReference').value},result=>{
    cinematicRows=result.regions;reviewDirty=true;paintCinemaRows();
    $('cinemaMessage').textContent=(cinematicRows.length?'Review and approve the suggested regions.':'No clear cinematic regions were found. You can add a range from the editor.')+' · '+result.cache_hits+' cached items reused';
  });
};
$('cinemaAdd').onclick=()=>{
  const {start,end}=settings();
  cinematicRows.push({start,end,approved:false,reason:'Manual region'});
  reviewDirty=true;paintCinemaRows();
};
$('cinemaSave').onclick=async()=>{
  cinemaLoading=true;cinemaControls();
  try{
    const result=await api('cinematics-save',{source:source.id,regions:cinematicRows});
    cinematicRows=result.regions;reviewDirty=false;clearRecovery();paintCinemaRows();
    if($('footage').value!=='entire')changeFootage();
    $('cinemaMessage').textContent='Review saved. Approved regions are available for scoped highlights and combined export.';
  }catch(error){$('cinemaMessage').textContent=error.message;}
  finally{cinemaLoading=false;controls();}
};
$('cinemaCombine').onclick=()=>job('combine',{source:source.id,audio:$('audio').value},displayExport);
function changeFootage(){
  clearRecovery();candidates=[];active=-1;
  $('bars').replaceChildren();drawEvents([]);renderClips();controls();
  if(reviewDirty&&$('footage').value!=='entire')notice('Save your cinematic review to use this highlight source.');
}
$('footage').onchange=changeFootage;
$('video').addEventListener('loadeddata',cinemaControls);
$('captureFrame').onclick=()=>{
  const video=$('video'),canvas=document.createElement('canvas');
  canvas.width=video.videoWidth;canvas.height=video.videoHeight;
  canvas.getContext('2d').drawImage(video,0,0);
  canvas.toBlob(blob=>{
    if(!blob)return;
    const url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=(source?.name||'PlayThru').replace(/\.[^.]+$/,'')+'-frame.png';
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  },'image/png');
};


function updateCinemaVisibility(){
  const show=$('showCinematics').checked;
  $('cinemaPanel').hidden=$('footageField').hidden=$('cinemaTimeline').hidden=!show;
  if(show&&source)loadCinematics();
  else if(!show){$('footage').value='entire';cinematicRows=[];reviewDirty=false;$('cinemaTimeline').replaceChildren();}
}
$('showCinematics').onchange=()=>{
  localStorage.setItem('playthru.showCinematics',String($('showCinematics').checked));
  updateCinemaVisibility();
};
$('showCinematics').checked=localStorage.getItem('playthru.showCinematics')==='true';
updateCinemaVisibility();

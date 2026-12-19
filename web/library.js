'use strict';
let imageKind="positive";
let editing = null, queue = [], drag = null, revision = 0;
const currentGame = () => libraryState?.games.find(g => g.id === libraryState.active);
const fullRect = () => [0, 0, 1, 1];

function drawEvents(events) {
  const root = $('markers');
  root.replaceChildren();
  for (const event of events) {
    const mark = document.createElement('i');
    mark.style.left = (100 * event.t / source.duration) + '%';
    mark.title = event.label + ' · ' + fmt(event.t,true) + ' · ' + Math.round(100*event.score) + '%';
    root.append(mark);
  }
}

function closeEditor() {
  $('pairForm').hidden=true;
  editing = null;
  drag = null;
  queue = [];
  $('refEditor').hidden = true;
  $('files').value = '';
}

async function display(state) {
  if(state.active==='ai')state={...state,active:'general'};
  const previous = libraryState?.active;
  libraryState = state;
  const selected=$('aiReference').value;
  $('aiReference').replaceChildren(new Option('No game profile',''),...state.games.filter(g=>g.refs.some(r=>r.kind!=='negative')).map(g=>new Option(g.name,g.id)));
  if([...$('aiReference').options].some(o=>o.value===selected))$('aiReference').value=selected;
  if(typeof syncCinemaReference==='function')syncCinemaReference(state);
  window.cleanerProfiles?.(state);
  const version = ++revision;
  const game = currentGame();
  $('profile').replaceChildren(new Option('General Mode','general'), ...state.games.map(g=>new Option(g.name,g.id)));
  $('profile').value = state.active;
  $('modeHint').textContent = game ? (game.refs.some(r=>r.kind!=='negative') ? 'Scanning with '+game.name+' · '+game.refs.filter(r=>r.kind!=='negative').length+' highlights to find' : game.name+' · Using movement, scene changes and audio until you add a positive reference.') : 'General Mode · movement, scene changes and audio';
  const aiMode=state.active==='ai';
  $('profile').closest('.modes').dataset.mode=aiMode?'ai':game?'reference':'general';
  $('aiPanel').hidden=!aiMode;
  $('libraryOpen').hidden=aiMode;
  $('count').parentElement.hidden=aiMode;
  $('scan').textContent=aiMode?'Analyze video':'Find Highlights';
  if(aiMode)$('modeHint').textContent='AI Agent · local visual and dialogue interpretation';
  $('general').hidden = !game || game.refs.some(r=>r.kind!=='negative');
  $('generalHint').hidden = !!game||aiMode;
  $('length').parentElement.hidden = false;
  $('gameTools').hidden = !game;
  $('renameGame').disabled = $('deleteGame').disabled = !game;
  $('gameName').value = game?.name || '';
  if (previous !== state.active) {
    clearRecovery();
    closeEditor();
    const selected=candidates[active];
    candidates=candidates.filter(c=>c.manual);active=candidates.indexOf(selected);drawEvents([]); $('bars').replaceChildren(); renderClips();
  }
  controls();
  $('pairForm').hidden=true;$('videoReference').hidden=true;
  if (!game) return;
  $('gameTitle').textContent = game.name+' references';
  for (const k of ['before','after']) $(k).value=game.settings[k];
  $('threshold').value=Number((game.settings.threshold*100).toFixed(8));
  $('signals').checked=game.settings.signals;
  const list=$('refList');
  list.replaceChildren();
  for(const [kind,title] of [['positive','Find Moments'],['negative','Remove Footage']]){
   const group=document.createElement('section'),heading=document.createElement('h3');heading.textContent=title;group.append(heading);list.append(group);
   const add=document.createElement('button');
   add.textContent=kind==='negative'?'Match Image':'Add Image';
   add.onclick=()=>run(async()=>{
    const files=await api('choose-media',{kind:'image',contents:true,multiple:true});
    if(!files.length)return;
    imageKind=kind;$('videoReference').hidden=true;closeEditor();queue=files;await nextFile();
   });
   group.append(add);
   if(kind==='negative'){
    const videos=document.createElement('button');
    const audio=document.createElement('button'),pair=document.createElement('button');
    audio.textContent='Match Audio';
    audio.title='Recommended for recurring music in videos or audio files';
    audio.onclick=()=>run(async()=>{
     const [path]=await api('choose-media',{kind:'audio'});
     if(!path)return;
     const name=prompt('Audio label (include Intro, Outro or Credits to color matches)',path.split(/[\\/]/).pop().replace(/\.[^.]+$/,''));
     if(name==null)return;
     $('libraryError').textContent='Preparing audio fingerprint...';
     await display(await api('match-reference',{method:'audio',profile:game.id,path,name}));
     $('libraryError').textContent='Audio reference saved.';
    });
    pair.textContent='Match Start & End';
    pair.onclick=()=>run(async()=>{
     const [startImage]=await api('choose-media',{kind:'image'});
     if(!startImage)return;
     const [endImage]=await api('choose-media',{kind:'image'});
     if(!endImage)return;
     closeEditor();$('videoReference').hidden=true;
     const form=$('pairForm');form.hidden=false;
     $('pairLabel').textContent=startImage.split(/[\\/]/).pop()+' to '+endImage.split(/[\\/]/).pop();
     $('pairName').value='';$('pairLength').value='';
     $('pairSave').onclick=()=>run(async()=>{
      if(!$('pairLength').reportValidity())return;
      await display(await api('match-reference',{method:'pair',profile:game.id,startImage,endImage,
       expected:$('pairLength').value,name:$('pairName').value}));
      $('libraryError').textContent='Start and end saved.';
     });
     form.scrollIntoView({block:'nearest'});
    });
    group.append(audio,pair);
    videos.textContent='Other video options';
    videos.onclick=()=>run(async()=>{
     closeEditor();
     $('videoReference').hidden=false;
     $('saveRange').disabled=!source||!valid();
     $('sequencePath').value=$('sequenceName').value='';
     $('savedVideos').hidden=true;
     $('videoReference').scrollIntoView({block:'nearest'});
     const available=(await api('sequences',{})).filter(v=>!game.videos.some(r=>r.id===v.id));
     $('sequenceList').replaceChildren(...available.map(v=>new Option(v.name,v.id)));
     $('savedVideos').hidden=!available.length;
    });
    group.append(videos);
    for(const video of game.videos){
     const card=document.createElement('article'),label=document.createElement('strong'),remove=document.createElement('button');
     label.textContent=video.label;
     remove.textContent='Unlink';
     remove.onclick=()=>run(()=>mutate({action:'unlinkVideo',id:video.id}));
     card.append(label,remove);group.append(card);
    }
   }
   for (const ref of game.refs.filter(r=>(r.kind||'positive')===kind)) {
    const card=document.createElement('article'), img=document.createElement('img'), name=document.createElement('strong');
    img.alt=ref.label+' crop'; name.textContent=ref.label;
    const edit=document.createElement('button'), del=document.createElement('button');
    edit.textContent='Edit'; del.textContent='Delete';
    edit.onclick=()=>run(async()=>{
      closeEditor();
      const result=await api('reference/'+ref.id+'/image');
      await editImage(result.image,ref);
    });
    del.onclick=()=>run(async()=>{
      if (confirm('Delete reference '+ref.label+'?')) {
        closeEditor();
        await mutate({action:'deleteRef',id:ref.id});
      }
    });
    card.append(img,name,edit,del); group.append(card);
    api('reference/'+ref.id+'/thumb').then(r=>{if(version===revision)img.src=imageURL(r.image);}).catch(()=>{img.alt='Missing thumbnail';});
   }
  }
}

function imageURL(raw) {
  const mime=raw.startsWith('/9j/')?'jpeg':raw.startsWith('UklGR')?'webp':'png';
  return 'data:image/'+mime+';base64,'+raw;
}

async function run(fn) {
  if(libraryPending||busy)return;
  libraryPending=true; controls();
  $('library').classList.add('pending');
  $('libraryError').textContent='';
  try { await fn(); }
  catch(e) {
    if($('library').open)$('libraryError').textContent=e.message;
    else notice(e.message,true);
    if(libraryState)$('profile').value=libraryState.active;
  }
  finally { libraryPending=false; $('library').classList.remove('pending'); controls(); }
}

async function mutate(fields) {
  await display(await api('library',{game:libraryState.active,...fields}));
}
$('profile').onchange=()=>run(()=>mutate({action:'select',game:$('profile').value}));
$('general').onclick=()=>run(()=>mutate({action:'select',game:'general'}));
$('libraryOpen').onclick=()=>{ $('libraryError').textContent=''; $('library').showModal(); };
$('closeLibrary').onclick=()=>$('library').close();
$('library').onclose=closeEditor;
$('createGame').onclick=()=>run(()=>mutate({action:'create',name:$('gameName').value}));
$('renameGame').onclick=()=>run(()=>mutate({action:'rename',name:$('gameName').value}));
$('deleteGame').onclick=()=>run(async()=>{if(confirm('Delete '+currentGame().name+' and its references?'))await mutate({action:'delete'});});
$('saveSettings').onclick=()=>run(async()=>{
  if(!$('threshold').reportValidity())return;
  await mutate({action:'settings',before:$('before').valueAsNumber,after:$('after').valueAsNumber,threshold:$('threshold').valueAsNumber/100,signals:$('signals').checked});
  $('libraryError').textContent='Settings saved.';
});

async function editImage(raw,ref,filename='') {
  const img=new Image(); img.src=imageURL(raw); await img.decode();
  editing={raw,img,id:ref?.id,crop:ref?.crop.slice()||fullRect(),region:ref?.region.slice()||fullRect(),
    details:structuredClone(ref?.cleaner_options?.details||[]),ignore:structuredClone(ref?.cleaner_options?.ignore||[])};
  $('refTestScore').textContent='';$('refTestImage').hidden=true;$('testRef').disabled=!source;
  $('eventLabel').value=ref?.label||'';$('refKind').value=ref?.kind||imageKind;$('refSensitivity').value=ref?.sensitivity==null?'':Number((ref.sensitivity*100).toFixed(8));
  $('editingFile').textContent=filename||ref.label;
  $('rectTool').value='crop';$('refAdvanced').open=false;
  $('refMatchArea').value=editing.crop.every((value,i)=>value===fullRect()[i])?'automatic':'object';
  $('refEditor').hidden=false;
  $('refCalibration').open=false;$('calibrationMatches').value='';$('calibrationGameplay').value='';
  $('calibrationStatus').textContent='';$('calibrationResults').replaceChildren();$('applyCalibration').hidden=true;
  referenceTools();
  const canvas=$('cropCanvas'), ratio=Math.min(1,1100/img.width);
  canvas.width=Math.max(1,Math.round(img.width*ratio)); canvas.height=Math.max(1,Math.round(img.height*ratio));
  paint();
}
async function nextFile() {
  if(!queue.length){closeEditor();return;}
  const file=queue.shift();
  await editImage(file.encoded||await referenceFile(file),null,file.name);
}
async function referenceFile(file){
  if(file.size>12*1024**2)throw Error('Choose a screenshot under 12 MB.');
  const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Cannot read screenshot.'));r.readAsDataURL(file);});
  return url.split(',')[1];
}
$('attachVideo').onclick=()=>run(()=>mutate({action:'linkVideo',id:$('sequenceList').value}));
$('files').onchange=()=>run(async()=>{$('videoReference').hidden=true;const files=Array.from($('files').files);closeEditor();queue=files;await nextFile();});
$('cancelRef').onclick=closeEditor;
$('testRef').onclick=async()=>{
  if(!source||!editing||busy)return;
  const current=editing,button=$('testRef');button.disabled=true;
  try{
    await window.finishTimelineSampling?.();
    const r=await api('reference-test',{source:source.id,time:Math.max(0,Math.min(source.duration-.01,absoluteClock())),
      image:current.raw,crop:current.crop,region:current.region,preset:$('cleanerPreset').value});
    if(editing===current){
      $('refTestScore').textContent=Math.round(r.score*1000)/10+'% at '+fmt(r.time,true);
      if(r.image){$('refTestImage').src='data:image/jpeg;base64,'+r.image;$('refTestImage').hidden=false;}
    }
  }catch(e){$('refTestScore').textContent=e.message;}
  finally{button.disabled=!source||!editing;}
};
$('saveRef').onclick=()=>run(async()=>{
  if(!$('refSensitivity').checkValidity()){
    $('refAdvanced').open=true;$('refSensitivity').reportValidity();return;
  }
  const {raw,id,crop,region,details,ignore}=editing;
  await mutate({action:'saveRef',id,crop,region,kind:$('refKind').value,sensitivity:$('refSensitivity').value===''?'':$('refSensitivity').valueAsNumber/100,
    cleaner_options:{details,ignore},label:$('eventLabel').value,...(!id&&{image:raw})});
  editing=null; $('refEditor').hidden=true;
  await nextFile();
});
$('refMatchArea').onchange=()=>{
  if(!editing)return;
  $('rectTool').value='crop';
  if($('refMatchArea').value==='automatic')editing.crop=fullRect();
  referenceTools();paint();
};
function referenceTools(){
  const negative=$('refKind').value==='negative';
  $('negativeReferenceTools').hidden=$('negativeAreaTools').hidden=!negative;
  $('refMatchHint').textContent=$('refMatchArea').value==='object'
    ?'Draw around a logo, symbol or artwork that stays visible as the rest of the screen changes.'
    :negative?'Uses the whole screenshot as the example. Matches stable images and checks the screen layout, shapes and patterns when text or animations change.'
    :'Uses the whole screenshot. Choose Match selected object to look for a HUD icon or other small detail.';
  $('refCalibration').hidden=!editing?.id;
  for(const option of $('rectTool').options)if(['detail','ignore'].includes(option.value))option.hidden=!negative;
  if(!negative&&['detail','ignore'].includes($('rectTool').value))$('rectTool').value='crop';
  if(editing)$('negativeAreaSummary').textContent=editing.details.length+' distinctive areas · '+editing.ignore.length+' ignored areas';
}
$('refKind').onchange=()=>{referenceTools();paint();};
$('clearNegativeAreas').onclick=()=>{editing.details=[];editing.ignore=[];referenceTools();paint();};
$('calibrateRef').onclick=()=>run(async()=>{
  const current=editing,profile=currentGame().id;
  const positives=Array.from($('calibrationMatches').files),negatives=Array.from($('calibrationGameplay').files);
  if(!positives.length||!negatives.length||positives.length+negatives.length>12){
    throw Error('Choose at least one match and one gameplay image, up to 12 examples total.');
  }
  $('calibrationStatus').textContent='Testing the saved reference against your examples…';
  $('applyCalibration').hidden=true;$('calibrationResults').replaceChildren();
  const examples=[];
  for(const [files,wanted] of [[positives,true],[negatives,false]]){
    for(const file of files){
      const result=await api('cleaner-calibrate',{profile,reference:current.id,
        preset:$('cleanerPreset').value,image:await referenceFile(file)});
      examples.push({name:file.name,wanted,...result});
    }
  }
  if(editing!==current)return;
  const bestUnwanted=Math.max(.45,...examples.filter(e=>!e.wanted&&e.verified).map(e=>e.review_score));
  const wanted=examples.filter(e=>e.wanted);
  const weakestWanted=Math.min(...wanted.map(e=>e.review_score));
  const saved=examples[0].threshold;
  const suggested=saved>=bestUnwanted+.03&&saved<=weakestWanted-.03?saved:
    Math.min(.99,Math.max(.50,Math.round((bestUnwanted+weakestWanted)*50)/100));
  const usable=wanted.every(e=>e.verified)&&weakestWanted-bestUnwanted>=.06&&suggested>bestUnwanted;
  const threshold=usable?suggested:examples[0].threshold;
  $('calibrationStatus').textContent=usable?'Suggested minimum match percentage '+Math.round(threshold*100)+'%. Use it, then save the reference.'
    :'These examples do not separate reliably. Try a more distinctive area or a separate animation reference.';
  $('calibrationResults').replaceChildren(...examples.map(e=>{
    const row=document.createElement('li');
    const detected=e.verified&&e.review_score>=threshold;
    row.textContent=e.name+' · '+(detected===e.wanted?'Pass':'Fail')+' · '+(detected?'Match':'Keep')+' · '+e.reason;
    return row;
  }));
  if(usable){
    $('applyCalibration').hidden=false;
    $('applyCalibration').onclick=()=>{$('refSensitivity').value=Math.round(threshold*100);$('applyCalibration').hidden=true;};
  }
});
function paint() {
  if(!editing)return;
  const c=$('cropCanvas'),ctx=c.getContext('2d');
  ctx.drawImage(editing.img,0,0,c.width,c.height);
  for(const key of ['region','crop']){
    const [x,y,w,h]=editing[key];ctx.strokeStyle=key==='region'?'#73f2b1':'#b398ff';ctx.lineWidth=3;
    ctx.strokeRect(x*c.width,y*c.height,w*c.width,h*c.height);
  }
  if($('refKind').value==='negative'){
    for(const [kind,areas,color] of [['detail',editing.details,'#6ce0cb'],['ignore',editing.ignore,'#efad75']]){
      ctx.strokeStyle=color;
      for(const [x,y,w,h] of editing.preview?.kind===kind?[...areas,editing.preview.rect]:areas){
        ctx.strokeRect(x*c.width,y*c.height,w*c.width,h*c.height);
      }
    }
  }
}
function point(e){
  const r=$('cropCanvas').getBoundingClientRect();
  return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(n=>Math.max(0,Math.min(1,n)));
}
const canvas=$('cropCanvas');
canvas.onpointerdown=e=>{drag=point(e);canvas.setPointerCapture(e.pointerId);};
canvas.onpointermove=e=>{
  if(!drag||!editing)return;
  const [x,y]=point(e),[a,b]=drag;
  const kind=$('rectTool').value,rect=[Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y)];
  if(kind==='detail'||kind==='ignore')editing.preview={kind,rect};
  else editing[kind]=rect;
  paint();
};
canvas.onpointerup=e=>{
  canvas.onpointermove(e);drag=null;
  if($('rectTool').value==='crop'&&editing){$('refMatchArea').value='object';referenceTools();}
  if(!editing?.preview)return;
  const {kind,rect}=editing.preview;
  const areas=kind==='detail'?editing.details:editing.ignore;
  if(rect[2]>=.02&&rect[3]>=.02&&areas.length<6)areas.push(rect);
  delete editing.preview;referenceTools();paint();
};
canvas.onpointercancel=()=>{drag=null;if(editing){delete editing.preview;paint();}};
run(async()=>display(await api('library')));


'use strict';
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
  editing = null;
  drag = null;
  queue = [];
  $('refEditor').hidden = true;
  $('files').value = '';
}

async function display(state) {
  const previous = libraryState?.active;
  libraryState = state;
  const selected=$('aiReference').value;
  $('aiReference').replaceChildren(new Option('No game profile',''),...state.games.filter(g=>g.refs.some(r=>r.kind!=='negative')).map(g=>new Option(g.name,g.id)));
  if([...$('aiReference').options].some(o=>o.value===selected))$('aiReference').value=selected;
  if(typeof syncCinemaReference==='function')syncCinemaReference(state);
  window.cleanerProfiles?.(state);
  const version = ++revision;
  const game = currentGame();
  $('profile').replaceChildren(new Option('General Mode','general'), new Option('AI Agent','ai'), ...state.games.map(g=>new Option(g.name,g.id)));
  $('profile').value = state.active;
  $('modeHint').textContent = game ? (game.refs.some(r=>r.kind!=='negative') ? 'Scanning with '+game.name+' · '+game.refs.filter(r=>r.kind!=='negative').length+' positive references' : game.name+' has no references. Add a screenshot or use General Mode.') : 'General Mode · movement, scene changes and audio';
  const aiMode=state.active==='ai';
  $('profile').closest('.modes').dataset.mode=aiMode?'ai':game?'reference':'general';
  $('aiPanel').hidden=!aiMode;
  $('libraryOpen').hidden=aiMode;
  $('count').parentElement.hidden=aiMode;
  $('scan').textContent=aiMode?'Analyze video':'✦  Scan recording';
  if(aiMode)$('modeHint').textContent='AI Agent · local visual and dialogue interpretation';
  $('general').hidden = !game || game.refs.length>0;
  $('generalHint').hidden = !!game||aiMode;
  $('length').parentElement.hidden = false;
  $('gameTools').hidden = !game;
  $('renameGame').disabled = $('deleteGame').disabled = !game;
  $('gameName').value = game?.name || '';
  if (previous !== state.active) {
    clearRecovery();
    closeEditor();
    candidates=[]; active=-1; drawEvents([]); $('bars').replaceChildren(); renderClips();
  }
  controls();
  if (!game) return;
  $('gameTitle').textContent = game.name+' references';
  for (const k of ['before','after','threshold']) $(k).value=game.settings[k];
  $('signals').checked=game.settings.signals;
  const list=$('refList');
  list.replaceChildren();
  for(const [kind,title] of [['positive','Positive References'],['negative','Negative References']]){
   const group=document.createElement('section'),heading=document.createElement('h3');heading.textContent=title;group.append(heading);list.append(group);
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
  await mutate({action:'settings',before:$('before').valueAsNumber,after:$('after').valueAsNumber,threshold:$('threshold').valueAsNumber,signals:$('signals').checked});
  $('libraryError').textContent='Settings saved.';
});

async function editImage(raw,ref,filename='') {
  const img=new Image(); img.src=imageURL(raw); await img.decode();
  editing={raw,img,id:ref?.id,crop:ref?.crop.slice()||fullRect(),region:ref?.region.slice()||fullRect()};
  $('refTestScore').textContent='';$('refTestImage').hidden=true;$('testRef').disabled=!source;
  $('eventLabel').value=ref?.label||'';$('refKind').value=ref?.kind||'positive';$('refSensitivity').value=ref?.sensitivity??'';
  $('editingFile').textContent=filename||ref.label;
  $('rectTool').value='crop'; $('refEditor').hidden=false;
  const canvas=$('cropCanvas'), ratio=Math.min(1,1100/img.width);
  canvas.width=Math.max(1,Math.round(img.width*ratio)); canvas.height=Math.max(1,Math.round(img.height*ratio));
  paint();
}
async function nextFile() {
  if(!queue.length){closeEditor();return;}
  const file=queue.shift();
  if(file.size>12*1024**2)throw Error('Choose a screenshot under 12 MB.');
  const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(Error('Cannot read screenshot.'));r.readAsDataURL(file);});
  await editImage(url.split(',')[1],null,file.name);
}
$('files').onchange=()=>run(async()=>{const files=Array.from($('files').files);closeEditor();queue=files;await nextFile();});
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
  const {raw,id,crop,region}=editing;
  await mutate({action:'saveRef',id,crop,region,kind:$('refKind').value,sensitivity:$('refSensitivity').value,label:$('eventLabel').value,...(!id&&{image:raw})});
  editing=null; $('refEditor').hidden=true;
  await nextFile();
});
function paint() {
  if(!editing)return;
  const c=$('cropCanvas'),ctx=c.getContext('2d');
  ctx.drawImage(editing.img,0,0,c.width,c.height);
  for(const key of ['region','crop']){
    const [x,y,w,h]=editing[key];ctx.strokeStyle=key==='region'?'#73f2b1':'#b398ff';ctx.lineWidth=3;
    ctx.strokeRect(x*c.width,y*c.height,w*c.width,h*c.height);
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
  editing[$('rectTool').value]=[Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y)];
  paint();
};
canvas.onpointerup=e=>{canvas.onpointermove(e);drag=null;};
canvas.onpointercancel=()=>{drag=null;};
run(async()=>display(await api('library')));


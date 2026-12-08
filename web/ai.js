'use strict';
const aiCategories=['Emotional Moments','Goated / Epic Moments','Funny Moments','Action Moments','Cinematic Moments','Relaxing Moments','Powerful Dialogue','Custom'];
const aiRatings=['Love It','Decent','Skip'];
let aiPreferences=[],setupBusy=false;
for(const category of aiCategories){
  const label=document.createElement('label'),box=document.createElement('input');
  box.type='checkbox';box.value=category;box.checked=category==='Emotional Moments';
  label.append(box,category);$('aiCategories').append(label);
}
const hybridPresets={Express:[10,2],Fast:[20,3],Balanced:[40,4]};
function syncHybrid(){
  const preset=hybridPresets[$('aiPreset').value];
  $('hybridAdvanced').hidden=!preset;
  $('aiMethod').textContent=preset?'Hybrid AI screens the full recording and reviews shortlisted moments. Lightweight screening can miss important scenes.':'Deep Analysis samples the full recording for broader coverage.';
  if(preset){$('aiCandidates').value=preset[0];$('aiFrames').value=preset[1];}
}
$('aiPreset').onchange=syncHybrid;
syncHybrid();
function aiInputs(){
  return {low_memory:$('aiLowMemory').checked,content:$('aiContent').value,preset:$('aiPreset').value,duration:$('aiDuration').valueAsNumber,
    candidate_count:$('aiCandidates').valueAsNumber,frame_count:$('aiFrames').valueAsNumber,speech_mode:$('aiSpeech').value,reference:$('aiReference').value,
    count:$('aiCount').valueAsNumber,instructions:$('aiInstructions').value,
    categories:[...document.querySelectorAll('#aiCategories :checked')].map(b=>b.value)};
}
function aiClipDetails(button,c){
  const img=document.createElement('img');img.src='data:image/jpeg;base64,'+c.thumbnail;img.alt='Sampled video frame';
  const info=document.createElement('small');info.textContent='AI interpretation · '+c.category+' · '+(c.end-c.start).toFixed(1)+'s';
  button.prepend(img,info);
  if(c.dialogue){const d=document.createElement('small');d.textContent='Transcript · '+c.dialogue;button.append(d);}
}
function voteControls(c){
  const wrap=document.createElement('div');wrap.className='feedback';
  for(const rating of aiRatings){
    const b=document.createElement('button');b.className='secondary';b.textContent=rating;
    b.setAttribute('aria-pressed',String(aiPreferences.find(x=>x.id===c.id)?.rating===rating));
    b.onclick=async()=>{
      try{
        const r=await api('ai-config',{action:'feedback',id:c.id,title:c.title,category:c.category,rating});
        aiPreferences=r.feedback;wrap.replaceWith(voteControls(c));
      }catch(e){notice(e.message,true);}
    };wrap.append(b);
  }
  return wrap;
}
const gib=n=>n==null?'unknown':(n/1073741824).toFixed(1)+' GiB';
async function refreshSetup(){
  const s=await api('ai-status');aiPreferences=s.feedback;
  const h=s.hardware;
  $('aiHealth').textContent=['Python: '+s.python,h.cpu+' · '+h.threads+' threads',gib(h.ram)+' RAM',
    ...h.gpus.map(g=>g.name+' · '+gib(g.vram)+' VRAM'),s.running?'Ollama '+s.version:s.installed?'Ollama installed · start the server':'Ollama unavailable',
    s.missing.length?'Missing packages: '+s.missing.join(', '):'Python packages installed',s.whisper?'Whisper Small installed':'Whisper Small missing',
    ...s.loaded.map(m=>m.name+' · '+(m.size_vram?gib(m.size_vram)+' loaded in VRAM':'CPU allocation'))].join('\n');
  $('aiModel').replaceChildren(new Option('Preset default',''),...s.models.map(x=>new Option(x,x)));
  if(s.model&&!s.models.includes(s.model))$('aiModel').add(new Option(s.model+' (missing)',s.model));
  $('aiModel').value=s.model;$('aiStorage').value=s.storage;
  $('aiVotes').replaceChildren();
  for(const v of s.feedback){
    const row=document.createElement('div'),name=document.createElement('strong');
    name.textContent=v.title+' · '+v.category;row.append(name,voteControls(v));$('aiVotes').append(row);
  }
  if(!s.feedback.length)$('aiVotes').textContent='No ratings yet.';
}
async function setupAction(fn){
  if(setupBusy)return;
  setupBusy=true;
  const buttons=[...$('aiDialog').querySelectorAll('button')];
  buttons.forEach(b=>b.disabled=true);$('aiSetupMessage').textContent='Working…';
  try{const message=await fn();await refreshSetup();$('aiSetupMessage').textContent=message||'';}
  catch(e){$('aiSetupMessage').textContent=e.message;}
  finally{buttons.forEach(b=>b.disabled=false);setupBusy=false;}
}
$('aiSetup').onclick=()=>{$('aiDialog').showModal();setupAction(async()=>'');};
$('aiClose').onclick=()=>$('aiDialog').close();
$('aiDialog').addEventListener('cancel',e=>{if(setupBusy)e.preventDefault();});
$('aiDialog').onclose=()=>{if(candidates.some(c=>c.ai))renderClips();};
$('aiRefresh').onclick=()=>setupAction(async()=>'Checks updated.');
$('aiSave').onclick=()=>setupAction(async()=>{await api('ai-config',{action:'settings',model:$('aiModel').value,storage:$('aiStorage').value});return 'Settings saved.';});
$('aiReset').onclick=()=>{if(confirm('Clear all local clip ratings?'))setupAction(async()=>{await api('ai-config',{action:'reset'});return 'Preferences reset.';});};
$('aiProbe').onclick=()=>setupAction(async()=>{
  const model=$('aiModel').value||(['Express','Fast'].includes($('aiPreset').value)?'qwen3-vl:2b-instruct':'qwen3-vl:4b-instruct');
  const r=await api('ai-probe',{model});
  return model+' · text '+(r.text_ok?'passed':'failed')+' · image '+(r.image_ok?'passed':'failed')+' · '+r.seconds+'s · '+r.tokens_per_second+' tokens/s · '+gib(r.vram)+' in VRAM / '+gib(r.size)+' loaded.';
});
document.querySelectorAll('[data-download]').forEach(b=>b.onclick=()=>{
  if(confirm(b.textContent+' to this computer?'))setupAction(async()=>{await api('ai-install',{model:b.dataset.download,approved:true});return 'Model installed.';});
});


let resourcePolling=false;
async function updateAiResources(){
  if($('aiPanel').hidden||resourcePolling)return;
  resourcePolling=true;
  try{
    const r=await api('ai-resources'), model=r.loaded[0];
    const stage=$('progress').hidden?'Idle':$('jobMessage').textContent;
    const whisper=stage.includes('Transcribing audio')&&!model;
    const processor=model?(model.vram?model.vram>=model.size?'GPU':'CPU + GPU':'CPU'):whisper?'CPU INT8':'Idle';
    $('aiResources').textContent=[gib(r.available)+' RAM available',r.gpu_used!=null?gib(r.gpu_used)+' dedicated GPU used':r.ollama?gib(r.loaded.reduce((a,m)=>a+(m.vram||0),0))+' model VRAM':'VRAM unavailable',
      model?.name||(whisper?'Whisper Small':r.ollama?'No AI model loaded':'Ollama unavailable'),processor,stage].join(' · ');
  }catch(e){$('aiResources').textContent=e.message;}
  finally{resourcePolling=false;}
}
setInterval(updateAiResources,1200);

'use strict';
(()=>{
 const button=document.createElement('button'),dialog=document.createElement('dialog');
 button.textContent='Sound Library';button.className='secondary';$('libraryOpen').after(button);
 dialog.innerHTML='<header><h2>Sound Library</h2><button id="soundsClose">Close</button></header><label>Import sounds<input id="soundsImport" type="file" accept=".mp3,.wav,.ogg,.m4a" multiple></label><div class="cinema-tools"><label>Search sounds<input id="soundSearch" type="search"></label><label class="subtitle-toggle"><input id="soundFavorites" type="checkbox"> Favorites</label></div><audio id="soundAudition" controls hidden></audio><p id="soundStatus" role="status" class="hint"></p><div id="soundList"></div>';
 document.body.append(dialog);
 const extraction=document.createElement('details');extraction.className='sound-extraction';
 extraction.innerHTML=`<summary>Extract Audio from Video</summary>
 <label>Video path<input id="soundVideoPath" placeholder="Paste the path to an MP4, MKV or MOV"></label>
 <div class="cinema-tools"><button id="soundVideoOpen">Open video path</button><button id="soundVideoPick">Browse videos</button></div>
 <div id="soundVideoFields" hidden><p id="soundVideoInfo"></p><div class="cinema-tools">
 <label>Start (seconds)<input id="soundVideoStart" type="number" min="0" step=".001"></label>
 <label>End (seconds)<input id="soundVideoEnd" type="number" min=".05" step=".001"></label>
 <label>Sound name<input id="soundVideoName" maxlength="80"></label>
 <button id="soundVideoPreview">Preview selection</button><button id="soundVideoSave" class="primary">Extract WAV</button>
 </div></div>`;
 $('soundsImport').parentElement.after(extraction);
 let video=null,extracting=false;
 async function extract(action){
  if(extracting)return;
  extracting=true;
  const buttons=[...extraction.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
  try{
   if(action==='open'||action==='pick'){
    const selected=await api('sound-video',action==='pick'?{}:{path:$('soundVideoPath').value.trim().replace(/^"|"$/g,'')});
    if(selected.cancelled)return;
    if(!selected.audio.length)throw Error('This recording has no audio tracks.');
    video=selected;$('soundVideoFields').hidden=false;
    $('soundVideoInfo').textContent=selected.name+' · '+fmt(selected.duration,true);
    $('soundVideoStart').value=0;$('soundVideoEnd').value=Math.min(30,selected.duration).toFixed(3);
    $('soundVideoName').value=selected.name.replace(/\.[^.]+$/,'').slice(0,80);
   }else if(video){
    const data={source:video.id,start:$('soundVideoStart').valueAsNumber,end:$('soundVideoEnd').valueAsNumber};
    if(action==='preview'){
     const result=await api('sound-audition',data),player=$('soundAudition');
     player.src='/media/'+result.media;player.hidden=false;await player.play();
    }else{
     entries=await api('sound-library',{...data,action:'extract',name:$('soundVideoName').value});
     draw();$('soundStatus').textContent='WAV saved to Sound Library.';
    }
   }
  }catch(error){$('soundStatus').textContent=error.message;}
  finally{extracting=false;buttons.forEach(b=>b.disabled=false);}
 }
 for(const [suffix,action] of [['Open','open'],['Pick','pick'],['Preview','preview'],['Save','save']])
  $('soundVideo'+suffix).onclick=()=>{
   $('soundStatus').textContent='';
   if(action==='open'&&!$('soundVideoPath').value.trim()){$('soundStatus').textContent='Paste a video path or choose Browse videos.';return;}
   extract(action);
  };
 const placed=document.createElement('div');$('audioSettings').append(placed);
 const track=document.createElement('div');track.className='short-track sound-track';track.hidden=true;
 track.setAttribute('aria-label','Sound effects track');$('previewFilmstrip').after(track);
 let entries=[],cues=[],scheduled=new Map(),prior=-1;
 const picker=$('editSound'),soundsPanel=$('audioSettings');
 const builtIn=[{id:'Chime',name:'Chime'},{id:'Tap',name:'Tap'}];
 const usage={};
 function readUsage(counts){
  for(const [id,count] of Object.entries(counts))usage[id]=Math.max(usage[id]||0,count);
  updatePicker();
 }
 function updatePicker(){
  const selected=picker.value;
  const sounds=[...builtIn,...entries].sort((a,b)=>a.name.localeCompare(b.name));
  const score=id=>Number(usage[id])||0;
  const common=sounds.filter(item=>score(item.id)>0).sort((a,b)=>score(b.id)-score(a.id)).slice(0,5);
  function group(label,items){
   const list=document.createElement('optgroup');list.label=label;
   list.append(...items.map(item=>new Option(item.name,item.id)));
   if(items.length)picker.append(list);
  }
  picker.replaceChildren();
  group('Most Used',common);
  group('Sound Library',sounds.filter(item=>!common.includes(item)));
  if(sounds.some(item=>item.id===selected))picker.value=selected;
 }
 function remember(id){
  usage[id]=(Number(usage[id])||0)+1;
  updatePicker();
  api('sound-library',{action:'placed',id}).then(readUsage).catch(error=>notice(error.message,true));
 }
 function place(item){
  if(!valid()||busy)return 'Select a clip before placing a sound.';
  if(cues.length>=24)return 'This clip already has 24 placed sounds.';
  const s=settings(),time=Math.max(0,Math.min(s.end-s.start-.01,timelineClock()-s.start));
  cues.push({id:item.id,name:item.name,time,volume:.8,duration:item.duration});
  remember(item.id);drawPlaced();checkpoint();tracks();
  return '';
 }
 const placeBuiltIn=$('editSoundSet').onclick;
 $('editSoundSet').onclick=()=>{
  if(!valid()||busy)return;
  const item=entries.find(item=>item.id===picker.value);
  if(item){const error=place(item);if(error)notice(error,true);return;}
  placeBuiltIn();
  remember(picker.value);
 };
 soundsPanel.addEventListener('toggle',()=>{if(soundsPanel.open)mutate({});});
 updatePicker();
 api('sound-library',{action:'usage'}).then(readUsage).catch(error=>notice(error.message,true));
 window.placedSounds=()=>cues.map(c=>({...c}));
 window.restoreSounds=list=>{stop();cues=Array.isArray(list)?list:[];drawPlaced();};
 window.shiftPlacedSounds=delta=>{for(const cue of cues)cue.time+=delta;drawPlaced();};
 function stop(){for(const audio of scheduled.values())audio.pause();scheduled.clear();prior=-1;}
 document.addEventListener('recordingchange',()=>window.restoreSounds([]));
 function control(label,action){const b=document.createElement('button');b.textContent=label;b.onclick=action;return b;}
 function field(label,value,opts){
  const wrap=document.createElement('label'),input=document.createElement('input');
  wrap.textContent=label;Object.assign(input,opts);input.value=value;wrap.append(input);
  return [wrap,input];
 }
 function drawPlaced(){
  placed.replaceChildren();
  for(const [i,c] of cues.entries()){
   const line=document.createElement('div');line.className='cinema-tools';
   const [time,a]=field('Seconds in clip',c.time.toFixed(3),{type:'number',step:'.01'});
   const [volume,b]=field('Volume',c.volume,{type:'range',min:'0',max:'1',step:'.01'});
   a.onchange=()=>{if(Number.isFinite(a.valueAsNumber)){c.time=a.valueAsNumber;checkpoint();tracks();}};
   b.onchange=()=>{c.volume=b.valueAsNumber;checkpoint();};
   const audition=control('Listen',()=>{
    const audio=new Audio('/sound-media/'+c.id);
    audio.volume=c.volume;
    audio.play().catch(error=>notice(error.message,true));
   });
   const locate=control('Go to cue',()=>seekTimeline(settings().start+c.time));
   line.append(c.name,time,volume,audition,locate,control('Remove',()=>{stop();cues.splice(i,1);drawPlaced();checkpoint();tracks();}));placed.append(line);
  }
 }
 async function mutate(data){try{entries=await api('sound-library',data);draw();return true;}catch(e){$('soundStatus').textContent=e.message;return false;}}
 function draw(){
  updatePicker();
  const query=$('soundSearch').value.trim().toLowerCase(),root=$('soundList');root.replaceChildren();
  for(const item of entries.filter(x=>(!$('soundFavorites').checked||x.favorite)&&(x.name+' '+x.category).toLowerCase().includes(query))){
   const line=document.createElement('div');line.className='cinema-tools sound-row';
   const [name,n]=field('Name',item.name,{maxLength:80}),[category,c]=field('Category',item.category,{maxLength:60});
   const write=favorite=>mutate({action:'edit',...item,name:n.value,category:c.value,favorite});
   const star=control(item.favorite?'★':'☆',()=>write(!item.favorite));star.setAttribute('aria-label',item.favorite?'Remove from favorites':'Mark as favorite');
   const add=control('Add at playhead',()=>{
    const error=place(item);
    $('soundStatus').textContent=error||item.name+' added at '+fmt(cues.at(-1).time,true)+'.';
   });add.disabled=!valid()||busy;
   line.append(name,category,star,control('Save',()=>write(item.favorite)),control('Play',()=>{
    const player=$('soundAudition');player.src='/sound-media/'+item.id;player.hidden=false;player.play().catch(e=>$('soundStatus').textContent=e.message);
   }),add,control('Delete',()=>{if(confirm('Remove this sound from the library? Existing placed sounds will still work.'))mutate({action:'delete',id:item.id});}));
   root.append(line);
  }
 }
 button.onclick=()=>{dialog.showModal();mutate({});};
 $('soundsClose').onclick=()=>dialog.close();
 dialog.addEventListener('close',()=>$('soundAudition').pause());
 $('soundSearch').oninput=$('soundFavorites').onchange=draw;
 $('soundsImport').onchange=async e=>{
  for(const file of [...e.target.files]){
   if(file.size>12*1024*1024){$('soundStatus').textContent='Choose sound files up to 12 MiB.';continue;}
   try{
    const encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(file);});
    await mutate({action:'import',filename:file.name,file:encoded});
   }catch{$('soundStatus').textContent='Could not read '+file.name;}
  }
  e.target.value='';
 };
 function tick(){
  if(editVideo.paused||!highlight||original)return;
  const time=relativeClock(),from=prior<0?time-.05:prior;
  for(const [i,c] of cues.entries())if(c.time>=from&&c.time<=time&&!scheduled.has(i)){
   const audio=new Audio('/sound-media/'+c.id);audio.volume=c.volume;audio.playbackRate=editVideo.playbackRate;
   if(c.limit)audio.ontimeupdate=()=>{if(audio.currentTime>=c.limit)audio.pause();};
   scheduled.set(i,audio);audio.play().catch(()=>{});
  }
  prior=time;
 }
 for(const e of ['timeupdate','playing'])editVideo.addEventListener(e,tick);
 for(const e of ['seeking','pause','ended','emptied'])editVideo.addEventListener(e,stop);
 const length=cue=>cue.limit??cue.duration??.3;
 window.soundSnapRanges=()=>{const start=settings().start;return cues.map(c=>({owner:c,a:start+c.time,b:start+c.time+length(c)}));};
 let dragging=false;
 window.drawSoundTrack=(origin,span)=>{
  if(dragging)return;
  track.hidden=!cues.length;track.replaceChildren();
  const clip=settings();
  for(const cue of cues){
   const a=clip.start+cue.time,b=a+length(cue);
   if(b<=origin||a>=origin+span)continue;
   const node=document.createElement('div');node.className='short-block';node.textContent=cue.name;
   const paint=(left,right)=>{
    node.style.left=Math.max(0,(left-origin)/span)*100+'%';
    node.style.width=(Math.min(1,(right-origin)/span)-Math.max(0,(left-origin)/span))*100+'%';
   };
   paint(a,b);track.append(node);
   if(cue.duration){
    const handle=document.createElement('span');handle.className='trim-handle end';handle.dataset.edge='end';node.append(handle);
   }
   node.onpointerdown=e=>{
    if(e.button!==0||busy)return;
    e.preventDefault();const scale=span/track.clientWidth,edge=e.target.dataset.edge;
    const points=window.timelineSnapPoints?.(cue)||[];
    let left=a,right=b;dragging=true;track.setPointerCapture(e.pointerId);
    track.onpointermove=move=>{
     if(move.pointerId!==e.pointerId)return;
     const delta=(move.clientX-e.clientX)*scale;
     left=edge?a:Math.max(clip.start,Math.min(clip.end-.05,a+delta));
     right=edge?Math.max(a+.05,Math.min(a+cue.duration,b+delta)):left+b-a;
     [left,right]=window.snapTimelineRange?.(left,right,edge,scale,points,clip.start,edge?a+cue.duration:source.duration)||[left,right];
     right=Math.max(left+.05,right);paint(left,right);
    };
    track.onpointerup=track.onpointercancel=track.onlostpointercapture=up=>{
     if(up.pointerId!==e.pointerId||!dragging)return;
     if(up.type==='pointerup'){
      track.onpointermove(up);cue.time=left-clip.start;if(edge)cue.limit=right-left;
      stop();checkpoint();
     }
     dragging=false;window.clearTimelineSnap?.();
     track.onpointermove=track.onpointerup=track.onpointercancel=track.onlostpointercapture=null;
     drawPlaced();tracks();
    };
   };
  }
 };
})();

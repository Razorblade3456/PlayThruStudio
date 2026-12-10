'use strict';
(()=>{
 const button=document.createElement('button'),dialog=document.createElement('dialog');
 button.textContent='Sound Library';button.className='secondary';$('libraryOpen').after(button);
 dialog.innerHTML='<header><h2>Sound Library</h2><button id="soundsClose">Close</button></header><label>Import sounds<input id="soundsImport" type="file" accept=".mp3,.wav,.ogg,.m4a" multiple></label><div class="cinema-tools"><label>Search sounds<input id="soundSearch" type="search"></label><label class="subtitle-toggle"><input id="soundFavorites" type="checkbox"> Favorites</label></div><audio id="soundAudition" controls hidden></audio><p id="soundStatus" role="status" class="hint"></p><div id="soundList"></div>';
 document.body.append(dialog);
 const placed=document.createElement('div');$('audioSettings').append(placed);
 let entries=[],cues=[],scheduled=new Map(),prior=-1;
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
   a.onchange=()=>{if(Number.isFinite(a.valueAsNumber))c.time=a.valueAsNumber;};
   b.onchange=()=>c.volume=b.valueAsNumber;
   line.append(c.name,time,volume,control('Remove',()=>{stop();cues.splice(i,1);drawPlaced();checkpoint();tracks();}));placed.append(line);
  }
 }
 async function mutate(data){try{entries=await api('sound-library',data);draw();return true;}catch(e){$('soundStatus').textContent=e.message;return false;}}
 function draw(){
  const query=$('soundSearch').value.trim().toLowerCase(),root=$('soundList');root.replaceChildren();
  for(const item of entries.filter(x=>(!$('soundFavorites').checked||x.favorite)&&(x.name+' '+x.category).toLowerCase().includes(query))){
   const line=document.createElement('div');line.className='cinema-tools sound-row';
   const [name,n]=field('Name',item.name,{maxLength:80}),[category,c]=field('Category',item.category,{maxLength:60});
   const write=favorite=>mutate({action:'edit',...item,name:n.value,category:c.value,favorite});
   const star=control(item.favorite?'★':'☆',()=>write(!item.favorite));star.setAttribute('aria-label',item.favorite?'Remove from favorites':'Mark as favorite');
   const add=control('Add at playhead',()=>{
    if(cues.length>=24){$('soundStatus').textContent='This clip already has 24 placed sounds.';return;}
    const time=Math.max(0,Math.min(settings().end-settings().start-.01,relativeClock()));
    cues.push({id:item.id,name:item.name,time,volume:.8});drawPlaced();checkpoint();tracks();$('soundStatus').textContent=item.name+' added at '+fmt(time,true)+'.';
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
   const audio=new Audio('/sound-media/'+c.id);audio.volume=c.volume;audio.playbackRate=editVideo.playbackRate;scheduled.set(i,audio);audio.play().catch(()=>{});
  }
  prior=time;
 }
 for(const e of ['timeupdate','playing'])editVideo.addEventListener(e,tick);
 for(const e of ['seeking','pause','ended','emptied'])editVideo.addEventListener(e,stop);
})();

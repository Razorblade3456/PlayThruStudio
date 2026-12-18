'use strict';
(()=>{
 const button=document.createElement('button');
 button.id='addReveal';button.className='secondary';button.textContent='Add Reveal';
 $('preview').after(button);
 const revealPanel=$('revealToolPanel'),panel=document.createElement('section');panel.className='short-text-panel image-reveal-panel';
 panel.id='mediaRevealPanel';
 panel.innerHTML=`<h4>Show an Image or Video</h4>
 <div class="cinema-tools">
  <label>Reveal<select id="imageRevealSelect"></select></label>
  <button id="imageRevealImport">Add image or video</button><button id="imageRevealReplace">Replace</button>
  <button id="imageRevealDelete">Remove</button><input id="imageRevealFile" type="file" accept="image/png,image/jpeg,image/webp" hidden>
 </div><details id="referenceVideoImport"><summary>Use a file path</summary>
 <label>Video path<input id="referenceVideoPath" placeholder="Paste an MP4, MKV, MOV or WebM path"></label>
 <div class="cinema-tools"><button id="referenceVideoOpen">Open video path</button><button id="referenceVideoPick">Browse media</button></div>
 </details><p class="hint" id="imageRevealStatus" role="status"></p>
 <div id="imageRevealFields" hidden>
  <img id="imageRevealPicture" alt="Imported image reveal preview" hidden>
  <div class="short-fields">
   <label>Start (source)<input id="imageRevealStart" type="text" inputmode="decimal"></label>
   <label>Duration (s)<input data-reveal="duration" type="number" min=".1" max="300" step=".1"></label>
   <label>Fade (s)<input data-reveal="fade" type="number" min="0" max="5" step=".05"></label>
   <label>Media fit<select data-reveal="fit"><option value="fit">Fit entire image</option><option value="fill">Fill frame</option></select></label>
   <label>Game audio<select data-reveal="audio"><option value="keep">Continue playing</option><option value="fade">Fade with image</option><option value="mute">Mute during image</option></select></label>
   <label>After reveal<select data-reveal="tail"><option value="false">Fade back to footage</option><option value="true">End clip with reference</option></select></label>
  </div>
  <div class="short-fields" id="referenceVideoFields" hidden>
   <label>Reference start (s)<input data-reveal="mediaStart" type="number" min="0" step="any"></label>
   <label>Reference end (s)<input data-reveal="mediaEnd" type="number" min=".05" step="any"></label>
   <label>Reference audio<input data-reveal="mediaVolume" type="range" min="0" max="1" step=".01"></label>
  </div>
  <label>Gameplay volume during reveal<input data-reveal="originalVolume" type="range" min="0" max="1" step=".01"></label>
  <div class="short-fields">
   <label>Flick Reveal Reaction<select id="flickReaction" data-reveal="flickReaction"><option value="">None</option>${window.flickMascot.reactions.map(([id,name])=>`<option value="${id}">${name}</option>`).join('')}</select></label>
   <label id="flickAimField" hidden>Flashlight aim<select id="flickAim" data-reveal="flickAim"><option value="highlight">Highlighted area</option><option value="media">Media focal point</option><option value="center">Frame center</option></select></label>
  </div>
  <div class="cinema-tools"><button id="imageRevealHere" class="secondary">Start at playhead</button><button id="mediaRevealInspect">View reveal</button></div>
  <details><summary>Size and position</summary><div class="short-fields">
   <label>Media zoom (%)<input data-reveal="size" type="number" min="15" max="300" step="1"></label>
   <label>Horizontal position (%)<input data-reveal="x" type="number" min="0" max="100" step="1"></label>
   <label>Vertical position (%)<input data-reveal="y" type="number" min="0" max="100" step="1"></label>
  </div><label class="subtitle-toggle"><input data-reveal="blur" type="checkbox"> Blur background in vertical videos</label></details>
 </div>`;
 revealPanel.append(panel);
 const stage=document.createElement('div');stage.className='image-reveal-stage';editPlayer.append(stage);
 const track=document.createElement('div');track.className='short-track image-reveal-track';track.hidden=true;
 track.setAttribute('aria-label','Media Reveal track');$('previewFilmstrip').after(track);
 let layers=[],selected=null,drag=null,raf=0,replace=false,uploading=false,lastGain=1,view=null;
 const cache=new Map(),pending=new Map(),videoLayers=new Map();
 const inputs=[...panel.querySelectorAll('[data-reveal]')];
 const current=()=>layers.find(layer=>layer.id===selected);
 const clamp=(value,a,b)=>Math.max(a,Math.min(b,value));
 const key=layer=>JSON.stringify([layer.asset,layout,layer.fit,layer.blur,$('blurStrength').value,layer.size,layer.x,layer.y]);
 const send=layer=>({asset:layer.asset,layout,fit:layer.fit,blur:layer.blur,blur_strength:Number($('blurStrength').value),size:layer.size,x:layer.x,y:layer.y});
 function load(layer){
  if(layer.kind==='video')return;
  const id=key(layer);
  if(cache.has(id)||pending.has(id))return;
  const request=api('image-reveal-preview',send(layer));pending.set(id,request);
  request.then(result=>{
   cache.set(id,'data:image/jpeg;base64,'+result.image);
   if(cache.size>32)cache.delete(cache.keys().next().value);
   if(layers.includes(layer)&&id===key(layer))paint();
  }).catch(error=>{$('imageRevealStatus').textContent=error.message;}).finally(()=>pending.delete(id));
 }
 function controls(){
  button.disabled=!source||!valid();
  button.setAttribute('aria-pressed',String(revealPanel.open));
  $('imageRevealImport').disabled=!source||!valid()||uploading||layers.length>=12;
  $('imageRevealReplace').disabled=!current()||uploading;
  $('imageRevealDelete').disabled=!current()||uploading;
  for(const id of ['referenceVideoOpen','referenceVideoPick'])$(id).disabled=button.disabled||uploading||layers.length>=12;
 }
 function read(){
  const item=current();
  $('imageRevealFields').hidden=!item;
  $('imageRevealSelect').replaceChildren(...layers.map(layer=>new Option(layer.name,layer.id)));
  $('imageRevealSelect').value=selected??'';
  controls();
  if(!item)return;
  $('imageRevealStart').value=fmt(item.start,true);
  $('referenceVideoFields').hidden=item.kind!=='video';
  $('flickAimField').hidden=(item.flickReaction??'flashlight')!=='flashlight';
  for(const input of inputs){
   const field=input.dataset.reveal;
   if(input.type==='checkbox')input.checked=item[field];
   else if(field==='duration')input.value=+(item.end-item.start).toFixed(3);
   else if(['size','x','y'].includes(field))input.value=+(item[field]*100).toFixed(2);
   else input.value=item[field]??({originalVolume:1,flickReaction:'flashlight',flickAim:'highlight'}[field]??0);
  }
 }
 function choose(layer,seek=false){
  selected=layer.id;revealPanel.open=true;
  if(seek){
   if(layer.start<bounds()[0]||layer.start>=bounds()[1])scope(false);
   editVideo.pause();seekAbsolute(layer.start);
  }
  read();paint();if(view)draw(view.origin,view.span);
 }
 function commit(){read();paint();checkpoint();tracks();window.repaintMascot?.();}
 function validRange(start,end){
  return Number.isFinite(start)&&Number.isFinite(end)&&start>=0&&end<=source.duration+.001&&end-start>=.099;
 }
 function startAt(item,time){
  const length=item.end-item.start;
  if(!Number.isFinite(time)||time<0||time>source.duration-.1)return false;
  item.start=time;item.end=Math.min(source.duration,time+length);return true;
 }
 button.onclick=()=>{
  revealPanel.open=!revealPanel.open;
  if(revealPanel.open)revealPanel.querySelector('summary').scrollIntoView({block:'nearest'});
 };
 revealPanel.addEventListener('toggle',controls);
 $('referenceVideoPick').hidden=true;
 $('imageRevealSelect').onchange=()=>choose(layers.find(layer=>layer.id===$('imageRevealSelect').value));
 $('imageRevealImport').onclick=()=>importVideo(true);
 $('imageRevealReplace').onclick=()=>importVideo(true,true);
 $('imageRevealDelete').onclick=()=>{
  layers=layers.filter(layer=>layer.id!==selected);selected=layers.at(-1)?.id??null;commit();
 };
 $('mediaRevealInspect').onclick=()=>{
  const layer=current();if(!layer)return;
  const at=layer.start+Math.min(layer.fade,(layer.end-layer.start)/2);
  if(at<bounds()[0]||at>=bounds()[1])scope(false);
  seekTimeline(at);
 };
 function addLayer(metadata){
  const s=settings(),start=clamp(timelineClock(),s.start,Math.max(s.start,s.end-.1));
  const length=Math.min(3,s.end-start,metadata.duration||3);
  const layer={id:crypto.randomUUID(),...metadata,start,end:start+length,
   fade:.5,fit:'fit',audio:'keep',tail:false,size:1,x:.5,y:.5,blur:true,
   originalVolume:1,mediaVolume:0,mediaStart:0,mediaEnd:length};
  layers.push(layer);selected=layer.id;
 }
 async function importVideo(browse,replacing=false){
  if(uploading||!source||!valid())return;
  const recording=source,path=$('referenceVideoPath').value.trim().replace(/^"|"$/g,'');
  if(!browse&&!path){$('imageRevealStatus').textContent='Paste a video path or choose Browse videos.';return;}
  uploading=true;controls();$('imageRevealStatus').textContent='Opening reference video…';
  try{
   const result=await api('reveal-video',browse?{}:{path});
   if(source!==recording)return;
   if(!result.cancelled){
    const old=replacing?current():null;
    if(old){
     const length=Math.min(old.end-old.start,result.duration||Infinity);
     Object.assign(old,result,{end:old.start+length,mediaStart:0,mediaEnd:length});
    }else addLayer(result);
   }
   $('imageRevealStatus').textContent='';commit();
  }catch(error){$('imageRevealStatus').textContent=error.message;}
  finally{uploading=false;controls();}
 }
 $('referenceVideoOpen').onclick=()=>importVideo(false);
 $('referenceVideoPick').onclick=()=>importVideo(true);
 $('imageRevealHere').onclick=()=>{if(startAt(current(),timelineClock()))commit();};
 $('imageRevealStart').onchange=()=>{if(startAt(current(),parse($('imageRevealStart').value)))commit();else read();};
 $('imageRevealFile').onchange=async()=>{
  const input=$('imageRevealFile'),file=input.files[0],recording=source;
  input.value='';if(!file||!recording)return;
  if(file.size>12*1024*1024){$('imageRevealStatus').textContent='Choose an image under 12 MB.';return;}
  uploading=true;controls();$('imageRevealStatus').textContent='Importing image…';
  try{
   const url=await new Promise((resolve,reject)=>{
    const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);
   });
   const {asset}=await api('image-reveal-import',{image:url.split(',')[1]});
   if(recording!==source)return;
   const item=replace?current():null;
   if(item)Object.assign(item,{asset,name:file.name,kind:'image'});
   else addLayer({asset,name:file.name,kind:'image'});
   $('imageRevealStatus').textContent='';commit();
  }catch(error){$('imageRevealStatus').textContent=error.message||'Could not read the image.';}
  finally{uploading=false;controls();}
 };
 for(const input of inputs){
  input.oninput=()=>{
   const layer=current(),field=input.dataset.reveal;
   if(!layer||!input.validity.valid||input.value==='')return;
   if(input.type==='range'){layer[field]=input.valueAsNumber;tick();}
   else if(layer.kind==='video'&&['size','x','y'].includes(field)){layer[field]=input.valueAsNumber/100;tick();}
  };
  input.onchange=()=>{
  const item=current(),field=input.dataset.reveal;
  if(field==='size'&&input.valueAsNumber>300)input.value=300;
  if(!item||!input.validity.valid){read();return;}
  if(field==='duration'){
   const end=Math.min(source.duration,item.start+input.valueAsNumber);
   if(validRange(item.start,end))item.end=end;
  }else if(field==='mediaStart'||field==='mediaEnd'){
   const a=field==='mediaStart'?input.valueAsNumber:item.mediaStart,b=field==='mediaEnd'?input.valueAsNumber:item.mediaEnd;
   if(a<0||b>item.duration||b-a<.05){read();return;}
   item.mediaStart=a;item.mediaEnd=b;
  }else if(field==='tail')item.tail=input.value==='true';
  else if(field==='blur'){item.blur=input.checked;item.blurChoice=true;}
  else if(['size','x','y'].includes(field))item[field]=input.valueAsNumber/100;
  else item[field]=input.type==='number'?input.valueAsNumber:input.value;
   commit();
  };
 }
 function paint(){
  if(!source)return;
  const ratio=layout==='vertical'?9/16:16/9;
  const height=Math.min(editPlayer.clientHeight,editPlayer.clientWidth/ratio);
  stage.style.width=height*ratio+'px';stage.style.height=height+'px';
  for(const node of [...stage.children])if(node.tagName!=='CANVAS')node.remove();
  for(const [id,entry] of videoLayers)if(!layers.some(layer=>layer.id===id&&layer.asset===entry.asset&&layer.kind==='video')){
   entry.video.pause();entry.video.removeAttribute('src');entry.video.load();entry.canvas.remove();videoLayers.delete(id);
  }
  for(const layer of layers){
   if(layer.kind==='video'){if(layer.id===selected)referencePlayer(layer);continue;}
   const image=new Image(),url=cache.get(key(layer));
   if(!url)continue;
   image.alt='';image.src=url;image.layer=layer;image.style.zIndex=layers.indexOf(layer);stage.append(image);
  }
  const item=current(),picture=$('imageRevealPicture');
  const url=item&&cache.get(key(item));picture.hidden=!url;if(url)picture.src=url;
  if(item)load(item);
  tick();
 }
 function referencePlayer(layer){
  if(videoLayers.has(layer.id))return videoLayers.get(layer.id);
  const video=document.createElement('video'),canvas=document.createElement('canvas');
  video.preload='metadata';video.playsInline=true;video.muted=true;video.src='/reveal-video/'+layer.asset;
  canvas.hidden=true;canvas.layer=layer;canvas.style.zIndex=layers.indexOf(layer);
  const context=canvas.getContext('2d',{alpha:false});
  const entry={asset:layer.asset,video,canvas,context};
  videoLayers.set(layer.id,entry);stage.append(canvas);
  for(const event of ['loadeddata','seeked'])video.addEventListener(event,tick);
  video.onerror=()=>{
   if(entry.proxy){$('imageRevealStatus').textContent='Could not play the prepared reference preview.';return;}
   entry.convert=true;prepareReference(layer,entry);
  };
  return entry;
 }
 async function prepareReference(layer,entry){
  if(entry.preparing)return;
  entry.preparing=true;
  const mediaStart=layer.mediaStart,mediaEnd=Math.min(layer.mediaEnd,mediaStart+layer.end-layer.start);
  $('imageRevealStatus').textContent='Preparing reference video playback…';
  try{
   const result=await api('reveal-video-proxy',{asset:layer.asset,mediaStart,mediaEnd});
   if(videoLayers.get(layer.id)!==entry)return;
   entry.proxy=result;entry.proxyRange=[mediaStart,mediaEnd];
   entry.video.src='/media/'+result.media;
   $('imageRevealStatus').textContent='';
  }catch(error){$('imageRevealStatus').textContent=error.message;entry.proxyRange=[mediaStart,mediaEnd];}
  finally{entry.preparing=false;}
 }
 function paintVideo(layer,time,opacity,on,freeze){
  const entry=on?referencePlayer(layer):videoLayers.get(layer.id);
  if(!entry)return;
  const {video,canvas,context}=entry;
  canvas.hidden=!on;canvas.style.opacity=opacity;
  if(!on){video.pause();return;}
  const mediaTime=Math.min(layer.mediaEnd-.001,layer.mediaStart+Math.max(0,time));
  if(entry.convert){
   const [a,b]=entry.proxyRange||[];
   if(a!==layer.mediaStart||b!==Math.min(layer.mediaEnd,layer.mediaStart+layer.end-layer.start)){
    video.pause();prepareReference(layer,entry);return;
   }
   if(!entry.proxy)return;
  }
  const current=Math.max(0,mediaTime-(entry.proxy?.start||0));
  if(!video.seeking&&video.readyState&&Math.abs(video.currentTime-current)>(editVideo.paused?.021:.15))video.currentTime=current;
  const moving=!editVideo.paused&&!editVideo.seeking&&!freeze&&mediaTime<layer.mediaEnd-.03;
  video.muted=!layer.mediaVolume;video.volume=(layer.mediaVolume||0)*opacity;
  video.playbackRate=editVideo.playbackRate;
  if(moving&&video.paused&&video.readyState>=2&&!entry.playing){
   entry.playing=true;video.play().catch(()=>{}).finally(()=>{entry.playing=false;});
  }else if(!moving&&!video.paused)video.pause();
  if(video.readyState<2)return;
  const w=Math.max(2,Math.min(640,Math.round(stage.clientWidth))),h=Math.max(2,Math.round(w*stage.clientHeight/Math.max(1,stage.clientWidth)));
  const sigma=w*Number($('blurStrength').value)/600;
  const key=[video.currentTime,w,h,sigma,layer.fit,layer.size,layer.x,layer.y,layer.blur].join('/');
  if(entry.key===key)return;entry.key=key;
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
  const sw=video.videoWidth,sh=video.videoHeight;
  context.filter='none';context.fillStyle='#000';context.fillRect(0,0,w,h);
  if(layer.blur&&h>w){
   const cover=Math.max(w/sw,h/sh),pad=sigma*3;
   context.filter='blur('+sigma+'px)';
   context.drawImage(video,(w-sw*cover)/2-pad,(h-sh*cover)/2-pad,sw*cover+2*pad,sh*cover+2*pad);
   context.filter='none';
  }
  const factor=(layer.fit==='fill'?Math.max:Math.min)(w/sw,h/sh)*layer.size;
  context.drawImage(video,w*layer.x-sw*factor/2,h*layer.y-sh*factor/2,sw*factor,sh*factor);
 }
 function clipEnd(s){
  return layers.reduce((end,layer)=>{
   const covered=window.removalPlan(s).some(([a,b])=>a<=Math.max(layer.start,s.start)&&b>=Math.min(layer.end,s.end));
   return layer.tail&&!covered&&layer.start<s.end&&layer.end>s.start?Math.min(end,layer.end):end;
  },s.end);
 }
 function tick(){
  if(!source){stage.hidden=true;for(const entry of videoLayers.values())entry.video.pause();return;}
  stage.hidden=editVideo.hidden||window.editorOriginal?.()||!layers.length;
  const s=settings(),at=timelineClock();
  const r=highlight?window.revealConfig?.():null;
  const split=s.start+(r?.time||0),hold=r?.freeze?r.freeze_duration:0;
  const elapsed=hold?window.revealElapsed?.():null;
  const shifted=t=>t+(t>split?hold:0);
  const time=elapsed==null?shifted(at):split+elapsed;
  let gain=1;
  const stopAt=clipEnd(s),cutoff=stopAt<s.end?shifted(stopAt):Infinity;
  if(!stage.hidden&&highlight&&time>=cutoff&&(at>stopAt+.001||!editVideo.paused)){
   editVideo.pause();seekAbsolute(Math.max(s.start,stopAt-.001));
  }
  for(const layer of layers){
   const a=shifted(Math.max(s.start,layer.start)),b=shifted(Math.min(s.end,layer.end));
   const selectedTime=layer.tail&&Math.abs(time-b)<.004?b:time;
   const on=!stage.hidden&&b>a&&selectedTime>=a&&selectedTime<=b;
   let opacity=0;
   if(on){
    const fade=Math.min(layer.fade,(b-a)/(layer.tail?1:2));
    opacity=fade?clamp(Math.min((selectedTime-a)/fade,layer.tail?1:(b-selectedTime)/fade),0,1):1;
    if(layer.audio==='mute')gain=0;
    else if(layer.audio==='fade')gain*=1-opacity;
    gain*=1-opacity*(1-(layer.originalVolume??1));
    load(layer);
   }
   if(layer.kind==='video'){paintVideo(layer,selectedTime-a+Math.max(0,s.start-layer.start),opacity,on,elapsed!=null);continue;}
   const image=[...stage.children].find(node=>node.layer===layer);
   if(image){image.hidden=!on;image.style.opacity=opacity;}
  }
  if(lastGain!==1||gain!==1){editVideo.volume=clamp(s.volume*gain,0,1);lastGain=gain;}
 }
 function animate(){
  raf=0;tick();
  if(!editVideo.paused&&layers.length)raf=requestAnimationFrame(animate);
 }
 function draw(origin,span){
  if(drag)return;
  view={origin,span};track.hidden=!layers.length;track.replaceChildren();
  for(const layer of layers){
   if(layer.end<=origin||layer.start>=origin+span)continue;
   const block=document.createElement('div');block.className='short-block';block.tabIndex=0;
   block.textContent=layer.name;block.classList.toggle('selected',layer.id===selected);
   block.title=layer.name+' · '+fmt(layer.start,true)+' → '+fmt(layer.end,true);
   function position(a,b){
    const left=clamp((a-origin)/span,0,1);
    block.style.left=left*100+'%';block.style.width=(clamp((b-origin)/span,0,1)-left)*100+'%';
   }
   position(layer.start,layer.end);
   for(const edge of ['start','end']){
    const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.dataset.edge=edge;block.append(handle);
   }
   block.onkeydown=event=>{if(event.key==='Enter'){event.stopPropagation();choose(layer,true);}};
   block.onpointerdown=event=>{
    if(event.button!==0)return;
    event.preventDefault();event.stopPropagation();
    const x=event.clientX,scale=span/track.clientWidth,pointer=event.pointerId;
    const edge=event.target.dataset.edge;
    let a=layer.start,b=layer.end;
    const points=window.timelineSnapPoints?.(layer)||[];
    drag=layer;track.setPointerCapture(pointer);
    track.onpointermove=move=>{
     if(move.pointerId!==pointer)return;
     const delta=(move.clientX-x)*scale;
     if(edge==='start')a=clamp(layer.start+delta,0,layer.end-.1);
     else if(edge==='end')b=clamp(layer.end+delta,layer.start+.1,source.duration);
     else{a=clamp(layer.start+delta,0,source.duration-(layer.end-layer.start));b=a+layer.end-layer.start;}
     [a,b]=window.snapTimelineRange?.(a,b,edge,scale,points)||[a,b];
     if(b-a<.1){if(edge==='start')a=b-.1;else b=a+.1;window.clearTimelineSnap?.();}
     position(a,b);
    };
    const finish=up=>{
     if(up.pointerId!==pointer||!drag)return;
     const moved=up.type==='pointerup'&&Math.abs(up.clientX-x)>2;
     if(moved){
      track.onpointermove(up);layer.start=a;layer.end=b;
     }
     drag=null;window.clearTimelineSnap?.();track.onpointermove=track.onpointerup=track.onpointercancel=track.onlostpointercapture=null;
     choose(layer,up.type==='pointerup'&&!moved);commit();
    };
    track.onpointerup=track.onpointercancel=track.onlostpointercapture=finish;
   };
   track.append(block);
  }
 }
 window.mediaSnapRanges=()=>layers.map(layer=>({owner:layer,a:layer.start,b:layer.end}));
 window.imageEditRunning=()=>Boolean(drag||uploading);
 window.imageReveals=()=>structuredClone(layers);
 window.imageRevealEnd=clipEnd;
 $('blurStrength').addEventListener('change',paint);
 window.restoreImageReveals=value=>{
  layers=Array.isArray(value)?value.map(item=>({...item,size:clamp(Number(item.size)||1,.15,3),
   blur:item.blurChoice?item.blur:true})):[];
  selected=layers[0]?.id??null;read();paint();
 };
 window.drawImageRevealTrack=draw;
 window.paintImageReveal=paint;
 window.tickImageReveal=tick;
 window.imageRevealControls=controls;
 for(const e of ['play','pause','timeupdate','loadedmetadata','seeked'])editVideo.addEventListener(e,()=>{if(!raf)animate();});
 document.addEventListener('recordingchange',()=>{layers=[];selected=null;read();paint();});
 controls();
})();

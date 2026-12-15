'use strict';
(()=>{
 const button=document.createElement('button');
 button.className='secondary';button.textContent='▧ Image Reveal';
 $('preview').after(button);
 const panel=document.createElement('details');panel.className='short-text-panel image-reveal-panel';
 panel.innerHTML=`<summary>Image Reveal</summary>
 <div class="cinema-tools">
  <label>Reveal<select id="imageRevealSelect"></select></label>
  <button id="imageRevealImport">Add image</button><button id="imageRevealReplace">Replace</button>
  <button id="imageRevealDelete">Remove</button><input id="imageRevealFile" type="file" accept="image/png,image/jpeg,image/webp" hidden>
 </div><p class="hint" id="imageRevealStatus" role="status"></p>
 <div id="imageRevealFields" hidden>
  <img id="imageRevealPicture" alt="Imported image reveal preview" hidden>
  <div class="short-fields">
   <label>Start (source)<input id="imageRevealStart" type="text" inputmode="decimal"></label>
   <label>Duration (s)<input data-reveal="duration" type="number" min=".1" max="300" step=".1"></label>
   <label>Fade (s)<input data-reveal="fade" type="number" min="0" max="5" step=".05"></label>
   <label>Image fit<select data-reveal="fit"><option value="fit">Fit entire image</option><option value="fill">Fill frame</option></select></label>
   <label>Game audio<select data-reveal="audio"><option value="keep">Continue playing</option><option value="fade">Fade with image</option><option value="mute">Mute during image</option></select></label>
   <label>After image<select data-reveal="tail"><option value="false">Fade back to footage</option><option value="true">End clip with image</option></select></label>
  </div>
  <button id="imageRevealHere" class="secondary">Start at playhead</button>
  <details><summary>Size and position</summary><div class="short-fields">
   <label>Image zoom (%)<input data-reveal="size" type="number" min="15" max="300" step="1"></label>
   <label>Horizontal position (%)<input data-reveal="x" type="number" min="0" max="100" step="1"></label>
   <label>Vertical position (%)<input data-reveal="y" type="number" min="0" max="100" step="1"></label>
  </div><label class="subtitle-toggle"><input data-reveal="blur" type="checkbox"> Blur background in vertical videos</label></details>
 </div>`;
 $('editTracks').before(panel);
 const stage=document.createElement('div');stage.className='image-reveal-stage';editPlayer.append(stage);
 const track=document.createElement('div');track.className='short-track image-reveal-track';track.hidden=true;
 track.setAttribute('aria-label','Image Reveal track');$('previewFilmstrip').after(track);
 let layers=[],selected=null,drag=null,raf=0,replace=false,uploading=false,lastGain=1,view=null;
 const cache=new Map(),pending=new Map();
 const inputs=[...panel.querySelectorAll('[data-reveal]')];
 const current=()=>layers.find(layer=>layer.id===selected);
 const clamp=(value,a,b)=>Math.max(a,Math.min(b,value));
 const key=layer=>JSON.stringify([layer.asset,layout,layer.fit,layer.blur,$('blurStrength').value,layer.size,layer.x,layer.y]);
 const send=layer=>({asset:layer.asset,layout,fit:layer.fit,blur:layer.blur,blur_strength:Number($('blurStrength').value),size:layer.size,x:layer.x,y:layer.y});
 function load(layer){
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
  button.setAttribute('aria-pressed',String(panel.open));
  $('imageRevealImport').disabled=!source||!valid()||uploading||layers.length>=12;
  $('imageRevealReplace').disabled=!current()||uploading;
  $('imageRevealDelete').disabled=!current()||uploading;
 }
 function read(){
  const item=current();
  $('imageRevealFields').hidden=!item;
  $('imageRevealSelect').replaceChildren(...layers.map(layer=>new Option(layer.name,layer.id)));
  $('imageRevealSelect').value=selected??'';
  controls();
  if(!item)return;
  $('imageRevealStart').value=fmt(item.start,true);
  for(const input of inputs){
   const field=input.dataset.reveal;
   if(input.type==='checkbox')input.checked=item[field];
   else if(field==='duration')input.value=+(item.end-item.start).toFixed(3);
   else if(['size','x','y'].includes(field))input.value=+(item[field]*100).toFixed(2);
   else input.value=item[field];
  }
 }
 function choose(layer,seek=false){
  selected=layer.id;panel.open=true;
  if(seek){
   if(layer.start<bounds()[0]||layer.start>=bounds()[1])scope(false);
   editVideo.pause();seekAbsolute(layer.start);
  }
  read();paint();if(view)draw(view.origin,view.span);
 }
 function commit(){read();paint();checkpoint();tracks();}
 function validRange(start,end){
  return Number.isFinite(start)&&Number.isFinite(end)&&start>=0&&end<=source.duration+.001&&end-start>=.099;
 }
 function startAt(item,time){
  const length=item.end-item.start;
  if(!Number.isFinite(time)||time<0||time>source.duration-.1)return false;
  item.start=time;item.end=Math.min(source.duration,time+length);return true;
 }
 button.onclick=()=>{panel.open=!panel.open;if(panel.open)panel.scrollIntoView({block:'nearest'});controls();};
 panel.ontoggle=controls;
 $('imageRevealSelect').onchange=()=>choose(layers.find(layer=>layer.id===$('imageRevealSelect').value),true);
 $('imageRevealImport').onclick=()=>{replace=false;$('imageRevealFile').click();};
 $('imageRevealReplace').onclick=()=>{replace=true;$('imageRevealFile').click();};
 $('imageRevealDelete').onclick=()=>{
  layers=layers.filter(layer=>layer.id!==selected);selected=layers.at(-1)?.id??null;commit();
 };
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
   if(item)Object.assign(item,{asset,name:file.name});
   else{
    const s=settings(),start=clamp(timelineClock(),s.start,Math.max(s.start,s.end-.1));
    const layer={id:crypto.randomUUID(),asset,name:file.name,start,end:Math.min(s.end,start+3),
     fade:.5,fit:'fit',audio:'keep',tail:false,size:1,x:.5,y:.5,blur:true};
    layers.push(layer);selected=layer.id;
   }
   $('imageRevealStatus').textContent='';commit();
  }catch(error){$('imageRevealStatus').textContent=error.message||'Could not read the image.';}
  finally{uploading=false;controls();}
 };
 for(const input of inputs)input.onchange=()=>{
  const item=current(),field=input.dataset.reveal;
  if(field==='size'&&input.valueAsNumber>300)input.value=300;
  if(!item||!input.validity.valid){read();return;}
  if(field==='duration'){
   const end=Math.min(source.duration,item.start+input.valueAsNumber);
   if(validRange(item.start,end))item.end=end;
  }else if(field==='tail')item.tail=input.value==='true';
  else if(field==='blur'){item.blur=input.checked;item.blurChoice=true;}
  else if(['size','x','y'].includes(field))item[field]=input.valueAsNumber/100;
  else item[field]=input.type==='number'?input.valueAsNumber:input.value;
  commit();
 };
 function paint(){
  if(!source)return;
  const ratio=layout==='vertical'?9/16:16/9;
  const height=Math.min(editPlayer.clientHeight,editPlayer.clientWidth/ratio);
  stage.style.width=height*ratio+'px';stage.style.height=height+'px';
  stage.replaceChildren();
  for(const layer of layers){
   const image=new Image(),url=cache.get(key(layer));
   if(!url)continue;
   image.alt='';image.src=url;image.layer=layer;stage.append(image);
  }
  const item=current(),picture=$('imageRevealPicture');
  const url=item&&cache.get(key(item));picture.hidden=!url;if(url)picture.src=url;
  if(item)load(item);
  tick();
 }
 function clipEnd(s){
  return layers.reduce((end,layer)=>{
   const covered=s.manual_cuts?.some(([a,b])=>a<=Math.max(layer.start,s.start)&&b>=Math.min(layer.end,s.end));
   return layer.tail&&!covered&&layer.start<s.end&&layer.end>s.start?Math.min(end,layer.end):end;
  },s.end);
 }
 function tick(){
  if(!source){stage.hidden=true;return;}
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
    load(layer);
   }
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
    drag=layer;track.setPointerCapture(pointer);
    track.onpointermove=move=>{
     if(move.pointerId!==pointer)return;
     const delta=(move.clientX-x)*scale;
     if(edge==='start')a=clamp(layer.start+delta,0,layer.end-.1);
     else if(edge==='end')b=clamp(layer.end+delta,layer.start+.1,source.duration);
     else{a=clamp(layer.start+delta,0,source.duration-(layer.end-layer.start));b=a+layer.end-layer.start;}
     position(a,b);
    };
    const finish=up=>{
     if(up.pointerId!==pointer||!drag)return;
     if(up.type==='pointerup'){
      track.onpointermove(up);layer.start=a;layer.end=b;
     }
     drag=null;track.onpointermove=track.onpointerup=track.onpointercancel=track.onlostpointercapture=null;
     choose(layer,up.type==='pointerup');commit();
    };
    track.onpointerup=track.onpointercancel=track.onlostpointercapture=finish;
   };
   track.append(block);
  }
 }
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

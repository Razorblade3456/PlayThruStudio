'use strict';
(()=>{
 const fonts=['Arial','Arial Black','Verdana','Georgia','Trebuchet MS'];
 const base={font:'Arial',size:.075,bold:true,italic:false,color:'#ffffff',outlineColor:'#000000',outline:.045,
  shadow:false,background:'#000000',opacity:0,align:'center',spacing:1.15,fadeIn:0,fadeOut:0,x:.5,y:.22};
 const builtins={
  'Bold white':{},'Yellow emphasis':{color:'#ffe04d',size:.085},'White with shadow':{outline:0,shadow:true},
  'Minimal cinematic':{font:'Georgia',size:.048,bold:false,outline:0,shadow:true,y:.82},
  'Meme style':{font:'Arial Black',size:.09,outline:.075,y:.16}
 };
 let overlays=[],active=null,drag=null,trackDrag=null,view=null;
 const stage=document.createElement('div');stage.className='short-text-stage';editPlayer.append(stage);
 const guide=document.createElement('div');guide.className='short-safe';stage.append(guide);
 const exact=document.createElement('div');exact.className='short-text-exact';stage.append(exact);
 const art=document.createElement('div');art.className='short-text-art';stage.append(art);
 const bitmaps=new Map();
 let renderTimer=0,renderPending=null;
 const visualKey=layer=>JSON.stringify([layout,layer.text,...Object.keys(base).filter(key=>!key.startsWith('fade')).map(key=>layer[key])]);
 window.finishTextSampling=()=>{clearTimeout(renderTimer);renderTimer=0;return renderPending?.catch(()=>{});};
 function queuePreview(){
  clearTimeout(renderTimer);renderTimer=0;
  if(!source||busy||drag||renderPending)return;
  const node=[...art.children].find(n=>!n.hidden&&n.layer.text.trim()&&!bitmaps.has(n.key));
  if(!node)return;
  renderTimer=setTimeout(async()=>{
   renderTimer=0;
   if(busy||drag||renderPending)return;
   const request=api('text-preview',{layout,overlay:node.layer});renderPending=request;
   try{
    const result=await request;
    bitmaps.set(node.key,result.image);
    if(bitmaps.size>40)bitmaps.delete(bitmaps.keys().next().value);
   }catch{
    // Keep the immediate browser preview when the still renderer is busy.
    return;
   }finally{renderPending=null;}
   if(!drag&&!busy)paint();
  },150);
 }
 const panel=document.createElement('details');panel.className='short-text-panel';
 panel.innerHTML=`<summary>On-screen text</summary>
 <div class="cinema-tools"><label>Text layer<select id="shortLayer"></select></label>
 <button id="shortDuplicate">Duplicate</button><button id="shortDelete">Delete</button><button id="shortUndo">Undo</button><button id="shortRedo">Redo</button>
 <label class="subtitle-toggle"><input type="checkbox" id="shortSafe"> Shorts safe area</label></div>
 <div id="shortFields" hidden>
 <label>Text<textarea id="shortBody" rows="3" maxlength="600"></textarea></label>
 <div class="cinema-tools"><label>Style preset<select id="shortPreset"></select></label><button id="shortApply">Apply style</button><button id="shortSave">Save style</button></div>
 <div class="short-fields">
  <label>Font<select data-text="font">${fonts.map(f=>'<option>'+f+'</option>').join('')}</select></label>
  <label>Size (% of frame height)<input type="number" data-text="size" data-scale="100" min="2" max="24" step=".1"></label>
  <label>Alignment<select data-text="align"><option>left</option><option>center</option><option>right</option></select></label>
  <label>Text color<input type="color" data-text="color"></label>
  <label>Outline color<input type="color" data-text="outlineColor"></label>
  <label>Outline (% of text size)<input type="number" data-text="outline" data-scale="100" min="0" max="16" step=".5"></label>
  <label>Background<input type="color" data-text="background"></label>
  <label>Background opacity (%)<input type="number" data-text="opacity" data-scale="100" min="0" max="100" step="5"></label>
  <label>Line spacing<input type="number" data-text="spacing" min=".8" max="2" step=".05"></label>
  <label>Fade in (s)<input type="number" data-text="fadeIn" min="0" max="3" step=".05"></label>
  <label>Fade out (s)<input type="number" data-text="fadeOut" min="0" max="3" step=".05"></label>
 </div><div class="cinema-tools">
 <label class="subtitle-toggle"><input type="checkbox" data-text="bold"> Bold</label>
 <label class="subtitle-toggle"><input type="checkbox" data-text="italic"> Italic</label>
 <label class="subtitle-toggle"><input type="checkbox" data-text="shadow"> Shadow</label>
 <button data-position=".18">Top</button><button data-position=".5">Center</button><button data-position=".82">Bottom</button>
 </div><div class="cinema-tools">
 <label class="subtitle-toggle"><input type="checkbox" data-text="whole"> Entire clip</label>
 <label>Start (source)<input id="shortStart" type="text" inputmode="decimal"></label>
 <label>End (source)<input id="shortEnd" type="text" inputmode="decimal"></label>
 </div></div>`;
 $('editTracks').before(panel);
 const track=document.createElement('div');track.className='short-track';track.hidden=true;
 track.setAttribute('aria-label','Text track');$('previewFilmstrip').after(track);
 const add=document.createElement('button');add.id='shortAdd';add.className='secondary';add.textContent='＋ Add Text';
 $('preview').after(add);
 const inputFields=[...panel.querySelectorAll('[data-text]')];
 const item=()=>overlays.find(layer=>layer.id===active);
 const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
 function setTiming(layer,a,b){
  if(!source||!Number.isFinite(a)||!Number.isFinite(b)||a<0||b>source.duration+.0006||b-a<.04)return false;
  layer.start=a;layer.end=Math.min(source.duration,b);layer.whole=false;return true;
 }
 let presets={};
 try{presets=JSON.parse(localStorage.getItem('playthru.text.presets')||'{}')||{};}catch{}
 function renderPresets(){
  $('shortPreset').replaceChildren(...[...Object.keys(builtins),...Object.keys(presets)].map(name=>new Option(name,name)));
 }
 renderPresets();
 function readout(){
  const layer=item(),list=$('shortLayer');
  list.replaceChildren(...overlays.map(o=>new Option(o.text.trim().split('\n')[0].slice(0,45)||'Text',o.id)));
  list.value=active??'';
  $('shortFields').hidden=!layer;
  $('shortDuplicate').disabled=!layer||overlays.length>=24;
  $('shortDelete').disabled=!layer;
  $('shortUndo').disabled=!past.length;$('shortRedo').disabled=!future.length;
  add.disabled=!source||!valid()||overlays.length>=24;
  if(!layer)return;
  $('shortBody').value=layer.text;
  for(const input of inputFields){
   const value=layer[input.dataset.text];
   if(input.type==='checkbox')input.checked=!!value;
   else input.value=typeof value==='number'?Math.round(value*Number(input.dataset.scale||1)*10000)/10000:value;
  }
  $('shortStart').value=fmt(layer.start,true);$('shortEnd').value=fmt(layer.end,true);
  $('shortStart').disabled=$('shortEnd').disabled=layer.whole;
 }
 function select(id,seek=false){
  active=id;panel.open=true;
  const layer=item();
  if(seek&&layer){
   const start=layer.whole?settings().start:layer.start;
   if(start<bounds()[0]||start>=bounds()[1]){scope(false);nativePlayback(start,false);}
   else seekAbsolute(start);
  }
  paint();readout();if(view)drawTrack(view.origin,view.span);
 }
 function commit(){checkpoint();readout();paint();tracks();}
 function addLayer(){
  if(add.disabled)return;
  const s=settings(),start=clamp(timelineClock(),s.start,Math.max(s.start,s.end-.25));
  const layer={...base,id:crypto.randomUUID(),text:'Your text',start,end:Math.min(s.end,start+3),whole:false};
  overlays.push(layer);select(layer.id,true);commit();
  panel.scrollIntoView({block:'nearest'});$('shortBody').focus({preventScroll:true});$('shortBody').select();
 }
 add.onclick=addLayer;
 $('shortLayer').onchange=()=>select($('shortLayer').value,true);
 $('shortDuplicate').onclick=()=>{
  const layer=item();if(!layer||overlays.length>=24)return;
  const duplicate={...layer,id:crypto.randomUUID(),y:clamp(layer.y+.07,0,1)};
  overlays.push(duplicate);select(duplicate.id);commit();
 };
 $('shortDelete').onclick=()=>{overlays=overlays.filter(o=>o.id!==active);active=overlays.at(-1)?.id??null;commit();};
 $('shortUndo').onclick=()=>historyMove(past,future).then(readout);
 $('shortRedo').onclick=()=>historyMove(future,past).then(readout);
 $('shortBody').oninput=()=>{item().text=$('shortBody').value;paint();if(view)drawTrack(view.origin,view.span);};
 $('shortBody').onchange=commit;
 for(const input of inputFields){
  input.oninput=()=>{
   const layer=item();if(!layer||!input.validity.valid||input.value==='')return;
   layer[input.dataset.text]=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber/Number(input.dataset.scale||1):input.value;
   paint();
  };
  input.onchange=commit;
 }
 for(const edge of ['Start','End'])$('short'+edge).onchange=()=>{
  const layer=item();const at=parse($('short'+edge).value);
  if(setTiming(layer,edge==='Start'?at:layer.start,edge==='End'?at:layer.end))commit();
  else readout();
 };
 for(const button of panel.querySelectorAll('[data-position]'))button.onclick=()=>{
  Object.assign(item(),{x:.5,y:Number(button.dataset.position),align:'center'});commit();
 };
 $('shortApply').onclick=()=>{
  const name=$('shortPreset').value;
  Object.assign(item(),base,builtins[name]||presets[name]||{});commit();
 };
 $('shortSave').onclick=()=>{
  const name=prompt('Text style name')?.trim().slice(0,60);if(!name)return;
  if(Object.hasOwn(builtins,name))return notice('Choose a name different from the built-in styles.',true);
  presets={...presets,[name]:Object.fromEntries(Object.keys(base).map(key=>[key,item()[key]]))};
  try{localStorage.setItem('playthru.text.presets',JSON.stringify(presets));renderPresets();$('shortPreset').value=name;}
  catch{notice('Could not save the text style on this device.',true);}
 };
 $('shortSafe').onchange=()=>paint();
 function layoutStage(){
  const ratio=layout==='vertical'?9/16:16/9;
  const height=Math.min(editPlayer.clientHeight,editPlayer.clientWidth/ratio);
  stage.style.width=height*ratio+'px';stage.style.height=height+'px';
  return height;
 }
 function style(node,layer,height){
  const size=layer.size*height;
  Object.assign(node.style,{left:layer.x*100+'%',top:layer.y*100+'%',
   transform:'translate('+({left:'0',right:'-100',center:'-50'}[layer.align])+'%,-50%)',
   fontFamily:layer.font+',sans-serif',fontSize:size+'px',fontWeight:layer.bold?'700':'400',
   fontStyle:layer.italic?'italic':'normal',color:layer.color,textAlign:layer.align,lineHeight:layer.spacing,
   webkitTextStroke:size*layer.outline*2+'px '+layer.outlineColor,
   textShadow:layer.shadow?size*.055+'px '+size*.055+'px #0008':'none'});
 }
 function paint(){
  if(drag)return;
  const height=layoutStage();
  stage.hidden=!source||editVideo.hidden;guide.hidden=!$('shortSafe').checked||!panel.open;
  art.replaceChildren();exact.replaceChildren();
  for(const layer of overlays){
   const node=document.createElement('div');
   node.className='short-text-object';node.layer=layer;node.key=visualKey(layer);
   const bitmap=bitmaps.get(node.key);
   if(bitmap){
    const image=new Image();image.alt='';image.src='data:image/png;base64,'+bitmap;
    image.onload=()=>{if(drag!==layer)node.classList.add('exact-ready');};
    exact.append(image);node.bitmap=image;
   }
   node.classList.toggle('selected',layer.id===active&&panel.open);
   for(const line of layer.text.replaceAll('\r','').split('\n')){
    const row=document.createElement('span');row.className='short-text-line';row.textContent=line||'\u00a0';
    row.style.backgroundColor=layer.background+Math.round(layer.opacity*255).toString(16).padStart(2,'0');
    if(layer.opacity)row.style.paddingInline='0.1em';
    node.append(row);
   }
   if(panel.open){
    node.onpointerdown=e=>startDrag(e,node,false);
    if(layer.id===active){
     const handle=document.createElement('span');handle.className='short-resize';handle.title='Resize text';
     handle.onpointerdown=e=>startDrag(e,node,true);node.append(handle);
    }
   }
   style(node,layer,height);art.append(node);
  }
  clock();queuePreview();
 }
 function clock(){
  if(!source)return;
  const at=timelineClock(),s=settings();
  const reveal=highlight?window.revealConfig?.():null;
  const elapsed=reveal?.freeze?window.revealElapsed?.():null;
  const split=s.start+(reveal?.time||0),hold=reveal?.freeze?reveal.freeze_duration:0;
  const shownAt=elapsed==null?at+(at>split?hold:0):split+elapsed;
  for(const node of art.children){
   const o=node.layer;
   let a=o.whole?s.start:Math.max(s.start,o.start),b=o.whole?s.end:Math.min(s.end,o.end);
   if(a>split)a+=hold;if(b>split)b+=hold;
   node.hidden=shownAt<a||shownAt>=b;
   if(node.bitmap)node.bitmap.hidden=node.hidden||drag===o;
   if(!node.hidden){
    const factor=Math.min(1,(b-a)/(o.fadeIn+o.fadeOut||1));
    node.style.opacity=clamp(Math.min(o.fadeIn?(shownAt-a)/(o.fadeIn*factor):1,o.fadeOut?(b-shownAt)/(o.fadeOut*factor):1),0,1);
    if(node.bitmap)node.bitmap.style.opacity=node.style.opacity;
   }
  }
 }
 function startDrag(e,node,resize){
  if(e.button!==0||drag)return;
  e.preventDefault();e.stopPropagation();
  const layer=node.layer,rect=stage.getBoundingClientRect();
  const x=e.clientX,y=e.clientY,prior={x:layer.x,y:layer.y,size:layer.size};
  active=layer.id;drag=layer;node.classList.remove('exact-ready');if(node.bitmap)node.bitmap.hidden=true;stage.setPointerCapture(e.pointerId);node.classList.add('selected');
  function snap(value,targets){
   return targets.find(target=>Math.abs(value-target)<.018)??clamp(value,.035,.965);
  }
  stage.onpointermove=event=>{
   if(event.pointerId!==e.pointerId)return;
   if(resize)layer.size=clamp(prior.size+(event.clientY-y)/rect.height,.02,.24);
   else{
    layer.x=snap(prior.x+(event.clientX-x)/rect.width,[.05,.5,.95]);
    layer.y=snap(prior.y+(event.clientY-y)/rect.height,[.05,.5,.95]);
    stage.classList.toggle('short-guide-x',[.05,.5,.95].includes(layer.x));stage.style.setProperty('--text-guide-x',layer.x*100+'%');
    stage.classList.toggle('short-guide-y',[.05,.5,.95].includes(layer.y));stage.style.setProperty('--text-guide-y',layer.y*100+'%');
   }
   style(node,layer,rect.height);
  };
  const end=event=>{
   if(event.pointerId!==e.pointerId||!drag)return;
   if(event.type!=='pointerup')Object.assign(layer,prior);
   drag=null;stage.onpointermove=stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=null;
   stage.classList.remove('short-guide-x','short-guide-y');commit();
  };
  stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=end;
 }
 function drawTrack(origin,span){
  if(trackDrag)return;
  view={origin,span};track.hidden=!source||!overlays.length;
  track.replaceChildren();
  if(track.hidden)return;
  const s=settings();
  for(const o of overlays){
   const a=o.whole?s.start:o.start,b=o.whole?s.end:o.end;
   if(b<=origin||a>=origin+span)continue;
   const block=document.createElement('div');block.className='short-block';
   block.classList.toggle('selected',o.id===active);block.tabIndex=0;
   block.textContent=o.text.split('\n')[0]||'Text';block.title=block.textContent+' · '+fmt(a,true)+' → '+fmt(b,true);
   const position=(start,end)=>{
    block.style.left=Math.max(0,(start-origin)/span)*100+'%';
    block.style.width=Math.max(0,Math.min(1,(end-origin)/span)-Math.max(0,(start-origin)/span))*100+'%';
   };
   position(a,b);
   for(const edge of ['start','end']){
    const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.dataset.edge=edge;
    block.append(handle);
   }
   block.onkeydown=e=>{if(e.key==='Enter'){e.stopPropagation();select(o.id,true);}};
   block.onpointerdown=e=>{
    if(e.button!==0)return;
    e.preventDefault();const scale=span/track.clientWidth,x=e.clientX,edge=e.target.dataset.edge;
    let start=a,end=b;
    trackDrag=true;track.setPointerCapture(e.pointerId);
    track.onpointermove=event=>{
     const d=(event.clientX-x)*scale;
     if(edge==='start')start=clamp(a+d,0,b-.04);
     else if(edge==='end')end=clamp(b+d,a+.04,source.duration);
     else{start=clamp(a+d,0,Math.max(0,source.duration-(b-a)));end=start+b-a;}
     position(start,end);
    };
    const finish=event=>{
     if(!trackDrag)return;
     trackDrag=false;
     if(event.type==='pointerup'&&Math.abs(event.clientX-x)>2){
      track.onpointermove(event);setTiming(o,start,end);
     }
     track.onpointermove=track.onpointerup=track.onpointercancel=track.onlostpointercapture=null;
     select(o.id,event.type==='pointerup');commit();
    };
    track.onpointerup=track.onpointercancel=track.onlostpointercapture=finish;
   };
   track.append(block);
  }
 }
 window.textEditRunning=()=>Boolean(drag||trackDrag);
 window.textOverlays=()=>structuredClone(overlays);
 window.restoreTextOverlays=items=>{overlays=Array.isArray(items)?items:[];if(!item())active=overlays[0]?.id??null;paint();readout();};
 window.paintShortText=paint;
 window.tickShortText=clock;
 window.drawShortTrack=drawTrack;
 window.shortTextControls=readout;
 document.addEventListener('recordingchange',()=>{overlays=[];active=null;paint();readout();});
 let animation=0;
 function animate(){
  clock();animation=0;
  if(!editVideo.paused&&overlays.some(o=>o.fadeIn||o.fadeOut))animation=requestAnimationFrame(animate);
 }
 for(const event of ['timeupdate','seeked','loadedmetadata','playing','pause'])editVideo.addEventListener(event,()=>{
  if(!animation)animate();
  if(!renderTimer&&[...art.children].some(node=>!node.hidden&&node.layer.text.trim()&&!bitmaps.has(node.key)))queuePreview();
 });
 panel.ontoggle=paint;
 readout();paint();
})();

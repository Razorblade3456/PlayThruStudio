'use strict';
(()=>{
 const sizes=[12,14,16,20,24,28,32,36,48,64,72];
 let lastSize=24;
 try{const saved=Number(localStorage.getItem('playthru.text.size'));if(saved>=6&&saved<=144)lastSize=saved;}catch{}
 const fonts=['Arial','Arial Black','Verdana','Georgia','Trebuchet MS'];
 const base={font:'Arial',size:.075,bold:true,italic:false,color:'#ffffff',outlineColor:'#000000',outline:.045,
  shadow:false,background:'#000000',opacity:0,align:'center',spacing:1.15,tracking:0,fadeIn:0,fadeOut:0,x:.5,y:.22};
 const builtins={
  'Bold white':{},'Yellow emphasis':{color:'#ffe04d',size:.085},'White with shadow':{outline:0,shadow:true},
  'Minimal cinematic':{font:'Georgia',size:.048,bold:false,outline:0,shadow:true,y:.82},
  'Meme style':{font:'Arial Black',size:.09,outline:.075,y:.16}
 };
 let overlays=[],active=null,drag=null,trackDrag=null,view=null,inline=null,lastClick=null;
 const stage=document.createElement('div');stage.className='short-text-stage';editPlayer.append(stage);
 const guide=document.createElement('div');guide.className='short-safe';stage.append(guide);
 const exact=document.createElement('div');exact.className='short-text-exact';stage.append(exact);
 const art=document.createElement('div');art.className='short-text-art';stage.append(art);
 const bitmaps=new Map();
 let renderTimer=0,renderPending=null;
 const visualKey=layer=>JSON.stringify([layout,layer.text,layer.marks,layer.pointSize,...Object.keys(base).filter(key=>!key.startsWith('fade')).map(key=>layer[key])]);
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
 const panel=document.createElement('details');panel.className='short-text-panel';panel.id='textToolPanel';
 panel.innerHTML=`<summary>On-screen text</summary>
 <div class="cinema-tools"><label>Text layer<select id="shortLayer"></select></label>
 <button id="shortDuplicate">Duplicate</button><button id="shortDelete">Delete</button><button id="shortUndo">Undo</button><button id="shortRedo">Redo</button>
 <label class="subtitle-toggle"><input type="checkbox" id="shortSafe"> Shorts safe area</label></div>
 <div id="shortFields" hidden>
 <label>Text<textarea id="shortBody" rows="3" maxlength="600"></textarea></label>
 <div class="cinema-tools"><button id="selectionBold">Bold selection</button><button id="selectionItalic">Italic selection</button><button id="selectionClear">Clear selection style</button></div>
 <div class="cinema-tools"><label>Style preset<select id="shortPreset"></select></label><button id="shortApply">Apply style</button><button id="shortSave">Save style</button></div>
 <div class="short-fields">
  <label>Font<select data-text="font">${fonts.map(f=>'<option>'+f+'</option>').join('')}</select></label>
  <label>Font size<input id="shortFontSize" type="number" min="6" max="144" step="any" list="shortFontSizes"></label>
  <datalist id="shortFontSizes">${sizes.map(size=>'<option value="'+size+'">').join('')}</datalist>
  <label>Alignment<select data-text="align"><option>left</option><option>center</option><option>right</option></select></label>
  <label>Text color<input type="color" data-text="color"></label>
  <label>Outline color<input type="color" data-text="outlineColor"></label>
  <label>Outline (% of text size)<input type="number" data-text="outline" data-scale="100" min="0" max="16" step=".5"></label>
  <label>Background<input type="color" data-text="background"></label>
  <label>Background opacity (%)<input type="number" data-text="opacity" data-scale="100" min="0" max="100" step="5"></label>
  <label>Line spacing<input type="number" data-text="spacing" min=".8" max="2" step=".05"></label>
  <label>Letter spacing (em)<input type="number" data-text="tracking" min="-.05" max=".2" step=".01"></label>
  <label class="subtitle-toggle"><input type="checkbox" id="shortSnap" checked> Snap text guides</label>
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
  $('shortFontSize').value=layer.pointSize??Math.round(layer.size*320);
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
  const layer={...base,pointSize:lastSize,id:crypto.randomUUID(),text:'Your text',start,end:Math.min(s.end,start+3),whole:false};
  overlays.push(layer);select(layer.id,true);commit();
  const node=[...art.children].find(child=>child.layer===layer);
  if(node&&!node.hidden)editInline(node);
  else {$('shortBody').focus({preventScroll:true});$('shortBody').select();}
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
 function charStyles(layer){
  const chars=[...layer.text],styles=chars.map(()=>({}));
  for(const mark of layer.marks||[]){
   for(let i=mark.start;i<Math.min(mark.end,chars.length);i++){
    if(mark.bold!==undefined)styles[i].bold=mark.bold;
    if(mark.italic!==undefined)styles[i].italic=mark.italic;
   }
  }
  return styles;
 }
 function saveStyles(layer,styles){
  const marks=[];
  for(const prop of ['bold','italic']){
   for(let i=0;i<styles.length;){
    const value=styles[i]?.[prop];
    let end=i+1;
    while(end<styles.length&&styles[end]?.[prop]===value)end++;
    if(value!==undefined)marks.push({start:i,end,[prop]:value});
    i=end;
   }
  }
  if(marks.length>120){notice('This overlay has too many separately formatted ranges.',true);return false;}
  layer.marks=marks;return true;
 }
 function setBody(layer,text){
  const before=[...layer.text],after=[...text],styles=charStyles(layer);
  let prefix=0,suffix=0;
  while(prefix<Math.min(before.length,after.length)&&before[prefix]===after[prefix])prefix++;
  while(suffix<Math.min(before.length,after.length)-prefix&&before.at(-suffix-1)===after.at(-suffix-1))suffix++;
  const next=[...styles.slice(0,prefix),...Array.from({length:after.length-prefix-suffix},()=>({})),...styles.slice(before.length-suffix)];
  if(saveStyles(layer,next))layer.text=text;
 }
 $('shortBody').oninput=()=>{const layer=item();if(!layer)return;setBody(layer,$('shortBody').value);paint();if(view)drawTrack(view.origin,view.span);};
 for(const [id,prop] of [['selectionBold','bold'],['selectionItalic','italic'],['selectionClear',null]]){
  $(id).onclick=()=>{
   const field=$('shortBody'),layer=item(),first=field.selectionStart,last=field.selectionEnd;
   if(!layer||first===last){notice('Select words in the text box first.');return;}
   const a=[...field.value.slice(0,first)].length,b=[...field.value.slice(0,last)].length;
   const styles=charStyles(layer),value=prop&&!styles.slice(a,b).every(row=>row[prop]??layer[prop]);
   for(let i=a;i<b;i++){if(prop)styles[i][prop]=value;else styles[i]={};}
   if(saveStyles(layer,styles))commit();
   field.focus({preventScroll:true});field.setSelectionRange(first,last);
  };
 }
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
  delete item().pointSize;Object.assign(item(),base,builtins[name]||presets[name]||{});commit();
 };
 $('shortSave').onclick=()=>{
  const name=prompt('Text style name')?.trim().slice(0,60);if(!name)return;
  if(Object.hasOwn(builtins,name))return notice('Choose a name different from the built-in styles.',true);
  presets={...presets,[name]:{...Object.fromEntries(Object.keys(base).map(key=>[key,item()[key]])),pointSize:item().pointSize}};
  try{localStorage.setItem('playthru.text.presets',JSON.stringify(presets));renderPresets();$('shortPreset').value=name;}
  catch{notice('Could not save the text style on this device.',true);}
 };
 $('shortSafe').onchange=()=>paint();
 $('shortFontSize').oninput=event=>{
  const input=event.target,layer=item();
  if(layer&&input.validity.valid&&input.value){layer.pointSize=input.valueAsNumber;paint();}
 };
 $('shortFontSize').onchange=()=>{
  if(!item()?.pointSize)return readout();
  lastSize=item().pointSize;
  try{localStorage.setItem('playthru.text.size',String(lastSize));}catch{}
  commit();
 };
 function layoutStage(){
  const ratio=layout==='vertical'?9/16:16/9;
  const height=Math.min(editPlayer.clientHeight,editPlayer.clientWidth/ratio);
  stage.style.width=height*ratio+'px';stage.style.height=height+'px';
  return height;
 }
 function style(node,layer,height){
  const size=layer.pointSize==null?layer.size*height:layer.pointSize/320*Math.min(height,height*(layout==='vertical'?9/16:16/9));
  Object.assign(node.style,{left:layer.x*100+'%',top:layer.y*100+'%',
   transform:'translate('+({left:'0',right:'-100',center:'-50'}[layer.align])+'%,-50%)',
   fontFamily:layer.font+',sans-serif',fontSize:size+'px',fontWeight:layer.bold?'700':'400',
   fontStyle:layer.italic?'italic':'normal',letterSpacing:(layer.tracking||0)*size+'px',color:layer.color,textAlign:layer.align,lineHeight:layer.spacing,
   webkitTextStroke:size*layer.outline*2+'px '+layer.outlineColor,
   textShadow:layer.shadow?size*.055+'px '+size*.055+'px #0008':'none'});
 }
 function paint(){
  if(drag||inline)return;
  const height=layoutStage();
  stage.hidden=!source||editVideo.hidden||original;guide.hidden=!$('shortSafe').checked||!panel.open;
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
   const styles=charStyles(layer);
   let offset=0;
   for(const line of layer.text.replaceAll('\r','').split('\n')){
    const row=document.createElement('span');row.className='short-text-line';
    const chars=[...line];
    if(!chars.length)row.textContent='\u00a0';
    for(let i=0;i<chars.length;){
     const mark=styles[offset+i]||{},signature=JSON.stringify(mark);
     let end=i+1;
     while(end<chars.length&&JSON.stringify(styles[offset+end]||{})===signature)end++;
     const run=document.createElement('span');run.textContent=chars.slice(i,end).join('');
     if(mark.bold!==undefined)run.style.fontWeight=mark.bold?'700':'400';
     if(mark.italic!==undefined)run.style.fontStyle=mark.italic?'italic':'normal';
     row.append(run);i=end;
    }
    offset+=chars.length+1;
    row.style.backgroundColor=layer.background+Math.round(layer.opacity*255).toString(16).padStart(2,'0');
    if(layer.opacity)row.style.paddingInline='0.1em';
    node.append(row);
   }
   node.tabIndex=layer.id===active?0:-1;
   node.setAttribute('aria-label','Text overlay. Enter edits text. Arrow keys move the box.');
   node.onfocus=()=>{active=layer.id;readout();};
   node.onkeydown=e=>{
    if(e.target!==node)return;
    if(e.key==='Enter'){e.preventDefault();e.stopPropagation();editInline(node);return;}
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();e.stopPropagation();
    const pixels=e.shiftKey?10:1,rect=stage.getBoundingClientRect();
    if(e.key==='ArrowLeft'||e.key==='ArrowRight')layer.x=clamp(layer.x+(e.key==='ArrowLeft'?-pixels:pixels)/rect.width,0,1);
    else layer.y=clamp(layer.y+(e.key==='ArrowUp'?-pixels:pixels)/rect.height,0,1);
    active=layer.id;commit();[...art.children].find(child=>child.layer===layer)?.focus({preventScroll:true});
   };
   node.onpointerdown=e=>startDrag(e,node,false);
   node.ondblclick=e=>{e.preventDefault();e.stopPropagation();editInline(node);};
   if(layer.id===active){
    for(const corner of ['nw','ne','sw','se']){
     const handle=document.createElement('span');handle.className='short-resize '+corner;handle.title='Resize text';
     handle.onpointerdown=e=>startDrag(e,node,corner);node.append(handle);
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
 function editInline(node){
  if(inline)return;
  const layer=node.layer,box=node.getBoundingClientRect(),frame=stage.getBoundingClientRect();
  active=layer.id;panel.open=true;readout();
  const field=document.createElement('textarea');inline=field;
  field.className='inline-text-edit';field.maxLength=600;field.value=layer.text;field.setAttribute('aria-label','Edit overlay text');
  style(field,layer,frame.height);
  field.style.left=Math.max(0,Math.min(frame.width-90,box.left-frame.left))+'px';
  field.style.top=Math.max(0,Math.min(frame.height-46,box.top-frame.top))+'px';
  field.style.width=Math.min(frame.width,Math.max(90,box.width+34))+'px';
  field.style.minHeight=Math.max(44,box.height+12)+'px';field.style.transform='none';
  node.style.visibility='hidden';if(node.bitmap)node.bitmap.style.visibility='hidden';
  field.oninput=()=>{
   setBody(layer,field.value);$('shortBody').value=layer.text;
   field.style.height='auto';field.style.height=Math.min(frame.height,field.scrollHeight+4)+'px';
  };
  field.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();field.blur();}};
  field.onblur=()=>{inline=null;field.remove();commit();};
  stage.append(field);field.focus({preventScroll:true});field.select();
 }
 function startDrag(e,node,resize){
  if(e.button!==0||drag||inline)return;
  e.preventDefault();e.stopPropagation();
  const layer=node.layer,rect=stage.getBoundingClientRect(),box=node.getBoundingClientRect();
  if(!rect.width||!rect.height)return;
  const x=e.clientX,y=e.clientY,prior={x:layer.x,y:layer.y,size:layer.size,pointSize:layer.pointSize};
  const anchorX=rect.left+layer.x*rect.width,anchorY=rect.top+layer.y*rect.height;
  const offsetsX=[box.left-anchorX,(box.left+box.right)/2-anchorX,box.right-anchorX];
  const offsetsY=[box.top-anchorY,(box.top+box.bottom)/2-anchorY,box.bottom-anchorY];
  const vx=[0,rect.width/2,rect.width],vy=[0,rect.height/2,rect.height];
  for(const other of art.children){
   if(other===node||other.hidden)continue;
   const o=other.getBoundingClientRect();
   vx.push(o.left-rect.left,(o.left+o.right)/2-rect.left,o.right-rect.left);
   vy.push(o.top-rect.top,(o.top+o.bottom)/2-rect.top,o.bottom-rect.top);
  }
  active=layer.id;drag=layer;node.classList.remove('exact-ready');if(node.bitmap)node.bitmap.hidden=true;
  stage.setPointerCapture(e.pointerId);node.classList.add('selected');let moved=false;
  function snap(value,targets,offsets,span,axis,enabled){
   let nearest=7,result=value,guide=null;
   if(enabled)for(const target of targets)for(const offset of offsets){
    const distance=Math.abs(value*span+offset-target);
    if(distance<nearest){nearest=distance;result=(target-offset)/span;guide=target;}
   }
   stage.classList.toggle('short-guide-'+axis,guide!==null);
   if(guide!==null)stage.style.setProperty('--text-guide-'+axis,guide/span*100+'%');
   return clamp(result,0,1);
  }
  stage.onpointermove=event=>{
   if(event.pointerId!==e.pointerId)return;
   if(!moved&&Math.hypot(event.clientX-x,event.clientY-y)<2)return;
   moved=true;
   if(resize){
    const dx=(event.clientX-x)*(resize.includes('w')?-1:1),dy=(event.clientY-y)*(resize.includes('n')?-1:1);
    const delta=Math.abs(dx)>Math.abs(dy)?dx/Math.max(1,box.width)*prior.size:dy/rect.height;
    if(prior.pointSize!=null)layer.pointSize=clamp(Math.round(prior.pointSize*(1+delta/prior.size)),6,144);
    else layer.size=clamp(prior.size+delta,.02,.24);
   }else{
    const enabled=$('shortSnap').checked&&!event.altKey;
    layer.x=snap(prior.x+(event.clientX-x)/rect.width,vx,offsetsX,rect.width,'x',enabled);
    layer.y=snap(prior.y+(event.clientY-y)/rect.height,vy,offsetsY,rect.height,'y',enabled);
   }
   style(node,layer,rect.height);
  };
  const end=event=>{
   if(event.pointerId!==e.pointerId||!drag)return;
   if(event.type!=='pointerup')Object.assign(layer,prior);
   drag=null;stage.onpointermove=stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=null;
   stage.classList.remove('short-guide-x','short-guide-y');
   if(moved)commit();
   else{
    for(const other of art.children)other.classList.toggle('selected',other===node);
    if(node.bitmap){node.bitmap.hidden=false;node.classList.add('exact-ready');}
    node.focus({preventScroll:true});readout();
    if(event.type==='pointerup'){
     const at=performance.now();
     if(lastClick?.id===layer.id&&at-lastClick.at<420){lastClick=null;editInline(node);}
     else lastClick={id:layer.id,at};
    }
   }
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
    const points=window.timelineSnapPoints?.(o)||[];
    trackDrag=true;track.setPointerCapture(e.pointerId);
    track.onpointermove=event=>{
     const d=(event.clientX-x)*scale;
     if(edge==='start')start=clamp(a+d,0,b-.04);
     else if(edge==='end')end=clamp(b+d,a+.04,source.duration);
     else{start=clamp(a+d,0,Math.max(0,source.duration-(b-a)));end=start+b-a;}
     [start,end]=window.snapTimelineRange?.(start,end,edge,scale,points)||[start,end];
     if(end-start<.04){if(edge==='start')start=end-.04;else end=start+.04;window.clearTimelineSnap?.();}
     position(start,end);
    };
    const finish=event=>{
     if(!trackDrag)return;
     trackDrag=false;
     const moved=event.type==='pointerup'&&Math.abs(event.clientX-x)>2;
     if(moved){
      track.onpointermove(event);setTiming(o,start,end);
     }
     window.clearTimelineSnap?.();
     track.onpointermove=track.onpointerup=track.onpointercancel=track.onlostpointercapture=null;
     select(o.id,event.type==='pointerup'&&!moved);commit();
    };
    track.onpointerup=track.onpointercancel=track.onlostpointercapture=finish;
   };
   track.append(block);
  }
 }
 window.textSnapRanges=()=>{const s=settings();return overlays.map(o=>({owner:o,a:o.whole?s.start:o.start,b:o.whole?s.end:o.end}));};
 window.textEditRunning=()=>Boolean(drag||trackDrag||inline);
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

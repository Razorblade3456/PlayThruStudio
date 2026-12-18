'use strict';
(()=>{
const panel=$('mascotStudio'), body=$('mascotBody'),video=$('video'),flick=window.flickMascot;
const names=['Neutral watching','Slow blink','Double blink','Head tilt','Side glance','Posture adjustment','Upward glance','Amused smile','Surprised','Confused'];
const colors={Black:'#292932',White:'#edeae3',Grey:'#82858c',Blue:'#526fa6',Green:'#547c68',Red:'#ae5564'};
let motions=names.map((name,pose)=>({name,pose})),actors=[{name:'Remy',accent:'#9d91c9',skin:'#dfab90'}],presets={},events=[],queue=[],seed=crypto.getRandomValues(new Uint32Array(1))[0],selected=0,raf=0,loaded=false;
body.innerHTML='<label><input id="msOn" type="checkbox"> Include mascot in preview and export</label><div class="cinema-tools"><label>Mascot<select id="msActor"></select></label><label>Shirt<select id="msShirt"></select></label><label>Size<input id="msSize" type="range" min="8" max="60" value="27"></label><label>Opacity<input id="msOpacity" type="range" min="5" max="100" value="100"></label></div><p class="hint">Generate a clip preview in the editor. Drag the mascot on the video to place it. Pause or seek to insert a reaction.</p><div id="msLibrary" aria-label="Manual reactions"></div><div class="cinema-tools"><button id="msInsert">Insert at Playhead</button><button id="msPreview">Preview selected clip</button></div><div id="msTrack" class="timeline" aria-label="Reaction timeline"></div><div id="msEvents"></div><details><summary>Idle timing, library and presets</summary><label><input type="checkbox" id="msIdle" checked> Randomized idles</label><div class="ai-grid"><label>Minimum seconds<input id="msMin" type="number" min="1" max="120" value="4"></label><label>Maximum seconds<input id="msMax" type="number" min="1" max="120" value="12"></label></div><div id="msEnabled"></div><label><input id="msRandom" type="checkbox"> Random shirt per export</label><div class="cinema-tools"><select id="msPreset"></select><button id="msSave">Save preset</button><button id="msLoad">Load preset</button><label>Import rig or motion JSON<input id="msImport" type="file" accept=".json"></label><select id="msKind"><option>Animation</option><option>Mascot</option></select><button id="msRename">Rename</button><button id="msEarlier">Move earlier</button><button id="msRemove">Remove</button></div></details><div class="cinema-tools"><label><input type="checkbox" id="msWhole"> Whole recording for queue or transparent MOV</label><button id="msAlpha">Export transparent MOV</button><button id="msQueue">Queue clip</button><button id="msBatch">Export queue (0)</button></div><p id="msStatus" class="hint" role="status"></p>';
const insertReaction=$('msInsert');
const flickOptions=document.createElement('details');
flickOptions.id='flickOptions';flickOptions.hidden=true;
flickOptions.innerHTML=`<summary>Flick animation</summary><label class="subtitle-toggle"><input type="checkbox" id="msFlickIdle" checked> Automatic idle animations</label>
<div class="short-fields"><label>Animation frequency<select id="msFlickFrequency"><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
<label>Floating intensity<input id="msFlickFloat" type="range" min="0" max="100" value="55"></label></div>
<label class="subtitle-toggle"><input id="msFlickEffects" type="checkbox" checked> Ghost effects</label>
<label class="subtitle-toggle"><input id="msFlickAutoReveal" type="checkbox" checked> Automatic reveal reaction</label>`;
$('msLibrary').before(flickOptions);
const placementHint=body.querySelector('.hint');
const overlay=document.createElement('canvas');overlay.id='mascotOverlay';overlay.width=overlay.height=128;overlay.hidden=true;overlay.style.cssText='position:absolute;z-index:1;touch-action:none;cursor:move';$('player').append(overlay);
const opt=(name,value)=>new Option(name,value);
for(const c of Object.keys(colors))$('msShirt').add(opt(c,c));
let x=.93,y=.95,enabled=[1,2,3,4,5,6],key='',audition=null;
const sprites=new Map();
async function loadSprite(uri,w,h){
 if(typeof uri!=='string'||!uri.startsWith('data:image/png;base64,')||uri.length>3000000)throw Error('Use a PNG data URL under 2 MB.');
 if(sprites.has(uri))return;
 const image=new Image();image.src=uri;await image.decode();
 if(image.width!==w||image.height!==h)throw Error('Artwork must be '+w+' × '+h+' pixels.');
 sprites.set(uri,image);
}
function draw(ctx,actor,color,pose,k,opacity){
 const strip=motions.find(m=>m.pose===pose)?.strip,img=sprites.get(strip||actor.sheet);
 if(img){ctx.save();ctx.globalAlpha=opacity;ctx.drawImage(img,k*128,strip?0:Math.min(9,pose)*128,128,128,0,0,128,128);ctx.restore();return;}
 ctx.save();ctx.globalAlpha=opacity;
 const phase=k/12*Math.PI*2,p=Math.sin(Math.PI*k/11)**2;
 const ellipse=(cx,cy,rx,ry,fill)=>{ctx.beginPath();ctx.ellipse(cx,cy,rx,ry,0,0,Math.PI*2);ctx.fillStyle=fill;ctx.fill();};
 const path=(d,fill,stroke,width=2)=>{const shape=new Path2D(d);if(fill){ctx.fillStyle=fill;ctx.fill(shape);}if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.lineCap='round';ctx.stroke(shape);}};
 const ink='#25232c';
 ellipse(64,103,43,24,'#474453');ellipse(64,101,39,20,'#635f70');
 ctx.translate(pose===5?2*p:0,pose===0?Math.sin(phase)*.8:0);
 path('M19 123 Q21 94 44 89 L54 85 L73 85 L86 90 Q104 94 110 123 Q68 130 19 123Z',color,ink);
 path('M42 105 Q39 112 38 122 M87 104 Q91 112 92 122',null,ink);
 path('M52 80 L52 91 Q64 101 77 90 L74 78Z',actor.skin,ink);
 ctx.translate(64,83);ctx.rotate((pose===3?.10:pose===9?-.07:0)*p);ctx.translate(-64,-83);
 ellipse(64,55,33,37,ink);ellipse(64,57,30,34,actor.skin);
 path('M32 59 Q22 40 36 24 L34 19 L45 20 Q51 9 76 15 Q95 17 97 38 L90 52 L84 37 Q77 47 66 47 L72 35 Q58 48 43 48 L48 39 Q39 45 35 60Z','#24232b',ink);
 path('M29 57 C22 3 103 0 99 57',null,ink,6);path('M29 52 C26 9 98 5 99 51',null,actor.accent,3);
 for(const xx of [31,96]){ellipse(xx,59,8,14,ink);ellipse(xx,59,5,10,actor.accent);}
 const blink=pose===1?1-.94*p:pose===2?1-.94*Math.sin(phase*12/11)**2:1;
 for(const xx of [53,77]){ellipse(xx+(pose===4?3*p:0),59-(pose===6?3*p:0),3.3,Math.max(.6,(4.6+(pose===8?2*p:0))*blink),'#111117');}
 path('M48 '+(51-(pose===9?3*p:0))+' Q53 49 58 51 M72 51 Q77 49 82 51',null,ink,1.8);
 if(pose===8&&p>.05)ellipse(65,76,2.5,1+3*p,ink);else path('M59 75 Q65 '+(77+(pose===7?5*p:0))+' 71 '+(75-(pose===7?2*p:0)),null,ink);
 ctx.restore();
}
const isFlick=(actor)=>actor?.id==='flick';
const currentActor=()=>$('msActor').value==='flick'?flick.actor:actors[+$('msActor').value||0];
const flickPosition={x:.04,y:.94},regularPosition={x:.93,y:.95};
let positions={flick:{...flickPosition},regular:{...regularPosition}},lastActor='regular',lastDrawing='',lastDrawingActor=null;
const activeType=()=>isFlick(currentActor())?'flick':'regular';
const visibleEvents=()=>events.flatMap((event,i)=>((event.actorId==='flick')===isFlick(currentActor()))?[{event,i}]:[]);
const flickMotions=flick.reactions.map(([name,label])=>({name:label,pose:name}));
const shownMotions=()=>isFlick(currentActor())?flickMotions:motions;
const eventName=event=>event.actorId==='flick'?flick.names.get(event.pose)||'Flick reaction':
 motions.find(m=>m.pose===event.pose)?.name||names[event.pose]||'Reaction';
function config(){
 return {actor:currentActor(),shirt:$('msShirt').value,size:+$('msSize').value/100,opacity:+$('msOpacity').value/100,
  x,y,positions:{...positions,[activeType()]:{x,y}},idle:$('msIdle').checked,
  min:Math.max(1,+$('msMin').value||4),max:Math.max(1,+$('msMax').value||12),
  enabled:[...enabled],random:$('msRandom').checked,events:events.map(e=>({...e})),seed,
  flickIdle:$('msFlickIdle').checked,flickFrequency:$('msFlickFrequency').value,
  flickFloat:+$('msFlickFloat').value/100,flickEffects:$('msFlickEffects').checked,
  flickAutoReveal:$('msFlickAutoReveal').checked};
}
function timer(c,d){
 const manual=c.events.filter(e=>e.actorId!=='flick');
 let n=c.seed,r=()=>((n=(Math.imul(1664525,n)+1013904223)>>>0)/4294967296),t=0,last=-1,items=[];
 while(c.idle&&c.enabled.length&&(t+=c.min+r()*Math.max(0,c.max-c.min))<d){
  let pool=c.enabled.filter(v=>v!==last);
  if(!pool.length)pool=c.enabled;
  last=pool[Math.floor(r()*pool.length)];
  if(!manual.some(e=>Math.abs(e.t-t)<1))items.push({t,pose:last});
  t+=1;
 }
 return [...items,...manual].sort((a,b)=>a.t-b.t);
}
function at(t,items){const event=items.findLast(e=>e.t<=t&&t<e.t+1);return event?[event.pose,Math.min(11,Math.floor((t-event.t)*12))]:[0,Math.floor(t*6)%12];}
function rows(){
 const box=$('msEvents'),track=$('msTrack');box.replaceChildren();track.replaceChildren();
 const s=settings(),duration=Math.max(.25,$('msWhole').checked&&source?source.duration:s.end-s.start);
 for(const {event} of visibleEvents()){
  const mark=document.createElement('button');mark.className='ms-mark';
  mark.title=eventName(event)+' · '+fmt(event.t,true);mark.style.left=Math.min(98,100*event.t/duration)+'%';
  mark.onpointerdown=e=>{
   const before=event.t;mark.setPointerCapture(e.pointerId);
   mark.onpointermove=v=>{
    const rect=track.getBoundingClientRect();
    event.t=Math.max(0,Math.min(duration-.01,duration*(v.clientX-rect.left)/rect.width));
    mark.style.left=100*event.t/duration+'%';key='';
   };
   mark.onpointerup=()=>{rows();checkpoint();paint();tracks();};
   mark.onpointercancel=()=>{event.t=before;rows();key='';paint();};
  };
  track.append(mark);
  const row=document.createElement('div');row.className='cinema-tools';
  const field=document.createElement('input');field.type='number';field.step='.083';field.min='0';
  field.value=event.t.toFixed(3);field.setAttribute('aria-label','Reaction seconds');
  field.onchange=()=>{event.t=Math.max(0,Math.min(duration,+field.value||0));key='';checkpoint();paint();tracks();};
  const button=document.createElement('button');button.textContent='Remove';
  button.onclick=()=>{events.splice(events.indexOf(event),1);rows();key='';checkpoint();paint();tracks();};
  row.append(eventName(event),field,button);box.append(row);
 }
}
function flickStyle(c){return {effects:c.flickEffects,look:c.x>.5?-1:1};}
function artwork(g,c,pose,frame){
 if(isFlick(c.actor))flick.draw(g,pose,frame,flickStyle(c));
 else draw(g,c.actor,shirtColor(c),pose,frame,1);
}
function library(){
 const actorMenu=$('msActor'),current=actorMenu.value;
 actorMenu.replaceChildren(...actors.map((a,i)=>opt(a.name,i)),opt(flick.actor.name,'flick'));
 if([...actorMenu.options].some(o=>o.value===current))actorMenu.value=current;
 $('msPreset').replaceChildren(...Object.keys(presets).map(n=>opt(n,n)));
 const box=$('msLibrary'),c=config(),ghost=isFlick(c.actor);box.replaceChildren();
 placementHint.textContent=ghost?'Drag Flick on the preview to place him. Pick a reaction and insert it at the playhead.':
  'Generate a clip preview in the editor. Drag the mascot on the video to place it. Pause or seek to insert a reaction.';
 flickOptions.hidden=!ghost;$('msShirt').parentElement.hidden=ghost;
 for(const id of ['msIdle','msMin','msMax','msRandom'])$(id).parentElement.hidden=ghost;
 $('msEnabled').hidden=ghost;
 const protect=ghost;$('msRename').disabled=$('msEarlier').disabled=$('msRemove').disabled=protect;
 shownMotions().forEach((motion,i)=>{
  const card=document.createElement('div');card.className='mascot-motion-card';
  const button=document.createElement('button'),canvas=document.createElement('canvas');
  canvas.width=canvas.height=128;canvas.style.width='55px';canvas.setAttribute('aria-hidden','true');
  const pose=ghost?flick.poses.findIndex(p=>p.id===motion.pose):motion.pose;
  artwork(canvas.getContext('2d'),c,pose,5);
  button.append(canvas,document.createTextNode(motion.name));button.className='secondary';
  button.setAttribute('aria-pressed',String(i===selected));
  button.onclick=()=>{
   selected=i;for(const child of box.querySelectorAll('[aria-pressed]'))child.setAttribute('aria-pressed',String(child===button));
   card.append(insertReaction);
   audition={time:performance.now(),pose,canvas,length:ghost?flick.duration(motion.pose):1};
   paint();
  };
  card.append(button);if(i===selected)card.append(insertReaction);box.append(card);
 });
 $('msEnabled').replaceChildren();
 names.slice(1,7).forEach((name,i)=>{
  const label=document.createElement('label'),checkbox=document.createElement('input');
  checkbox.type='checkbox';checkbox.checked=enabled.includes(i+1);
  checkbox.onchange=()=>{enabled=enabled.filter(v=>v!==i+1);if(checkbox.checked)enabled.push(i+1);key='';checkpoint();};
  label.append(checkbox,name);$('msEnabled').append(label);
 });
}
let schedule=[],lastPlan='';
function paint(){
 cancelAnimationFrame(raf);raf=0;
 const c=config(),ghost=isFlick(c.actor);
 overlay.hidden=!$('msOn').checked||video.hidden||window.editorOriginal?.();
 let sample=null;
 if(audition){
  const phase=(performance.now()-audition.time)/1000/audition.length;
  const g=audition.canvas.getContext('2d');
  if(phase<1){
   sample=[audition.pose,Math.floor(phase*12)];
   g.clearRect(0,0,128,128);artwork(g,c,...sample);
  }else{g.clearRect(0,0,128,128);artwork(g,c,audition.pose,5);audition=null;}
 }
 if(!overlay.hidden&&source){
  const s=settings(),whole=$('msWhole').checked&&valid();
  if(whole){s.start=0;s.end=source.duration;}
  const t=whole?absoluteClock():relativeClock();
  let pose,frame,bob=0;
  if(ghost){
   s.image_reveals=window.imageReveals?.()||[];
   const signature=JSON.stringify([c.events,c.seed,c.flickIdle,c.flickFrequency,c.flickAutoReveal,c.x,c.y,c.size,
    s.start,s.end,s.layout,s.reveal,s.manual_cuts,s.image_reveals]);
   if(signature!==lastPlan){schedule=flick.plan(c,s);lastPlan=signature;key='';}
   const elapsed=whole?null:window.revealElapsed?.();
   const sampleNo=Math.floor(flick.clock(absoluteClock()-s.start,s,elapsed)*12+1e-5);
   [pose,frame]=flick.frameAt(sampleNo/12,schedule);
   bob=flick.hover(Math.max(0,sampleNo),c.flickFloat);
  }else{
   const signature=JSON.stringify([c.events,c.enabled,c.min,c.max,c.idle,c.seed,s.end-s.start]);
   if(signature!==key){schedule=timer(c,s.end-s.start);key=signature;lastPlan='';}
   [pose,frame]=revealPose(t,schedule,window.revealConfig?.(),window.revealElapsed?.());
  }
  if(sample)[pose,frame]=sample;
  const drawing=[shirtColor(c),pose,frame,bob,c.flickEffects,c.x>.5,sprites.size].join('/');
  if(c.actor!==lastDrawingActor||drawing!==lastDrawing){
   const g=overlay.getContext('2d');g.clearRect(0,0,128,128);g.save();g.translate(0,bob);
   artwork(g,c,pose,frame);g.restore();lastDrawing=drawing;lastDrawingActor=c.actor;
  }
  overlay.style.opacity=c.opacity;
  const player=$('player'),w=player.clientWidth,h=player.clientHeight,r=editorRatio(video);
  const vw=Math.min(w,h*r),vh=vw/r,side=Math.min(vw,vh)*c.size;
  overlay.style.width=side+'px';overlay.style.left=((w-vw)/2+(vw-side)*x)+'px';
  overlay.style.top=((h-vh)/2+(vh-side)*y)+'px';overlay.dataset.dx=vw-side;overlay.dataset.dy=vh-side;
 }
 if(audition||(!overlay.hidden&&(!video.paused||window.revealPlaying?.())&&!video.ended))raf=requestAnimationFrame(paint);
}
overlay.onpointerdown=e=>{overlay.setPointerCapture(e.pointerId);const sx=e.clientX,sy=e.clientY,ox=x,oy=y;overlay.onpointermove=v=>{x=Math.max(0,Math.min(1,ox+(v.clientX-sx)/overlay.dataset.dx));y=Math.max(0,Math.min(1,oy+(v.clientY-sy)/overlay.dataset.dy));paint();};};overlay.onlostpointercapture=()=>{overlay.onpointermove=null;checkpoint();};
async function persist(){await api('mascot-library',{actors,motions,presets});}
document.addEventListener('recordingchange',()=>{seed=crypto.getRandomValues(new Uint32Array(1))[0];events=[];key='';rows();});
panel.ontoggle=async()=>{if(panel.open&&!loaded){try{const d=await api('mascot-library',{});if(d.actors?.length){actors=d.actors.filter(a=>a.id!=='flick');if(!actors.length)actors=[{name:'Remy',accent:'#9d91c9',skin:'#dfab90'}];motions=d.motions;presets=d.presets;for(const a of actors)if(a.sheet)await loadSprite(a.sheet,1536,1280);for(const m of motions)if(m.strip)await loadSprite(m.strip,1536,128);}loaded=true;library();}catch(e){notice(e.message,true);}}paint();};library();
for(const ev of ['play','pause','seeking','seeked','loadeddata','ended','emptied'])video.addEventListener(ev,paint);
body.oninput=event=>{if(event.target!==$('msActor'))paint();};
body.addEventListener('change',event=>{if(event.target.id.startsWith('ms')&&event.target.type!=='file')checkpoint();});
$('msActor').onchange=()=>{
 positions[lastActor]={x,y};lastActor=activeType();({x,y}=positions[lastActor]);
 selected=0;audition=null;key=lastPlan='';library();rows();checkpoint();tracks();paint();
};
$('msPreview').onclick=()=>{
 if(!$('msWhole').checked){$('preview').click();return;}
 if(!source)return;
 scope(false);nativePlayback(0,false);lastPreview='whole:'+source.id;paint();
};
$('msWhole').onchange=()=>{rows();key='';paint();};
$('msInsert').onclick=()=>{
 const ghost=isFlick(currentActor());
 if(!source||video.hidden||!valid())return notice('Open a recording before inserting a reaction.',true);
 const time=timelineClock(),s=settings();
 if(!$('msWhole').checked&&(time<s.start||time>=s.end))
  return notice('Move the playhead inside the selected clip to insert a reaction.',true);
 const motion=shownMotions()[selected];if(!motion)return;
 const canvas=insertReaction.parentElement.querySelector('canvas');
 const pose=ghost?flick.poses.findIndex(entry=>entry.id===motion.pose):motion.pose;
 audition=video.paused&&canvas?{time:performance.now(),pose,canvas,length:ghost?flick.duration(motion.pose):1}:null;
 events.push({t:$('msWhole').checked?time:time-s.start,pose:motion.pose,...(ghost?{actorId:'flick'}:{})});
 rows();key=lastPlan='';checkpoint();tracks();paint();
};
$('msSave').onclick=async()=>{const name=prompt('Preset name');if(name){presets[name]=config();await persist();library();}};
$('msLoad').onclick=()=>{const c=presets[$('msPreset').value];if(c){restore({...c,active:$('msOn').checked,open:panel.open});checkpoint();tracks();}};
$('msImport').onchange=async e=>{try{const d=JSON.parse(await e.target.files[0].text());if(typeof d.name!=='string'||!d.name.trim())throw Error('A name is required.');if(d.strip){await loadSprite(d.strip,1536,128);const used=new Set(motions.map(m=>m.pose));let pose=10;while(used.has(pose))pose++;if(pose>=32)throw Error('The library supports 22 additional sprite strips.');motions.push({name:d.name,pose,strip:d.strip});}else if(d.sheet){await loadSprite(d.sheet,1536,1280);actors.push({name:d.name,sheet:d.sheet,accent:'#9988bb',skin:'#dfab90'});}else if(Number.isInteger(d.pose)&&d.pose>=0&&d.pose<10)motions.push({name:d.name,pose:d.pose});else if([d.skin,d.accent].every(v=>/^#[a-f0-9]{6}$/i.test(v)))actors.push(d);else throw Error('Use a mascot with name, skin and accent hex colors, or a motion with name and pose (0â€“9).');await persist();library();}catch(err){notice(err.message,true);}};
for(const id of ['msRename','msEarlier','msRemove'])$(id).onclick=async()=>{if(isFlick(currentActor()))return;const anim=$('msKind').value==='Animation',list=anim?motions:actors,i=anim?selected:+$('msActor').value;if(id==='msRename'){const name=prompt('New name',list[i].name);if(name)list[i].name=name;}else if(id==='msEarlier'&&i>0)[list[i-1],list[i]]=[list[i],list[i-1]];else if(id==='msRemove'&&list.length>1)list.splice(i,1);selected=0;await persist();library();};
function shirtColor(c){const palette=Object.values(colors);return c.random?palette[c.seed%palette.length]:colors[c.shirt];}
$('msOn').onchange=paint;
window.repaintMascot=paint;
function revealPose(t,items,r,elapsed=null){
 const reactionTime=elapsed??(t-r?.time);
 return r?.reaction&&reactionTime>=0&&reactionTime<2?[8,Math.min(11,Math.floor(reactionTime*6))]:at(t,items);
}
function payload(s,c,transparent){
 const ghost=isFlick(c.actor),canvas=document.createElement('canvas');canvas.width=1536;
 const num=ghost?flick.poses.length:Math.max(10,...motions.map(m=>m.pose+1));
 canvas.height=num*128;
 const g=canvas.getContext('2d');
 for(let pose=0;pose<num;pose++)for(let k=0;k<12;k++){
  g.save();g.translate(k*128,pose*128);artwork(g,c,pose,k);g.restore();
 }
 g.globalCompositeOperation='destination-in';g.fillStyle='rgba(0,0,0,'+c.opacity+')';
 g.fillRect(0,0,canvas.width,canvas.height);
 const r=transparent?null:s.reveal,hold=r?.freeze?r.freeze_duration:0,d=s.end-s.start+hold;
 const items=ghost?flick.plan(c,s,transparent):timer(c,s.end-s.start);
 const frames=Array.from({length:Math.ceil(d*12)},(_,i)=>{
  const t=i/12;
  if(ghost){const [p,k]=flick.frameAt(t,items);return p*12+k;}
  const elapsed=r?t-r.time:0,clock=elapsed>0?t-Math.min(hold,elapsed):t;
  const [p,k]=revealPose(clock,items,r,hold&&elapsed>=0?elapsed:null);return p*12+k;
 });
 return {...s,mascot:{atlas:canvas.toDataURL().split(',')[1],frames,size:c.size,x:c.x,y:c.y,transparent,
  ...(ghost?{flickFloat:c.flickFloat}:{})}};
}
async function exportOne(s,c,alpha){s={text_overlays:window.textOverlays?.()||[],image_reveals:window.imageReveals?.()||[],...s};
 if(s.subtitle_range&&!$('msWhole').checked)c={...c,events:c.events.map(event=>({...event,t:event.t+s.subtitle_range[0]}))};
 let done=false;await job('mascot',payload(s,c,alpha),r=>{displayExport(r);done=true;});return done;}
async function selection(){if($('msWhole').checked&&source)return {...settings(),start:0,end:source.duration,footage:'entire',mascot_whole:true,subtitle_enabled:false};if(!valid())throw Error('Select valid clip timestamps first.');const s=settings();s.subtitle_enabled=await prepareSubtitleExport(s);return s;}
for(const id of ['msAlpha','msQueue'])$(id).onclick=async()=>{try{if(busy)return;const s=await selection(),c=config();if(id==='msQueue'){queue.push([s,c]);$('msBatch').textContent='Export queue ('+queue.length+')';}else await exportOne(s,c,id==='msAlpha');}catch(e){notice(e.message,true);}};
$('msBatch').onclick=async()=>{while(!busy&&queue.length){if(!await exportOne(...queue[0],false))break;queue.shift();$('msBatch').textContent='Export queue ('+queue.length+')';}};
function restore(c){
 if(!c)return;
 $('msOn').checked=c.active??c.open;
 events=Array.isArray(c.events)?c.events:[];
 positions={flick:{...flickPosition},regular:{...regularPosition},...c.positions};
 const oldFlick=isFlick(c.actor);
 $('msActor').value=oldFlick?'flick':String(Math.max(0,actors.findIndex(a=>a.name===c.actor?.name)));
 lastActor=activeType();
 x=c.x??positions[lastActor].x;y=c.y??positions[lastActor].y;
 positions[lastActor]={x,y};
 enabled=c.enabled||[];seed=Number.isInteger(c.seed)?c.seed:seed;
 $('msSize').value=(c.size??.27)*100;$('msOpacity').value=(c.opacity??1)*100;
 $('msShirt').value=c.shirt||'Black';$('msMin').value=c.min??4;$('msMax').value=c.max??12;
 $('msRandom').checked=!!c.random;$('msIdle').checked=c.idle!==false;
 $('msFlickIdle').checked=c.flickIdle!==false;$('msFlickFrequency').value=c.flickFrequency||'low';
 $('msFlickFloat').value=(c.flickFloat??.55)*100;
 $('msFlickEffects').checked=c.flickEffects!==false;$('msFlickAutoReveal').checked=c.flickAutoReveal!==false;
 panel.open=!!c.open;selected=0;audition=null;key=lastPlan='';library();rows();paint();
}
window.mascotEdit={
 active:()=>$('msOn').checked,export:async s=>exportOne(s,config(),false),get:()=>({...config(),active:$('msOn').checked,open:panel.open}),
 set:restore,visibleEvents,move:(i,t)=>{if(events[i])events[i].t=t;rows();key=lastPlan='';paint();}
};
})();

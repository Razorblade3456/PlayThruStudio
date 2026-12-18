'use strict';
(()=>{
 const panel=document.createElement('details');panel.id='revealToolPanel';
 panel.innerHTML='<summary>Reveal</summary><h4>Highlight a Detail</h4><label class="subtitle-toggle"><input id="revealOn" type="checkbox"> Enable reveal</label><div id="revealFields" hidden><div class="cinema-tools"><button id="revealPick">Select / adjust area</button><button id="revealClear">Clear area</button><button id="revealHere">Use playhead</button></div><div class="ai-grid"><label>Time in clip (s)<input id="revealTime" type="number" min="0" step=".01"></label><label>Duration (s)<input id="revealLength" type="number" min=".25" max="10" step=".25" value="2"></label><label>Zoom<input id="revealZoom" type="number" min="1" max="3" step=".05" value="1.25"></label><label>Sound<select id="revealSound"><option value="">None</option><option>Chime</option><option>Tap</option></select></label></div><label class="subtitle-toggle"><input id="revealOutline" type="checkbox" checked> Highlight outline</label><div class="ai-grid"><label>Outline color<input id="revealColor" type="color" value="#ffdf91"></label><label>Thickness<input id="revealWidth" type="range" min=".1" max="2" step=".1" value=".3"></label><label>Corner roundness<input id="revealRound" type="range" min="0" max="100" value="0"></label><button id="revealReset">Reset outline</button></div><label class="subtitle-toggle"><input id="revealReaction" type="checkbox" checked> React with enabled mascot</label><label class="subtitle-toggle"><input id="revealFreeze" type="checkbox"> Freeze frame</label><label id="freezeField" hidden>Freeze duration (s)<input id="revealHold" type="number" min=".25" max="10" step=".25" value="2"></label></div>';
 const flickFields=document.createElement('div');
 flickFields.className='short-fields';
 flickFields.innerHTML=`<label>Flick Reveal Reaction<select id="effectFlickReaction"><option value="">None</option>${window.flickMascot.reactions.map(([id,name])=>`<option value="${id}">${name}</option>`).join('')}</select></label>
 <label id="effectFlickAimField">Flashlight aim<select id="effectFlickAim"><option value="highlight">Highlighted area</option><option value="center">Frame center</option></select></label>`;
 panel.querySelector('#revealReaction').parentElement.after(flickFields);
 $('editTracks').before(panel);
 $('effectFlickReaction').value='flashlight';
 const layer=document.createElement('div'),box=document.createElement('div');
 layer.className='reveal-selection';box.className='reveal-box';layer.append(box);editPlayer.append(layer);
 let hold=null,played=false,prior=null,anchor=null;
 let rect=null,picking=false,frame=0,drag=null,sounded=false,ctx=null;
 const clamp=(n,a=0,b=1)=>Math.min(b,Math.max(a,n));
 function frameMapping(){
  const output=layout==='vertical'?9/16:16/9,ratio=source.width/source.height/output;
  const crop=$('framing').value==='crop',z=+$('editPictureZoom').value;
  const w=(crop?Math.max(1,ratio):Math.min(1,ratio))*z;
  const h=(crop?Math.max(1,1/ratio):Math.min(1,1/ratio))*z;
  return [(1-w)/2,(1-h)/2,w,h];
 }
 function projected(){
  if(!anchor||!source)return rect;
  const [x,y,w,h]=frameMapping();
  const a=clamp(x+anchor[0]*w),b=clamp(y+anchor[1]*h);
  const c=clamp(x+(anchor[0]+anchor[2])*w),d=clamp(y+(anchor[1]+anchor[3])*h);
  return c-a>=.005&&d-b>=.005?[a,b,c-a,d-b]:null;
 }
 function captureAnchor(area){
  if(!area)return null;
  const [x,y,w,h]=frameMapping();
  const a=clamp((area[0]-x)/w),b=clamp((area[1]-y)/h);
  const c=clamp((area[0]+area[2]-x)/w),d=clamp((area[1]+area[3]-y)/h);
  return c>a&&d>b?[a,b,c-a,d-b]:null;
 }
 function draft(){return {on:$('revealOn').checked,rect:drag?rect:projected(),anchor,time:+$('revealTime').value,duration:+$('revealLength').value,zoom:+$('revealZoom').value,outline:$('revealOutline').checked,outline_color:$('revealColor').value,outline_width:+$('revealWidth').value,outline_rounding:+$('revealRound').value,reaction:$('revealReaction').checked,flickReaction:$('effectFlickReaction').value,flickAim:$('effectFlickAim').value,sound:$('revealSound').value,freeze:$('revealFreeze').checked,freeze_duration:+$('revealHold').value};}
 window.revealDraft=draft;
 window.revealConfig=()=>{const r=draft();return r.on&&r.rect&&r.time>=0&&r.time<settingsDuration()&&r.duration>=.25&&r.duration<=10&&(!r.freeze||(r.freeze_duration>=.25&&r.freeze_duration<=10))&&r.zoom>=1&&r.zoom<=3?r:null;};
 function settingsDuration(){return parse($('end').value)-parse($('start').value);}
 function here(){$('revealTime').value=Math.min(Math.max(0,settingsDuration()-.01),relativeClock()).toFixed(2);}
 function changed(){ if($('revealZoom').valueAsNumber>3)$('revealZoom').value=3;$('revealFields').hidden=!$('revealOn').checked;$('freezeField').hidden=!$('revealFreeze').checked;flickFields.hidden=!$('revealReaction').checked;$('effectFlickAimField').hidden=$('effectFlickReaction').value!=='flashlight';paint();window.repaintMascot?.();tracks();checkpoint(); }
 window.restoreReveal=r=>{
  r??={};rect=r.rect??null;anchor=r.anchor??null;picking=false;window.cancelRevealHold();
  for(const [id,key,fallback] of [['Time','time',0],['Length','duration',2],['Hold','freeze_duration',2],['Zoom','zoom',1.25],['Color','outline_color','#ffdf91'],['Width','outline_width',.3],['Round','outline_rounding',0],['Sound','sound','']])$('reveal'+id).value=id==='Zoom'?clamp(Number(r.zoom)||fallback,1,3):r[key]??fallback;
  for(const [id,key,fallback] of [['On','on',false],['Outline','outline',true],['Reaction','reaction',true],['Freeze','freeze',false]])$('reveal'+id).checked=r[key]??fallback;
  $('effectFlickReaction').value=r.flickReaction??'flashlight';
  $('effectFlickAim').value=r.flickAim??'highlight';
  changed();
 };
 document.addEventListener('recordingchange',()=>window.restoreReveal(null));
 $('revealOn').onchange=()=>{if($('revealOn').checked&&!rect)here();else picking=false;changed();};
 panel.addEventListener('change',e=>{if(!e.target.closest('#mediaRevealPanel'))changed();});
 for(const id of ['revealColor','revealWidth','revealRound','revealZoom'])$(id).addEventListener('input',paint);
 $('revealReset').onclick=()=>{
  $('revealColor').value='#ffdf91';$('revealWidth').value=.3;$('revealRound').value=0;$('revealOutline').checked=true;
  changed();
 };
 $('revealHere').onclick=()=>{here();changed();};
 $('revealClear').onclick=()=>{rect=null;anchor=null;picking=false;changed();};
 $('revealPick').onclick=()=>{if(!source||!valid()||busy){notice('Select a valid clip before choosing a reveal area.');return;}
  const t=absoluteClock();
  editVideo.pause();
  if(!highlight||original||(!direct&&!liveProxy)){
   scope(true);original=false;$('editOriginal').textContent='◉ Show Original';nativePlayback(t,false);
  }
  window.cancelRevealHold();picking=!picking;rect=projected();paint();};
 function point(e){const b=layer.getBoundingClientRect();return [clamp((e.clientX-b.left)/b.width),clamp((e.clientY-b.top)/b.height)];}
 layer.onpointerdown=e=>{
  if(!picking)return;e.preventDefault();e.stopPropagation();rect=projected();const [x,y]=point(e);
  let mode='draw';
  if(rect){const [a,b,w,h]=rect;if(Math.abs(x-a-w)<.04&&Math.abs(y-b-h)<.04)mode='resize';else if(x>=a&&x<a+w&&y>=b&&y<b+h)mode='move';}
  drag={x,y,old:rect,mode};layer.setPointerCapture(e.pointerId);
 };
 layer.onpointermove=e=>{
  if(!drag)return;const [x,y]=point(e),{x:a,y:b,old,mode}=drag;
  if(mode==='move')rect=[clamp(old[0]+x-a,0,1-old[2]),clamp(old[1]+y-b,0,1-old[3]),old[2],old[3]];
  else if(mode==='resize')rect=[old[0],old[1],clamp(x-old[0],0,1-old[0]),clamp(y-old[1],0,1-old[1])];
  else rect=[Math.min(a,x),Math.min(b,y),Math.abs(x-a),Math.abs(y-b)];
  paint();
 };
 layer.onpointerup=e=>{if(!drag)return;layer.onpointermove(e);if(rect[2]<.005||rect[3]<.005)rect=drag.old;
  else {
   const selected=captureAnchor(rect);
   if(selected)anchor=selected;else {rect=drag.old;notice('Select an area on the visible footage.');}
  }
  drag=null;picking=false;changed();};
 layer.onpointercancel=()=>{if(drag)rect=drag.old;drag=null;picking=false;paint();};
 window.revealPlaying=()=>!!hold&&!hold.paused;
 window.revealElapsed=()=>{const r=window.revealConfig();return hold?hold.elapsed:r?.freeze&&played?relativeClock()-r.time+r.freeze_duration:null;};
 window.cancelRevealHold=()=>{hold=null;played=false;prior=null;};
 window.toggleRevealHold=()=>{
  if(!hold)return false;
  hold.paused=!hold.paused;hold.last=performance.now();updatePlayButton();paint();return true;
 };
 function paint(){
  if(frame)cancelAnimationFrame(frame);frame=0;
  if(!source||!highlight||original||(!direct&&!liveProxy)||editVideo.hidden){layer.hidden=true;if(hold)window.cancelRevealHold();return;}
  const r=window.revealConfig(),position=relativeClock(),now=performance.now();
  const freezing=r?.freeze&&!picking&&!window.segmentIsDeleted?.(settings().start+r.time);
  if(hold&&!freezing){hold=null;editVideo.play().catch(()=>{});}
  if(freezing&&position<r.time-.02){played=false;hold=null;}
  if(freezing&&!played&&!editVideo.paused&&!editVideo.seeking&&position>=r.time&&
     (prior!=null&&prior<r.time||position-r.time<=1/(source.fps||30))){
   played=true;hold={last:now,elapsed:0,paused:false};editVideo.pause();
   const t=settings().start+r.time;
   if(position-r.time>.001)editVideo.currentTime=direct?t:t-bakedStart;
   updatePlayButton();
  }
  if(!editVideo.seeking)prior=position;
  if(hold&&!hold.paused){
   hold.elapsed+=(now-hold.last)*editVideo.playbackRate/1000;hold.last=now;
   if(hold.elapsed>=r.freeze_duration){hold=null;editVideo.play().catch(()=>{});}
  }
  const t=hold?r.time+hold.elapsed:position+(played&&freezing?r.freeze_duration:0);
  const length=freezing?Math.max(r.duration,r.freeze_duration):r?.duration;
  const active=r&&!picking&&t>=r.time&&t<r.time+length;
  const w=editVideo.offsetWidth,h=editVideo.offsetHeight;
  Object.assign(layer.style,{width:w+'px',height:h+'px',left:(editPlayer.clientWidth-w)/2+'px',top:(editPlayer.clientHeight-h)/2+'px',pointerEvents:picking?'auto':'none'});
  layer.hidden=!picking&&!(active&&r.outline);
  const area=drag?rect:projected(),a=area||[0,0,0,0],ramp=active?clamp(Math.min(t-r.time,r.time+length-t)/.35):0,z=1+(active?r.zoom-1:0)*ramp*ramp*(3-2*ramp);
  const cx=a[0]+a[2]/2,cy=a[1]+a[3]/2,b=+$('editPictureZoom').value,k=b*z;
  const ox=clamp(z*cx-.5,0,z-1),oy=clamp(z*cy-.5,0,z-1);
  const dx=-ox+z*(1-b)/2,dy=-oy+z*(1-b)/2;
  editVideo.style.transformOrigin='0 0';editVideo.style.transform='translate('+dx*100+'%,'+dy*100+'%) scale('+k+')';
  editVideo.style.clipPath='inset('+[-dy/k,(dx+k-1)/k,(dy+k-1)/k,-dx/k].map(n=>Math.max(0,n)*100+'%').join(' ')+')';
  const x=z*a[0]-ox,y=z*a[1]-oy;
  box.hidden=!area;Object.assign(box.style,{left:x*100+'%',top:y*100+'%',width:a[2]*z*100+'%',height:a[3]*z*100+'%'});
  const look=r||draft(),thickness=Math.max(1,h*look.outline_width/100)*z;
  Object.assign(box.style,{borderColor:look.outline_color+'d6',borderWidth:thickness+'px',borderRadius:Math.min(a[2]*w,a[3]*h)*z*look.outline_rounding/200+'px'});
  layer.classList.toggle('picking',picking);
  if(!active)sounded=false;
  if(active&&r.sound&&!sounded&&(!editVideo.paused||hold)){sounded=true;if(t-r.time<.18){ctx??=new AudioContext();ctx.resume();const o=ctx.createOscillator(),g=ctx.createGain(),now=ctx.currentTime;o.frequency.value=r.sound==='Chime'?880:330;g.gain.setValueAtTime(.125,now);g.gain.linearRampToValueAtTime(0,now+.18);o.connect(g).connect(ctx.destination);o.start();o.stop(now+.18);}}
  if(hold){window.updateEditedClock?.();window.repaintMascot?.();window.tickShortText?.();window.tickImageReveal?.();}
  if($('framing').value==='blur'&&(active||picking))window.paintBlur?.();
  if(r&&(!editVideo.paused||(hold&&!hold.paused)))frame=requestAnimationFrame(paint);
 }
 window.paintReveal=paint;
 editVideo.addEventListener('play',()=>{if(hold){hold=null;updatePlayButton();}});
 editVideo.addEventListener('seeking',()=>{if(!hold)prior=null;});
 for(const event of ['play','pause','seeking','loadeddata','ended'])editVideo.addEventListener(event,paint);
})();

'use strict';
(()=>{
 const strip=document.createElement('div'),tools=document.createElement('div');
 const ruler=document.createElement('div'),scroll=document.createElement('div'),spacer=document.createElement('div');
 ruler.className='filmstrip-ruler';scroll.className='filmstrip-scroll';scroll.tabIndex=0;
 scroll.setAttribute('aria-label','Scroll filmstrip');scroll.append(spacer);
 const playhead=document.createElement('i');playhead.className='filmstrip-playhead';

 strip.id='previewFilmstrip';strip.hidden=true;
 strip.setAttribute('aria-label','Preview filmstrip and clip trim');
 tools.className='cinema-tools preview-timeline-tools';tools.hidden=true;
 $('editTransport').after(ruler,strip,scroll,tools);
 tools.append($('editZoom').parentElement,$('editSnap').parentElement);
 let thumbnail=null,paintedThumbnail=null,request=0,dragging=false,pending=null,timer=0,range=null,pan=null,blockPan=null;
 const cache=new Map();
 const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
 window.timelineOrigin=(fallback,span)=>clamp(pan??fallback,0,Math.max(0,source.duration-span));
 window.centerTimeline=(at,section=at)=>{
  if(!source)return;
  const span=source.duration/zoom;
  let origin=at-span/2;
  if(section>=origin+span)origin=Math.max(at-span/2,section-span*.95);
  pan=clamp(origin,0,source.duration-span);tracks();
 };
 window.finishTimelineSampling=()=>{clearTimeout(timer);request++;return pending?.catch(()=>{});};
 window.clipBlockDragging=()=>dragging;
 document.addEventListener('recordingchange',()=>{thumbnail=null;request++;pan=null;cache.clear();});
 function queueSample(){clearTimeout(timer);timer=setTimeout(sample,300);}
 async function sample(){
  if(!source||busy||subtitleLoading||pending||dragging||!range||!valid())return;
  const {origin,span,key}=range,s=settings();
  if(thumbnail?.key===key)return;
  const id=++request,images=[];
  try{
   for(const f of [.1,.3,.5,.7,.9]){
    if(busy||subtitleLoading||pending||dragging)return;
    const step=Math.max(.25,2**Math.floor(Math.log2(span/10)));
    const at=Math.round((origin+span*f)/step)*step,a=clamp(at,0,source.duration-.25);
    if(cache.has(a)){const hit=cache.get(a);cache.delete(a);cache.set(a,hit);images.push(hit);continue;}
    const capture=api('subtitles/frame',{...s,start:a,end:Math.min(a+.25,source.duration),footage:'entire',frame_time:0,thumbnail:true});
    pending=capture;
    let r;
    try{r=await capture;}finally{if(pending===capture)pending=null;}
    if(id!==request||busy){if(!busy&&range&&key!==range.key)queueSample();return;}
    if(key!==range.key){queueSample();return;}
    images.push(r.image);cache.set(a,r.image);if(cache.size>60)cache.delete(cache.keys().next().value);
   }
   thumbnail={key,images};if(!dragging)tracks();
  }catch{}
 }
 window.drawPreviewTimeline=(origin,span)=>{
  const s=settings(),key=[s.source,origin.toFixed(3),span.toFixed(3)].join('/');
  const changed=range?.key!==key;range={origin,span,key};
  strip.hidden=tools.hidden=ruler.hidden=!source;
  const images=thumbnail?.key===key?thumbnail:null;
  for(const node of [...strip.children])if(node.tagName!=='IMG'||paintedThumbnail!==images)node.remove();
  if(images&&paintedThumbnail!==images){
   for(const data of images.images){
    const img=new Image();img.src='data:image/jpeg;base64,'+data;img.alt='';img.draggable=false;strip.append(img);
   }
  }
  paintedThumbnail=images;
  if(!images&&(changed||!pending))queueSample();
  bindScrub(strip,()=>[origin,origin+span],true);
  window.attachClipBlock(strip,s,origin,span);strip.append(playhead);window.paintCleanerTimeline?.(strip,origin,span);drawRuler();updateScroll();updateHead();
 };
 document.addEventListener('click',e=>{if(e.target.closest('.clip')){pan=null;tracks();}if(e.target.closest('.clip,#preview'))queueSample();});
 function drawRuler(){
  ruler.replaceChildren();
  for(let i=0;i<=4;i++){const label=document.createElement('span');label.textContent=fmt(range.origin+range.span*i/4,range.span<12);ruler.append(label);}
 }
 function updateHead(){
  if(!range||!source)return;
  const t=timelineClock(),fraction=(t-range.origin)/range.span;
  playhead.hidden=fraction<0||fraction>1;
  playhead.style.left=clamp(fraction,0,1)*100+'%';playhead.title=fmt(t,true);
 }
 for(const e of ['timeupdate','seeking','seeked','loadedmetadata'])editVideo.addEventListener(e,updateHead);
 function updateScroll(){
  scroll.hidden=!range||range.span>=source.duration-.001;
  if(scroll.hidden)return;
  const width=scroll.clientWidth;
  spacer.style.width=Math.round(width*source.duration/range.span)+'px';
  scroll.scrollLeft=Math.round(range.origin/range.span*width);
 }
 function setPan(t){
  const next=clamp(t,0,source.duration-range.span);
  if(Math.abs(next-range.origin)<1e-6)return;
  pan=next;
  if(dragging){range.origin=pan;drawRuler();updateScroll();updateHead();blockPan?.();}
  else tracks();
 }
 scroll.onscroll=()=>{
  if(!range||scroll.hidden||!scroll.clientWidth)return;
  const t=scroll.scrollLeft/scroll.clientWidth*range.span;
  if(Math.abs(t-range.origin)>range.span/scroll.clientWidth*1.5)setPan(t);
 };
 strip.onwheel=e=>{
  if(!range||dragging||!source)return;
  e.preventDefault();
  if(e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)){
   setPan(range.origin+(e.deltaX||e.deltaY)*range.span/strip.clientWidth);return;
  }
  const point=clamp((e.clientX-strip.getBoundingClientRect().left)/strip.clientWidth,0,1);
  const at=range.origin+point*range.span;
  zoom=clamp(zoom*Math.exp(-e.deltaY*.003),1,Number($('editZoom').max));
  const span=source.duration/zoom;
  pan=clamp(at-point*span,0,source.duration-span);
  $('editZoom').value=zoom;tracks();
 };
 window.attachClipBlock=(bar,s,origin,span)=>{
  if(!valid())return;
  const block=document.createElement('div');block.className='clip-block';block.title='Drag to move clip';
  const position=(a,b,origin=range.origin)=>{
   block.style.left=Math.max(0,(a-origin)/span)*100+'%';
   block.style.width=Math.max(0,Math.min(1,(b-origin)/span)-Math.max(0,(a-origin)/span))*100+'%';
  };
  position(s.start,s.end,origin);
  for(const edge of ['start','end']){
   const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.dataset.edge=edge;handle.title='Trim '+edge;block.append(handle);
  }
  bar.append(block);
  block.onpointerdown=e=>{
   if(e.button!==0||busy)return;
   e.preventDefault();e.stopPropagation();block.setPointerCapture(e.pointerId);dragging=true;
   const edge=e.target.dataset.edge,x=e.clientX,scale=span/bar.clientWidth;
   const initial=absoluteClock(),playing=!editVideo.paused||window.revealPlaying?.(),wasHighlight=highlight;
   const originalMedia=editVideo.getAttribute('src');
   let seekFrame=0,target=initial,autoFrame=0,pointer=x,lastFrame=0;
   editVideo.pause();
   window.cancelRevealHold?.();
   function showFrame(){
    seekFrame=0;
    if(!direct&&(target<bakedStart||target>proxyEnd-.02))nativePlayback(target,false,true);
    else if(editVideo.readyState)seekAbsolute(target);
    else if(dragging)seekFrame=requestAnimationFrame(showFrame);
   }
   let a=s.start,b=s.end;
   const resetInputs=()=>{$('start').value=fmt(s.start,true);$('end').value=fmt(s.end,true);};
   const stop=()=>{
    dragging=false;blockPan=null;cancelAnimationFrame(autoFrame);cancelAnimationFrame(seekFrame);resetInputs();
    if(Math.abs(a-s.start)+Math.abs(b-s.end)<.002){seekAbsolute(initial);if(playing)editVideo.play().catch(()=>{});tracks();return;}
    checkpoint();
    const delta=s.start-a,clip=subtitleKey===clipSubtitleKey(s)&&subtitleDoc?structuredClone(subtitleDoc):null;
    const mascot=window.mascotEdit?.get(),reveal=window.revealDraft?.();
    restoring=true;
    setTimes(a,b);
    if(clip){
     clip.words=clip.words.flatMap(w=>{
      const x=Math.max(0,w.start+delta),y=Math.min(b-a,w.end+delta);
      if(y-x<.01)return [];
      const result={...w,start:x,end:y};
      if(w.parts)result.parts=w.parts.map(p=>({...p,start:p.start+delta,end:p.end+delta})).filter(p=>p.start>=x&&p.end<=y);
      return [result];
     });
     subtitleDocuments.set(clipSubtitleKey(settings()),clip);subtitleKey=null;updateSubtitleSelection();
    }
    if(mascot){mascot.events=mascot.events.map(r=>({...r,t:r.t+delta}));window.mascotEdit.set(mascot);}
    if(reveal?.rect){reveal.time+=delta;window.restoreReveal(reveal);}
    if(sound)sound={...sound,time:sound.time+delta};
    window.shiftPlacedSounds?.(delta);
    restoring=false;
    scope(wasHighlight);
    const position=playing?Math.max(a,Math.min(b-.02,initial)):target;
    if(!direct||!editVideo.readyState||editVideo.getAttribute('src')!==originalMedia)nativePlayback(position,playing);
    else {seekAbsolute(position);if(playing)editVideo.play().catch(()=>{});}
    syncRange();checkpoint();tracks();queueSample();
   };
   function move(){
    const delta=(pointer-x)*scale+range.origin-origin;
    const snap=t=>$('editSnap').checked?([0,source.duration,...candidates.flatMap(c=>[c.start,c.end])].find(n=>Math.abs(t-n)<4*scale)??t):t;
    if(edge==='start')a=clamp(snap(s.start+delta),Math.max(0,b-300),b-.25);
    else if(edge==='end')b=clamp(snap(s.end+delta),a+.25,Math.min(a+300,source.duration));
    else {a=clamp(snap(s.start+delta),0,source.duration-(s.end-s.start));b=a+s.end-s.start;}
    if(Math.abs(a-s.start)+Math.abs(b-s.end)>.002){
     $('start').value=fmt(a,true);$('end').value=fmt(b,true);$('duration').textContent=fmt(b-a,true);
     target=edge==='end'?Math.max(a,b-1/(source.fps||30)):a;
     if(!seekFrame)seekFrame=requestAnimationFrame(showFrame);
    }
    position(a,b);
   }
   blockPan=move;
   function autoScroll(now){
    const rect=bar.getBoundingClientRect(),edgeWidth=Math.min(40,rect.width*.14);
    const speed=clamp((pointer-(rect.right-edgeWidth))/edgeWidth,0,1)-clamp(((rect.left+edgeWidth)-pointer)/edgeWidth,0,1);
    const dt=Math.min(40,now-(lastFrame||now));lastFrame=now;
    if(speed)setPan(range.origin+speed*span*dt/1400);
    autoFrame=requestAnimationFrame(autoScroll);
   }
   block.onpointermove=v=>{pointer=v.clientX;move();if(!autoFrame)autoFrame=requestAnimationFrame(autoScroll);};
   block.onpointerup=stop;
   block.onpointercancel=()=>{dragging=false;blockPan=null;cancelAnimationFrame(autoFrame);cancelAnimationFrame(seekFrame);resetInputs();nativePlayback(initial,playing);refresh();tracks();};
   block.onlostpointercapture=()=>{if(dragging)stop();};
  };
 };
})();

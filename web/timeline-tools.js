'use strict';
(()=>{
 const strip=document.createElement('div'),tools=document.createElement('div');
 const ruler=document.createElement('div'),scroll=document.createElement('div'),spacer=document.createElement('div');
 ruler.className='filmstrip-ruler';scroll.className='filmstrip-scroll';scroll.tabIndex=0;
 scroll.setAttribute('aria-label','Scroll filmstrip');scroll.append(spacer);
 const playhead=document.createElement('i');playhead.className='filmstrip-playhead filmstrip-needle';
 const grip=document.createElement('button');
 grip.className='filmstrip-grip';grip.type='button';grip.setAttribute('role','slider');
 grip.setAttribute('aria-label','Timeline playhead');grip.title='Drag to seek · Left and Right step one frame';
 const readout=document.createElement('span');readout.className='filmstrip-time';readout.hidden=true;

 strip.id='previewFilmstrip';strip.hidden=true;strip.tabIndex=0;
 strip.setAttribute('aria-label','Preview filmstrip and clip trim');
 tools.className='cinema-tools preview-timeline-tools';tools.hidden=true;
 $('editTransport').after(ruler,strip,scroll,tools);
 tools.append($('editZoom').parentElement,$('editSnap').parentElement);
 let request=0,dragging=false,pending=null,timer=0,range=null,pan=null,blockPan=null;
 let scrub=null,videoFrame=0,clipSelected=false;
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
 document.addEventListener('recordingchange',()=>{request++;pan=null;cache.clear();range=null;scrub=null;clipSelected=false;readout.hidden=true;});
 window.timelineSnapPoints=(skip=null,includeHead=true)=>{
  const s=settings(),points=[s.start,s.end,...(window.segmentPoints?.()||[]).slice(1)];
  if(includeHead)points.push(timelineClock());
  for(const provider of [window.textSnapRanges,window.mediaSnapRanges,window.soundSnapRanges]){
   for(const item of provider?.()||[])if(item.owner!==skip)points.push(item.a,item.b);
  }
  return points.filter(Number.isFinite);
 };
 window.snapTimelineRange=(start,end,edge,secondsPerPixel,points,low=0,high=source?.duration)=>{
  let best=7*secondsPerPixel,shift=0,guide=null;
  if($('editSnap').checked){
   for(const point of points)for(const value of edge==='start'?[start]:edge==='end'?[end]:[start,end]){
    const delta=point-value;
    if(Math.abs(delta)>best)continue;
    const a=start+(edge==='end'?0:delta),b=end+(edge==='start'?0:delta);
    if(a<low||b>high||b<a+.0001)continue;
    best=Math.abs(delta);shift=delta;guide=point;
   }
  }
  if(guide!==null&&range&&guide>=range.origin&&guide<=range.origin+range.span){
   strip.style.setProperty('--snap-x',(guide-range.origin)/range.span*100+'%');
   strip.classList.add('has-snap-guide');
  }else strip.classList.remove('has-snap-guide');
  return [start+(edge==='end'?0:shift),end+(edge==='start'?0:shift)];
 };
 window.clearTimelineSnap=()=>strip.classList.remove('has-snap-guide');
 const observer=new ResizeObserver(()=>{if(source&&range&&strip.clientWidth!==range.width)tracks();});
 observer.observe(strip);
 function queueSample(delay=190){clearTimeout(timer);timer=setTimeout(sample,delay);}
 for(const name of ['pause','seeked'])editVideo.addEventListener(name,()=>queueSample());
 function slots(origin,span,width){
  const count=clamp(Math.ceil(width/(zoom>8?68:96)),4,16);
  const step=Math.max(.001,2**Math.floor(Math.log2(span/count)));
  const result=[];
  for(let t=Math.ceil(origin/step)*step;t<origin+span&&result.length<30;t+=step){
   result.push({at:+clamp(t,0,Math.max(0,source.duration-.04)).toFixed(5),
    left:(t-origin)/span*100,width:Math.min(step,origin+span-t)/span*100});
  }
  return result;
 }
 function paintImages(){
  for(const img of document.querySelectorAll('#previewFilmstrip img[data-at],.section-cards img[data-at]')){
   const at=+img.dataset.at;
   if(img.getAttribute('src')||!cache.has(at))continue;
   const value=cache.get(at);cache.delete(at);cache.set(at,value);img.src='data:image/jpeg;base64,'+value;
  }
 }
 window.sampleSections=()=>{paintImages();queueSample();};
 document.addEventListener('scroll',e=>{
  if(e.target.classList?.contains('section-cards'))queueSample();
 },true);
 function cardSample(){
  const cards=document.querySelector('.section-cards');
  if(!cards||!cards.clientWidth)return;
  const view=cards.getBoundingClientRect();
  for(const img of cards.querySelectorAll('img:not([src])')){
   const box=img.getBoundingClientRect();
   if(box.right>=view.left&&box.left<=view.right)return {at:+img.dataset.at};
  }
 }
 async function sample(){
  if(!source||busy||subtitleLoading||pending||dragging||scrub||window.timelineScrubbing?.()||!range||!editVideo.paused||editVideo.seeking)return;
  const batch=range;
  const center=timelineClock();
  const entry=cardSample()||batch.slots.filter(row=>!cache.has(row.at)).sort((a,b)=>Math.abs(a.at-center)-Math.abs(b.at-center))[0];
  if(!entry)return;
  const tape=source,id=request,a=Math.min(entry.at,Math.max(0,tape.duration-.25));
  const capture=api('subtitles/frame',{source:tape.id,start:a,end:Math.min(a+.25,tape.duration),
   layout:'horizontal',framing:'fit',audio:'none',footage:'entire',frame_time:entry.at-a,thumbnail:true});
  pending=capture;
  try{
   const r=await capture;
   if(source!==tape||id!==request)return;
   cache.set(entry.at,r.image);
   if(cache.size>96)cache.delete(cache.keys().next().value);
   paintImages();queueSample(22);
  }catch{
   // Another job may have taken the engine while this still was queued.
   if(!busy&&batch===range)queueSample(600);
  }finally{
   if(pending===capture)pending=null;
   if(range!==batch)queueSample();
  }
 }
 window.drawPreviewTimeline=(origin,span)=>{
  const s=settings(),width=strip.clientWidth,key=[s.source,origin.toFixed(3),span.toFixed(3),width].join('/');
  const changed=range?.key!==key;
  strip.hidden=tools.hidden=ruler.hidden=!source;
  if(changed){
   range={origin,span,key,width,slots:slots(origin,span,width)};
   strip.replaceChildren();
   for(const cell of range.slots){
    const img=new Image();img.alt='';img.draggable=false;img.dataset.at=cell.at;
    img.style.left=cell.left+'%';img.style.width=cell.width+'%';strip.append(img);
   }
   paintImages();queueSample();
  }else{
   for(const node of [...strip.children])if(node.tagName!=='IMG')node.remove();
   if(!pending)queueSample();
  }
  bindScrub(strip,()=>[origin,origin+span],true);
  const selectRange=strip.onpointerdown;
  strip.onpointerdown=e=>{
   if(e.shiftKey)selectRange(e);
   else{if(e.target!==playhead){clipSelected=false;strip.querySelector('.clip-block')?.classList.remove('is-selected');}startScrub(e);}
  };
  if(hasHighlightRange(s))window.attachClipBlock(strip,s,origin,span);
  strip.append(playhead,readout);window.paintCleanerTimeline?.(strip,origin,span);drawRuler();updateScroll();updateHead();
 };
 document.addEventListener('click',e=>{if(e.target.closest('.clip')){pan=null;clipSelected=true;tracks();}if(e.target.closest('.clip,#preview'))queueSample();});
 function drawRuler(){
  for(const label of ruler.querySelectorAll('.filmstrip-tick'))label.remove();
  for(let i=0;i<=4;i++){
   const label=document.createElement('span');label.className='filmstrip-tick';
   label.textContent=fmt(range.origin+range.span*i/4,range.span<45);ruler.append(label);
  }
  if(!grip.isConnected)ruler.append(grip);
 }
 function updateHead(){
  if(!range||!source)return;
  const t=scrub?.time??timelineClock(),fraction=(t-range.origin)/range.span;
  playhead.hidden=fraction<0||fraction>1;grip.classList.toggle('offscreen',playhead.hidden);
  grip.style.left=playhead.style.left=clamp(fraction,0,1)*100+'%';
  const stamp=fmt(t,true);
  if(scrub)readout.textContent=stamp;
  if(grip.getAttribute('aria-valuetext')!==stamp){
   grip.setAttribute('aria-valuemin','0');grip.setAttribute('aria-valuemax',source.duration);
   grip.setAttribute('aria-valuenow',t);grip.setAttribute('aria-valuetext',stamp);
  }
 }
 window.updateFilmstripHead=updateHead;
 function position(event){
  const rect=strip.getBoundingClientRect();
  return range.origin+range.span*clamp((event.clientX-rect.left)/Math.max(1,rect.width),0,1);
 }
 function jump(event,final=true,points=window.timelineSnapPoints(null,false)){
  const raw=position(event),precise=range.span<=8;
  const [time]=window.snapTimelineRange(raw,raw+.001,null,range.span/Math.max(1,strip.clientWidth),points);
  const cached=precise?sourceFrameAt(time):undefined;
  if(scrub)scrub.time=cached??time;
  seekTimeline(time,precise,final);updateHead();
 }
 function startScrub(event,selectBlock=null){
  if(!source||!range||busy||dragging||scrub||event.button!==0)return;
  event.preventDefault();
  const target=event.currentTarget,id=event.pointerId;
  const playing=!editVideo.paused||window.revealPlaying?.();
  const points=window.timelineSnapPoints(null,false),initialX=event.clientX;
  let moved=!selectBlock;
  let pendingEvent=event,scheduled=0;
  scrub={time:position(event)};
  target.setPointerCapture(id);grip.focus({preventScroll:true});
  function begin(next){
   editVideo.pause();window.cancelRevealHold?.();
   readout.hidden=false;strip.classList.add('scrubbing');jump(next,false,points);
  }
  if(moved)begin(event);
  function move(next){
   if(next.pointerId!==id||!scrub)return;
   if(!moved){if(Math.abs(next.clientX-initialX)<3)return;moved=true;begin(next);}
   pendingEvent=next;
   if(!scheduled)scheduled=requestAnimationFrame(()=>{scheduled=0;jump(pendingEvent,false,points);});
  }
  function finish(next){
   if(next.pointerId!==id)return;
   cancelAnimationFrame(scheduled);
   target.removeEventListener('pointermove',move);
   for(const name of ['pointerup','pointercancel','lostpointercapture'])target.removeEventListener(name,finish);
   if(scrub&&next.type==='pointerup'){
    if(moved)jump(next,!playing,points);
    else{clipSelected=true;selectBlock.classList.add('is-selected');}
   }
   window.clearTimelineSnap();
   scrub=null;readout.hidden=true;strip.classList.remove('scrubbing');updateHead();queueSample();
   if(moved&&playing&&next.type==='pointerup')playToggle();
  }
  target.addEventListener('pointermove',move);
  for(const name of ['pointerup','pointercancel','lostpointercapture'])target.addEventListener(name,finish);
 }
 ruler.onpointerdown=startScrub;
 function followPlayback(){
  videoFrame=0;updateHead();
  if(!editVideo.paused&&editVideo.requestVideoFrameCallback)videoFrame=editVideo.requestVideoFrameCallback(followPlayback);
 }
 editVideo.addEventListener('play',()=>{if(!videoFrame)followPlayback();});
 for(const e of ['timeupdate','seeking','seeked','loadedmetadata'])editVideo.addEventListener(e,updateHead);
 editVideo.addEventListener('seeked',()=>{
  if(source&&range&&zoom>1&&!dragging&&!scrub&&playhead.hidden)window.centerTimeline(timelineClock());
 });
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
  const at=timelineClock();
  const point=.5;
  zoom=clamp(zoom*Math.exp(-e.deltaY*.003),1,maxTimelineZoom());
  const span=source.duration/zoom;
  pan=clamp(at-point*span,0,source.duration-span);
  tracks();
 };
 window.attachClipBlock=(bar,s,origin,span)=>{
  if(!valid())return;
  const block=document.createElement('div');block.className='clip-block';
  block.classList.toggle('is-selected',clipSelected);
  block.title=clipSelected?'Drag to move the selected clip':'Click to select · drag to scrub';
  const position=(a,b,origin=range.origin)=>{
   for(const handle of block.children)
    handle.hidden=handle.dataset.edge==='start'?a<origin:b>origin+span;
   block.style.left=Math.max(0,(a-origin)/span)*100+'%';
   block.style.width=Math.max(0,Math.min(1,(b-origin)/span)-Math.max(0,(a-origin)/span))*100+'%';
  };
  for(const edge of ['start','end']){
   const handle=document.createElement('span');handle.className='trim-handle '+edge;handle.dataset.edge=edge;handle.title='Trim '+edge;block.append(handle);
  }
  position(s.start,s.end,origin);
  bar.append(block);
  block.onpointerdown=e=>{
   if(e.button!==0||busy||e.shiftKey)return;
   if(!e.target.dataset.edge&&!clipSelected){e.stopPropagation();startScrub(e,block);return;}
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
    dragging=false;blockPan=null;window.clearTimelineSnap();cancelAnimationFrame(autoFrame);cancelAnimationFrame(seekFrame);resetInputs();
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
   let moved=false;
   function move(){
    const delta=(pointer-x)*scale+range.origin-origin;
    if(!moved&&Math.abs(pointer-x)<3&&!edge)return;
    moved=true;
    const points=[0,source.duration,initial,...(window.segmentPoints?.()||[]).slice(1),
      ...candidates.filter((_,i)=>i!==active).flatMap(c=>[c.start,c.end])];
    if(edge==='start')a=clamp(s.start+delta,0,b-.25);
    else if(edge==='end')b=clamp(s.end+delta,a+.25,source.duration);
    else {a=clamp(s.start+delta,0,source.duration-(s.end-s.start));b=a+s.end-s.start;}
    const snapped=window.snapTimelineRange(a,b,edge,scale,points);
    if(snapped[1]-snapped[0]>=.25)[a,b]=snapped;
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
   block.onpointermove=v=>{if(v.pointerId!==e.pointerId)return;pointer=v.clientX;move();if(!autoFrame)autoFrame=requestAnimationFrame(autoScroll);};
   block.onpointerup=e=>{
    if(!moved&&!edge){
     dragging=false;blockPan=null;cancelAnimationFrame(autoFrame);cancelAnimationFrame(seekFrame);
     block.onpointermove=block.onpointerup=block.onpointercancel=block.onlostpointercapture=null;
     jump(e,!playing);window.clearTimelineSnap();grip.focus({preventScroll:true});
     if(playing)playToggle();
     return;
    }
    stop();
   };
   block.onpointercancel=()=>{dragging=false;blockPan=null;cancelAnimationFrame(autoFrame);cancelAnimationFrame(seekFrame);resetInputs();nativePlayback(initial,playing);refresh();tracks();};
   block.onlostpointercapture=()=>{if(dragging)stop();};
  };
 };
})();

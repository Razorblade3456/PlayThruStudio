'use strict';
(()=>{
 const bar=$('timeline'),marks=document.createElement('div'),head=document.createElement('i');
 marks.id='overviewEdits';head.id='overviewHead';bar.append(marks,head);
 const legend=document.createElement('div');
 legend.className='editLegend';bar.after(legend);
 const colors={Highlight:'#c48e16',Text:'#3975c4',Subtitles:'#278563',Media:'#984bbb',Mascot:'#cb5388',
  Audio:'#208d99',Reveal:'#e26826',Removed:'#ba233a',Split:'#6454ac',Transition:'#705239'};
 const hidden=new Set();
 for(const [kind,color] of Object.entries(colors)){
  const button=document.createElement('button');
  button.textContent=kind;button.style.borderLeft='7px solid '+color;
  button.setAttribute('aria-pressed','true');
  button.onclick=()=>{
   if(hidden.has(kind))hidden.delete(kind);else hidden.add(kind);
   button.setAttribute('aria-pressed',String(!hidden.has(kind)));draw();
  };
  legend.append(button);
 }
 window.resetOverviewZoom=()=>{
  if(zoom!==1){zoom=1;$('editZoom').value='0';window.centerTimeline(timelineClock());}
 };
 const seek=document.createElement('input');
 seek.type='range';seek.step='any';seek.min=0;seek.max=1;seek.id='playerSeek';
 seek.setAttribute('aria-label','Seek preview');
 document.querySelector('.preview-frame-tools').before(seek);
 seek.oninput=()=>{
  if(!source)return;
  const [a,b]=bounds();seekAbsolute(a+seek.valueAsNumber*(b-a));update();
 };
 function update(){
  if(!source)return;
  const t=timelineClock(),[a,b]=bounds();
  head.style.left='min(calc(100% - 2px),'+100*t/source.duration+'%)';
  bar.setAttribute('aria-valuenow',String(t));
  seek.value=(t-a)/Math.max(.001,b-a);
 }
 window.overviewHead=update;
 for(const event of ['timeupdate','seeking','loadedmetadata'])editVideo.addEventListener(event,update);
 function draw(){
  marks.replaceChildren();legend.hidden=!source;seek.hidden=!source;head.hidden=!source;
  if(!source)return;
  update();
  const s=settings(),fragment=document.createDocumentFragment();
  const rows=new Map();
  function mark(kind,start,end,panel,select,title=kind){
   if(hidden.has(kind)||!Number.isFinite(start)||start<0||start>source.duration)return;
   if(!rows.has(kind))rows.set(kind,rows.size);
   const button=document.createElement('button');
   button.title=title+' · source '+fmt(start,true);
   if(start>=s.start&&start<=s.end)button.title+=' · edited '+fmt(window.editedClock(start,s),true);
   button.setAttribute('aria-label',button.title);
   button.style.cssText='background:'+colors[kind]+';left:'+Math.min(99.6,100*start/source.duration)+'%;width:'+100*Math.max(0,end-start)/source.duration+'%;top:'+rows.get(kind)*7+'px';
   if(kind==='Removed'){
    button.style.background=panel==='cleanerPanel'?window.cleanerCategory(start,end):'#e55196';
    button.style.minWidth='0';button.style.left=100*start/source.duration+'%';
   }
   button.onpointerdown=e=>e.stopPropagation();
   button.onclick=e=>{
    e.stopPropagation();if(busy)return;
    window.resetOverviewZoom();
    if(previewLocked&&(start<s.start||start>s.end))return notice('Choose Full Recording to inspect this edit outside the locked preview.');
    editVideo.pause();seekTimeline(start);
    const tool=$(panel);
    const section=tool?.closest('details');
    if(section)section.open=true;
    select?.();
    tool?.querySelector('summary,h4')?.scrollIntoView({block:'nearest'});
    update();
   };
   fragment.append(button);
  }
  if(hasHighlightRange(s))mark('Highlight',s.start,s.end,'editTracks',()=>$('start').focus({preventScroll:true}));
  for(const layer of window.textOverlays?.()||[]){
   mark('Text',layer.whole?s.start:layer.start,layer.whole?s.end:layer.end,'textToolPanel',()=>{
    $('shortLayer').value=layer.id;$('shortLayer').onchange();
   },layer.text.slice(0,45));
  }
  for(const layer of window.imageReveals?.()||[]){
   mark('Media',layer.start,layer.end,'mediaRevealPanel',()=>{
    $('imageRevealSelect').value=layer.id;$('imageRevealSelect').onchange();
   },layer.name);
  }
  const pixelsPerSecond=bar.clientWidth/source.duration;
  let lastCaption=-Infinity;
  if($('subtitleEnabled').checked)subtitleDoc?.words.forEach((word,index)=>{
   if((word.start-lastCaption)*pixelsPerSecond<5)return;
   lastCaption=word.start;
   mark('Subtitles',s.start+word.start,s.start+word.end,'subtitlePanel',()=>{
    $('subtitleWords').children[index]?.querySelector('input')?.focus();
   },word.text);
  });
  if(window.mascotEdit.active())window.mascotEdit.visibleEvents().forEach(({event},index)=>{
   const t=s.start+event.t;
   mark('Mascot',t,t+(event.actorId==='flick'?window.flickMascot.duration(event.pose):1),'mascotStudio',
    ()=>$('msEvents').children[index]?.querySelector('input')?.focus());
  });
  if(s.sound)mark('Audio',s.start+s.sound.time,s.start+s.sound.time+.2,'audioSettings',()=>$('editSound').focus());
  s.sounds.forEach((cue,index)=>mark('Audio',s.start+cue.time,s.start+cue.time+(cue.limit||cue.duration),'audioSettings',
    ()=>$('audioSettings').querySelectorAll('input[type=number]')[index]?.focus(),cue.name));
  if(s.reveal){
   const t=s.start+s.reveal.time;
   mark('Reveal',t,t+s.reveal.duration,'revealToolPanel',()=>$('revealTime').focus(),s.reveal.freeze?'Freeze and zoom':'Zoom');
  }
  if(s.picture_zoom>1)mark('Reveal',s.start,s.end,'editTracks',()=>$('editPictureZoom').focus(),'Picture zoom');
  for(const [a,b] of s.cuts)mark('Removed',a,b,'cleanerPanel',()=>window.inspectRemoval(a,b));
  for(const [a,b,fade] of s.manual_cuts){
   const choose=()=>{$('segmentJoin').value=String(a);$('segmentJoin').dispatchEvent(new Event('change'));$('segmentJoin').focus();};
   mark('Removed',a,b,'editedLane',choose);
   if(fade)mark('Transition',a-fade/2,a,'editedLane',choose);
  }
  for(const t of window.segmentState().splits)mark('Split',t,t,'editedLane',()=>window.selectSegmentAt(t));
  marks.append(fragment);bar.style.height=45+7*rows.size+'px';
 }
 const sticky=document.querySelector('.sticky-preview');
 new ResizeObserver(()=>document.querySelector('.editor').style.setProperty('--preview-offset',sticky.offsetHeight+'px')).observe(sticky);
 window.drawOverview=draw;
 draw();
})();

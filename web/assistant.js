'use strict';
(()=>{
 const thumb=document.createElement('button');thumb.className='secondary';thumb.textContent='▧ Find Best Thumbnails';
 $('captureFrame').after(thumb);
 const panel=document.createElement('details');panel.className='assistant-thumbnails';
 panel.innerHTML=`<summary>AI Thumbnail Finder</summary>
 <div class="cinema-tools">
  <label>Search in<select id="assistantScope"><option value="selected">Selected highlight</option>
   <option value="range">Current Start–End range</option><option value="all">Detected highlights</option></select></label>
  <label>Results<select id="assistantCount"><option value="5">5</option><option value="10">10</option></select></label>
  <button id="assistantSearch" class="secondary">Search selected ranges</button>
 </div><p id="assistantStatus" class="hint" role="status"></p><div id="assistantFrames" class="assistant-frames"></div>`;
 $('editTracks').before(panel);
 const rank=document.createElement('div');rank.className='cinema-tools assistant-rank';
 rank.innerHTML=`<button id="assistantRank" class="secondary">Rank Highlights</button>
 <label>Order<select id="assistantOrder"><option value="original">Original</option><option value="rating">AI rating</option><option value="time">Chronological</option></select></label>
 <label class="subtitle-toggle"><input id="assistantTranscript" type="checkbox"> Use saved transcripts</label>`;
 $('clips').before(rank);
 let ratings=new WeakMap(),saving=false,results=[];
 const range=()=>{const {start,end}=settings();return [start,end];};
 const selected=()=>candidates[active];
 function options(){
  const s=$('assistantScope');
  s.querySelector('[value=selected]').disabled=!selected();
  s.querySelector('[value=all]').disabled=!candidates.length;
  if(s.selectedOptions[0]?.disabled)s.value='range';
  thumb.disabled=$('assistantSearch').disabled=busy||!source||(s.value==='range'&&!valid());
  $('assistantRank').disabled=busy||!source||!candidates.length;
  $('assistantTranscript').disabled=!candidates.length||busy;
 }
 function jump(at){
  if(busy||!source)return;
  scope(false);editVideo.pause();nativePlayback(at,false);window.centerTimeline?.(at);
  editPlayer.scrollIntoView({block:'nearest'});
 }
 function drawThumbnails(){
  const list=$('assistantFrames');list.replaceChildren();
  for(const {time,image,score,reason} of results){
   const card=document.createElement('article'),preview=document.createElement('button'),img=new Image();
   img.src='data:image/jpeg;base64,'+image;img.alt='Thumbnail candidate at '+fmt(time,true);
   preview.className='assistant-image';preview.title='Preview frame';preview.onclick=()=>jump(time);preview.append(img);
   const title=document.createElement('strong');title.textContent=score.toFixed(1)+' / 10 · '+fmt(time,true);
   const note=document.createElement('p');note.className='hint';note.textContent=reason;
   const buttons=document.createElement('div');buttons.className='cinema-tools';
   const go=document.createElement('button');go.textContent='Preview Frame';go.onclick=()=>jump(time);
   const save=document.createElement('button');save.textContent='Save Frame';
   save.onclick=async()=>{
    if(saving||!source)return;
    saving=true;save.disabled=true;
    try{
     const result=await api('save-frame',{source:source.id,time});
     $('assistantStatus').textContent='Saved '+result.name;
     $('frameFeedback').hidden=false;$('frameStatus').textContent='Saved '+result.name;$('frameStatus').classList.remove('error');
     $('frameFolder').hidden=false;
    }catch(error){$('assistantStatus').textContent='Could not save the frame. '+error.message;}
    finally{saving=false;save.disabled=false;}
   };
   buttons.append(go,save);card.append(preview,title,note,buttons);list.append(card);
  }
 }
 function search(){
  if($('assistantSearch').disabled)return;
  panel.open=true;
  const mode=$('assistantScope').value;
  const ranges=mode==='all'?candidates.map(c=>[c.start,c.end]):mode==='selected'&&selected()?[[selected().start,selected().end]]:[range()];
  const cuts=[...window.editCuts(),...(window.excludedRegions?.()||[])].slice(0,40);
  $('assistantStatus').textContent='Searching the selected source ranges…';
  job('thumbnail-ai',{source:source.id,ranges,cuts,avoid:window.thumbnailAvoid?.()||[],count:Number($('assistantCount').value)},r=>{
   results=r.items;drawThumbnails();$('assistantStatus').textContent=r.items.length+' ranked frames · '+r.model;
  }).finally(()=>{
   if($('notice').classList.contains('error'))$('assistantStatus').textContent=$('notice').textContent;
  });
 }
 thumb.onclick=()=>{
  if(!panel.open&&selected())$('assistantScope').value='selected';
  panel.open=true;options();search();panel.scrollIntoView({block:'nearest'});
 };
 $('assistantSearch').onclick=search;
 $('assistantScope').onchange=options;
 $('assistantOrder').onchange=renderClips;
 $('assistantRank').onclick=()=>{
  const clips=[...candidates],ranges=clips.map(c=>[c.start,c.end]),s=settings();
  const use=$('assistantTranscript').checked;
  const live=use&&subtitleKey===clipSubtitleKey(s)&&subtitleDoc?.words?.length;
  job('rank-ai',{source:source.id,ranges,use_transcript:use,...(live?{transcript:subtitleDoc.words.map(w=>w.text).join(' ').slice(0,1400),
   transcript_range:[s.start,s.end]}:{})},r=>{
   for(const entry of r.items)ratings.set(clips[entry.index],entry);
   $('assistantOrder').value='rating';renderClips();
   notice(r.items.length+' highlights rated by '+r.model+'.');
  });
 };
 window.assistantControls=options;
 window.assistantClipOrder=clips=>{
  const rows=clips.map((clip,index)=>({clip,index}));
  switch($('assistantOrder').value){
   case 'rating':return rows.sort((a,b)=>(ratings.get(b.clip)?.score??0)-(ratings.get(a.clip)?.score??0)||a.index-b.index);
   case 'time':return rows.sort((a,b)=>a.clip.start-b.clip.start);
   default:return rows;
  }
 };
 window.assistantClipRating=clip=>{
  const r=ratings.get(clip);if(!r)return null;
  const node=document.createElement('small');node.className='assistant-rating';
  node.textContent='AI '+r.score.toFixed(1)+' / 10 · '+r.category+' · '+r.reason;
  return node;
 };
 document.addEventListener('recordingchange',()=>{
  ratings=new WeakMap();results=[];drawThumbnails();$('assistantStatus').textContent='';$('assistantOrder').value='original';
 });
 options();
})();

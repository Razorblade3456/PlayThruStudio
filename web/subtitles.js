'use strict';

const defaultSubtitleStyle={size:6,color:'#ffffff',position:50,animation:'pop',font:'Arial',outline:7.5,outline_color:'#000000'};
const subtitleDocuments=new Map();
const subtitleStyleFields={size:'subtitleSize',color:'subtitleColor',position:'subtitlePosition',animation:'subtitleAnimation',font:'subtitleFont',outline:'subtitleOutline',outline_color:'subtitleOutlineColor'};
let subtitleKey=null,previewSubtitleKey=null,subtitleDoc=null,subtitleRegion=null,subtitleRegionSource=null,subtitleSelection=-1;
let subtitleLoading=false,subtitleSaving=false,subtitleLoadVersion=0;

const subtitleUndoHistory=[];
function rememberWords(){
  subtitleUndoHistory.push(structuredClone(subtitleDoc.words));
  if(subtitleUndoHistory.length>20)subtitleUndoHistory.shift();
  $('subtitleUndo').disabled=false;
}
function wordsChanged(){
  renderSubtitleWords();paintSubtitle();tracks();checkpoint();subtitleMessage('Unsaved edits');
}
$('subtitleUndo').onclick=()=>{
  if(!subtitleUndoHistory.length)return;
  subtitleDoc.words=subtitleUndoHistory.pop();subtitleSelection=-1;wordsChanged();subtitleControls();
};
function clipSubtitleKey(s){
  return s.source+'|'+s.start.toFixed(3)+'|'+s.end.toFixed(3);
}
function subtitleMessage(message){
  $('subtitleStatus').textContent=message;
}
function subtitleControls(){
  const editing=$('subtitleEnabled').checked&&valid()&&!busy&&!subtitleLoading&&!subtitleSaving&&!!subtitleDoc;
  $('subtitleUndo').disabled=!editing||!subtitleUndoHistory.length;
  $('subtitleEnabled').disabled=busy;
  $('subtitleFields').hidden=!$('subtitleEnabled').checked;
  $('subtitleWords').inert=!editing;
  for(const id of ['subtitleMethod','subtitleRegion','subtitleGenerate','subtitleMerge','subtitleUnmerge','subtitleAdd','subtitleSave','subtitleStyleSave',...Object.values(subtitleStyleFields)])$(id).disabled=!editing;
  $('speechOptions').hidden=$('subtitleMethod').value!=='whisper';
  $('speechListen').disabled=!editing||$('audio').value==='none';
  $('subtitleRegion').hidden=$('subtitleMethod').value!=='ocr';
}
async function updateSubtitleSelection(){
  const key=$('subtitleEnabled').checked&&valid()?clipSubtitleKey(settings()):null;
  if(key===subtitleKey)return;
  const version=++subtitleLoadVersion;
  subtitleUndoHistory.length=0;subtitleKey=key;subtitleSelection=-1;subtitleDoc=null;subtitleLoading=false;
  $('subtitleWords').replaceChildren();$('subtitleColumns').hidden=true;
  if(!key){subtitleMessage('Select valid clip times to add subtitles.');paintSubtitle();return;}
  if(subtitleDocuments.has(key)){
    subtitleDoc=subtitleDocuments.get(key);showSubtitleDocument();
    subtitleMessage(subtitleDoc.words.length?'Review subtitle words for this clip.':'Generate subtitles or add a word.');
    return;
  }
  subtitleLoading=true;
  subtitleMessage('Loading saved subtitles…');
  try{
    const doc=await api('subtitles/load',settings());
    if(version!==subtitleLoadVersion)return;
    subtitleDocuments.set(key,doc);subtitleDoc=doc;
    showSubtitleDocument();
    subtitleMessage(doc.words.length?'Saved corrections loaded.':'Generate subtitles or add a word.');
  }catch(e){
    if(version!==subtitleLoadVersion)return;
    subtitleDoc={words:[],style:{...defaultSubtitleStyle}};
    subtitleMessage(e.message);
  }finally{
    if(version===subtitleLoadVersion){subtitleLoading=false;controls();}
  }
}
function showSubtitleDocument(){
  for(const [name,id] of Object.entries(subtitleStyleFields))$(id).value=subtitleDoc.style[name];
  renderSubtitleWords();paintSubtitle();
}
function renderSubtitleWords(){
  const root=$('subtitleWords');root.replaceChildren();$('subtitleColumns').hidden=!subtitleDoc.words.length;
  subtitleDoc.words.forEach((word,i)=>{
    const row=document.createElement('div');row.className='subtitle-row';
    for(const [field,label] of [['text','Word'],['start','Start (seconds)'],['end','End (seconds)']]){
      const input=document.createElement('input');
      input.type=field==='text'?'text':'number';if(field==='text')input.maxLength=160;if(field!=='text'){input.step='.001';input.min='0';input.max=settings().end-settings().start;}
      input.value=word[field];input.setAttribute('aria-label',label+' '+(i+1));
      let changed=false;
      input.onfocus=()=>{subtitleSelection=i;changed=false;};
      input.oninput=()=>{if(!changed){rememberWords();changed=true;}word[field]=field==='text'?input.value:input.valueAsNumber;subtitleMessage('Unsaved edits');paintSubtitle();};
      if(field!=='text')input.onchange=()=>{
        const duration=settings().end-settings().start;
        const low=field==='start'?(subtitleDoc.words[i-1]?.end??0):word.start+.01;
        const high=field==='start'?word.end-.01:(subtitleDoc.words[i+1]?.start??duration);
        word[field]=Number(Math.max(low,Math.min(high,Number.isFinite(input.valueAsNumber)?input.valueAsNumber:low)).toFixed(3));
        input.value=word[field];paintSubtitle();tracks();
      };
      row.append(input);
    }
    const remove=document.createElement('button');remove.className='secondary';remove.textContent='Delete';
    remove.setAttribute('aria-label','Delete word '+(i+1));
    remove.onclick=()=>{rememberWords();subtitleDoc.words.splice(i,1);subtitleSelection=i-1;wordsChanged();};
    row.append(remove);root.append(row);
  });
}
$('subtitleEnabled').onchange=()=>{if(!valid())subtitleMessage('Select valid clip times to add subtitles.');updateSubtitleSelection();controls();paintSubtitle();};
function clearAudition(){const p=$('speechPlayer');p.pause();p.removeAttribute('src');p.hidden=true;}
for(const id of ['start','end','audio','subtitleMethod','subtitleEnabled'])$(id).addEventListener('change',clearAudition);
document.addEventListener('recordingchange',clearAudition);
$('speechListen').onclick=async()=>{
  const s=settings(),p=$('speechPlayer');subtitleLoading=true;controls();
  try{
    await window.finishTimelineSampling?.();
    const r=await api('subtitles/audio',s);
    if(JSON.stringify(s)!==JSON.stringify(settings()))return;
    p.src='data:audio/wav;base64,'+r.wav;p.hidden=false;await p.play();
  }catch(e){subtitleMessage(e.message);}
  finally{subtitleLoading=false;controls();}
};
$('subtitleMethod').onchange=subtitleControls;
for(const [name,id] of Object.entries(subtitleStyleFields))$(id).oninput=()=>{
  if(!subtitleDoc)return;
  subtitleDoc.style[name]=$(id).type==='number'?$(id).valueAsNumber:$(id).value;
  subtitleMessage('Unsaved edits');paintSubtitle();
};
$('subtitleMerge').onclick=()=>{
  const i=subtitleSelection,words=subtitleDoc.words,a=words[i],b=words[i+1];
  if(!a||!b){subtitleMessage('Select a subtitle box with another box after it.');return;}
  const text=(a.text.trim()+' '+b.text.trim()).trim();
  if(text.length>160){subtitleMessage('The merged subtitle would exceed 160 characters.');return;}
  rememberWords();words.splice(i,2,{text,start:a.start,end:b.end,parts:[...(a.parts??[a]),...(b.parts??[b])]});wordsChanged();
  $('subtitleWords').children[i].firstChild.focus();
};
$('subtitleUnmerge').onclick=()=>{
  const i=subtitleSelection,w=subtitleDoc.words[i];
  if(!w?.parts){subtitleMessage('Select a merged subtitle box first.');return;}
  const parts=structuredClone(w.parts);
  if(parts[0].start<w.start||parts.at(-1).end>w.end){
    subtitleMessage('Undo the timing edit before restoring the original boxes.');return;
  }
  rememberWords();subtitleDoc.words.splice(i,1,...parts);wordsChanged();
  $('subtitleWords').children[i].firstChild.focus();
};
$('subtitleAdd').onclick=()=>{
  const words=subtitleDoc.words,d=settings().end-settings().start;
  const i=subtitleSelection<0?words.length:subtitleSelection+1;
  const before=words[i-1],after=words[i];
  let start=before?.end??0,end=Math.min(after?.start??d,start+.35);
  let splitBefore=false;
  if(end-start<.02&&before&&before.end-before.start>=.04){
    end=before.end;
    start=Number(((before.start+before.end)/2).toFixed(3));splitBefore=true;
  }
  if(end-start<.01){subtitleMessage('Make room between existing words by editing their times.');return;}
  rememberWords();if(splitBefore)before.end=start;
  words.splice(i,0,{text:'word',start,end});
  wordsChanged();$('subtitleWords').children[i].firstChild.select();subtitleMessage('Unsaved edits');
};
let pendingSubtitleSave=null;
function saveSubtitles(s){
  if(pendingSubtitleSave)return pendingSubtitleSave.then(()=>{
    if(clipSubtitleKey(s)!==subtitleKey)throw Error('The selected clip changed during the save.');
  });
  pendingSubtitleSave=writeSubtitles(s).finally(()=>{pendingSubtitleSave=null;});
  return pendingSubtitleSave;
}
async function writeSubtitles(s){
  const key=clipSubtitleKey(s);
  if(!subtitleDoc||key!==subtitleKey||subtitleLoading)throw Error('Wait for subtitles to load for the selected clip.');
  subtitleSaving=true;controls();
  try{
    const doc=await api('subtitles/save',{...s,...subtitleDoc});
    subtitleDocuments.set(key,doc);
    if(key===subtitleKey){subtitleDoc=doc;showSubtitleDocument();subtitleMessage('Subtitle corrections saved.');}
  }finally{subtitleSaving=false;controls();}
}
$('subtitleStyleSave').onclick=async()=>{
  try{await api('subtitles/style',{style:subtitleDoc.style});subtitleMessage('Appearance saved for new subtitle clips.');}
  catch(e){subtitleMessage(e.message);}
};
$('subtitleSave').onclick=async()=>{
  try{await saveSubtitles(settings());}catch(e){subtitleMessage(e.message);}
};
window.flushSubtitlesForRestart=async()=>{
 if(pendingSubtitleSave)await pendingSubtitleSave;
 if(subtitleDoc&&subtitleKey===clipSubtitleKey(settings())){
  await saveSubtitles(settings());
 }
};
async function prepareSubtitleExport(s){
  if(!$('subtitleEnabled').checked)return false;
  await saveSubtitles(s);
  if(JSON.stringify(settings())!==JSON.stringify(s)||!$('subtitleEnabled').checked)
    throw Error('Clip settings changed while saving. Export again to use the current settings.');
  return !!subtitleDoc.words.length;
}
$('subtitleGenerate').onclick=()=>{
  const method=$('subtitleMethod').value,s=settings(),key=subtitleKey;
  if(method==='ocr'&&(!subtitleRegion||subtitleRegionSource!==s.source)){subtitleMessage('Select the screen region that contains the original subtitles.');return;}
  if(subtitleDoc.words.length&&!confirm('Replace the current subtitle words?'))return;
  job('subtitles',{...s,method,language:$('speechLanguage').value,region:subtitleRegion},r=>{
    if(key!==subtitleKey)return;
    if(!r.words.length){subtitleMessage(method==='whisper'?'No dialogue detected. Listen to the selected track, check the clip range, or select English and try again.':'No words detected. Check the screen region or add words manually.');return;}
    rememberWords();subtitleDoc.words=r.words;subtitleSelection=-1;showSubtitleDocument();
    subtitleMessage(r.words.length?r.words.length+' words generated. Review and save corrections.':'No subtitle words detected. You can add words manually.');
  });
};

const regionCanvas=$('subtitleCanvas'),regionCtx=regionCanvas.getContext('2d');
let regionFrame=null,regionDraft=null,regionAnchor=null;
function drawSubtitleRegion(){
  if(!regionFrame)return;
  regionCtx.drawImage(regionFrame,0,0,regionCanvas.width,regionCanvas.height);
  if(!regionDraft)return;
  const [x,y,w,h]=regionDraft;
  regionCtx.strokeStyle='#b398ff';regionCtx.lineWidth=3;
  regionCtx.strokeRect(x*regionCanvas.width,y*regionCanvas.height,w*regionCanvas.width,h*regionCanvas.height);
}
function regionPoint(e){
  const r=regionCanvas.getBoundingClientRect();
  return [Math.max(0,Math.min(1,(e.clientX-r.x)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.y)/r.height))];
}
regionCanvas.onpointerdown=e=>{regionAnchor=regionPoint(e);regionCanvas.setPointerCapture(e.pointerId);};
regionCanvas.onpointermove=e=>{
  if(!regionAnchor)return;
  const [a,b]=regionAnchor,[x,y]=regionPoint(e);
  regionDraft=[Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y)];drawSubtitleRegion();
};
regionCanvas.onpointerup=e=>{regionCanvas.onpointermove(e);regionAnchor=null;};
regionCanvas.onpointercancel=()=>{regionAnchor=null;};
async function loadSubtitleFrame(open){
  if(subtitleLoading)return;
  const key=subtitleKey;
  subtitleLoading=true;controls();$('subtitleLoadFrame').disabled=true;$('subtitleUseRegion').disabled=true;
  try{
    const frameTime=$('subtitleFrameTime').valueAsNumber;
    if(!Number.isFinite(frameTime))throw Error('Enter a frame time in seconds.');
    await window.finishTimelineSampling?.();
    const r=await api('subtitles/frame',{...settings(),frame_time:frameTime});
    if(key!==subtitleKey)return;
    const img=new Image();img.src='data:image/jpeg;base64,'+r.image;await img.decode();
    if(key!==subtitleKey)return;
    regionFrame=img;
    if(open)regionDraft=subtitleRegionSource===source.id?subtitleRegion:null;
    regionCanvas.width=img.width;regionCanvas.height=img.height;
    drawSubtitleRegion();$('subtitleRegionStatus').hidden=true;
    if(open)$('subtitleDialog').showModal();
  }catch(e){
    if($('subtitleDialog').open){$('subtitleRegionStatus').textContent=e.message;$('subtitleRegionStatus').hidden=false;}
    else subtitleMessage(e.message);
  }
  finally{subtitleLoading=false;$('subtitleLoadFrame').disabled=false;$('subtitleUseRegion').disabled=false;controls();}
}
$('subtitleRegion').onclick=()=>{
  const s=settings();$('subtitleFrameTime').value=((s.end-s.start)/2).toFixed(2);
  loadSubtitleFrame(true);
};
$('subtitleLoadFrame').onclick=()=>loadSubtitleFrame(false);
$('subtitleClose').onclick=()=>$('subtitleDialog').close();
$('subtitleUseRegion').onclick=()=>{
  if(!regionDraft||regionDraft[2]<.01||regionDraft[3]<.01)return;
  subtitleRegion=regionDraft;subtitleRegionSource=source.id;
  $('subtitleDialog').close();subtitleMessage('Screen region selected. Generate subtitles for this clip.');
};

const subtitleVideo=$('video'),subtitleOverlay=$('subtitleWord');
let visualWord=null,subtitleAnimation=null,subtitlePaintQueued=false;
function markSubtitlePreview(s){previewSubtitleKey=clipSubtitleKey(s);visualWord=null;paintSubtitle();}
function wordAtTime(words,t){
  let lo=0,hi=words.length;
  while(lo<hi){
    const mid=(lo+hi)>>>1;
    if(words[mid].start<=t)lo=mid+1;else hi=mid;
  }
  const word=words[lo-1];
  return word&&t<word.end?word:null;
}
function paintSubtitle(){
  const show=$('subtitleEnabled').checked&&subtitleKey===previewSubtitleKey&&!subtitleVideo.hidden&&subtitleDoc&&subtitleVideo.videoWidth>0;
  const t=typeof relativeClock==='function'?relativeClock():subtitleVideo.currentTime;
  const word=show&&!window.editorOriginal?.()&&wordAtTime(subtitleDoc.words,t);
  subtitleOverlay.hidden=!word;
  if(word){
    const box=$('player'),ratio=editorRatio(subtitleVideo);
    const h=Math.min(box.clientHeight,box.clientWidth/ratio);
    const style=subtitleDoc.style;
    subtitleOverlay.style.top=((box.clientHeight-h)/2+h*style.position/100)+'px';
    subtitleOverlay.style.color=style.color;
    subtitleOverlay.style.fontFamily=style.font;
    subtitleOverlay.style.webkitTextStrokeColor=style.outline_color;
    const size=Number(style.size)||6;
    subtitleOverlay.style.fontSize=(h*size/100)+'px';
    subtitleOverlay.style.webkitTextStrokeWidth=h*size/100*style.outline*2/100+'px';
    const playPop=style.animation==='pop'&&!subtitleVideo.paused;
    if(visualWord!==word||subtitleOverlay.textContent!==word.text){
      visualWord=word;subtitleOverlay.textContent=word.text;
      subtitleAnimation?.cancel();subtitleAnimation=null;
      if(playPop&&t-word.start<.135){
        subtitleAnimation=subtitleOverlay.animate([{scale:'.88'},{scale:'1.05',offset:.407},{scale:'1'}],135);
        subtitleAnimation.currentTime=(t-word.start)*1000;
      }
    }
    if(!playPop){subtitleAnimation?.cancel();subtitleAnimation=null;}
  }else{visualWord=null;subtitleAnimation?.cancel();subtitleAnimation=null;}
  if(show&&subtitleDoc.words.length&&!subtitleVideo.paused&&!subtitleVideo.ended&&!subtitlePaintQueued){
    subtitlePaintQueued=true;
    requestAnimationFrame(()=>{subtitlePaintQueued=false;paintSubtitle();});
  }
}
for(const event of ['play','pause','timeupdate','seeking','loadedmetadata','ended','emptied'])subtitleVideo.addEventListener(event,paintSubtitle);
new ResizeObserver(paintSubtitle).observe($('player'));


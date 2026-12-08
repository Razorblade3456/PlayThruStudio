'use strict';

const defaultSubtitleStyle={size:6,color:'#ffffff',position:50,animation:'pop',font:'Arial',outline:7.5,outline_color:'#000000'};
const subtitleDocuments=new Map();
const subtitleStyleFields={size:'subtitleSize',color:'subtitleColor',position:'subtitlePosition',animation:'subtitleAnimation',font:'subtitleFont',outline:'subtitleOutline',outline_color:'subtitleOutlineColor'};
let subtitleKey=null,previewSubtitleKey=null,subtitleDoc=null,subtitleRegion=null,subtitleRegionSource=null,subtitleSelection=-1;
let subtitleLoading=false,subtitleSaving=false,subtitleLoadVersion=0;

function clipSubtitleKey(s){
  return s.source+'|'+s.start.toFixed(3)+'|'+s.end.toFixed(3);
}
function subtitleMessage(message){
  $('subtitleStatus').textContent=message;
}
function subtitleControls(){
  const editing=$('subtitleEnabled').checked&&valid()&&!busy&&!subtitleLoading&&!subtitleSaving&&!!subtitleDoc;
  $('subtitleEnabled').disabled=busy;
  $('subtitleFields').hidden=!$('subtitleEnabled').checked;
  $('subtitleWords').inert=!editing;
  for(const id of ['subtitleMethod','subtitleRegion','subtitleGenerate','subtitleAdd','subtitleSave','subtitleStyleSave',...Object.values(subtitleStyleFields)])$(id).disabled=!editing;
  $('subtitleRegion').hidden=$('subtitleMethod').value!=='ocr';
}
async function updateSubtitleSelection(){
  const key=$('subtitleEnabled').checked&&valid()?clipSubtitleKey(settings()):null;
  if(key===subtitleKey)return;
  const version=++subtitleLoadVersion;
  subtitleKey=key;subtitleSelection=-1;subtitleDoc=null;subtitleLoading=false;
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
      input.type=field==='text'?'text':'number';if(field!=='text'){input.step='.001';input.min='0';input.max=settings().end-settings().start;}
      input.value=word[field];input.setAttribute('aria-label',label+' '+(i+1));
      input.onfocus=()=>{subtitleSelection=i;};
      input.oninput=()=>{word[field]=field==='text'?input.value:input.valueAsNumber;subtitleMessage('Unsaved edits');paintSubtitle();};
      row.append(input);
    }
    const remove=document.createElement('button');remove.className='secondary';remove.textContent='Delete';
    remove.setAttribute('aria-label','Delete word '+(i+1));
    remove.onclick=()=>{subtitleDoc.words.splice(i,1);subtitleSelection=-1;renderSubtitleWords();subtitleMessage('Unsaved edits');paintSubtitle();};
    row.append(remove);root.append(row);
  });
}
$('subtitleEnabled').onchange=()=>{if(!valid())subtitleMessage('Select valid clip times to add subtitles.');updateSubtitleSelection();controls();paintSubtitle();};
$('subtitleMethod').onchange=subtitleControls;
for(const [name,id] of Object.entries(subtitleStyleFields))$(id).oninput=()=>{
  if(!subtitleDoc)return;
  subtitleDoc.style[name]=$(id).type==='number'?$(id).valueAsNumber:$(id).value;
  subtitleMessage('Unsaved edits');paintSubtitle();
};
$('subtitleAdd').onclick=()=>{
  const words=subtitleDoc.words,d=settings().end-settings().start;
  const i=subtitleSelection<0?words.length:subtitleSelection+1;
  const before=words[i-1],after=words[i];
  let start=before?.end??0,end=Math.min(after?.start??d,start+.35);
  if(end-start<.02&&before&&before.end-before.start>=.04){
    end=before.end;
    start=Number(((before.start+before.end)/2).toFixed(3));before.end=start;
  }
  if(end-start<.01){subtitleMessage('Make room between existing words by editing their times.');return;}
  words.splice(i,0,{text:'word',start,end});
  renderSubtitleWords();$('subtitleWords').children[i].firstChild.select();subtitleMessage('Unsaved edits');
};
async function saveSubtitles(s){
  if(subtitleSaving)throw Error('Subtitle corrections are already saving.');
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
async function prepareSubtitleExport(s){
  if(!$('subtitleEnabled').checked)return false;
  await saveSubtitles(s);
  if(JSON.stringify(settings())!==JSON.stringify(s)||!$('subtitleEnabled').checked)
    throw Error('Clip settings changed while saving. Export again to use the current settings.');
  return true;
}
$('subtitleGenerate').onclick=()=>{
  const method=$('subtitleMethod').value,s=settings(),key=subtitleKey;
  if(method==='ocr'&&(!subtitleRegion||subtitleRegionSource!==s.source)){subtitleMessage('Select the screen region that contains the original subtitles.');return;}
  if(subtitleDoc.words.length&&!confirm('Replace the current subtitle words?'))return;
  job('subtitles',{...s,method,region:subtitleRegion},r=>{
    if(key!==subtitleKey)return;
    subtitleDoc.words=r.words;subtitleSelection=-1;showSubtitleDocument();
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
function paintSubtitle(){
  const show=$('subtitleEnabled').checked&&subtitleKey===previewSubtitleKey&&!subtitleVideo.hidden&&subtitleDoc&&subtitleVideo.videoWidth>0;
  const t=subtitleVideo.currentTime;
  const word=show&&subtitleDoc.words.find(x=>x.start<=t&&t<x.end);
  subtitleOverlay.hidden=!word;
  if(word){
    const box=$('player'),ratio=subtitleVideo.videoWidth/subtitleVideo.videoHeight;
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
  if(!subtitleVideo.paused&&!subtitleVideo.ended&&!subtitlePaintQueued){
    subtitlePaintQueued=true;
    requestAnimationFrame(()=>{subtitlePaintQueued=false;paintSubtitle();});
  }
}
for(const event of ['play','pause','timeupdate','seeking','loadedmetadata','ended','emptied'])subtitleVideo.addEventListener(event,paintSubtitle);
new ResizeObserver(paintSubtitle).observe($('player'));


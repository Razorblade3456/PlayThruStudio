'use strict';
(()=>{
 const canvas=document.createElement('canvas');
 canvas.className='preview-blur';canvas.hidden=true;editVideo.before(canvas);
 const ctx=canvas.getContext('2d',{alpha:false});
 let ticket=0;
 function blur(){
  const show=!!source&&(direct||liveProxy)&&!original&&layout==='vertical'&&$('framing').value==='blur'&&editVideo.readyState>=2;
  canvas.hidden=!show;
  if(!show)return;
  const w=editVideo.offsetWidth,h=editVideo.offsetHeight;
  if(!w||!h)return;
  const width=160,height=284;
  if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
  const scale=Math.max(width/editVideo.videoWidth,height/editVideo.videoHeight);
  const vw=editVideo.videoWidth*scale,vh=editVideo.videoHeight*scale;
  const pad=width*.18;
  ctx.filter='blur('+width*Number($('blurStrength').value)/600+'px)';
  ctx.drawImage(editVideo,(width-vw)/2-pad,(height-vh)/2-pad,vw+pad*2,vh+pad*2);
  Object.assign(canvas.style,{width:w+'px',height:h+'px',left:(editPlayer.clientWidth-w)/2+'px',top:(editPlayer.clientHeight-h)/2+'px',transform:editVideo.style.transform,transformOrigin:editVideo.style.transformOrigin,clipPath:editVideo.style.clipPath});
  if(!ticket&&!editVideo.paused&&!editVideo.ended){
   if(editVideo.requestVideoFrameCallback)ticket=editVideo.requestVideoFrameCallback(()=>{ticket=0;blur();});
   else ticket=requestAnimationFrame(()=>{ticket=0;blur();});
  }
 }
 window.paintBlur=blur;
 for(const e of ['loadeddata','seeked','play','pause','emptied'])editVideo.addEventListener(e,blur);
 $('blurStrength').addEventListener('input',blur);
 const features={
  'Reveal Effect':['◎','revealOn'],'Subtitles':['▤','subtitleEnabled'],'Mascot Studio':['◉','msOn'],
  'Editing timeline and project':['≋'],'Audio and Sound Effects':['♫'],'Project Settings':['▣'],
  'Live Activity Monitor':['◈']
 };
 for(const panel of document.querySelectorAll('details')){
  const header=panel.querySelector(':scope > summary');
  if(!header||panel.id==='aiRecovery')continue;
  const name=panel.id==='activityMonitor'?'Live Activity Monitor':header.textContent.trim();
  const [icon,toggle]=features[name]||[name.includes('Advanced')?'⚙':'◇'];
  header.dataset.icon=icon;panel.classList.add('feature-panel');
  if(toggle){
   const input=$(toggle),badge=document.createElement('span');badge.className='feature-badge';header.append(badge);
   const status=()=>{badge.textContent=input.checked?'Enabled':'Disabled';badge.classList.toggle('on',input.checked);};
   input.addEventListener('change',status);new MutationObserver(status).observe(input.closest('details'),{attributes:true,subtree:true,attributeFilter:['hidden','disabled']});status();
  }
  const key='playthru.panel.'+(panel.id||name);
  try{const saved=localStorage.getItem(key);if(saved!==null)panel.open=saved==='true';}catch{}
  panel.addEventListener('toggle',()=>{try{localStorage.setItem(key,String(panel.open));}catch{}});
 }
})();

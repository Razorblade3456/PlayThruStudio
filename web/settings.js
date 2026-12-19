'use strict';
(()=>{
 const lessons=[
 ['start','Getting Started','Open a gameplay recording and choose the job you want to do.',
  'Use Import video or paste a recording path. Choose a reference profile for a game you have set up. Open Footage Cleaner for the whole recording or Highlight Finder for clips.',
  'Use General Mode for highlights when you have no game profile.','If import fails, check Engine ready and confirm FFmpeg can read the file.'],
 ['cleaner','Footage Cleaner','Find menus and loading screens in a long recording.',
  'Select a profile and choose Scan unwanted footage. Click a result thumbnail and play through the boundary. Confirm Removal or Keep Footage. Use Export full recording when the cuts are ready.',
  'Start with Balanced and Automatic. Review uncertain matches individually.','A match appears on the timeline before it becomes a confirmed removal. The export plan shows what will be cut.'],
 ['sequences','Remove footage with video references','Find recurring intros and outros in Footage Cleaner.',
  'In Reference Library, choose Remove Footage and Add Video. Import a short video or use 1 to 300 seconds of your selection. Cleaner scans all images and videos in that profile. Add episode paths under Scan a season.',
  'Review each red section and adjust its edges before confirming. Export each episode before switching.','Only fingerprints are stored. The scan checks the full sequence at 0.1 second intervals.'],
 ['library','Reference Library','Teach Studio which game screens to find or remove.',
  'In Reference Library, choose a profile and click Add Image under Find Moments or Remove Footage. Use Advanced Settings to mark where to look.',
  'Use distinctive details and test examples before changing thresholds.','For an animation, give its reference states the same name and mark details that stay visible.'],
 ['highlights','Highlight Finder','Find clips worth reviewing in a recording.',
  'Set Start and Set End at the playhead, type the times, or Shift-drag the filmstrip. Choose Create Highlight. You can also run Highlight Finder to get suggestions.',
  'Use General Mode for a first pass and select a game profile when it has useful highlight references.','If a profile has only screens to remove, use General Mode to find highlights.'],
 ['preview','Video Preview','Watch a clip, step through source frames or check the unedited picture.',
  'Use Play, the five-second skips and the frame buttons under the player. Generate Preview prepares the selected clip. Show Original lets you inspect the source.',
  'Use a lower preview quality when the laptop struggles with playback.','If you are in clip mode and need an earlier frame, choose Full Recording first.'],
 ['timeline','Timeline Editing','Find a precise edit point and adjust sections against the recording.',
  'Drag Recording Timeline to reset zoom. Click a colored edit to inspect it. Generate Preview locks seeking to the clip until Full Recording is selected. Zoom in for frame-accurate positioning. Drag a clip edge to trim. Split twice, select the middle segment, and choose Delete Section.',
  'Space plays or pauses. Left and Right step a frame. S splits, Delete removes the selected segment, I and O set the range, and Ctrl+Z or Ctrl+Shift+Z undo or redo.','Ripple Delete closes the gap. Switch it off to see the source gap. For a softer cut, pick its Join and choose Fade to black. Text, images and effects keep their source timing.'],
 ['thumbnail','Saving Thumbnails','Capture an original-resolution frame as a PNG.',
  'Pause near the moment. Step forward or back one frame. Choose Save Current Frame, then Open Folder.',
  'Use Show Original to judge foreground detail from the source.','For a clean frame, use Save Current Frame. Save Edited Frame captures the rendered preview when that button is available.'],
 ['assistant','AI Content Assistant','Get a visual opinion on thumbnail choices, highlights and questionable Cleaner matches.',
  'Use Find Best Thumbnails for a short range or Compare screenshots for your own images. Use Rank Highlights beside the results or Rate selected range under the preview. In Cleaner, choose AI Second Opinion for a result with a reference.',
  'Start with a short clip or two or three screenshots. Keep a visual model installed in Ollama.','A cold model may take several minutes. Treat a rating as an opinion and verify any Cleaner cut yourself.'],
 ['text','Text Editing','Put titles, captions or callouts over a Short.',
  'Choose Add Text, then double-click its box on the video to type. Use Enter for a new line. Drag the box, resize a corner, or use the arrow keys for small moves. Hold Alt to bypass guides.',
  'Select words in the text field to bold or italicize them. Use the safe-area guide for vertical clips.','If text is invisible, move the playhead inside its timeline block or choose Entire clip.'],
 ['subtitles','Subtitles','Generate, correct and style spoken captions.',
  'Open Subtitles for the current clip. Select an available method and generate. Correct words and timings, choose a style and save the corrections.',
  'Review captions before exporting, especially game names.','Captions are saved for the selected clip range. Reopen that range to find its corrections.'],
 ['reveal','Reveal Effect','Guide attention to an area with zoom, an outline or a freeze.',
  'Open Reveal and enable Highlight a Detail. Select an area in the preview and set the start time. Adjust zoom and duration, then play through it.',
  'Use a short freeze only when it adds time to read or inspect a detail.','A freeze adds time to the export. Review timed overlays on both sides of it.'],
 ['image','Media Reveal','Fade from gameplay into an image or reference video.',
  'Open Reveal and choose Add image or video. Set the start with the playhead, then set fade, duration and audio. Choose a Flick Reveal Reaction if you want him to react when the reveal starts.',
  'Start with Fit, a half-second fade and continued game audio. Wide images use the same blur strength as the gameplay background in vertical clips.','End clip with reference stops the clip at that reveal’s end. Video audio starts muted. Set reference start and end, then raise its volume if you want it in the export.'],
 ['mascot','Mascot Studio','Add an animated mascot or timed reaction.',
  'Open Mascot Studio, select a mascot and enable it. Drag it into position and insert reactions at the playhead. Flick animation lets you set idle frequency, hover and automatic reveal reactions.',
  'Keep the mascot away from captions and important game UI.','Use normal export to keep the gameplay. The transparent option exports the mascot animation on its own.'],
 ['sound','Sound Library','Import, audition and place sound effects.',
  'In Sound Library, import an audio file or open Extract Audio from Video. Open a video, mark Start and End, preview the selection, and save it as a named WAV.',
  'Listen at normal volume after mixing sound with game audio.','If a cue lands outside the clip, move its timing or extend the clip.'],
 ['export','Exporting Videos','Save a finished clip or the full cleaned recording.',
  'Choose Export Highlight for Start to End, or Export Full Video for the entire recording. Both include manual deletions and confirmed Cleaner cuts. Check the duration beside each button.',
  'Use Fast Export for Cleaner and let Studio fall back when a cut needs precise encoding.','A Highlight Clip export follows the selected clip range. To recover a cut after reopening a project, select it under Removed section and click Restore Section.'],
 ['updates','Updating PlayThru Studio','Receive application code changes from your tracked Git branch.',
  'Open Settings and Updates. Check for updates and review the changes. Choose Download and Install Update, then Restart Application to confirm.',
  'Finish current jobs and save edits before restarting.','If the checkout has local changes or diverged, resolve them in GitHub Desktop before checking again. A failed restart can use the previous commit’s recovery branch.'],
 ['troubleshooting','Troubleshooting','Diagnose a stalled operation or an unexpected preview.',
  'Open Live Activity Monitor for the current job. Review the latest message and elapsed time. Cancel if needed, then retry on a short range.',
  'Use Fast Cleaner or a smaller scope when testing.','If the browser temporarily loses contact during Cleaner, wait for reconnect. If the source moved, import it again.']
 ];
 const settings=document.createElement('dialog');settings.id='studioSettings';
 settings.innerHTML=`<header><h2>Settings</h2><button id="settingsClose" class="secondary">Close</button></header>
 <label class="appearance-setting">Appearance<select id="studioTheme"><option value="adventure">Adventure</option><option value="arcade">Retro Arcade</option><option value="classic">Classic Dark</option></select></label>
 <details id="studioTutorials" open><summary>Tutorials</summary>
 <label>Search tutorials<input id="tutorialSearch" type="search" placeholder="Try loading screen or frame"></label>
 <div id="tutorialResults"></div></details>
 <details id="studioUpdates"><summary>Updates</summary>
 <p id="updateVersion"></p><p id="updateLast" class="hint"></p><pre id="updateNotes" hidden></pre>
 <p id="updateMessage" role="status"></p>
 <div class="cinema-tools"><button id="updateCheck">Check for Updates</button><button id="updateInstall" disabled>Download and Install Update</button><button id="updateRestart" hidden>Restart Application</button></div>
 <label class="subtitle-toggle"><input id="updateNotify" type="checkbox"> Check automatically when Studio opens</label></details>`;
 document.body.append(settings);
 $('studioTheme').value=document.documentElement.dataset.theme;
 $('studioTheme').onchange=event=>window.setStudioTheme(event.target.value);
 const open=document.createElement('button');open.className='secondary';open.textContent='⚙ Settings';
 $('engine').after(open);
 const list=$('tutorialResults');
 function tutorials(selected=null){
  const tokens=$('tutorialSearch').value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  list.replaceChildren();
  for(const lesson of lessons){
   if(!tokens.every(token=>lesson.slice(1).join(' ').toLowerCase().includes(token)))continue;
   const [id,title,...paragraphs]=lesson;
   const card=document.createElement('details');card.dataset.tutorial=id;card.open=id===selected;
   const summary=document.createElement('summary');summary.textContent=title;card.append(summary);
   for(const paragraph of paragraphs){const p=document.createElement('p');p.textContent=paragraph;card.append(p);}
   list.append(card);
  }
  if(!list.childElementCount)list.textContent='No tutorials match that search.';
 }
 function showTutorial(id){
  if(!settings.open){settings.showModal();load();}
  $('studioTutorials').open=true;$('tutorialSearch').value='';tutorials(id);
  if(id)list.querySelector('[data-tutorial="'+id+'"]')?.scrollIntoView({block:'nearest'});
 }
 const help=document.createElement('button');help.type='button';help.className='secondary';
 help.textContent='Help';open.before(help);help.onclick=()=>showTutorial();
 tutorials();$('tutorialSearch').oninput=()=>tutorials();
 $('settingsClose').onclick=()=>settings.close();
 open.onclick=()=>{settings.showModal();load();};
 let plan=null,checking=false,armed=false,installing=false;
 settings.addEventListener('cancel',event=>{if(installing)event.preventDefault();});
 const shorten=value=>value?.slice(0,12)||'Unknown commit';
 function describe(value){
  plan=value;armed=false;
  $('updateRestart').hidden=true;
  $('updateInstall').disabled=!plan?.available||plan.dirty||busy;
  $('updateLast').textContent=plan?'Last checked '+new Date(plan.checked*1000).toLocaleString()+' · Latest '+plan.latest+' · '+shorten(plan.after):'Updates have not been checked in this session.';
  $('updateNotes').hidden=!plan?.notes;$('updateNotes').textContent=plan?.notes||'';
  if(plan)$('updateMessage').textContent=plan.dirty?'Resolve local changes in GitHub Desktop before installing.'
   :plan.diverged?'The histories diverged. Resolve the branch in GitHub Desktop.'
   :plan.available?'A fast-forward update is available.':'This branch is current.';
 }
 async function load(){
  try{
   const info=await api('update-status');
   $('updateVersion').textContent='Installed '+info.version+' · '+shorten(info.commit);
   describe(info.plan);
   if(!info.plan&&info.last)$('updateLast').textContent='Last checked '+new Date(info.last.checked*1000).toLocaleString()+' · Latest '+info.last.latest;
   if(info.report)$('updateMessage').textContent=info.report.message+(info.report.backup?' · Recovery branch '+info.report.backup:'');
  }catch(error){$('updateMessage').textContent=error.message;}
 }
 async function check(automatic=false){
  if(checking||busy)return;
  checking=true;$('updateCheck').disabled=true;$('updateInstall').disabled=true;
  $('updateMessage').textContent='Checking the configured Git branch…';
  try{
   describe(await api('update-check',{}));
   if(automatic&&plan?.available)notice('A Studio update is available in Settings.');
  }catch(error){describe(null);$('updateMessage').textContent=error.message;}
  finally{checking=false;$('updateCheck').disabled=false;}
 }
 $('updateCheck').onclick=()=>check();
 $('updateInstall').onclick=()=>{
  if(!plan?.available||busy)return;
  armed=true;$('updateRestart').hidden=false;
  $('updateMessage').textContent='Restart Application confirms the installation. Studio saves the current project before restarting.';
 };
 $('updateRestart').onclick=async()=>{
  if(!armed||busy)return;
  installing=true;busy=true;controls();$('settingsClose').disabled=true;$('updateRestart').disabled=true;
  try{
   await Promise.all([window.finishTimelineSampling?.(),window.finishTextSampling?.()]);
   await window.flushStudioProject?.();
   await api('update-install',{commit:plan.after});
   $('updateMessage').textContent='Installing and verifying startup. Studio will open when it is ready.';
  }catch(error){
   installing=false;busy=false;controls();$('settingsClose').disabled=false;$('updateRestart').disabled=false;$('updateMessage').textContent=error.message;
  }
 };
 try{
  $('updateNotify').checked=localStorage.getItem('studio.update.notify')==='yes';
  $('updateNotify').onchange=()=>localStorage.setItem('studio.update.notify',$('updateNotify').checked?'yes':'no');
  if($('updateNotify').checked)setTimeout(()=>check(true),3500);
 }catch{}
 const inspector=document.createElement('section');inspector.className='live-inspector';
 const heading=document.createElement('h3');heading.textContent='Editing tools';inspector.append(heading);
 const panels=['textToolPanel','revealToolPanel','mascotStudio','subtitlePanel','audioSettings'];
 for(const id of panels){const panel=$(id);if(panel)inspector.append(panel);}
 const zoomLabel=$('editPictureZoom').parentElement;
 inspector.append(zoomLabel);
 const timelineDock=document.createElement('div');timelineDock.className='timeline-edit-tracks';
 document.querySelector('.sticky-preview').after(timelineDock);
 for(const selector of ['.cleaner-review-tools','.edit-actions','[aria-label="Preview actions"]','#editTransport',
     '.filmstrip-ruler','#previewFilmstrip','.filmstrip-scroll','.preview-timeline-tools','#editedLane','.short-track']){
  for(const node of document.querySelectorAll('.sticky-preview '+selector))timelineDock.append(node);
 }
 const projects=document.createElement('div');
 projects.className='pathline saved-projects';
 $('editOpen').textContent='Open Project';
 projects.append($('editProjects'),$('editOpen'));
 $('importPath').parentElement.after(projects);
 const actions=timelineDock.querySelector('.edit-actions');
 const group=(name,ids)=>{
  const row=document.createElement('div'),title=document.createElement('strong');
  row.className='action-group';title.textContent=name;
  row.append(title,...ids.map($));actions.append(row);
 };
 group('Highlights',['editIn','editOut','createHighlight']);
 group('Edit video',['editSplit','segmentDelete','editUndo','editRedo','editSave']);
 $('editSave').textContent='Save Project';$('editSave').disabled=true;
 const addBar=document.createElement('div');addBar.className='action-group add-tools';
 addBar.innerHTML='<strong>Add to Video</strong>';
 const launch=(id,label)=>{
  const button=document.createElement('button');button.textContent=label;
  button.onclick=()=>{
   const tool=$(id);tool.open=true;
   tool.querySelector('summary').scrollIntoView({block:'nearest'});
  };
  addBar.append(button);
 };
 addBar.append($('shortAdd'));
 launch('subtitlePanel','Add Subtitles');launch('audioSettings','Add Sound');launch('mascotStudio','Add Mascot');
 addBar.append($('addReveal'));actions.append(addBar);
 const exports=document.createElement('section');exports.className='export-actions';
 exports.innerHTML='<div><output id="highlightDuration"></output></div><div><output id="fullExpected"></output></div><small id="fullDuration"></small><small id="fullMethod"></small>';
 for(const [i,id,title] of [[0,'export','Export Highlight'],[1,'cleanerExport','Export Full Video']]){
  $(id).textContent=title;exports.children[i].prepend($(id));
 }
 const exportLabel=document.createElement('strong');exportLabel.textContent='Export';exports.prepend(exportLabel);
 actions.after(exports);window.updateExportPlan();
 const frameBar=document.querySelector('.preview-frame-tools');
 const playback=document.createElement('strong');playback.textContent='Playback';frameBar.prepend(playback);
 frameBar.append($('editFull'),inspector.querySelector('#editVolume').parentElement,$('editSpeed').parentElement);
 $('captureFrame').textContent='Save Frame';
 const paths=document.createElement('details');paths.innerHTML='<summary>Open from a path</summary>';
 const pathline=$('importPath').parentElement;pathline.before(paths);paths.append(pathline);
 const wide=matchMedia('(min-width:1050px)');
 function dockTools(){
  if(wide.matches)document.querySelector('.workspace>.export .panel-head').after(inspector);
  else document.querySelector('.workspace>.editor').append(inspector);
 }
 wide.addEventListener('change',dockTools);dockTools();
})();

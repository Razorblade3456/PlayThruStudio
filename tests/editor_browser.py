import tempfile,time
from pathlib import Path
from browser_workflow import start,studio
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
 root=Path(tmp);server,url=start(root)
 try:
  browser=pw.chromium.launch(channel='msedge',headless=True);page=browser.new_page();page.set_default_timeout(12000)
  page.on('pageerror',lambda e:print('Browser error',e,flush=True))
  def wait(expr):
   for _ in range(150):
    if page.evaluate(expr):return
    page.wait_for_timeout(100)
   raise AssertionError((expr,page.locator('#notice').inner_text()))
  page.goto(url);loc=lambda id:page.locator('#'+id)
  loc('path').fill(str(Path('.venv/hybrid-podium.mp4').resolve()));loc('importPath').click()
  wait("document.querySelector('video').readyState>=2")
  page.evaluate("editVideo.play()");page.wait_for_timeout(350);page.evaluate("editVideo.pause()")
  assert page.evaluate('editVideo.currentTime')>0
  page.evaluate('seekAbsolute(3)');loc('editNext').click()
  assert page.evaluate('absoluteClock()')>3
  loc('editTracks').locator('summary').first.click();loc('editSample').click()
  expect(loc('editTracksView').locator('.edit-lane > div > img')).to_have_count(1)
  loc('editSplit').click();assert page.evaluate('bookmarks.length')==2
  loc('editUndo').click();assert page.evaluate('bookmarks.length')==0
  loc('end').fill('10');loc('end').press('Tab')
  loc('preview').click();wait("editVideo.src.includes('/media/')&&!direct&&!busy&&editVideo.videoHeight===480")
  assert page.evaluate('editVideo.videoHeight')==480
  path=next((root/'cache'/'proxies').glob('*.mp4'));stamp=path.stat().st_mtime_ns
  loc('preview').click();wait('!busy')
  assert len(list(path.parent.glob('*.mp4')))==1
  page.evaluate("seekAbsolute(3);editVideo.play()");wait('absoluteClock()>3.1')
  clip_url=page.evaluate('editVideo.src')
  for expr in ["$('editPictureZoom').value=1.2;$('editPictureZoom').dispatchEvent(new Event('input'))",
               "$('msSize').value=35;$('msSize').dispatchEvent(new Event('input',{bubbles:true}))",
               "$('subtitleEnabled').click()", "document.querySelector('[data-layout=vertical]').click()"]:
   page.evaluate(expr)
   assert page.evaluate('highlight&&!editVideo.paused&&absoluteClock()>3') and page.evaluate('editVideo.src')==clip_url
  wait('subtitleDoc!==null');loc('subtitleAdd').click();page.get_by_label('Word 1',exact=True).fill('Test')
  page.get_by_label('Word 1',exact=True).press('ArrowLeft')
  assert page.evaluate('highlight&&!editVideo.paused&&absoluteClock()>3') and page.evaluate('editVideo.src')==clip_url
  page.evaluate("editVideo.pause();seekAbsolute(2);document.activeElement.blur()")
  page.keyboard.press('ArrowLeft');wait('absoluteClock()<.05')
  page.keyboard.press('ArrowRight');wait('Math.abs(absoluteClock()-5)<.05')
  loc('skipAhead').click();wait('absoluteClock()>9.95')
  loc('skipBack').click();wait('Math.abs(absoluteClock()-5)<.05')
  page.evaluate('document.activeElement.blur()');page.keyboard.press('Space');wait('!editVideo.paused')
  page.keyboard.press('Space');wait('editVideo.paused')
  loc('editQuality').select_option('360');wait('!busy&&editVideo.videoHeight===360&&absoluteClock()>4.9')
  assert page.evaluate('editVideo.paused&&highlight')
  loc('returnFull').click();wait('direct&&!highlight&&absoluteClock()>4.9')
  loc('subtitleEnabled').uncheck()
  loc('audioSettings').locator('summary').click();loc('editSoundSet').click()
  loc('projectSettings').locator('summary').click()
  loc('editSave').click();loc('projectName').fill('QA project')
  loc('projectConfirm').click();wait("!!savedEdits['QA project']")
  loc('editProjects').select_option('QA project')
  loc('end').fill('5');loc('end').press('Tab');loc('editProjects').select_option('QA project');loc('editOpen').click()
  wait('settings().end===10 && sound!==null')
  loc('export').click();expect(loc('output')).to_contain_text('.mp4',timeout=60000)
  assert studio.probe(next((root/'exports').glob('*.mp4')))['audio']
  long=Path('.venv/v1-hour/silent-hour.mkv')
  if long.exists():
   loc('path').fill(str(long.resolve()));loc('importPath').click()
   expect(loc('filename')).to_have_text(long.name)
   page.evaluate('setTimes(3590,3595);nativePlayback(3590)')
   wait('editVideo.readyState>=2 && Math.abs(absoluteClock()-3590)<.15')
   page.evaluate('editVideo.play()');wait('absoluteClock()>3590.25');page.evaluate('editVideo.pause()')
   bar=loc('timeline');bar.scroll_into_view_if_needed();rect=bar.bounding_box()
   x=rect['x']+rect['width']*.3;y=rect['y']+rect['height']/2
   page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+20,y);page.wait_for_timeout(100)
   coarse=page.evaluate('absoluteClock()')
   page.mouse.move(x+20,y+190);page.wait_for_timeout(100)
   assert abs(page.evaluate('absoluteClock()')-coarse)<.1
   page.mouse.move(x+40,y+190);page.wait_for_timeout(100)
   fine=page.evaluate('absoluteClock()')-coarse
   assert 0<fine<20*3600/rect['width']*.15
   page.mouse.move(x+40,y);page.mouse.move(x+60,y);page.mouse.up()
   assert page.evaluate('absoluteClock()')-coarse-fine>20*3600/rect['width']*.85
   print('PASS late seeking and playback on one-hour MKV')
  print('PASS saved project reopened and originally silent footage exported with a sound cue')
  print('PASS native playback, seek/frame step, timeline media, split, undo and reused 480p proxy',flush=True)
 finally:server.terminate();server.wait()


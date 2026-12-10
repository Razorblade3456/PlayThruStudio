from pathlib import Path
import tempfile
import base64,json,cv2
import numpy as np
from browser_workflow import start,fixture,studio
from playwright.sync_api import sync_playwright,expect

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    root=Path(tmp);file=root/'input.mp4';fixture(file)
    proc,url=start(root)
    try:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page();page.goto(url)
        atlases=[]
        def capture(request):
            if request.url.endswith('/api/mascot'):
                png=json.loads(request.post_data)['mascot']['atlas'].split(',')[-1]
                atlases.append(cv2.imdecode(np.frombuffer(base64.b64decode(png),np.uint8),-1))
        page.on('request',capture)
        loc=lambda name:page.locator('#'+name)
        loc('path').fill(str(file));loc('importPath').click()
        expect(loc('filename')).to_have_text(file.name)
        loc('end').fill('3');loc('mascotStudio').locator('summary').first.click()
        loc('msOn').check()
        buttons=loc('msLibrary').locator('button')
        expect(buttons).to_have_count(10)
        for b in buttons.all():b.click()
        loc('msPreview').click();expect(loc('previewState')).to_have_text('PREVIEW READY',timeout=60000)
        loc('video').evaluate('v=>v.currentTime=1')
        loc('msInsert').click();expect(loc('msEvents')).to_contain_text('Confused')
        loc('mascotBody').locator('details summary').click()
        loc('msRandom').check()
        page.evaluate('Math.random=()=>0');loc('msAlpha').click();expect(loc('output')).to_contain_text('.mov',timeout=60000)
        alpha=next((root/'exports').glob('*.mov'))
        raw=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-i',str(alpha),'-pix_fmt','rgba','-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
        frames=np.frombuffer(raw,np.uint8).reshape(-1,128,128,4)
        assert frames[0,:,:,3].min()==0 and frames[0,:,:,3].max()==255
        assert np.any(frames[15]!=frames[0])
        loc('export').click();expect(loc('output')).to_contain_text('.mp4',timeout=90000)
        loc('msWhole').check();loc('msPreview').click();page.evaluate('Math.random=()=>.99');loc('msQueue').click();loc('msBatch').click();expect(loc('output')).to_contain_text('.mp4',timeout=90000)
        assert studio.probe(next((root/'exports').glob('*.mp4')))['audio']
        expect(loc('msBatch')).to_have_text('Export queue (0)',timeout=90000)
        assert len(atlases)==3 and np.array_equal(atlases[0],atlases[1])
        for row in range(1,10):
            pose=atlases[0][row*128:(row+1)*128]
            assert np.array_equal(pose[:,:128],pose[:,-128:]) and not np.array_equal(pose[:,:128],pose[:,384:512]),row
        browser.close();print('PASS ten animation previews, manual cue, transparent animated MOV and queued MP4 with audio')
    finally:proc.terminate();proc.wait()


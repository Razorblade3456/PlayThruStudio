"""Exercise real cinematic review, scope, thumbnail capture and combined MP4 in Edge."""
import re
import subprocess
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from playwright.sync_api import expect,sync_playwright

from ai_fixture import studio
from browser_workflow import start


def fixture(path):
    width,height,fps=480,270,6
    command=[studio.tool('ffmpeg'),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24',
             '-s',f'{width}x{height}','-r',str(fps),'-i','pipe:0','-f','lavfi','-i',
             'sine=frequency=432:sample_rate=48000:duration=38','-c:v','libx264',
             '-pix_fmt','yuv420p','-c:a','aac','-threads','2',str(path)]
    with subprocess.Popen(command,stdin=subprocess.PIPE) as proc:
        with proc.stdin as pipe:
            for frame in range(38*fps):
                t=frame/fps
                cinematic=7<=t<14 or 23<=t<31
                bgr=(150,78,46) if t<15 else (36,110,155)
                picture=np.full((height,width,3),bgr,np.uint8)
                if cinematic:
                    y=103 if t<10 or 23<=t<27 else 138
                    cv2.circle(picture,(126,y),36,(151,182,224),-1)
                    cv2.circle(picture,(335,y),44,(105,168,218),-1)
                    picture[:24]=0;picture[-24:]=0
                elif t<3:
                    picture[:]=0
                else:
                    for k in range(5):
                        x=(frame*19+k*93)%width
                        cv2.rectangle(picture,(x,45+k*30),(x+70,85+k*30),(215,205,80),-1)
                pipe.write(picture.tobytes())
        assert proc.wait()==0


def run(root):
    path=root/'cutscene-review.mkv'
    fixture(path)
    proc,url=start(root)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1024,'height':768},accept_downloads=True)
            loc=lambda name:page.locator('#'+name)
            errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(url)
            loc('path').fill(str(path));loc('importPath').click()
            expect(loc('filename')).to_have_text(path.name)
            loc('editTracks').locator('summary').first.click()
            page.get_by_text('Advanced Settings',exact=True).click()
            loc('showCinematics').check()
            loc('cinemaPanel').locator('summary').click()
            loc('activityMonitor').locator('summary').first.click()
            t=time.monotonic();loc('cinemaDetect').click()
            expect(loc('cinemaRows').locator('article')).to_have_count(2,timeout=45000)
            cold=time.monotonic()-t
            expect(loc('activityRegions')).to_be_visible()
            pending=loc('cinemaRows').locator('article')
            expect(page.get_by_label('start cinematic 1')).to_have_value('00:07.000')
            expect(page.get_by_label('end cinematic 2')).to_have_value('00:31.000')
            t=time.monotonic();loc('cinemaDetect').click()
            expect(loc('cinemaMessage')).to_contain_text(re.compile(r'· [2-9]\d* cached items reused'),timeout=45000)
            warm=time.monotonic()-t
            assert int(loc('cinemaMessage').inner_text().split('· ')[-1].split()[0])>=2
            page.get_by_label('Approve cinematic 1').check()
            page.get_by_label('Approve cinematic 2').check()
            page.get_by_label('start cinematic 1').fill('00:07.250')
            page.get_by_label('start cinematic 1').press('Tab')
            loc('cinemaSave').click()
            expect(loc('cinemaMessage')).to_contain_text('Review saved')
            pending.first.get_by_role('button',name='Preview').click()
            expect(loc('previewState')).to_have_text('PREVIEW READY',timeout=60000)
            page.wait_for_function("document.querySelector('video').readyState>=2")
            with page.expect_download() as capture:
                loc('captureFrame').click()
            assert capture.value.suggested_filename.endswith('.png')
            loc('cinemaCombine').click()
            expect(loc('output')).to_contain_text('All_Cutscenes',timeout=90000)
            out=next((root/'exports').glob('*All_Cutscenes*.mp4'))
            probe=studio.probe(out)
            assert abs(probe['duration']-14.75)<.2 and probe['audio'],probe
            cap=cv2.VideoCapture(str(out))
            frames=[]
            for t in (2,9):
                cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
                ok,frame=cap.read()
                assert ok
                frames.append(frame[120,240].tolist())
            cap.release()
            raw=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-i',str(out),'-vn','-ac','1','-ar','8000','-f','s16le','pipe:1'],capture_output=True,check=True).stdout
            audio=np.frombuffer(raw,'<i2').astype(np.float64)
            for t in (2,6.6,6.85,9):
                sample=audio[round(t*8000):round(t*8000)+800]
                freq=np.argmax(np.abs(np.fft.rfft(sample)))*10
                assert np.std(sample)>500 and abs(freq-432)<=12,(t,freq,np.std(sample))
            assert frames[0][0]>frames[0][2] and frames[1][0]<frames[1][2],frames
            for footage in ('cutscenes','gameplay'):
                loc('footage').select_option(footage)
                loc('scan').click()
                expect(loc('notice')).to_contain_text(re.compile(r'Found|Low activity detected'),timeout=45000)
                state=page.evaluate('candidates')
                assert state,state
                approved=((7.25,14),(23,31))
                if footage=='cutscenes':
                    assert all(any(a<=c['start']<c['end']<=b for a,b in approved) for c in state),state
                else:
                    assert all(all(c['end']<=a or c['start']>=b for a,b in approved) for c in state),state
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth') and not errors,errors
            browser.close()
            print(f'PASS cinematic MKV, review, preview/capture, both scopes and played chronological MP4. Cold {cold:.2f}s; warm {warm:.2f}s.',flush=True)
    finally:
        proc.terminate()
        proc.wait(timeout=20)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))


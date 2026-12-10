"""Controlled FFmpeg, OCR, Ollama and browser check for highlight triage and continuation."""
import argparse
import contextlib
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ai_fixture import studio
from ai_live import setup
from browser_workflow import start
import ai_analysis
import ai_quality
import subtitles


def create(path):
    w,h,fps=640,360,4
    ff=studio.tool('ffmpeg')
    cmd=[ff,'-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}',
         '-r',str(fps),'-i','pipe:0','-f','lavfi','-i',
         "flite=text='I missed you. I waited every day for you to come home.':voice=slt,volume=0.06,adelay=51000,apad",
         '-t','85','-c:v','libx264','-pix_fmt','yuv420p','-threads','2','-c:a','aac',str(path)]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    dark=np.zeros((h,w,3),np.uint8)
    card=np.full_like(dark,(55,32,25))
    cv2.circle(card,(500,150),40,(200,150,100),-1)
    cv2.rectangle(card,(126,103),(330,225),(50,140,190),-1)

    def marker(label):
        img=np.full_like(dark,38)
        size=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,1.7,4)[0]
        cv2.putText(img,label,((w-size[0])//2,190),cv2.FONT_HERSHEY_SIMPLEX,1.7,(255,255,255),4,cv2.LINE_AA)
        return img

    loading,menu,pause=[marker(label) for label in ('LOADING SCREEN','MAIN MENU','GAME PAUSED')]
    quiet=card.copy()
    for x in (220,400):
        cv2.circle(quiet,(x,115),40,(175,200,241),-1)
        cv2.ellipse(quiet,(x,257),(55,87),0,0,360,(180,87,50),-1)
        for eye in (x-13,x+13):cv2.circle(quiet,(eye,113),4,(12,12,12),-1)
    assert proc.stdin
    try:
        for i in range(85*fps):
            t=i/fps
            if t<6:img=dark
            elif t<12:img=loading
            elif t<18:img=menu
            elif t<24:img=pause
            elif t<38:img=card
            elif t<48:img=dark if int(t-38)%2==0 else card
            elif t<63:img=quiet
            else:
                img=np.full_like(dark,(85,67,53))
                x=(i*19)%520
                cv2.rectangle(img,(x,150),(x+90,199),(61,170,244),-1)
                for edge in (x+15,x+75):cv2.circle(img,(edge,204),14,(8,8,8),-1)
            proc.stdin.write(img.tobytes())
    finally:proc.stdin.close()
    assert proc.wait()==0


def check_screen(root,recording):
    subtitles.tesseract_path()
    source=studio.import_source(str(recording.resolve()))
    source=studio.SOURCES[source['id']]
    track=source['audio'][0]['index']
    signals=studio.analyze(source,audio=track,signal_details=True,include_quality=True)
    with contextlib.closing(ai_analysis.Cache(root/'screen-cache',source)) as cache:
        filters=ai_quality.Filter(source,signals['quality'],[[51,55,'I waited every day.']],
                                  signals['power'],[],cache,ai_analysis.picture,False)
        expectations=[(0,5,'Black screen'),(6.5,11.5,'Loading screen'),(12.5,17.5,'Main menu'),
                      (18.5,23.5,'Pause menu'),(25,36,'Prolonged unchanged'),
                      (38,48,'Repeated dark transition'),(49,61,None),(66,73,None)]
        for a,b,expected in expectations:
            reason=filters.check(a,b)
            print(f'{a}–{b}s {reason or "eligible"}',flush=True)
            assert (reason or '').startswith(expected) if expected else reason is None,(a,b,reason)
        filters.events=[dict(label='Main Menu',t=68,end=74,score=.97)]
        assert 'reference matched' in filters.check(68,73)


def check_browser(root,recording):
    from playwright.sync_api import sync_playwright,expect
    setup(root)
    insufficient=root/'black.mp4'
    subprocess.run([studio.tool('ffmpeg'),'-v','error','-f','lavfi','-i','color=black:s=640x360:r=4:d=12',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(insufficient)],check=True)
    proc,url=start(root)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1450,'height':1080})
            loc=lambda id:page.locator('#'+id)
            page.goto(url)
            loc('activityMonitor').locator('summary').first.click()
            loc('profile').select_option('ai')
            loc('path').fill(str(recording.resolve()));loc('importPath').click()
            expect(loc('filename')).to_have_text(recording.name)
            loc('aiContent').select_option('Movie')
            loc('aiPreset').select_option('Express')
            loc('aiCount').fill('5');loc('length').select_option('custom');loc('customLength').fill('6')
            page.get_by_label('Cinematic Moments',exact=True).check()
            loc('aiInstructions').fill('Find a visually cinematic fast-moving car or a quiet scene with distinct characters. Exclude menus, loading, black and static cards.')
            loc('hybridAdvanced').locator('summary').click()
            loc('aiCandidates').fill('1')
            loc('scan').click()
            expect(loc('aiMoreButton')).to_be_visible(timeout=150000)
            expect(loc('activitySearchTotals')).to_contain_text('5 requested')
            first=page.evaluate('async () => (await api("job/"+aiMoreJob)).result')
            assert first['search']['additional']>0 and first['search']['remaining']>0,first['search']
            loc('aiMoreButton').click()
            expect(loc('aiMoreButton')).to_be_enabled(timeout=150000)
            second=page.evaluate('async () => (await api("job/"+aiMoreJob)).result')
            assert second['search']['cursor']==first['search']['cursor']+1,second['search']
            assert second['cache_hits']>0 and second['inference']['requests']<=1,second['inference']
            assert {c['id'] for c in first['clips'] if c.get('ai')}<={c['id'] for c in second['clips'] if c.get('ai')}
            print('Initial',first['search'],first['inference'],flush=True)
            print('Find more',second['search'],second['inference'],flush=True)
            loc('path').fill(str(insufficient));loc('importPath').click()
            expect(loc('filename')).to_have_text(insufficient.name)
            loc('aiCount').fill('2');loc('scan').click()
            expect(loc('aiShortfall')).to_contain_text('Found 0 of 2',timeout=90000)
            expect(loc('aiShortfall')).to_contain_text('No more suitable')
            expect(loc('aiMoreButton')).to_be_hidden()
            expect(loc('activitySearchTotals')).to_contain_text('0 analyzed')
            expect(loc('activitySearchReasons')).to_contain_text('Black screen')
            last=page.evaluate('async () => (await api("job/"+monitorJob)).result')
            assert last['inference']['requests']==last['inference']['screenshots']==0,last['inference']
            print('Insufficient footage',last['search'],last['inference'],flush=True)
            browser.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--browser',action='store_true')
    p.add_argument('--fixture',type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        file=args.fixture or root/'quality.mp4'
        if not file.exists():create(file)
        check_screen(root,file)
        if args.browser:check_browser(root,file)


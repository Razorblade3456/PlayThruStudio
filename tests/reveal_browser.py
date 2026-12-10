"""Exercise preview selection and real FFmpeg reveal exports through Edge."""
from pathlib import Path
import numpy as np
import tempfile
from browser_workflow import start,studio
from playwright.sync_api import sync_playwright,expect

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    root=Path(tmp);server,url=start(root)
    try:
        page=pw.chromium.launch(channel='msedge',headless=True).new_page()
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(url)
        def wait(expr):
            for _ in range(60):
                if page.evaluate(expr):return
                page.wait_for_timeout(100)
            raise AssertionError((expr,errors))

        el=lambda key:page.locator('#'+key)
        el('path').fill(str(Path('.venv/agent-test.mp4').resolve()));el('importPath').click()
        el('end').fill('4');el('end').press('Tab')
        expect(el('playScope')).to_have_text('Full recording')
        page.locator('summary').filter(has_text='Reveal Effect').click();el('revealOn').check()
        el('revealPick').click()
        layer=page.locator('.reveal-selection')
        layer.scroll_into_view_if_needed()
        expect(el('playScope')).to_have_text('Highlight preview')
        def drag(x,y,a,b):
            layer.scroll_into_view_if_needed()
            rect=layer.bounding_box()
            pos=lambda u,v:(rect['x']+u*rect['width'],rect['y']+v*rect['height'])
            page.mouse.move(*pos(x,y));page.mouse.down();page.mouse.move(*pos(a,b));page.mouse.up()
        drag(.2,.2,.4,.4)
        el('revealPick').click();drag(.4,.4,.5,.5)
        assert abs(page.evaluate('revealConfig().rect[2]')-.3)<.03
        el('revealPick').click();drag(.28,.28,.33,.33)
        assert abs(page.evaluate('revealConfig().rect[0]')-.25)<.03
        el('revealTime').fill('1')
        el('revealFreeze').check();el('revealSound').select_option('Tap')
        page.evaluate('seekAbsolute(1.5)')
        expect(page.locator('.reveal-box')).to_be_visible()
        assert page.evaluate("editVideo.style.transform.includes('scale(1.25)') && highlight")
        el('mascotStudio').locator('summary').first.click();el('msOn').check()
        page.evaluate("seekAbsolute(.5);editVideo.play()")
        wait("window.revealPlaying()")
        held=page.evaluate("absoluteClock()")
        mascot_frame=page.evaluate("document.querySelector('#player canvas:not(.preview-blur)').toDataURL()")
        page.wait_for_timeout(350)
        assert mascot_frame!=page.evaluate("document.querySelector('#player canvas:not(.preview-blur)').toDataURL()")
        assert abs(held-page.evaluate("absoluteClock()"))<.01
        wait("absoluteClock()>1.25&&!editVideo.paused")
        page.evaluate("editVideo.pause()")
        el('msOn').uncheck()
        el('subtitleEnabled').check();el('subtitleAdd').click()
        page.get_by_label('Word 1',exact=True).fill('Look')
        el('subtitleAdd').click()
        page.get_by_label('Word 2',exact=True).fill('here!')
        page.get_by_label('Word 1',exact=True).focus()
        el('subtitleMerge').click()
        expect(page.get_by_label('Word 1',exact=True)).to_have_value('Look here!')
        expect(page.locator('.subtitle-row')).to_have_count(1)
        el('subtitleUnmerge').click()
        expect(page.locator('.subtitle-row')).to_have_count(2)
        page.get_by_label('Word 1',exact=True).focus();el('subtitleMerge').click()
        page.get_by_role('button',name='Delete word 1').click()
        expect(page.locator('.subtitle-row')).to_have_count(0)
        el('subtitleUndo').click()
        expect(page.get_by_label('Word 1',exact=True)).to_have_value('Look here!')
        page.set_viewport_size({'width':900,'height':700})
        page.evaluate('seekAbsolute(.2)')
        word=page.get_by_label('Word 1',exact=True)
        word.evaluate("(input)=>input.scrollIntoView({block:'end'})")
        wait("document.querySelector('.sticky-preview').getBoundingClientRect().top<8")
        word.fill('Live edit')
        expect(el('subtitleWord')).to_have_text('Live edit')
        assert page.evaluate("Math.abs(absoluteClock()-.2)<.06&&highlight")
        assert page.evaluate("document.querySelector('#player').getBoundingClientRect().bottom<innerHeight-160")
        page.set_viewport_size({'width':1280,'height':820})
        page.evaluate('seekAbsolute(1.65)')
        for zoom in [1,1.25,1.5,2,2.5,3]:
            el('revealZoom').fill(str(zoom))
            assert abs(page.evaluate(r"Number(editVideo.style.transform.match(/scale\(([^)]+)\)/)[1])")-zoom)<.005
        assert page.evaluate("""()=>{
          const r=revealConfig(),[x,y,w,h]=r.rect,v=editVideo,m=new DOMMatrix(getComputedStyle(v).transform);
          const center=(a,b)=>{const c=a+b/2;return 3*c-Math.max(0,Math.min(2,3*c-.5));};
          return Math.abs(m.a*(x+w/2)+m.e/v.offsetWidth-center(x,w))<.01 &&
                 Math.abs(m.d*(y+h/2)+m.f/v.offsetHeight-center(y,h))<.01;
        }""")
        el('revealColor').fill('#22eedd');el('revealWidth').fill('1.4');el('revealRound').fill('75')
        assert page.locator('.reveal-box').evaluate("box=>parseFloat(box.style.borderRadius)>0")
        el('revealOutline').uncheck();expect(page.locator('.reveal-box')).not_to_be_visible()
        el('revealReset').click();expect(el('revealColor')).to_have_value('#ffdf91')
        expect(el('revealRound')).to_have_value('0')
        el('revealColor').fill('#22eedd');el('revealWidth').fill('1.4');el('revealRound').fill('75')
        anchor=page.evaluate('revealConfig().anchor')
        for layout,framing in [('horizontal','fit'),('vertical','blur'),('vertical','crop')]:
            page.locator('[data-layout="'+layout+'"]').click()
            el('framing').select_option(framing);el('blurStrength').fill('20',force=True) if framing=='blur' else None
            if framing=='blur':expect(page.locator('.preview-blur')).to_be_visible()
            if layout=='vertical':el('msOn').check()
            page.evaluate('seekAbsolute(1.65)')
            expect(page.locator('.reveal-box')).to_be_visible()
            assert page.evaluate('revealConfig().anchor')==anchor
            if framing=='blur':
                assert page.evaluate('revealConfig().rect[3]')<anchor[3]*.4
            if framing=='crop':
                assert page.evaluate('revealConfig().rect[2]')>anchor[2]*1.5
            with page.expect_request(lambda r:r.url.endswith('/api/'+('mascot' if layout=='vertical' else 'export'))):
                el('export').click()
            expect(el('notice')).to_contain_text('Saved to',timeout=60000)
        outputs=list((root/'exports').glob('*.mp4'))
        probes=[studio.probe(p) for p in outputs]
        assert sorted((p['width'],p['height']) for p in probes)==[(1080,1920),(1080,1920),(1920,1080)],(probes,el('notice').inner_text())
        assert all(abs(p['duration']-6)<.1 and p['audio'] for p in probes)
        for output in outputs:
            def outline_pixels(t):
                rgb=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-ss',str(t),'-i',str(output),'-frames:v','1','-vf','scale=320:-2','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
                pixels=np.frombuffer(rgb,dtype=np.uint8).reshape(-1,3).astype(int)
                red,green,blue=pixels.T
                return int(((red<105)&(green>155)&(blue>140)&(green>red+65)&(blue>red+45)).sum())
            assert outline_pixels(1.65)>outline_pixels(.65)+30,output
        page.set_viewport_size({'width':900,'height':700})
        el('length').select_option('custom');el('customLength').fill('17')
        assert page.evaluate('clipLength()')==17
        el('scan').click()
        expect(page.locator('.clip').first).to_be_visible(timeout=60000)
        assert page.evaluate('candidates.every(c=>Math.abs(c.end-c.start-17)<.01)')
        summary=el('subtitlePanel').locator(':scope > summary')
        summary.click();expect(el('subtitleEnabled')).to_be_hidden()
        expect(summary).to_contain_text('Enabled')
        wait("localStorage.getItem('playthru.panel.subtitlePanel')==='false'")
        page.reload();expect(el('subtitlePanel')).not_to_have_attribute('open','')
        assert not errors,errors
        print('PASS selection, resize, move, live zoom, 3x custom rounded outline in Fit, Crop and Blurred Background exports, mascot, captions, audio, sticky live subtitle edits and freeze/resume.')
    finally:
        server.terminate();server.wait()


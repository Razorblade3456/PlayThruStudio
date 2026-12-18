"""Real Edge and FFmpeg checks for editor timeline, custom audio and negative references."""
import tempfile
from pathlib import Path
import numpy as np
from browser_workflow import start,studio,fixture
import references
from test_references import reference,screenshot
from playwright.sync_api import sync_playwright,expect

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    root=Path(tmp)
    video=root/'fixture.mp4';fixture(video)
    with references.database(root) as db:
        references.change(db,reference(screenshot(),label='Positive'))
        references.change(db,reference(screenshot(),label='Loading',kind='negative',sensitivity=.84))
        references.change(db,dict(action='select',game='valorant'))
    files=[]
    for hz,ext in ((800,'wav'),(1200,'m4a'),(1400,'ogg'),(1500,'mp3')):
        path=root/f'tone{hz}.{ext}'
        studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-f','lavfi','-i',f'sine=frequency={hz}:duration=.4'.replace('=.4','=0.4'),str(path)],check=True)
        files.append(path)
    server,url=start(root)
    try:
        page=pw.chromium.launch(channel='msedge',headless=True).new_page(viewport={'width':1380,'height':930})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(15000)
        page.goto(url)
        el=lambda name:page.locator('#'+name)
        def wait(expr):
            for _ in range(100):
                if page.evaluate(expr):return
                page.wait_for_timeout(100)
            raise AssertionError((expr,errors,el('notice').inner_text()))
        el('path').fill(str(video));el('importPath').click()
        wait('editVideo.readyState>=2')
        el('libraryOpen').click()
        card=page.locator('#refList article').filter(has_text='Loading')
        card.get_by_role('button',name='Edit').click()
        el('testRef').click();expect(el('refTestScore')).to_contain_text('% at')
        expect(el('refTestImage')).to_be_visible()
        el('closeLibrary').click()
        el('length').select_option('custom');el('customLength').fill('3')
        el('scan').click();neg=page.locator('.negative-row')
        expect(page.locator('.clip').first).to_be_visible()
        expect(neg).to_have_count(0)
        expect(el('cinemaPanel')).to_be_hidden()
        el('cleanerPanel').locator('summary').click()
        el('cleanerScan').click()
        expect(neg).to_have_count(3)
        expect(neg.first.locator('img').first).to_be_visible()
        expect(neg.first.get_by_alt_text('Matching reference crop')).to_be_visible()
        el('cleanerScan').click()
        expect(el('notice')).to_contain_text('Loaded cached')
        el('cleanerForce').click()
        expect(el('notice')).to_contain_text('3 unwanted sections detected')
        el('cleanerPanel').locator('summary').click()
        expect(page.locator('#negativeMarkers .negative')).to_have_count(3)
        assert abs(float(neg.first.get_by_label('End (s)').get_attribute('max'))-8)<.1
        assert abs(float(neg.first.get_by_label('End (s)').input_value())-1.2)<.21
        page.locator('.clip').first.click()
        expect(el('playScope')).to_have_text('Highlight preview')
        wait("!busy&&highlight&&editVideo.readyState>=2")
        clips=page.locator('.clip')
        if clips.count()>1:
            clips.last.click();clips.first.click()
            expect(clips.first).to_have_class('clip active')
            wait('Math.abs(absoluteClock()-settings().start)<.05')
            with page.expect_request(lambda r:r.url.endswith('/api/preview')):
                el('preview').click()
            clips.last.click();clips.first.click()
            wait('!busy&&!hasQueuedHighlight()&&active===0&&highlight')
            expect(clips.first).to_have_class('clip active')
        el('preview').click();wait('!busy&&!direct')
        el('returnFull').click();clips.first.click()
        wait('highlight&&!direct')
        old=page.evaluate('settings().end')
        expect(el('editTracks')).not_to_have_attribute('open','')
        block=page.locator('.clip-block')
        expect(el('previewFilmstrip').locator('img')).to_have_count(5)
        el('editSnap').uncheck()
        handle=block.locator('.end');handle.scroll_into_view_if_needed()
        rect=handle.bounding_box();x=rect['x']+rect['width']/2;y=rect['y']+8
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+45,y,steps=5)
        wait('direct&& !editVideo.seeking && Math.abs(absoluteClock()-(settings().end-1/source.fps))<.06')
        page.mouse.up()
        wait(f'settings().end>{old}+.15')
        el('editTracks').locator('summary').first.click()
        el('editUndo').click();wait(f'Math.abs(settings().end-{old})<.01')
        el('editRedo').click();wait(f'settings().end>{old}+.15')
        el('subtitleEnabled').check();el('subtitleAdd').click()
        page.get_by_label('Word 1',exact=True).fill('Keep me')
        page.get_by_label('End (seconds) 1',exact=True).fill('1.5')
        page.get_by_label('Start (seconds) 1',exact=True).fill('1.15')
        page.get_by_label('Start (seconds) 1',exact=True).press('Tab')
        el('previewFilmstrip').scroll_into_view_if_needed()
        expect(block).to_be_visible()
        rect=block.bounding_box();x=rect['x']+rect['width']/2;y=rect['y']+8
        prior=page.evaluate('[settings().start,settings().end]')
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+35,y);page.mouse.up()
        wait(f'settings().start>{prior[0]}+.1')
        assert abs(page.evaluate('settings().end-settings().start')-(prior[1]-prior[0]))<.01
        assert page.evaluate('Math.abs(settings().start+subtitleDoc.words[0].start-1.15)<.01')
        handle=block.locator('.start');handle.scroll_into_view_if_needed()
        r=handle.bounding_box();x=r['x']+r['width']/2;y=r['y']+8
        a=page.evaluate('settings().start')
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+20,y,steps=4)
        wait(f'settings().start>{a}+.1&& !editVideo.seeking && Math.abs(absoluteClock()-settings().start)<.05')
        page.mouse.up()
        expect(el('playScope')).to_have_text('Highlight preview')
        el('subtitleEnabled').uncheck()
        el('start').fill('0');el('start').press('Tab');el('end').fill('5');el('end').press('Tab')
        el('cleanerPanel').locator('summary').click()
        el('negativeCopy').click()
        expect(el('notice')).to_contain_text('Timestamps copied')
        cleaner_edge=page.locator('.cleaner-timeline-range .end').first
        el('previewFilmstrip').scroll_into_view_if_needed()
        edge=cleaner_edge.bounding_box()
        page.mouse.move(edge['x']+edge['width']/2,edge['y']+7);page.mouse.down()
        page.mouse.move(edge['x']+edge['width']/2+20,edge['y']+7,steps=4)
        wait('absoluteClock()>1.25')
        page.mouse.up()
        assert float(neg.first.get_by_label('End (s)').input_value())>1.25
        el('negativeUndo').click()
        assert abs(float(neg.first.get_by_label('End (s)').input_value())-1.2)<.21
        neg.first.get_by_role('button',name='Loading',exact=True).click()
        expect(el('playScope')).to_have_text('Full recording')
        neg.first.get_by_role('button',name='After section').click()
        wait('Math.abs(absoluteClock()-1.2)<.22')
        neg.first.get_by_label('End (s)').fill('1');neg.first.get_by_label('End (s)').press('Tab')
        neg.first.get_by_role('button',name='Remove from edit').click()
        assert page.evaluate('editCuts()')==[[0,1]]
        el('editUndo').click();wait('editCuts().length===0')
        el('editRedo').click();wait('editCuts().length===1')
        el('cleanerExport').click()
        expect(el('notice')).to_contain_text('_Cleaned_',timeout=90000)
        clean=next((root/'exports').glob('*_Cleaned_*.mp4'))
        cleaned=studio.probe(clean)
        assert abs(cleaned['duration']-7)<.1 and len(cleaned['audio'])==1
        clean.unlink()
        neg.first.get_by_role('button',name='After section').click()
        wait('Math.abs(absoluteClock()-1)<.01')
        el('negativeAdd').click()
        el('editNext').click();wait('absoluteClock()>1.001')
        el('negativeAdd').click();expect(neg).to_have_count(4)
        manual=neg.filter(has_text='Manual removal')
        manual.get_by_role('button',name='Delete section').click();expect(neg).to_have_count(3)
        page.get_by_role('button',name='Sound Library').click()
        el('soundsImport').set_input_files(files)
        rows=page.locator('.sound-row');expect(rows).to_have_count(4)
        rows.first.get_by_label('Category').fill('Comedy')
        rows.first.get_by_role('button',name='Mark as favorite').click()
        el('soundFavorites').check();expect(rows).to_have_count(1)
        el('soundSearch').fill('comedy');expect(rows).to_have_count(1)
        rows.first.get_by_role('button',name='Play',exact=True).click()
        expect(el('soundAudition')).to_be_visible()
        el('soundSearch').fill('');el('soundFavorites').uncheck()
        for i,t in enumerate((1.5,3.0)):
            page.evaluate(f'seekAbsolute({t})')
            rows.nth(i).get_by_role('button',name='Add at playhead').click()
        assert len(page.evaluate('placedSounds()'))==2
        el('soundsClose').click()
        el('export').click();expect(el('notice')).to_contain_text('Saved to',timeout=90000)
        output=next((root/'exports').glob('*.mp4'))
        info=studio.probe(output)
        assert abs(info['duration']-4)<.1 and len(info['audio'])==1
        raw=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-i',str(output),'-vn','-ac','1','-ar','16000','-f','s16le','pipe:1'],capture_output=True,check=True).stdout
        pcm=np.frombuffer(raw,dtype='<i2')
        def amplitude(t,hz):
            x=pcm[round(t*16000):round((t+.12)*16000)]
            return abs(np.dot(x,np.exp(-2j*np.pi*hz*np.arange(len(x))/16000)))/len(x)
        assert amplitude(.55,800)>300 and amplitude(2.05,1200)>300
        assert amplitude(.1,440)>500 and amplitude(3,440)>500
        page.evaluate("scope(true);nativePlayback(1.5,false)")
        el('subtitleEnabled').check();el('subtitleAdd').click()
        page.get_by_label('Word 1',exact=True).fill('Combined effects')
        page.locator('[data-layout=vertical]').click();el('framing').select_option('blur')
        el('mascotStudio').locator('summary').first.click();el('msOn').check()
        page.evaluate("restoreReveal({on:true,rect:[.3,.4,.25,.15],time:2,duration:2,zoom:1.3,freeze:true,freeze_duration:1,outline:true,reaction:true,sound:'Tap'})")
        with page.expect_request(lambda r:r.url.endswith('/api/mascot')):
            el('export').click()
        expect(el('notice')).to_contain_text('mascot_',timeout=90000)
        combined=studio.probe(next((root/'exports').glob('mascot_*.mp4')))
        assert abs(combined['duration']-5)<.15 and (combined['width'],combined['height'])==(1080,1920) and combined['audio']
        strip=el('previewFilmstrip')
        strip.scroll_into_view_if_needed()
        rect=strip.bounding_box()
        x=rect['x']+rect['width']*.65;y=rect['y']+rect['height']/2
        original_span=page.evaluate('visibleSpan')
        page.mouse.move(x,y);page.mouse.wheel(0,-250)
        wait(f'visibleSpan<{original_span}*.8')
        assert abs(page.evaluate('visibleStart+.65*visibleSpan')-original_span*.65)<.12
        prior=page.evaluate('visibleStart')
        page.mouse.wheel(170,0);wait(f'visibleStart>{prior}+.05')
        expect(page.locator('.filmstrip-ruler span')).to_have_count(5)
        page.evaluate('seekAbsolute(absoluteClock())')
        scroll=page.locator('.filmstrip-scroll')
        scroll.evaluate('el=>el.scrollLeft=0');wait('visibleStart<.08')
        # Hold the end handle at the visible edge and let auto-pan run.
        handle=page.locator('.clip-block .end')
        handle.scroll_into_view_if_needed()
        point=handle.bounding_box();width=strip.bounding_box()
        page.mouse.move(point['x']+point['width']/2,point['y']+9);page.mouse.down()
        page.mouse.move(width['x']+width['width']-3,point['y']+9,steps=5)
        wait("Number(document.querySelector('.filmstrip-scroll').scrollLeft)>4")
        page.mouse.up()
        page.mouse.move(x,y);page.mouse.wheel(0,1200);wait('Math.abs(visibleSpan-source.duration)<.01')
        el('excludeNegative').check()
        el('scan').click();wait('!busy')
        assert page.evaluate('candidates.every(c=>c.start>=1)')
        assert not errors,errors
        print('PASS automatic preview, sampled drag/trim, undo/redo, four audio imports, favorites/search/audition, negative boundaries and cut exports with two verified cues, combined vertical effects, cleaned full recording, timestamp copying, cursor zoom, scrolling and edge auto-pan.')
    finally:
        server.terminate();server.wait()

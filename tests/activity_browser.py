"""Verify the live monitor against actual tool activity in Edge."""
import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright,expect

from ai_live import setup
from browser_workflow import start
from subtitles_live import ocr_fixture
from test_references import fixture,reference,screenshot
from ai_fixture import create


def exercise(root,dialogue,screen):
    setup(root)
    if not dialogue.exists():create(dialogue)
    if not screen.exists():ocr_fixture(screen)
    hud=root/'hud.mp4';fixture(hud)
    server,url=start(root)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1480,'height':1040})
            errors=[];responses=[];resources=[]
            page.on('dialog',lambda dialog:dialog.accept())
            page.on('pageerror',lambda error:errors.append(str(error)))
            def observed(r):
                if r.ok and '/api/activity/' in r.url:responses.append(r)
                if r.ok and r.url.endswith('/api/activity-resources'):resources.append(r)
            page.on('response',observed)
            get=lambda name:page.locator('#'+name)
            log=get('activityLog')
            def imported(file,a=None,b=None):
                get('path').fill(str(file.resolve()));get('importPath').click()
                expect(get('filename')).to_have_text(file.name)
                if a is not None:get('start').fill(str(a));get('end').fill(str(b))
            def started(button):
                before=page.evaluate('() => monitorJob')
                button.click()
                for _ in range(100):
                    if page.evaluate('() => monitorJob')!=before:return
                    page.wait_for_timeout(50)
                raise AssertionError('No new activity job was registered')
            def completed(button):
                started(button)
                expect(get('activitySummary')).to_have_text('Complete',timeout=90000)
            page.goto(url)
            assert get('activityMonitor').get_attribute('open') is None
            page.get_by_text('Live Activity Monitor',exact=False).first.click()
            expect(get('activityResources')).to_contain_text('RAM')
            imported(dialogue,8,15)
            completed(get('scan'))
            expect(log).to_contain_text('FFmpeg · Decoding video frames')
            expect(get('activityHighlights')).to_contain_text('Highlight')
            expect(get('activityTiming')).to_contain_text('elapsed')
            print('General Mode video decode, ranking and discovered highlight verified.',flush=True)
            imported(hud)
            enrolled=reference(screenshot())
            page.evaluate('(value)=>api("library",value)',enrolled)
            page.reload()
            get('activityMonitor').locator('summary').first.click()
            imported(hud)
            get('profile').select_option('valorant')
            completed(get('scan'))
            expect(log).to_contain_text('OpenCV · Matching reference')
            expect(get('activityHighlights')).to_contain_text('Kill')
            print('Real OpenCV reference match verified.',flush=True)
            get('profile').select_option('general')
            imported(screen,.5,6.5);get('subtitleEnabled').check()
            get('subtitleRegion').click()
            get('subtitleFrameTime').fill('1')
            get('subtitleLoadFrame').click()
            expect(get('subtitleUseRegion')).to_be_enabled()
            box=get('subtitleCanvas').bounding_box()
            page.mouse.move(box['x']+box['width']*.1,box['y']+box['height']*.64);page.mouse.down()
            page.mouse.move(box['x']+box['width']*.9,box['y']+box['height']*.96);page.mouse.up()
            get('subtitleUseRegion').click();completed(get('subtitleGenerate'))
            expect(log).to_contain_text('Tesseract OCR')
            expect(log).to_contain_text('STAY READY')
            expect(log).to_contain_text('Subtitle disappeared')
            completed(get('export'))
            expect(log).to_contain_text('FFmpeg · Encoding horizontal export')
            print('Real OCR text and FFmpeg export captured.',flush=True)
            imported(dialogue,8,15)
            get('subtitleMethod').select_option('whisper')
            completed(get('subtitleGenerate'))
            expect(log).to_contain_text('FFmpeg · Extracting audio')
            expect(log).to_contain_text('Whisper')
            expect(log).to_contain_text('waited for you')
            get('audio').select_option('none')
            started(get('subtitleGenerate'))
            expect(log).to_contain_text('Select an audio track',timeout=30000)
            expect(log.locator('[data-kind=error]')).to_have_count(1)
            print('Live Whisper transcript and real missing-audio error captured.',flush=True)
            get('subtitleEnabled').uncheck()
            get('profile').select_option('ai')
            get('aiContent').select_option('Movie')
            get('aiCount').fill('1')
            get('length').select_option('custom');get('customLength').fill('8')
            get('audio').select_option(index=0)
            page.get_by_label('Powerful Dialogue',exact=True).check()
            get('aiInstructions').fill('Find the quiet homecoming where someone says they waited every day. Exclude racing and scenery.')
            page.locator('.activity-technical summary').click()
            responses.clear();resources.clear();completed(get('scan'))
            expect(get('activityPrompt')).to_contain_text('quiet homecoming')
            expect(get('activityResponse')).to_contain_text('score')
            expect(get('activityImages').locator('img').first).to_be_visible()
            assert get('activityImages').locator('img').evaluate_all('(items)=>items.every(i=>i.complete&&i.naturalWidth>0)')
            samples=[r.json() for r in responses]
            assert any(s['status']=='running' and any(e['kind']=='response' for e in s['events']) for s in samples)
            assert any(e['kind']=='screenshot' for s in samples for e in s['events'])
            readings=[r.json() for r in resources]
            assert any(x.get('cpu') is not None and x.get('available') for x in readings)
            assert any(m['name'].startswith('qwen3-vl') for x in readings for m in x.get('loaded',[]))
            assert get('activityImages').locator('img').count()<=3 and log.locator('li').count()<=100
            print('Real prompt, decoded screenshots and response fragments were visible while Ollama was running.',flush=True)
            completed(get('scan'))
            assert int(get('activityCache').inner_text())>0
            expect(log).to_contain_text('cache entry')
            expect(get('activityImages').locator('img')).to_have_count(0)
            expect(get('activityPrompt')).to_be_empty()
            page.evaluate('(model)=>api("ai-config",{action:"settings",model})','qwen3-vl:2b-instruct')
            get('aiPreset').select_option('Deep Analysis')
            completed(get('scan'))
            expect(log).to_contain_text('Inspecting scene group')
            expect(get('activityPrompt')).not_to_be_empty()
            expect(get('activityImages').locator('img').first).to_be_visible()
            get('activityMonitor').locator('summary').first.click()
            assert get('activityMonitor').get_attribute('open') is None
            assert not errors,errors
            browser.close()
            print('Cache reuse, Deep Analysis and collapse verified.',flush=True)
    finally:
        server.terminate();server.wait()


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--dialogue',type=Path);p.add_argument('--ocr',type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        exercise(root,args.dialogue or root/'dialogue.mp4',args.ocr or root/'screen.mp4')


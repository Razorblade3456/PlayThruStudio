"""Real Edge workflow for OCR region selection, editing, preview and export."""
import argparse
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright,expect
from ai_live import setup
from browser_workflow import start
from subtitles_live import center_word,ocr_fixture,studio
from ai_fixture import create


def workflow(root,dialogue,screen):
    setup(root)
    if not dialogue.exists():create(dialogue)
    if not screen.exists():ocr_fixture(screen)
    server,url=start(root)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1480,'height':1050})
            errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            get=lambda id:page.locator('#'+id)
            def select(path,a,b):
                get('path').fill(str(path.resolve()));get('importPath').click()
                expect(get('filename')).to_have_text(path.name)
                get('start').fill(a);get('end').fill(b)
            page.goto(url)
            expect(get('subtitleEnabled')).not_to_be_checked()
            select(screen,'0.5','6.5');get('subtitleEnabled').check()
            get('subtitleRegion').click()
            expect(get('subtitleCanvas')).to_be_visible()
            get('subtitleFrameTime').fill('1')
            get('subtitleLoadFrame').click()
            expect(get('subtitleUseRegion')).to_be_enabled()
            box=get('subtitleCanvas').bounding_box()
            page.mouse.move(box['x']+box['width']*.1,box['y']+box['height']*.64);page.mouse.down()
            page.mouse.move(box['x']+box['width']*.9,box['y']+box['height']*.96);page.mouse.up()
            get('subtitleUseRegion').click();get('subtitleGenerate').click()
            rows=page.locator('.subtitle-row')
            expect(rows).to_have_count(6,timeout=45000)
            page.get_by_label('Word 1',exact=True).fill('GO')
            page.get_by_label('Start (seconds) 1',exact=True).fill('0.6')
            page.get_by_label('End (seconds) 1',exact=True).fill('1.24')
            page.get_by_role('button',name='Delete word 2',exact=True).click()
            page.get_by_label('Word 1',exact=True).focus()
            get('subtitleAdd').click()
            page.get_by_label('Word 2',exact=True).fill('TEAM')
            page.get_by_label('Start (seconds) 2',exact=True).fill('1.35')
            page.get_by_label('End (seconds) 2',exact=True).fill('2.35')
            page.get_by_text('Appearance',exact=True).click()
            get('subtitleSize').fill('8');get('subtitlePosition').fill('45')
            get('subtitleFont').select_option('Tahoma');get('subtitleOutline').fill('9');get('subtitleOutlineColor').fill('#202020')
            get('subtitleStyleSave').click();expect(get('subtitleStatus')).to_contain_text('Appearance saved')
            get('subtitleColor').fill('#ffffcc')
            get('subtitleAnimation').select_option('none')
            get('subtitleSave').click();expect(get('subtitleStatus')).to_have_text('Subtitle corrections saved.')
            get('preview').click();expect(get('previewState')).to_have_text('PREVIEW READY',timeout=45000)
            get('video').evaluate("video=>new Promise((resolve,reject)=>{video.muted=true;video.currentTime=.55;const tick=()=>{if(video.currentTime>=.9){video.pause();video.removeEventListener('timeupdate',tick);resolve();}};video.addEventListener('timeupdate',tick);video.play().catch(reject)})")
            expect(get('subtitleWord')).to_have_text('GO')
            expect(get('subtitleWord')).to_be_visible()
            expect(get('subtitleWord')).to_have_css('font-family','Tahoma')
            get('video').evaluate("video=>{video.currentTime=1.85}")
            expect(get('subtitleWord')).to_have_text('TEAM')
            page.reload()
            expect(get('subtitleEnabled')).not_to_be_checked()
            select(screen,'0.5','6.5');get('subtitleEnabled').check()
            expect(page.get_by_label('Word 2',exact=True)).to_have_value('TEAM')
            expect(get('subtitleAnimation')).to_have_value('none')
            for layout in ['horizontal','vertical']:
                page.locator('[data-layout="'+layout+'"]').click()
                get('export').click()
                expect(get('notice')).to_contain_text(layout,timeout=95000)
                output=next((root/'exports').glob('*'+layout+'*.mp4'))
                assert center_word(output,.95)=='GO'
                assert center_word(output,1.85)=='TEAM'
            get('mascotStudio').locator('summary').first.click();get('msOn').check()
            get('export').click()
            expect(get('output')).to_contain_text('mascot_',timeout=90000)
            combined=next((root/'exports').glob('mascot_*.mp4'))
            assert center_word(combined,.95)=='GO'
            get('msOn').uncheck()
            select(dialogue,'8','15')
            get('subtitleMethod').select_option('whisper');get('speechLanguage').select_option('en')
            get('speechListen').click();expect(get('speechPlayer')).to_be_visible()
            get('subtitleGenerate').click()
            expect(get('subtitleStatus')).to_contain_text('words generated',timeout=60000)
            assert 'waited' in rows.locator('input[type=text]').evaluate_all('(els)=>els.map(x=>x.value.toLowerCase())')
            def words():
                return rows.evaluate_all("rs=>rs.map(r=>Array.from(r.querySelectorAll('input'),i=>i.value))")
            original=words()
            for i in (0,len(original)//2,len(original)-1):
                rows.nth(i).get_by_role('button').click()
                assert words()==original[:i]+original[i+1:]
                get('subtitleUndo').click()
                assert words()==original
            rows.first.get_by_role('button').click()
            rows.last.get_by_role('button').click()
            assert words()==original[1:-1]
            page.get_by_label('Word 1',exact=True).fill('Corrected')
            with page.expect_response(lambda r:r.url.endswith('/api/export')) as submitted:
                get('export').click()
            assert submitted.value.ok
            expect(get('notice')).to_contain_text('vertical',timeout=90000)
            while rows.count():rows.first.get_by_role('button').click()
            get('msOn').check()
            with page.expect_request(lambda r:r.url.endswith('/api/mascot')) as submitted:
                get('export').click()
            assert submitted.value.post_data_json['subtitle_enabled'] is False
            expect(get('notice')).to_contain_text('mascot_',timeout=90000)
            get('subtitleUndo').click()
            expect(rows).to_have_count(1)
            assert not errors,errors
            browser.close()
            print('PASS: default off, real OCR region, edits/add/delete/timing/appearance, reload persistence, playback overlay, both rendered exports, audio detection.',flush=True)
    finally:
        server.terminate();server.wait()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dialogue',type=Path);p.add_argument('--ocr',type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as name:
        root=Path(name)
        workflow(root,args.dialogue or root/'dialogue.mp4',args.ocr or root/'screen.mp4')


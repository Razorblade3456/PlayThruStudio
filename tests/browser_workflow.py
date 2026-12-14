"""Optional UI integration check. Requires Playwright and Microsoft Edge."""
import os
import subprocess
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from test_references import fixture, screenshot, cv2, studio


def start(root):
    proc=subprocess.Popen([studio.sys.executable,'studio.py','--port','0','--no-browser'],
                          env={**os.environ,'PLAYTHRU_DATA':str(root)},stdout=subprocess.PIPE,text=True)
    return proc,proc.stdout.readline().strip().split()[-1]


def main():
    with tempfile.TemporaryDirectory() as folder,sync_playwright() as playwright:
        root=Path(folder)
        recording=root/'recording.mp4'; fixture(recording)
        files=[root/'first.png',root/'second.webp']
        for file in files: cv2.imwrite(str(file),screenshot())
        browser=playwright.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1400,'height':950})
        page.set_default_timeout(20000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        el=lambda key:page.locator('#'+key)
        proc,url=start(root)
        def draw(rect):
            box=el('cropCanvas').bounding_box()
            def xy(x,y):return (box['x']+box['width']*x,box['y']+box['height']*y)
            page.mouse.move(*xy(*rect[:2]));page.mouse.down()
            page.mouse.move(*xy(*rect[2:]));page.mouse.up()
        try:
            page.goto(url); expect(el('profile')).to_have_value('general')
            el('profile').select_option('valorant'); expect(el('general')).to_be_visible()
            el('general').click();expect(el('profile')).to_have_value('general')
            el('libraryOpen').click();el('gameName').fill('Fixture');el('createGame').click()
            expect(el('gameTitle')).to_have_text('Fixture references')
            el('gameName').fill('Fixture Game');el('renameGame').click()
            expect(el('gameTitle')).to_have_text('Fixture Game references')
            el('files').set_input_files(files)
            for i in range(2):
                expect(el('editingFile')).to_have_text(files[i].name)
                draw([40/320,24/180,64/320,48/180])
                el('refAdvanced').locator('summary').click()
                el('rectTool').select_option('region');draw([.05,.05,.33,.38])
                el('eventLabel').fill('Kill');el('saveRef').click()
            expect(page.locator('#refList article')).to_have_count(2)
            page.get_by_role('button',name='Edit',exact=True).first.click()
            el('eventLabel').fill('Victory');el('saveRef').click()
            expect(page.locator('#refList strong').first).to_have_text('Victory')
            page.get_by_role('button',name='Delete',exact=True).first.click()
            expect(page.locator('#refList article')).to_have_count(1)
            page.locator('#gameTools > details > summary').click();el('before').fill('1');el('after').fill('1');el('saveSettings').click()
            expect(el('libraryError')).to_have_text('Settings saved.')
            gid=el('profile').input_value()
            proc.terminate();proc.wait()
            proc,url=start(root);page.goto(url)
            expect(el('profile')).to_have_value(gid)
            el('libraryOpen').click();expect(el('before')).to_have_value('1')
            expect(page.locator('#refList article')).to_have_count(1)
            el('closeLibrary').click()
            el('path').fill(str(recording));el('importPath').click();el('scan').click()
            expect(page.locator('#markers i')).to_have_count(3)
            expect(el('clips')).to_contain_text('Kill ×2')
            page.locator('.clip').first.click()
            el('end').fill('00:02.500');el('preview').click()
            expect(el('previewState')).to_have_text('PREVIEW READY')
            page.locator('video').evaluate('(v)=>v.play()')
            page.locator('video').evaluate("(v)=>new Promise(resolve=>v.currentTime>0?resolve():v.addEventListener('timeupdate',resolve,{once:true}))")
            page.locator('[data-offset="1"]').click()
            expect(el('previewState')).to_have_text('PREVIEW READY')
            assert page.evaluate('direct'), 'Moving the trim should switch to the live source preview'
            for layout in ['vertical','horizontal']:
                page.locator('[data-layout="'+layout+'"]').click()
                el('export').click()
                expect(el('notice')).to_contain_text(layout,timeout=120000)
                output=next((root/'exports').glob('*'+layout+'*.mp4'))
                info=studio.probe(output)
                assert info['audio'] and abs(info['duration']-2.5)<.25
                subprocess.run([studio.tool('ffmpeg'),'-v','error','-xerror','-i',str(output),'-f','null','-'],check=True)
            el('libraryOpen').click();el('deleteGame').click()
            expect(el('profile')).to_have_value('general')
            assert not errors,errors
            print('PASS: profile CRUD, two-file crop and ROI, edit/delete, server restart, scan, timeline, trim, playback, two playable exports and selected mode.')
        finally:
            proc.terminate();proc.wait()
            browser.close()

if __name__=='__main__':main()


"""Real Edge AI workflow. Uses already installed local models only."""
import argparse
import subprocess
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright,expect
from ai_live import setup,studio
from ai_fixture import create
from browser_workflow import start


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--file',type=Path);args=ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp);setup(root)
        file=args.file.resolve() if args.file else root/'test.mp4'
        if not file.exists():create(file)
        cinematic_file=root/'cinematic-dialogue.mp4'
        subprocess.run([studio.tool('ffmpeg'),'-v','error','-i',str(file),'-vf',
                        "drawbox=y=0:w=iw:h=22:color=black:t=fill:enable='between(t,8,15.99)',drawbox=y=ih-22:w=iw:h=22:color=black:t=fill:enable='between(t,8,15.99)'",
                        '-c:v','libx264','-threads','2','-c:a','copy',str(cinematic_file)],check=True)
        server,url=start(root);browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(viewport={'width':1500,'height':1000})
            page.set_default_timeout(30000)
            loc=lambda k:page.locator('#'+k)
            page.on('dialog',lambda d:d.accept())
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);loc('profile').select_option('ai')
            expect(loc('aiPanel')).to_be_visible()
            expect(loc('aiLowMemory')).to_be_checked()
            expect(loc('aiResources')).to_contain_text('RAM available')
            expect(loc('aiPreset')).to_have_value('Express')
            loc('aiPreset').select_option('Deep Analysis');expect(loc('hybridAdvanced')).to_be_hidden()
            loc('aiPreset').select_option('Balanced');expect(loc('aiCandidates')).to_have_value('40')
            loc('aiPreset').select_option('Express');loc('aiSetup').click()
            expect(loc('aiHealth')).to_contain_text('Ollama')
            loc('aiProbe').click();expect(loc('aiSetupMessage')).to_contain_text('image passed',timeout=300000)
            loc('aiClose').click()
            loc('path').fill(str(cinematic_file));loc('importPath').click()
            loc('aiContent').select_option('Movie');loc('aiCount').fill('1');loc('length').select_option('custom');loc('customLength').fill('7')
            page.get_by_label('Powerful Dialogue',exact=True).check()
            loc('aiInstructions').fill('Find the quiet homecoming where someone says they waited every day. Exclude racing and scenery.')
            loc('length').select_option('custom');loc('customLength').fill('6')
            page.locator('#hybridAdvanced summary').click()
            loc('aiSpeech').select_option('first')
            loc('aiCandidates').fill('4')
            loc('aiFrames').fill('2')
            loc('scan').click();loc('aiCancel').click()
            expect(loc('notice')).to_contain_text('cancelled',timeout=30000)
            expect(loc('aiResources')).to_contain_text('No AI model loaded')
            page.evaluate("document.querySelector('#showCinematics').click()")
            loc('cinemaPanel').locator('summary').click()
            loc('cinemaDetect').click()
            expect(loc('cinemaRows').locator('article')).to_have_count(1,timeout=45000)
            expect(page.get_by_label('start cinematic 1')).to_have_value('00:08.000')
            expect(page.get_by_label('end cinematic 1')).to_have_value('00:16.000')
            page.get_by_label('Approve cinematic 1').check();loc('cinemaSave').click()
            expect(loc('cinemaMessage')).to_contain_text('Review saved')
            loc('footage').select_option('cutscenes')
            loc('scan').click()
            expect(page.locator('.clip')).to_have_count(1,timeout=90000)
            expect(loc('notice')).to_contain_text('screenshots sent')
            expect(loc('clips')).to_contain_text('AI interpretation')
            expect(loc('clips')).to_contain_text('waited')
            assert page.evaluate('candidates.every(c=>c.start>=8 && c.end<=16)')
            page.get_by_role('button',name='Love It',exact=True).first.click()
            loc('aiSetup').click()
            page.locator('#aiDialog summary').filter(has_text='Preference memory').click()
            expect(loc('aiVotes')).to_contain_text('Love It')
            loc('aiVotes').get_by_role('button',name='Decent').click()
            expect(loc('aiVotes').get_by_role('button',name='Decent')).to_have_attribute('aria-pressed','true')
            loc('aiReset').click();expect(loc('aiVotes')).to_have_text('No ratings yet.')
            loc('aiClose').click();page.locator('.clip').click()
            loc('preview').click();expect(loc('previewState')).to_have_text('PREVIEW READY',timeout=90000)
            page.locator('video').evaluate('(v)=>v.play()')
            loc('end').fill('00:14.000');loc('subtitleEnabled').check()
            loc('subtitleMethod').select_option('whisper');loc('subtitleGenerate').click()
            expect(page.get_by_label('Word 1',exact=True)).to_be_visible(timeout=45000)
            page.get_by_label('Word 1',exact=True).fill('HOME')
            for layout in ['horizontal','vertical']:
                page.locator('[data-layout="'+layout+'"]').click();loc('export').click()
                expect(loc('notice')).to_contain_text(layout,timeout=120000)
                info=studio.probe(next((root/'exports').glob('*'+layout+'*.mp4')))
                assert info['audio']
            loc('footage').select_option('entire');loc('aiContent').select_option('TV Show')
            loc('aiInstructions').fill('Find the emotional reunion in this TV scene where someone says they waited every day. Do not choose the race.')
            loc('scan').click()
            expect(loc('clips')).to_contain_text('AI interpretation',timeout=90000)
            expect(loc('clips')).to_contain_text('waited')
            loc('profile').select_option('general');expect(loc('aiPanel')).to_be_hidden()
            assert not errors,errors
            print('PASS real Edge Cutscenes Only AI, cancellation/resume, feedback, playback, edit, Whisper and both exports.')
        finally:
            browser.close();server.terminate();server.wait()


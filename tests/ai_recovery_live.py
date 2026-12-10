"""Real local Ollama through a loopback proxy that injects bounded response faults."""
import argparse
import collections
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from urllib.request import Request, urlopen

import psutil
from ai_live import setup,studio
import ai_local as ai
from browser_workflow import start


def exercise(root,fixture):
    downstream=int(os.environ.get('PLAYTHRU_OLLAMA_PORT','11434'))
    requests=collections.Counter()
    budgets=[]
    state={'faults':True,'one':False,'limit':3}
    class Proxy(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def handle_request(self):
            body=self.rfile.read(int(self.headers.get('Content-Length',0)))
            command=json.loads(body) if body else {}
            if command.get('stream') and isinstance(command.get('format'),dict):
                key=tuple(command['images'])
                requests[key]+=1
                attempt=requests[key]
                budgets.append(command['options']['num_predict'])
                if state['faults'] and (not state['one'] or len(requests)==1) and attempt<=state['limit']:
                    part=dict(response='{\n"reason":"cut off',done=False)
                    records=[part] if attempt==2 else [part,dict(response='',done=True,done_reason='length' if attempt==1 else 'stop',eval_count=320)]
                    raw=b''.join(json.dumps(r).encode()+b'\n' for r in records)
                    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
                    self.wfile.write(raw)
                    return
            conn=http.client.HTTPConnection('127.0.0.1',downstream,timeout=300)
            try:
                conn.request(self.command,self.path,body or None,{'Content-Type':'application/json'})
                res=conn.getresponse();raw=res.read()
                self.send_response(res.status);self.send_header('Content-Type',res.getheader('Content-Type','application/json'));self.end_headers()
                self.wfile.write(raw)
            finally:conn.close()
        do_GET=do_POST=handle_request

    with ThreadingHTTPServer(('127.0.0.1',0),Proxy) as proxy:
        thread=threading.Thread(target=proxy.serve_forever,daemon=True);thread.start()
        old=os.environ.get('PLAYTHRU_OLLAMA_PORT')
        os.environ['PLAYTHRU_OLLAMA_PORT']=str(proxy.server_port)
        server,url=start(root)
        try:
            import re
            markup=urlopen(url).read().decode()
            token=re.search(r'name="studio-token" content="([^"]+)',markup)[1]
            def api(path,data=None):
                payload=None if data is None else json.dumps(data).encode()
                return json.load(urlopen(Request(url+'api/'+path,data=payload,headers={'X-Studio-Token':token}),timeout=45))
            def wait(job):
                began=time.monotonic();minimum=psutil.virtual_memory().available;vram=0;peak=0;last=0
                process=psutil.Process(server.pid)
                while time.monotonic()-began<160:
                    r=api('job/'+job)
                    if r['state']!='running':
                        assert r['state']=='done',r
                        print('job',round(time.monotonic()-began,2),'sec; minimum available RAM',round(minimum/2**20),
                              'MiB; peak server tree',round(peak/2**20),'MiB; model VRAM',round(vram/2**20),'MiB',flush=True)
                        return r['result']
                    minimum=min(minimum,psutil.virtual_memory().available)
                    rss=0
                    for p in [process,*process.children(recursive=True)]:
                        try:rss+=p.memory_info().rss
                        except psutil.NoSuchProcess:pass
                    peak=max(peak,rss)
                    if time.monotonic()-last>=1:
                        vram=max(vram,sum(m.get('vram') or 0 for m in ai.resources()['loaded']))
                        last=time.monotonic()
                    time.sleep(.2)
                raise TimeoutError('Analysis did not complete')
            source=api('import',{'path':str(fixture.resolve())})['id']
            req=dict(source=source,preset='Express',content='Movie',categories=['Emotional Moments','Powerful Dialogue'],
                     count=1,duration=8,low_memory=True,speech_mode='first',
                     instructions='Find the quiet homecoming where someone says they waited every day. Exclude racing and scenery.')
            first=api('ai',req)['job'];r=wait(first)
            assert r['failed'] and len(r['failed'])==r['shortlisted'],r
            assert r['clips'] and all(c.get('general_fallback') for c in r['clips']),r
            assert sorted(requests.values())==[3]*r['shortlisted'] and budgets[:3]==[640,768,896]
            state['faults']=False
            retry=api('ai-retry',{'job':first})['job'];r=wait(retry)
            assert not r.get('failed') and r['clips'] and r['clips'][0]['ai'],r
            assert r['clips'][0]['start']<10<r['clips'][0]['end'],r
            assert 'waited' in r['clips'][0]['dialogue'] and r['cache_hits']>=5,r
            logs=(root/'cache'/'ai-diagnostics.log').read_text(encoding='utf-8')
            for expected in ('reason=length','done=False','Unterminated string','reason=stop'):
                assert expected in logs,logs
            print('All failed candidates recovered through real streaming Ollama; diagnostics and cached media verified.',flush=True)

            state.update(faults=True,one=True);requests.clear()
            req['instructions']+=' Prefer the spoken line.'
            partial=api('ai',req)['job'];r=wait(partial)
            assert len(r.get('failed',[]))==1 and any(c.get('ai') for c in r['clips']),r
            before=sum(requests.values())
            state['faults']=False
            r=wait(api('ai-retry',{'job':partial})['job'])
            assert sum(requests.values())==before+1 and not r.get('failed'),r
            print('Partial success preserved; explicit retry sent exactly one new inference request.',flush=True)

            from contextlib import closing
            import sqlite3
            with closing(sqlite3.connect(root/'ai'/'analysis.sqlite3')) as db, db:
                key=db.execute("SELECT k FROM artifacts WHERE k LIKE '%/hybrid/eval/%' ORDER BY rowid DESC LIMIT 1").fetchone()[0]
                db.execute('UPDATE artifacts SET v=? WHERE k=?',('{"reason":"cut off',key))
            before=sum(requests.values())
            r=wait(api('ai',req)['job'])
            assert sum(requests.values())==before+1 and not r.get('failed'),r
            assert 'stage=cache invalid entry=' in (root/'cache'/'ai-diagnostics.log').read_text(encoding='utf-8')
            print('Corrupt cached candidate was regenerated with one real request.',flush=True)

            requests.clear();state.update(faults=True,one=True,limit=2)
            req['instructions']+=' Focus on the reunion.'
            r=wait(api('ai',req)['job'])
            assert sorted(requests.values())==[1,1,3] and not r.get('failed') and r['clips'],r
            print('Automatic third attempt recovered with real inference and no failed candidates.',flush=True)

            from playwright.sync_api import sync_playwright,expect
            requests.clear();state.update(faults=True,one=False,limit=3)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                page=browser.new_page(viewport={'width':1400,'height':960})
                loc=lambda id:page.locator('#'+id)
                page.goto(url)
                loc('profile').select_option('ai')
                loc('path').fill(str(fixture.resolve()));loc('importPath').click()
                loc('aiContent').select_option('Movie');loc('aiCount').fill('1');loc('length').select_option('custom');loc('customLength').fill('8')
                page.get_by_label('Powerful Dialogue',exact=True).check()
                loc('aiInstructions').fill(req['instructions']+' Match the dialogue.')
                page.locator('#hybridAdvanced summary').click();loc('aiSpeech').select_option('first')
                loc('scan').click()
                expect(loc('aiRecovery')).to_be_visible(timeout=35000)
                expect(loc('clips')).to_contain_text('General Mode suggestion')
                expect(loc('aiFailures').locator('li')).to_have_count(3)
                state['faults']=False
                loc('aiRetry').click()
                expect(loc('clips')).to_contain_text('AI interpretation',timeout=90000)
                expect(loc('aiRecovery')).to_be_hidden()
                browser.close()
            print('Edge recovery control showed failed time ranges and restored real AI results.',flush=True)
        finally:
            server.terminate();server.wait();proxy.shutdown();thread.join()
            if old is None:os.environ.pop('PLAYTHRU_OLLAMA_PORT',None)
            else:os.environ['PLAYTHRU_OLLAMA_PORT']=old


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('fixture',type=Path);args=p.parse_args()
    with tempfile.TemporaryDirectory() as name:
        root=Path(name);setup(root);exercise(root,args.fixture)


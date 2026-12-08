"""Measure shared caches and exercise a real server's graceful shutdown."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.request import Request,urlopen

from ai_fixture import studio
from ai_analysis import Cache
from browser_workflow import start
from contextlib import closing


def benchmark(path,root):
    imported=studio.import_source(path)
    source=studio.source_for(imported['id'])
    track=studio.audio_for(source,None)
    with closing(Cache(root,source)) as cache:
        t=time.perf_counter()
        baseline=studio.analyze(source,audio=track,signal_details=True)
        old=time.perf_counter()-t
        t=time.perf_counter()
        cold=studio.cached_signals(source,track,cache,lambda *_:None)
        new=time.perf_counter()-t
        t=time.perf_counter()
        warm=studio.cached_signals(source,track,cache,lambda *_:None)
        hit=time.perf_counter()-t
        assert cache.hits==1 and all(cold[k]==baseline[k] for k in baseline)
        assert warm==cold
        print(f'Original decode {old:.3f}s; new cold {new:.3f}s; shared cache read {hit:.3f}s.',flush=True)


def shutdown(path,root):
    proc,url=start(root)
    try:
        with urlopen(url,timeout=10) as page:
            token=re.search(r'name="studio-token" content="([^"]+)',page.read().decode())[1]
        def api(route,data=None):
            request=Request(url+'api/'+route,headers={'X-Studio-Token':token,'Content-Type':'application/json'},
                            data=json.dumps(data).encode() if data is not None else None)
            with urlopen(request,timeout=10) as reply:return json.load(reply)
        s=api('import',dict(path=str(path)))['id']
        args=dict(source=s,start=0,end=2)
        def job(name):
            key=api(name,args)['job']
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                state=api('job/'+key)
                if state['state']=='done':return Path(state['result']['path'])
                assert state['state']=='running',state
                time.sleep(.1)
            raise AssertionError('Job timed out')
        preview=job('preview')
        export=job('export')
        assert preview.is_file() and export.is_file()
        assert api('shutdown',{})['closing']
        assert proc.wait(timeout=15)==0
        assert not preview.exists() and export.is_file()
        print('PASS: graceful shutdown closed the server and removed its preview while preserving the export.',flush=True)
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('recording',type=Path)
    args=p.parse_args()
    path=args.recording.resolve()
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        benchmark(path,root/'benchmark')
        shutdown(path,root/'lifecycle')


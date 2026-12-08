"""Real model acceptance run. No model downloads or mocked responses."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch
import psutil
from ai_fixture import create, studio
import ai_local as ai


def setup(root):
    weights=Path(ai.preferences(studio.DATA)['storage'])/'whisper-small'
    target=root/'ai'/'whisper-small';target.mkdir(parents=True,exist_ok=True)
    for name in ('model.bin','config.json','vocabulary.txt','tokenizer.json'):
        if not (target/name).exists() and (weights/name).exists():
            try:os.link(weights/name,target/name)
            except OSError:shutil.copyfile(weights/name,target/name)
    studio.DATA=root


def execute(file,opts,audio=None,cancel=False):
    source=studio.import_source(file)
    req=dict(source=source['id'],audio=audio,content='Other',categories=['Custom'],count=1,duration=6,preset='Fast')
    req.update(opts)
    job=studio.start_job('ai',req)['job']
    start=time.monotonic();peak=0;stages=[]
    min_ram=psutil.virtual_memory().available;max_vram=0;last_sample=0;max_models=0
    parent=psutil.Process()
    while studio.JOBS[job]['state']=='running':
        if time.monotonic()-start>2400:studio.CANCEL_AI[job].set();raise TimeoutError('AI test exceeded 40 minutes')
        message=studio.JOBS[job]['message']
        if not stages or stages[-1]!=message:
            stages.append(message)
            if len(stages)<10 or len(stages)%12==0:print(message,flush=True)
        min_ram=min(min_ram,psutil.virtual_memory().available)
        if time.monotonic()-last_sample>1:
            last_sample=time.monotonic()
            snapshot=ai.resources()
            max_models=max(max_models,len(snapshot['loaded']))
            max_vram=max(max_vram,sum(m['vram'] or 0 for m in snapshot['loaded']))
        mem=0
        for p in [parent,*parent.children(recursive=True)]:
            try:mem+=p.memory_info().rss
            except psutil.NoSuchProcess:pass
        peak=max(mem,peak)
        if cancel and time.monotonic()-start>1:studio.CANCEL_AI[job].set()
        time.sleep(.2)
    final=studio.JOBS[job]
    print(final['state'],round(time.monotonic()-start,2),'seconds, peak app tree',round(peak/2**20),'MiB',flush=True)
    print('min available RAM',round(min_ram/2**20),'MiB; peak model VRAM',round(max_vram/2**20),'MiB;',max_models,'models; after',ai.resources(),flush=True)
    if cancel:
        assert final['state']=='cancelled',final['message']
        return
    if final['state']!='done':raise RuntimeError(final['message'])
    result=final['result']
    print('Cache hits',result['cache_hits'],'scenes or shortlisted',result.get('scenes',result.get('shortlisted')),result['inference'],flush=True)
    for c in result['clips']:
        print(json.dumps({k:v for k,v in c.items() if k!='thumbnail'},ensure_ascii=True),flush=True)
        assert .25<=c['end']-c['start']<=180 and 0<=c['start']<c['end']<=source['duration']+.001
        assert c['thumbnail'] and c['category'] in req['categories']
    return result


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('suite',choices=['fixture','hour','replay','fallback'])
    ap.add_argument('--low',action='store_true');ap.add_argument('--file',type=Path);ap.add_argument('--root',type=Path,required=True)
    args=ap.parse_args();setup(args.root.resolve())
    if args.suite=='fixture':
        path=args.file or args.root/'controlled.mp4'
        if not path.exists():create(path)
        for content,instruction,expected,preset in [
                ('Movie','Find the quiet homecoming conversation where someone says they waited every day. Avoid racing.',(9,12),'Fast'),
                ('Gameplay','Find the intense action with moving red racing cars. Ignore quiet dialogue and scenery.',(16,24),'Balanced')]:
            r=execute(path,dict(content=content,instructions=instruction,preset=preset,low_memory=args.low))
            assert r['clips'],'No highlight returned'
            c=r['clips'][0]
            assert c['start']<expected[1] and expected[0]<c['end'],f'Expected overlap with {expected}'
        execute(path,dict(instructions='Find the reunion'),cancel=True)
    elif args.suite=='fallback':
        actual=studio.ai_worker.available_ram
        reads=iter([3*1024**3])
        with patch.object(studio.ai_worker,'available_ram',lambda:next(reads,None) or actual()):
            result=execute(args.file,dict(content='Movie',categories=['Custom'],preset='Balanced',
                           instructions='Find the quiet homecoming conversation where someone says they waited every day. Avoid racing.',low_memory=True))
        assert result['model']=='qwen3-vl:2b-instruct' and 'Switched' in result['fallback']
        print('Fallback verified with injected preflight RAM reading and real 2B inference/cache.')
    elif args.suite=='replay':
        r=execute(args.file,dict(content='Gameplay',instructions='Find the post-match victory podium showing four fighters and the blue team wins banner. Exclude fighting and character selection menus.',preset='Deep Analysis',duration=7,low_memory=args.low),audio='none')
        assert r['clips'] and r['clips'][0]['start']<71 and r['clips'][0]['end']>66,'Top clip missed manually labeled podium'
    else:
        path=args.file or args.root/'silent-hour.mkv'
        if not path.exists():
            subprocess.run([studio.tool('ffmpeg'),'-v','error','-f','lavfi','-i','color=c=navy:s=320x180:r=2:d=3600','-c:v','libx264','-threads','2','-preset','ultrafast',str(path)],check=True)
        r=execute(path,dict(instructions='Find an outdoor landscape with waterfalls. Exclude solid color screens.',low_memory=args.low),audio='none')
        assert not r['clips'],'Solid-color negative control received a suggestion.'
        assert r['search']['rejected'] and r['inference']['requests']==0,r['search']


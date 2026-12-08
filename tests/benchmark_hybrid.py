"""Time real Deep and Express jobs on identical source clips and local model."""
import argparse
import json
from pathlib import Path
import time

import psutil
from ai_live import setup,studio
import ai_local as ai


def run(file,preset,instructions,content,categories,audio,count=1,speech='auto',reference=''):
    source=studio.import_source(file)
    pid=studio.start_job('ai',dict(source=source['id'],preset=preset,content=content,categories=categories,
             instructions=instructions,count=count,duration=8,low_memory=True,speech_mode=speech,audio=audio,reference=reference,candidate_count=1 if reference else ai.HYBRID.get(preset,(10,2))[0]))['job']
    start=time.monotonic();stages={};last=0
    available=psutil.virtual_memory().available;ram=0;vram=0;dedicated=0
    proc=psutil.Process()
    while studio.JOBS[pid]['state']=='running':
        now=time.monotonic()
        msg=studio.JOBS[pid]['message']
        for match,stage in [('General screening','screening'),('Detecting scene','screening'),('Transcribing','speech'),
                            ('Inspecting scene','observation'),('Ranking scenes','ranking'),('Reviewing candidate','review'),
                            ('Evaluating','evaluation')]:
            if match in msg and stage not in stages:
                stages[stage]=round(now-start,2);print(file.name,preset,stage,stages[stage],flush=True)
        available=min(available,psutil.virtual_memory().available)
        rss=0
        for process in [proc,*proc.children(recursive=True)]:
            try:rss+=process.memory_info().rss
            except psutil.NoSuchProcess:pass
        ram=max(ram,rss)
        if now-last>=1:
            res=ai.resources();last=now
            vram=max(vram,sum(m['vram'] or 0 for m in res['loaded']))
            dedicated=max(dedicated,res['gpu_used'] or 0)
        time.sleep(.2)
    result=studio.JOBS[pid]
    if result['state']!='done':raise RuntimeError(result)
    r=result['result']
    print(json.dumps(dict(file=file.name,preset=preset,total=round(time.monotonic()-start,2),stage_starts=stages,
                     app_peak_mib=round(ram/2**20),ram_available_min_mib=round(available/2**20),model_vram_mib=round(vram/2**20),
                     gpu_used_mib=round(dedicated/2**20),cache_hits=r['cache_hits'],model=r['model'],inference=r['inference'],
                     confirmed_events=r.get('events',[]),shortlist=r.get('shortlisted'),clips=[{k:c[k] for k in ('start','end','title','score')} for c in r['clips']],
                     loaded_after=ai.resources()['loaded'])),flush=True)
    return r


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True);p.add_argument('--dialogue',type=Path)
    p.add_argument('--replay',type=Path,required=True);p.add_argument('--repeat',action='store_true');p.add_argument('--hud-image',type=Path);p.add_argument('--express-only',action='store_true');p.add_argument('--preset',choices=ai.PRESETS)
    args=p.parse_args()
    if args.hud_image:
        import base64
        import references
        setup(args.root.resolve())
        with references.database(studio.DATA) as db:
            state=references.change(db,dict(action='create',name='Replay test'))
            gid=state['active']
            references.change(db,dict(action='saveRef',game=gid,label='Victory',image=base64.b64encode(args.hud_image.read_bytes()).decode(),
                                      crop=[400/960,20/540,157/960,20/540],region=[.36,.015,.29,.12]))
        result=run(args.replay,'Express','Find the confirmed blue team victory podium. Exclude character selection.',
                   'Gameplay',['Custom'],'none',speech='off',reference=gid)
        assert len(result['events'])==1 and result['clips'],result['events']
        event=result['events'][0]
        assert 13<=event['t']<=16 and result['clips'][0]['start']<=event['t']<=result['clips'][0]['end']
        raise SystemExit(0)
    if not args.dialogue:p.error('--dialogue is required for the A/B benchmark')
    paths=[(args.dialogue,'Find the quiet homecoming where someone says they waited every day. Exclude racing and scenery.','Movie',['Emotional Moments','Powerful Dialogue'],None,'first'),
           (args.replay,'Find the post-match victory podium with four fighters and the blue team wins banner. Exclude fighting and character selection menus.','Gameplay',['Custom'],'none','off')]
    root=studio.DATA
    for cycle in range(2 if args.repeat else 1):
        for file,instructions,content,cats,track,speech in paths:
            presets=(args.preset,) if args.preset else (('Express',) if cycle or args.express_only else ('Deep Analysis','Express'))
            for preset in presets:
                studio.DATA=root
                setup((args.root/preset).resolve())
                ai.configure(studio.DATA,dict(action='settings',model='qwen3-vl:2b-instruct'))
                run(file,preset,instructions,content,cats,track,speech=speech)


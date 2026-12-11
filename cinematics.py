"""Reviewable cinematic regions and bounded chronological export."""
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import uuid

import activity


def identity(source):
    path=Path(source['path'])
    stat=path.stat()
    return hashlib.sha256(f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{source['video_index']}".encode()).hexdigest()


def reviewed(root,source,items=None):
    folder=root/'cinematics'
    path=folder/(identity(source)+'.json')
    if items is None:
        return dict(regions=json.loads(path.read_text(encoding='utf-8')) if path.exists() else [],saved=path.exists())
    if not isinstance(items,list) or len(items)>500:raise ValueError('Save at most 500 cinematic regions.')
    rows=[]
    for item in items:
        try:a,b=round(float(item['start']),3),round(float(item['end']),3)
        except (TypeError,ValueError,KeyError):raise ValueError('Enter valid start and end times for every cinematic.')
        b=min(b,source['duration']) if b<=source['duration']+.0006 else b
        if not math.isfinite(a) or not math.isfinite(b) or not 0<=a<b<=source['duration'] or b-a<.25:
            raise ValueError('Each cinematic must be inside the recording and at least a quarter second long.')
        rows.append(dict(start=a,end=b,approved=item.get('approved') is True,reason=str(item.get('reason','Manual region'))[:150]))
    rows.sort(key=lambda row:row['start'])
    accepted=[row for row in rows if row['approved']]
    if any(a['end']>b['start'] for a,b in zip(accepted,accepted[1:])):
        raise ValueError('Approved cinematics cannot overlap. Adjust their timestamps or deselect one.')
    folder.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(uuid.uuid4().hex+'.partial')
    try:
        temp.write_text(json.dumps(rows),encoding='utf-8')
        temp.replace(path)
    finally:temp.unlink(missing_ok=True)
    return dict(regions=rows,saved=True)


def scope(root,source,kind):
    if kind in (None,'entire'):return None
    if kind not in ('cutscenes','gameplay'):raise ValueError('Choose a valid highlight source.')
    rows=[r for r in reviewed(root,source)['regions'] if r['approved']]
    if not rows:raise ValueError('Approve and save cinematic regions before using this highlight source.')
    if kind=='cutscenes':return [[r['start'],r['end']] for r in rows]
    spans=[];end=0
    for row in rows:
        if row['start']-end>=.25:spans.append([end,row['start']])
        end=row['end']
    if source['duration']-end>=.25:spans.append([end,source['duration']])
    if not spans:raise ValueError('The approved cinematics cover the entire recording.')
    return spans


def within(a,b,spans):
    if spans is None:return [(a,b)]
    return [(max(a,x),min(b,y)) for x,y in spans if min(b,y)-max(a,x)>=.25]


def bounds(a,b,t,spans):
    if spans is None:return a,b
    for left,right in within(a,b,spans):
        if left<=t<=right:return left,right
    return None


def detect(studio,root,s,data,track,progress):
    import ai_analysis as media
    import ai_hybrid
    import ai_local as ai
    import ai_quality as quality

    folder=Path(ai.preferences(root)['storage'])
    with closing(media.Cache(folder,s)) as cache:
        visual=cache.get('scenes/v2',lambda:media.scenes(s,progress))
        signals=cache.peek(f'hybrid/general/v1/{track}')
        power=signals['power'] if signals else cache.get(f'power/v1/{track}',lambda:studio.audio_power(s,track,progress))
        refs=ai_hybrid.reference_events(root,s,data.get('reference'),cache,progress)
        filter=quality.Filter(s,visual['quality'],[],power,refs,cache,media.picture,True)
        cuts=visual['cuts']
        bars=visual['bands']
        fps=visual['quality']['fps']
        rows=[]
        def push(a,b,reason):
            if b-a>=2:rows.append((a,b,reason))
        first=None
        for i,present in enumerate([*bars,False]):
            if present and first is None:first=i
            elif not present and first is not None:
                push(first/fps,min(s['duration'],i/fps),'Sustained cinematic framing')
                first=None
        # A second pass can pick out unletterboxed sequences with multiple quiet shots
        # and audible content. A confirmed gameplay HUD wins over this softer signal.
        letterboxed=bool(rows)
        for i,(a,b) in enumerate(zip(cuts,cuts[1:])):
            if letterboxed or b-a<2:continue
            if any(not quality.negative_label(e['label']) and e['t']<b and a<e.get('end',e['t']+.2) for e in refs):continue
            motion=visual['motion'][int(a):math.ceil(b)]
            sound=power[int(a):math.ceil(b)]
            if 0<i<len(cuts)-2 and max(motion[1:] or motion,default=1)<.09 and sum(x>=.005 for x in sound)>=2:
                push(a,b,'Quiet audible scene between cuts')
        accepted=[]
        for i,(a,b,reason) in enumerate(sorted(rows)):
            progress(55+35*i/max(1,len(rows)),'Checking cinematic candidates')
            if unwanted:=filter.check(a,b):
                activity.emit('Python',f'{a:.2f}–{b:.2f}s · {unwanted}','warning')
                continue
            if any(not quality.negative_label(e['label']) and max(a,e['t'])<min(b,e.get('end',e['t']+.2)) for e in refs):continue
            if accepted and 0<=a-accepted[-1]['end']<=.25 and reason==accepted[-1]['reason']:
                accepted[-1]['end']=b
            else:accepted.append(dict(start=a,end=b,reason=reason,approved=False))
        for row in accepted[:3]:
            t=(row['start']+row['end'])/2
            try:image=media.picture(s,t,cache,True)
            except ValueError:continue
            activity.emit('FFmpeg',f'Representative cinematic frame at {t:.2f}s','frame',image=image)
        for row in accepted:
            activity.emit('Python',f"{row['start']:.2f}–{row['end']:.2f}s · {row['reason']}",'highlight')
        activity.emit('Python','Cinematic regions detected','regions',regions=accepted[:500],duration=s['duration'])
        return dict(regions=accepted[:500],cache_hits=cache.hits)


def combine(studio,s,spans,track,progress,label='All_Cutscenes'):
    """Encode each discontinuous range once, then mux and encode audio continuously."""
    folder=studio.EXPORTS;folder.mkdir(parents=True,exist_ok=True)
    mid=uuid.uuid4().hex
    name=re.sub(r'[^A-Za-z0-9._-]+','_',Path(s['name']).stem).strip('._')[:60] or 'recording'
    final=folder/f'{name}_{label}_{mid[:8]}.mp4'
    total=sum(b-a for a,b in spans)
    elapsed=0
    file_fps=max(1,min(120,s['fps'] or 30))
    with tempfile.TemporaryDirectory(prefix='playthru-combine-',dir=folder) as work:
        work=Path(work)
        entries=[]
        for i,(a,b) in enumerate(spans,1):
            target=work/f'part-{i:04d}.mkv'
            cmd=['-ss',f'{a:.6f}','-i',str(s['path']),'-t',f'{b-a:.6f}','-map',f"0:{s['video_index']}"]
            cmd+=['-an'] if track is None else ['-map',f'0:{track}','-af','apad','-c:a','pcm_s16le','-ar','48000','-ac','2']
            cmd+=['-vf',f'fps={file_fps},scale=trunc(iw/2)*2:trunc(ih/2)*2','-filter_threads','2',
                  '-c:v','libx264','-pix_fmt','yuv420p','-preset','fast','-crf','18','-threads','4']
            message=f'Encoding retained section {i} of {len(spans)}'
            activity.stage('FFmpeg',message)
            base=elapsed
            studio.encode(cmd,target,lambda seconds:progress(min(94,94*(base+max(0,seconds))/total),message))
            entries.extend([f"file '{target.name}'",f'duration {b-a:.6f}'])
            elapsed+=b-a
        listing=work/'cutscenes.txt';listing.write_text('\n'.join(entries)+'\n',encoding='ascii')
        temp=work/'combined.mp4'
        progress(96,'Joining sections in recording order')
        studio.encode(['-f','concat','-safe','1','-i',listing.name,'-c:v','copy',
                       *(['-an'] if track is None else ['-c:a','aac','-b:a','256k']),'-movflags','+faststart'],temp,cwd=work)
        info=studio.probe(temp)
        if abs(info['duration']-total)>max(.25,len(spans)/file_fps) or bool(info['audio'])!=(track is not None):
            raise ValueError('The combined video failed duration or audio verification.')
        temp.replace(final)
    with studio.LOCK:studio.MEDIA[mid]=final
    return dict(media=mid,name=final.name,path=str(final),size=final.stat().st_size,duration=info['duration'])


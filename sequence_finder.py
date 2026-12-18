"""Compact, time-aligned audio and visual fingerprints for repeated clips."""
import hashlib
import json
import threading
from pathlib import Path
import re
import time
import uuid

import references
import cv2
import numpy as np

RATE = 10
WIDTH = 16
HEIGHT = 10


def identifiers(folder):
    return [p.stem for p in sorted((folder / 'sequence-references').glob('*_*.npz'))]


def library(studio):
    return [dict(id=i,name=i.split('_',1)[1]) for i in identifiers(studio.DATA)]


def samples(studio, args, width, cancel, report):
    with studio.child(args, stdout=-1, stderr=-3) as process, process.stdout:
        count = 0
        while True:
            studio.cleaner_export.check(cancel)
            raw = process.stdout.read(width * 40)
            if not raw:
                break
            count += len(raw) // width
            report(count)
            yield raw
        if process.wait():
            raise ValueError('FFmpeg could not decode the sequence. Check the recording and selected tracks.')


def fingerprint(studio, source, start, duration, cancel, progress, audio_only=False):
    base = [studio.tool('ffmpeg'), '-v', 'error', '-threads', '4', '-ss', str(start),
            '-i', str(source['path']), '-t', str(duration)]
    count = max(1, round(duration * RATE))
    audio = np.zeros((count, 32), np.float32)
    if source['audio']:
        track = next((a for a in source['audio'] if a['default']), source['audio'][0])
        args = base + ['-map', '0:'+str(track['index']), '-ac', '1', '-ar', '8000', '-f', 's16le', '-']
        offset = 0
        window = np.hanning(800)
        for raw in samples(studio, args, 1600, cancel, lambda n: progress((1 if audio_only else .25)*n/count)):
            size = min(count-offset, len(raw)//1600)
            if size <= 0:
                continue
            pcm = np.frombuffer(raw, '<i2', size*800).reshape(size,800)
            spectrum = np.abs(np.fft.rfft(pcm*window))[:, 4:388]
            bands = spectrum.reshape(size,32,12).sum(axis=2)
            bands = np.log1p(bands / (bands.mean(axis=1,keepdims=True)+1))
            bands -= bands.mean(axis=1,keepdims=True)
            audio[offset:offset+size] = bands / np.maximum(np.linalg.norm(bands,axis=1,keepdims=True), .001)
            offset += size
    if audio_only:
        return dict(audio=audio,duration=duration)
    args = base + ['-map','0:'+str(source['video_index']),'-vf',
                   f'fps={RATE},scale={WIDTH}:{HEIGHT}:flags=area,format=gray','-f','rawvideo','-']
    visual = np.empty((count, WIDTH*HEIGHT), np.uint8)
    offset = 0
    for raw in samples(studio,args,WIDTH*HEIGHT,cancel,lambda n: progress(.25+.75*n/count)):
        size = min(count-offset,len(raw)//(WIDTH*HEIGHT))
        if size:
            visual[offset:offset+size] = np.frombuffer(raw,np.uint8,size*WIDTH*HEIGHT).reshape(size,-1)
            offset += size
    if offset < count-2 or not offset:
        raise ValueError('Incomplete video decode for '+source['name'])
    return dict(audio=audio[:offset], visual=visual[:offset], duration=duration)


def features(studio, source, start, duration, cancel, progress, reuse, audio_only=False):
    path = Path(source['path'])
    stat = path.stat()
    key = hashlib.sha256(str((path,stat.st_size,stat.st_mtime_ns,start,duration,RATE,1)).encode()).hexdigest()
    root = studio.CACHE / 'sequences'
    root.mkdir(parents=True,exist_ok=True)
    target = root / (key+'.npz')
    if audio_only and not (reuse and target.exists()):
        target=root/(key+'-audio.npz')
    if reuse and target.exists():
        try:
            with np.load(target) as cached:
                return dict(cached)
        except (OSError, ValueError, EOFError):
            pass  # Rebuild incomplete cache entries from the recording.
    result = fingerprint(studio,source,start,duration,cancel,progress,audio_only)
    temp = root / (uuid.uuid4().hex+'.tmp.npz')
    try:
        np.savez(temp,**result)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    for old in sorted(root.glob('*.npz'),key=lambda p:p.stat().st_mtime,reverse=True)[8:]:
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass  # A busy cache file can be evicted on a later scan.
    return result


def save_reference(studio,data):
    """Save compact fingerprints in the existing profile-linked library."""
    method=data['method']
    if method=='audio':
        path=Path(data['path'])
        if not path.is_file():raise ValueError('Choose an audio or video file.')
        probe=studio.run_cmd([studio.tool('ffprobe'),'-v','error','-select_streams','a',
            '-show_streams','-show_format','-of','json',str(path)],capture_output=True)
        if probe.returncode:raise ValueError('Cannot read this reference.')
        info=json.loads(probe.stdout)
        if not info['streams']:raise ValueError('This reference has no audio track.')
        length=float(info['format'].get('duration',0))
        if not 1<=length<=300:raise ValueError('Choose 1 second to 5 minutes of audio.')
        source=dict(path=path,audio=[dict(index=s['index'],default=s.get('disposition',{}).get('default')) for s in info['streams']])
        ref=fingerprint(studio,source,0,length,threading.Event(),lambda _:None,True)
        if np.linalg.norm(ref['audio'],axis=1).mean()<.15:
            raise ValueError('Too little audible material. Choose a clearer sample.')
        default=path.stem
    elif method=='pair':
        length=float(data.get('expected') or 0)
        if length and not 1<=length<=600:raise ValueError('Expected length must be 1 to 600 seconds.')
        def frame(path):
            p=Path(path)
            if p.stat().st_size>12*1024**2:raise ValueError('Choose screenshots under 12 MB.')
            im=cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
            if im is None:raise ValueError('Choose two valid screenshots.')
            small=cv2.resize(im,(WIDTH,HEIGHT),interpolation=cv2.INTER_AREA).flatten()
            if small.std()<4:raise ValueError('Use a distinctive screenshot instead of a blank frame.')
            return small
        ref=dict(pair=np.stack([frame(data['startImage']),frame(data['endImage'])]),duration=length)
        default=Path(data['startImage']).stem
    else:raise ValueError('Choose a matching method.')
    name=re.sub(r'[^\w .-]','_',data.get('name','').strip() or default)[:60]
    prefix='Audio - ' if method=='audio' else 'Start & End - '
    identifier=uuid.uuid4().hex+'_'+prefix+name
    root=studio.DATA/'sequence-references'
    root.mkdir(parents=True,exist_ok=True)
    target=root/(identifier+'.npz')
    temp=root/(uuid.uuid4().hex+'.npz')
    try:
        np.savez(temp,**ref)
        temp.replace(target)
        with references.database(studio.DATA) as db:
            return references.change(db,dict(game=data['profile'],action='linkVideo',id=identifier))
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        temp.unlink(missing_ok=True)


def audio_hits(audio,sound,length,duration):
    if len(audio)<len(sound) or not np.any(audio):return
    # Score the ordered spectral bands, then check separate parts of the song.
    scores=cv2.matchTemplate(audio,sound,cv2.TM_CCORR_NORMED).ravel()
    peaks=cv2.dilate(scores[:,None],np.ones((len(sound),1),np.uint8)).ravel()
    last=-len(sound)
    for i in np.flatnonzero((scores>=.72)&(scores==peaks)):
        if i-last<len(sound)*.85:continue
        local=(audio[i:i+len(sound)]*sound).sum(axis=1)
        parts=[p.mean() for p in np.array_split(local,4)]
        if sum(p>.52 for p in parts)<3:continue
        last=i
        yield float(i)/RATE,min(duration,float(i)/RATE+length),float(scores[i]),'Matching audio sequence'


def paired_hits(video,pair,length):
    def peaks(frame):
        diff=cv2.matchTemplate(video,frame[None,:],cv2.TM_SQDIFF).ravel()
        score=1-np.sqrt(np.maximum(0,diff)/frame.size)/128
        strong=np.flatnonzero(score>=.80)
        if not len(strong):return []
        return [(int(indices[np.argmax(score[indices])]),float(score[indices].max()))
                for indices in np.split(strong,np.flatnonzero(np.diff(strong)>2)+1)]
    starts,ends=map(peaks,pair)
    # Never bridge a second start or reuse an ending for another episode.
    j=0
    for k,(a,first) in enumerate(starts):
        lower=a+max(2,round(.75*length*RATE))
        upper=a+round((length*1.25 if length else 180)*RATE)
        if k+1<len(starts):upper=min(upper,starts[k+1][0])
        while j<len(ends) and ends[j][0]<lower:j+=1
        choices=[]
        while j<len(ends) and ends[j][0]<=upper:
            choices.append(ends[j]);j+=1
        if choices:
            b,last=min(choices,key=lambda p:abs(p[0]-a-length*RATE) if length else p[0])
            yield a/RATE,b/RATE,min(first,last),'Matched start and end screenshots'


def matches(source, ref, name, duration, cancel, studio):
    if 'visual' not in ref:
        if 'pair' in ref:
            hits=paired_hits(source['visual'],ref['pair'],float(ref['duration']))
        else:
            hits=audio_hits(source['audio'],ref['audio'],float(ref['duration']),duration)
        return [dict(t=a,end=b,label=name,score=min(1,score),possible=True,
                     confidence='likely' if score>=.90 else 'possible',reason=reason+' - review before removal')
                for a,b,score,reason in hits]
    video = source['visual']
    template = ref['visual']
    length = len(template)
    if len(video)<length:
        return []
    # Correlate the complete ordered fingerprints. Validate each temporal quarter separately.
    visual = cv2.matchTemplate(video,template,cv2.TM_SQDIFF).ravel()
    visual = 1-np.sqrt(np.maximum(0,visual)/template.size)/128
    sound = ref['audio']
    audible = np.linalg.norm(sound,axis=1).mean()>.5 and sound.std(axis=0).mean()>.035
    score = visual
    if audible:
        audio = cv2.matchTemplate(source['audio'],sound,cv2.TM_CCORR_NORMED).ravel()
        score = np.where(audio>.7,.6*audio+.4*visual,visual)
    peaks = np.flatnonzero((score>=.72)&(score==cv2.dilate(score[:,None],np.ones((length//2,1),np.uint8)).ravel()))
    found = []
    blocked = np.zeros(len(score),dtype=bool)
    separation = int(np.ceil(length*.85))
    motion = float(template.std(axis=0).mean())
    change = np.diff(template.astype(np.float32),axis=0)
    change_norm = np.linalg.norm(change)
    # A nearby weak candidate must never displace an exact sequence.
    for i in peaks[np.argsort(-score[peaks],kind="stable")]:
        studio.cleaner_export.check(cancel)
        if blocked[i]:
            continue
        delta = cv2.absdiff(video[i:i+length],template)
        parts = [1-float(part.mean())/100 for part in np.array_split(delta,4)]
        if min(parts)<.55 or np.mean(parts)<.72:
            continue
        # A similar palette or a shared soundtrack alone cannot authorize bulk removal.
        observed = np.diff(video[i:i+length].astype(np.float32),axis=0)
        similarity = float(np.sum(change*observed)/max(1,change_norm*np.linalg.norm(observed)))
        strong = min(parts)>.82 and visual[i]>.81 and motion>5 and similarity>.45
        if audible and np.any(source['audio'][i:i+length]) and audio[i]<.55:
            strong = False
        start = float(i)/RATE
        found.append(dict(t=start,end=min(duration,start+float(ref['duration'])),label=name,
                          score=float(np.clip(score[i],0,1)),possible=not strong,
                          reason='Full sequence verified' if strong else 'Check visual or audio differences before removal'))
        blocked[max(0,i-separation+1):i+separation] = True
    return sorted(found,key=lambda hit:hit["t"])


def run(studio,source,data,progress,cancel):
    started = time.monotonic()
    root = studio.DATA / 'sequence-references'
    root.mkdir(parents=True,exist_ok=True)
    if data.get('saveSequence'):
        path = data.get('videoPath','').strip().strip('"')
        if path:
            video = Path(path).expanduser().resolve()
            if not video.is_file():
                raise ValueError('Choose an existing video reference.')
            source = dict(studio.probe(video),path=video)
        start,end = (0,source['duration']) if path else (float(data['start']),float(data['end']))
        if not 0<=start<end<=source['duration']+.01 or not 1<=end-start<=300:
            raise ValueError('Choose a sequence between 1 second and 5 minutes.')
        name = re.sub(r'[^\w .-]','_',data.get('name','').strip() or source['name'])[:70]
        ref = fingerprint(studio,source,start,end-start,cancel,lambda f:progress(98*f,'Preparing '+name))
        identifier = uuid.uuid4().hex+'_'+name
        temp = root/(uuid.uuid4().hex+'.npz')
        try:
            np.savez(temp,**ref)
            temp.replace(root/(identifier+'.npz'))
        finally:
            temp.unlink(missing_ok=True)
        if data.get('profile'):
            with references.database(studio.DATA) as db:
                references.change(db,dict(game=data['profile'],action='linkVideo',id=identifier))
        return dict(negative_regions=[],savedSequence=identifier)

    images = False
    if data.get('sequence'):  # Resume a job from the previous interface.
        ids = [data['sequence']]
    else:
        with references.database(studio.DATA) as db:
            key = (data['profile'],)
            ids = [r[0] for r in db.execute("SELECT id FROM video_refs WHERE game=?",key)]
            images = bool(db.execute("SELECT 1 FROM refs WHERE game=? AND kind='negative' LIMIT 1",key).fetchone())
    if not ids and not data.get('episodes','').strip():
        return references.cleaner(studio,source,data,progress,cancel)
    if not images and not ids:
        raise ValueError('Add a reference under Remove Footage first.')
    available = set(identifiers(studio.DATA))
    templates = {}
    for identifier in ids:
        if identifier not in available:
            raise ValueError('Missing video reference. Reattach it in Reference Library.')
        with np.load(root/(identifier+'.npz')) as stored:
            templates[identifier] = dict(stored)
    paths = [source['path']]
    for line in data.get('episodes','').splitlines():
        if line.strip():
            path = Path(line.strip().strip('"')).resolve()
            if not path.is_file() or path.suffix.lower() not in ('.mp4','.mov','.mkv','.webm','.m4v'):
                raise ValueError('Choose an existing episode video: '+str(path))
            if path not in paths:
                paths.append(path)
    results = []
    for index,path in enumerate(paths):
        studio.cleaner_export.check(cancel)
        stat = path.stat()
        revision = (stat.st_size,stat.st_mtime_ns)
        episode = source if index==0 else dict(studio.probe(path),path=path,revision=revision)
        if tuple(episode.get('revision',revision)) != revision:
            raise ValueError('Recording changed. Reopen '+path.name)
        def report(f,message='Matching videos'):
            progress(min(99,99*(index+f)/len(paths)),f'{index+1}/{len(paths)} · {path.name} · {message}')
        report(0,'Preparing references')
        share = (.65 if templates else 1) if images else 0
        result = references.cleaner(studio,episode,data,lambda p,m:report(share*p/100,m),cancel) if images else {}
        hits = result.get('negative_regions',[]) + result.get('possible_regions',[])
        if templates:
            sample = features(studio,episode,0,episode['duration'],cancel,
                              lambda f:report(share+(1-share)*.9*f),data.get('reuse',True),
                              audio_only=all('audio' in r and 'visual' not in r for r in templates.values()))
            for n,(identifier,ref) in enumerate(templates.items()):
                studio.cleaner_export.check(cancel)
                name = identifier.split('_',1)[1]
                report(1-(1-share)*.1*(1-n/len(templates)),'Checking '+name)
                for hit in matches(sample,ref,name,episode['duration'],cancel,studio):
                    hits.append(dict(hit,reference=identifier,video=True))
            del sample
        after = path.stat()
        if revision != (after.st_size,after.st_mtime_ns):
            raise ValueError('Recording changed while scanning '+path.name)
        results.append(dict(path=str(path),regions=sorted(hits,key=lambda h:h['t']),
                            diagnostics=result.get('diagnostics',[]),revision=list(revision)))
    output = dict(negative_regions=results[0]['regions'],diagnostics=results[0]['diagnostics'],
                  elapsed=time.monotonic()-started)
    if len(paths)>1 or data.get('sequence'):
        output['episodes'] = results
    return output

"""Compact, time-aligned audio and visual fingerprints for repeated clips."""
import hashlib
from pathlib import Path
import re
import time
import uuid

import cv2
import numpy as np

RATE = 10
WIDTH = 16
HEIGHT = 10


def library(studio):
    root = studio.DATA / 'sequence-references'
    return [dict(id=p.stem, name=p.stem.split('_', 1)[1]) for p in sorted(root.glob('*_*.npz'))]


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


def fingerprint(studio, source, start, duration, cancel, progress):
    base = [studio.tool('ffmpeg'), '-v', 'error', '-threads', '4', '-ss', str(start),
            '-i', str(source['path']), '-t', str(duration)]
    count = max(1, round(duration * RATE))
    audio = np.zeros((count, 32), np.float32)
    if source['audio']:
        track = next((a for a in source['audio'] if a['default']), source['audio'][0])
        args = base + ['-map', '0:'+str(track['index']), '-ac', '1', '-ar', '8000', '-f', 's16le', '-']
        offset = 0
        window = np.hanning(800)
        for raw in samples(studio, args, 1600, cancel, lambda n: progress(.25*n/count)):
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


def features(studio, source, start, duration, cancel, progress, reuse):
    path = Path(source['path'])
    stat = path.stat()
    key = hashlib.sha256(str((path,stat.st_size,stat.st_mtime_ns,start,duration,RATE,1)).encode()).hexdigest()
    root = studio.CACHE / 'sequences'
    root.mkdir(parents=True,exist_ok=True)
    target = root / (key+'.npz')
    if reuse and target.exists():
        with np.load(target) as cached:
            return dict(cached)
    result = fingerprint(studio,source,start,duration,cancel,progress)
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


def matches(source, ref, name, duration, cancel, studio):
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
    last = -length
    motion = float(template.std(axis=0).mean())
    change = np.diff(template.astype(np.float32),axis=0)
    change_norm = np.linalg.norm(change)
    for i in peaks:
        studio.cleaner_export.check(cancel)
        if i-last<length*.85:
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
        last = i
    return found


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
        return dict(negative_regions=[],savedSequence=identifier)
    item = next((r for r in library(studio) if r['id']==data['sequence']),None)
    if not item:
        raise ValueError('Select a saved sequence.')
    with np.load(root/(item['id']+'.npz')) as stored:
        ref = dict(stored)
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
        episode = source if index==0 else dict(studio.probe(path),path=path)
        def report(f):
            progress(min(99,99*(index+f)/len(paths)),f'Sequence {index+1}/{len(paths)} · {path.name}')
        report(0)
        sample = features(studio,episode,0,episode['duration'],cancel,report,data.get('reuse',True))
        hits = matches(sample,ref,item['name'],episode['duration'],cancel,studio)
        results.append(dict(path=str(path),regions=hits,revision=[path.stat().st_size,path.stat().st_mtime_ns]))
    return dict(negative_regions=results[0]['regions'],episodes=results,elapsed=time.monotonic()-started)

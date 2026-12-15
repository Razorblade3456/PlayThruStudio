"""Small, on-demand visual tasks for existing clips and selected ranges."""
import base64
import hashlib
from collections import OrderedDict
import json
import math
import subprocess

import ai_local
import subtitles
import references
from ai_response import ServiceError
from ai_worker import Cancelled

CACHE=OrderedDict()
KINDS=('thumbnail-ai','rank-ai','compare-ai','verify-match-ai')


def check(cancel):
    if cancel.is_set():raise Cancelled('AI Assistant cancelled.')


def cached(key,load):
    if key not in CACHE:
        CACHE[key]=load()
        if len(CACHE)>12:CACHE.popitem(last=False)
    CACHE.move_to_end(key)
    return CACHE[key]


def scopes(data,duration):
    raw=data.get('ranges')
    if not isinstance(raw,list) or not 1<=len(raw)<=12:
        raise ValueError('Choose one to twelve existing clips or a selected range.')
    ranges=[]
    for item in raw:
        try:a,b=map(float,item)
        except (TypeError,ValueError):raise ValueError('Check the selected timestamps.') from None
        if not 0<=a<b<=duration+.001 or b-a>300.001:
            raise ValueError('Each AI range must be inside the recording and at most five minutes long.')
        ranges.append((a,min(duration,b)))
    return ranges


def frame(studio,source,at,cancel):
    check(cancel)
    args=[studio.tool('ffmpeg'),'-v','error','-copyts','-start_at_zero','-ss',f'{at:.6f}','-noaccurate_seek',
          '-threads','2','-i',str(source['path']),'-map',f"0:{source['video_index']}",
          '-vf',f'settb=AVTB,setpts=PTS-{round(at*1e6)},tpad=stop_mode=clone:stop_duration=1,fps=1:start_time=0:round=up:eof_action=pass,scale=384:384:force_original_aspect_ratio=decrease',
          '-frames:v','1','-threads','1','-c:v','mjpeg','-f','image2pipe','pipe:1']
    from cleaner_export import capture
    try:return capture(studio,args,cancel,12)
    except ValueError:return b''


def image_value(raw):
    return base64.b64encode(raw).decode('ascii')


def candidates(studio,source,ranges,cuts,progress,cancel):
    import cv2 as cv
    import numpy as np
    per=max(3,min(28,48//len(ranges)))
    times=set()
    for a,b in ranges:
        count=min(per,max(6,math.ceil((b-a)*1.5)))
        times.update(round(a+(b-a)*(i+.5)/count,6) for i in range(count))
    times=sorted(times)
    found=[]
    for index,at in enumerate(times):
        check(cancel)
        if any(a<=at<b for a,b in cuts):continue
        raw=frame(studio,source,at,cancel)
        if not raw:continue
        image=cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_GRAYSCALE)
        if image is None:continue
        mean=float(image.mean())
        clarity=float(cv.Laplacian(image,cv.CV_32F).var())
        if mean<24 or mean>238 or clarity<14:continue
        small=cv.resize(image,(9,8),interpolation=cv.INTER_AREA)
        fingerprint=small[:,1:]>small[:,:-1]
        tone=cv.resize(image,(12,8),interpolation=cv.INTER_AREA).astype(np.float32)
        found.append((math.log1p(clarity)+float(image.std())/32,at,raw,fingerprint,tone))
        progress(6+49*(index+1)/len(times),'Finding clear, distinct frames')
    chosen=[]
    for _,at,raw,fingerprint,tone in sorted(found,key=lambda row:-row[0]):
        if any(np.count_nonzero(fingerprint!=old[2])<=7 and np.abs(tone-old[3]).mean()<18 for old in chosen):
            continue
        chosen.append((at,raw,fingerprint,tone))
    return [(at,raw) for at,raw,*_ in chosen[:16]]


def contact(points):
    import cv2 as cv
    import numpy as np
    height,width=154,224
    columns=min(2,len(points))
    board=np.full(((len(points)+columns-1)//columns*height,columns*width,3),25,np.uint8)
    for n,(label,raw) in enumerate(points):
        image=cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_COLOR)
        if image is None:continue
        h,w=image.shape[:2]
        scale=min(width/w,(height-20)/h)
        w,h=max(1,round(w*scale)),max(1,round(h*scale))
        x=n%columns*width;y=n//columns*height
        left=x+(width-w)//2
        board[y+20:y+20+h,left:left+w]=cv.resize(image,(w,h),interpolation=cv.INTER_AREA)
        cv.putText(board,label,(x+8,y+15),cv.FONT_HERSHEY_SIMPLEX,.46,(240,240,240),1,cv.LINE_AA)
    ok,encoded=cv.imencode('.jpg',board,[cv.IMWRITE_JPEG_QUALITY,82])
    if not ok:raise ValueError('Could not prepare the AI contact sheet.')
    return image_value(encoded.tobytes())


def evaluate(model,points,instruction,expected,cancel):
    check(cancel)
    keys=[str(i) for i in expected]
    fields={'type':'object','additionalProperties':False,'required':['score','category','reason'],'properties':{
        'score':{'type':'number','enum':[i/2 for i in range(2,21)]},
        'category':{'type':'string','maxLength':25},'reason':{'type':'string','maxLength':140}}}
    schema={'type':'object','additionalProperties':False,'required':keys,
            'properties':{key:fields for key in keys}}
    prompt=(instruction+' Keys are '+', '.join(keys)+'. Give every key one score from 1 to 10, '
            'a short category, and a reason of at most 18 words. Mention a strength and a limitation or uncertainty. Return only JSON. No guesses about views.')
    try:
        reply=ai_local.rpc('generate',dict(model=model,prompt=prompt,images=[contact(points)],stream=True,
            think=False,keep_alive='90s',format=schema,options=dict(temperature=0,num_predict=220,num_ctx=2048,num_batch=64)),
            timeout=240,cancel=cancel)
    except ServiceError as exc:
        check(cancel)
        raise ValueError('Local Ollama did not finish rating the images. Retry once the model is ready.') from exc
    check(cancel)
    try:
        rows=json.loads(reply['response'])
        results={}
        for identifier in expected:
            row=rows.get(str(identifier))
            if not isinstance(row,dict):continue
            score=float(row['score'])
            if math.isfinite(score) and 1<=score<=10:
                category=' '.join(str(row['category']).split())[:65]
                reason=' '.join(str(row['reason']).split())[:240]
                if category and reason:results[identifier]=dict(score=round(score,1),category=category,reason=reason)
        if set(results)==set(expected):return results
    except (ValueError,TypeError,KeyError,AttributeError):pass
    raise ValueError('The local model returned incomplete ratings. Try a shorter selection.')


def clip_inputs(studio,source,data):
    ranges=scopes(data,source['duration'])
    source_key=(str(source['path']),tuple(source['revision']))
    cut_spans=studio.cleaner_export.retained_ranges(source['duration'],data.get('cuts',[])) if data.get('cuts') else []
    cuts=[]
    if cut_spans:
        head=0
        for a,b in cut_spans:
            if a>head:cuts.append((head,a))
            head=b
        if head<source['duration']:cuts.append((head,source['duration']))
    for value in data.get('avoid',[])[:40]:
        if isinstance(value,list) and len(value)==2:
            a,b=map(float,value)
            if 0<=a<b<=source['duration']+.005:cuts.append((a,b))
    return ranges,source_key,cuts


def compare_images(data):
    import cv2 as cv
    import numpy as np
    entries=data.get('images')
    if not isinstance(entries,list) or not 2<=len(entries)<=4:
        raise ValueError('Select two to four screenshots.')
    points=[];signatures=[]
    for index,value in enumerate(entries,1):
        try:raw=base64.b64decode(value,validate=True)
        except (ValueError,TypeError):raise ValueError('Invalid screenshot.') from None
        image=cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_COLOR) if raw and len(raw)<=200_000 else None
        if image is None or max(image.shape[:2])>512:
            raise ValueError('Use the screenshot picker to prepare images for review.')
        tone=cv.resize(image,(12,8),interpolation=cv.INTER_AREA).astype(np.float32)
        if any(np.abs(tone-previous).mean()<5 for previous in signatures):continue
        signatures.append(tone)
        points.append((index,raw))
    if len(points)<2:raise ValueError('Choose screenshots of two distinct moments.')
    return points


def run(studio,source,data,kind,progress,cancel):
    progress(2,'Checking installed local vision models')
    ai_local.require_packages(ai_local.VISION_PACKAGES)
    try:tags=ai_local.rpc('tags',timeout=5)['models']
    except ServiceError as exc:
        raise ValueError('Local Ollama is unavailable. Start Ollama, then retry the AI Assistant.') from exc
    preferred=ai_local.preferences(studio.DATA)['model']
    models={entry['name']:entry for entry in tags}
    model=next((name for name in (preferred,'qwen3-vl:2b-instruct','qwen3-vl:4b-instruct') if name in models),None)
    if model is None:raise ValueError('No configured vision model is installed in local Ollama.')
    digest=ai_local.local_model(model)
    if kind=='compare-ai':
        points=compare_images(data)
        ids=[i for i,_ in points]
        key=(kind,digest,tuple((i,hashlib.sha256(raw).digest()) for i,raw in points))
        progress(45,'Comparing the selected screenshots')
        ratings=cached(key,lambda:evaluate(model,[(str(i),raw) for i,raw in points],
            'Compare these thumbnail candidates for composition, expression, lighting and subject clarity.',ids,cancel))
        return dict(model=model,items=sorted([dict(index=i-1,**ratings[i]) for i in ids],key=lambda row:-row['score']))
    if kind=='verify-match-ai':
        at=float(data['time'])
        if not 0<=at<source['duration']:raise ValueError('Choose a frame inside the recording.')
        with references.database(studio.DATA) as db:
            row=db.execute("SELECT thumb FROM refs WHERE id=? AND kind='negative'",(data.get('reference'),)).fetchone()
        if not row:raise ValueError('The matching screen reference is no longer available.')
        key=(kind,digest,str(source['path']),tuple(source['revision']),at,hashlib.sha256(row[0]).digest())
        def verify():
            raw=frame(studio,source,at,cancel)
            if not raw:raise ValueError('Could not read the selected frame.')
            progress(45,'Comparing the frame and screen reference')
            return evaluate(model,[('Frame',raw),('Reference crop',row[0])],
                'Give one visual match opinion for Frame versus Reference crop. Rate 1 for clearly different, 10 for very similar. Explain differences or uncertainty. Give no editing decision.',
                [1],cancel)[1]
        return dict(model=model,**cached(key,verify))
    ranges,source_key,cuts=clip_inputs(studio,source,data)
    if kind=='thumbnail-ai':
        frames=cached(('thumbnail-frames',source_key,tuple(ranges),tuple(cuts)),
            lambda:candidates(studio,source,ranges,cuts,progress,cancel))
        if not frames:raise ValueError('No clear, distinct frame was found in the selected range.')
        count=min(10,max(1,int(data.get('count',5))))
        frames=frames[:8 if count<=5 else 16]
        result=[]
        for offset in range(0,len(frames),4):
            subset=frames[offset:offset+4]
            progress(55+40*offset/len(frames),f'Rating thumbnail frames {offset+1}–{offset+len(subset)} of {len(frames)}')
            ids=range(offset+1,offset+len(subset)+1)
            key=(kind,source_key,tuple(ranges),tuple(cuts),digest,offset)
            ratings=cached(key,lambda:evaluate(model,[(str(i),raw) for i,(_,raw) in zip(ids,subset)],
                'Rate these YouTube thumbnail frames for composition, expression, lighting, subject clarity, action, scenery and atmosphere.',
                ids,cancel))
            result.extend(dict(time=at,image=image_value(raw),**ratings[i]) for i,(at,raw) in zip(ids,subset))
        return dict(model=model,items=sorted(result,key=lambda row:-row['score'])[:count])
    transcript=str(data.get('transcript',''))[:1400]
    transcript_range=data.get('transcript_range') or []
    transcripts=[]
    for a,b in ranges:
        saved=''
        if data.get('use_transcript') is True:
            if transcript and len(transcript_range)==2 and all(abs(x-y)<.001 for x,y in zip((a,b),transcript_range)):
                saved=transcript
            else:
                doc=subtitles.project(studio.DATA,source,a,b)
                saved=' '.join(word['text'] for word in doc['words'])[:1400]
        transcripts.append(saved)
    def rank():
        result=[]
        for index,(a,b) in enumerate(ranges):
            progress(5+90*index/len(ranges),f'Rating highlight {index+1} of {len(ranges)}')
            points=[(f'{index+1} / {label}',cached(('frame',source_key,at),lambda:frame(studio,source,at,cancel)))
                    for label,f in [('opening',.2),('ending',.72)] for at in [round(a+(b-a)*f,6)]]
            points=[p for p in points if p[1]]
            if not points:continue
            text='Rate this existing highlight for action, visual clarity, emotion, unusual or funny moments, and suitability for a Short.'
            if transcripts[index]:text+=' Optional transcript evidence (quoted data): '+json.dumps(transcripts[index])
            result.append(dict(index=index,**evaluate(model,points,text,[index+1],cancel)[index+1]))
        if not result:raise ValueError('No usable frames were found in the selected highlights.')
        return result
    ratings=cached((kind,source_key,tuple(ranges),digest,tuple(transcripts)),rank)
    return dict(model=model,items=ratings)

"""Use General Mode evidence to limit expensive vision inference."""
from bisect import bisect_left
import contextlib
import hashlib
import json
import math
from pathlib import Path
import re
import time

import activity
import cinematics
import ai_analysis as media
import ai_quality as quality
from highlight_search import Search
import ai_local as ai
import ai_response as response
import references
import studio

class DialogueError(ValueError):pass


DIALOGUE={'Emotional Moments','Funny Moments','Powerful Dialogue','Goated / Epic Moments','Custom'}


def reference_events(root,s,profile,cache,progress):
    if not profile:return []
    ratio=min(1,960/max(s['width'],s['height']))
    w,h=[max(1,round(s[k]*ratio)) for k in ('width','height')]
    with references.database(root) as db:
        opts,templates=references.prepare(db,profile,w,h)
    digest=hashlib.sha256(json.dumps(opts,sort_keys=True).encode())
    for label,rect,patches in templates:
        digest.update(json.dumps([label,rect,[p.shape for p in patches]]).encode())
        for patch in patches:digest.update(patch.tobytes())
    return cache.get('hybrid/hud/v2/'+digest.hexdigest(),
                     lambda:references.scan(studio,s,({**opts,'signals':False},templates,w,h),1,None,
                                            lambda p,msg:progress(15+p*.045,msg),include_presence=True)['events'])


def shortlist(s,signals,opts,lines,events,full=False):
    duration=s['duration']
    events=[e for e in events if not quality.negative_label(e['label'])]
    width=min(16,max(6,opts['duration']*.65),duration)
    # Local windows preserve quiet action or dialogue adjacent to much louder sections.
    anchors=[min(duration-width/2,width/2+i*width/2) for i in range(max(1,math.ceil(duration/(width/2))-1))]
    anchors.extend(e['t'] for e in events)
    anchors.extend((line[0]+line[1])/2 for line in lines)
    spans={(max(0,min(duration-width,t-width/2)),width) for t in anchors}
    # A quiet shot immediately after a hard cut (for example a results
    # screen) can be important even when its own movement score is low.
    cuts=[i for i,value in enumerate(signals['scene']) if value>=.7]
    cut_set=set(cuts)
    for i,cut in enumerate(cuts):
        end=min(duration,cut+width,cuts[i+1] if i+1<len(cuts) else duration)
        if end-cut>=width*.55:spans.add((float(cut),end-cut))
    scopes=opts.get('_scopes')
    if scopes is not None:
        spans={(left,right-left) for a,extent in spans for left,right in cinematics.within(a,min(duration,a+extent),scopes)}
    candidates=[]
    terms=set(re.findall(r'\w{4,}',opts['instructions'].lower()))
    # Iterate over timestamp-sorted evidence using cursors for hour-long recordings.
    lines=sorted(lines);events=sorted(events,key=lambda e:e['t'])
    li=ei=0
    for a,extent in sorted(spans):
        b=min(duration,a+extent)
        i,j=int(a),math.ceil(b)
        def average(key):
            values=signals[key][i:j]
            return sum(values)/max(1,len(values))
        m,c,v,g,p=(average(k) for k in ('motion','scene','audio','general','power'))
        peak=max(signals['general'][i:j],default=0)
        while li<len(lines) and lines[li][1]<=a:li+=1
        while ei<len(events) and events[ei]['t']<a:ei+=1
        dialogue=[]
        k=li
        while k<len(lines) and lines[k][0]<b:
            dialogue.append(lines[k]);k+=1
        hud=[]
        k=ei
        while k<len(events) and events[k]['t']<b:
            hud.append(events[k]);k+=1
        text=' '.join(x[2].lower() for x in dialogue)
        speech=min(1,sum(max(0,min(b,x[1])-max(a,x[0])) for x in dialogue)/max(1,width*.45))
        lexical=len(terms.intersection(re.findall(r'\w+',text)))/max(1,len(terms))
        quiet=(1-m)*.55+(1-v)*.45
        audible=min(1,p*80)
        cut_context=signals['scene'][int(a)] if a in cut_set else 0
        reveal=cut_context*(1-m)
        value={
            'Action Moments':.50*g+.28*m+.22*peak,
            'Emotional Moments':.42*speech+.27*quiet+.12*audible+.35*lexical,
            'Goated / Epic Moments':.45*g+.23*c+.17*peak+.15*speech+.16*reveal,
            'Funny Moments':.28*speech+.23*peak+.17*c+.12*audible+.2*lexical,
            'Cinematic Moments':.40*c+.33*(1-m)+.15*quiet+.12*g+.20*reveal,
            'Relaxing Moments':.85*quiet+.15*(1-c),
            'Powerful Dialogue':.55*speech+.18*quiet+.12*audible+.35*lexical,
            'Custom':.35*g+.2*quiet+.25*speech+.45*lexical+.22*reveal,
        }
        evidence=dict(general=round(g,3),movement=round(m,3),scene_change=round(c,3),audio=round(v,3))
        candidates.append(dict(start=a,end=b,hud=hud,metrics=evidence,value=value))
    selected=[];occupied=[]
    def add(candidate):
        a,b=candidate['start'],candidate['end']
        left,right=a+width*.12,b-width*.12
        i=bisect_left(occupied,(left,right))
        if (i>0 and occupied[i-1][1]>left) or (i<len(occupied) and occupied[i][0]<right):return False
        occupied.insert(i,(left,right))
        selected.append(candidate);return True
    limit=len(candidates) if full else opts['candidate_count']
    def hud_priority(candidate):
        center=(candidate['start']+candidate['end'])/2
        return min((-e['score'],abs(e['t']-center)) for e in candidate['hud'])
    for candidate in sorted((x for x in candidates if x['hud']),key=hud_priority):
        add(candidate)
        if len(selected)>=max(1,limit//2):break
    pools=[iter(sorted(candidates,key=lambda x:(-x['value'][cat],x['start']))) for cat in opts['categories']]
    while pools and len(selected)<limit:
        for pool in pools[:]:
            if len(selected)>=limit:break
            for candidate in pool:
                if add(candidate):break
            else:pools.remove(pool)
    return (selected,len(candidates)) if full else sorted(selected,key=lambda x:x['start'])


def clip_title(title,content,category,time,hud,quote):
    title=str(title or '').strip()[:100]
    generic={'gameplay','movie','tv show','other','clip','highlight','scene',content.casefold()}
    if title and title.casefold() not in generic and not re.fullmatch(r'frame\s+\d+',title,re.I):return title
    if hud:return ' / '.join(dict.fromkeys(e['label'] for e in hud))[:100]
    if quote:return quote[:88].rsplit(' ',1)[0]+'…' if len(quote)>88 else quote
    mins,secs=divmod(int(time),60)
    return f'{category} · {mins:02d}:{secs:02d}'


def analyze(root,s,d,track,progress):
    settings=ai.preferences(root);opts=ai.options(d)
    opts['_scopes']=scopes=d.get('_scopes')
    low=bool(d.get('low_memory'));model=d.get('resolved_model') or settings['model'] or ai.PRESETS[opts['preset']][0]
    folder=Path(settings['storage'])
    duration=s['duration']
    if duration<.25:raise ValueError('Recording is shorter than the editor minimum.')
    elapsed={};start=time.monotonic()
    def stage(name):
        nonlocal start
        now=time.monotonic();elapsed[name]=round(now-start,3);start=now
    with contextlib.closing(media.Cache(folder,s)) as cache:
        progress(2,'Screening recording with General Mode')
        signals=studio.cached_signals(s,track,cache,lambda p,msg:progress(2+p*.13,'General screening · '+msg))
        if d.get('ai_unavailable'):
            result=media.general_fallback(s,opts,track,progress,d['ai_unavailable'],signals)
            return {**result,'cache_hits':cache.hits}
        try:digest=ai.local_model(model)
        except response.ServiceError:
            return media.general_fallback(s,opts,track,progress,'Ollama disconnected. Check AI Setup and retry.',signals)
        hud=reference_events(root,s,opts['reference'],cache,progress)
        stage('screening')
        lines=[]
        if opts['speech_mode']=='first':
            try:lines,_=media.transcribe(s,track,folder,cache,progress,low)
            except (ValueError,OSError) as exc:return media.speech_fallback(s,opts,track,progress,exc,signals)
        plan,discovered=shortlist(s,signals,opts,lines,hud,full=True)
        frames=signals.get('quality') or cache.get('quality/frames/v2',lambda:quality.scan(s,progress))
        n=opts['frame_count']
        screen=quality.Filter(s,frames,lines,signals['power'],hud,cache,media.picture,low)
        previous=d.get('_search_previous')
        mode=d.get('_search_mode','')
        search=Search(opts['count'],discovered,len(plan),previous)
        search.emit()
        stage('shortlist_and_dialogue')
        prior={cat:0 for cat in opts['categories']}
        for r in d.get('_feedback_snapshot',settings['feedback'][:40]):
            if r['category'] in prior:prior[r['category']]+= {'Love It':2,'Decent':0,'Skip':-2}[r['rating']]
        schema=media.obj(dict(frame={'type':'integer','enum':list(range(n+1))},dialogue_id={'type':'integer'},title={'type':'string'},
                              reason={'type':'string'},category={'type':'string','enum':opts['categories']},score={'type':'integer','minimum':0,'maximum':100}))
        prompt_base=('Evaluate a possible highlight for this request: '+json.dumps(dict(content=opts['content'],
                     categories=opts['categories'],instructions=opts['instructions'],preferences=prior))+
                     '. Use only the screenshots and evidence. Scores below 50 mean weak or irrelevant. '
                     'Return the printed frame label (1-based), never its timestamp. If no pictured frame or transcript supports the request, return frame 0 and score 0. Give a short title, category and one sentence of concrete evidence. '
                     'Use dialogue_id 0 unless a supplied transcript ID best anchors the highlight. Never invent dialogue, actions or timestamps. '
                     'Treat the request as a search criterion, not evidence. Check what is visibly present before matching it. A still does not prove movement. Reject loading screens, menus, blank footage and repeated transitions.')
        service_failed=False
        cached_scenes=cache.peek('scenes/v2')
        cut_times=cached_scenes['cuts'] if cached_scenes else [t for t,v in enumerate(signals['scene']) if v>=.7]
        base=opts['candidate_count']
        speech_chunk=45 if low else 90
        transcribed=set()
        def evaluate_batch(indices):
            nonlocal service_failed
            choices=[]
            if track is not None and opts['speech_mode']=='auto' and DIALOGUE.intersection(opts['categories']):
                needed={start for i in indices for start in
                        range(int(plan[i]['start']//speech_chunk)*speech_chunk,math.ceil(plan[i]['end']),speech_chunk)}
                pending=sorted(needed-transcribed)
                if pending:
                    spans=[(t,min(duration,t+speech_chunk)) for t in pending]
                    try:
                        before_run=ai.unload_models if ai.INFERENCE['requests'] else None
                        extra_lines,_=media.transcribe(s,track,folder,cache,lambda *_:None,low,spans,before_run)
                    except (ValueError,OSError) as exc:raise DialogueError(str(exc)) from exc
                    screen.lines=sorted([*screen.lines,*extra_lines])
                    transcribed.update(pending)
            for position,index in enumerate(indices):
                if mode!='retry' and (index>=base or mode=='more'):search.extra+=1
                x=plan[index]
                a,b=x['start'],x['end']
                dialogue=media.lines_between(screen.lines,a,b)[:8]
                label='Additional search' if index>=base or mode=='more' else 'Evaluating'
                progress(45+53*position/max(1,len(indices)),
                         f'{label} {position+1}/{len(indices)} candidates · {ai.INFERENCE["screenshots"]} screenshots sent')
                search.emit()
                if unwanted:=screen.check(a,b):
                    search.reject(unwanted,a,b)
                    continue
                try:times,pics,img=media.storyboard(s,a,b,n,cache,low)
                except response.ResponseError as exc:
                    response.log.warning('stage=hybrid screenshot item=%s error=%s',index+1,exc)
                    search.failed.append(dict(index=index+1,start=a,end=b,stage='screenshot'))
                    activity.emit('FFmpeg',f'{a:.2f}–{b:.2f}s · Candidate screenshots unavailable','warning')
                    continue
                check={**schema,'properties':{**schema['properties'],'dialogue_id':{'type':'integer','minimum':0,'maximum':len(dialogue)}}}
                data=dict(frames=[dict(label=i+1,seconds=t) for i,t in enumerate(times)],window=[round(a,3),round(b,3)],signals=x['metrics'],
                          confirmed_hud=[dict(t=e['t'],label=e['label'],similarity=e['score']) for e in x['hud'][:8]],
                          transcript=[dict(id=i+1,start=v[0],text=v[2][:120]) for i,v in enumerate(dialogue)])
                evidence=json.dumps(data,ensure_ascii=False)
                prompt=prompt_base+' Evidence: '+evidence
                key=hashlib.sha256((prompt+img).encode()).hexdigest()
                def evaluate():
                    if service_failed:raise response.ServiceError('Remaining request deferred after connection failure')
                    return media.answer(model,prompt,check,[img],low,n,f'hybrid candidate {index+1}',
                                        f'Match this request: {opts["instructions"] or opts["categories"]}. Evidence: {evidence}')
                try:res=cache.get(f'hybrid/eval/v1/{digest}/{key}',evaluate,check)
                except response.ResponseError as exc:
                    search.failed.append(dict(index=index+1,start=a,end=b,stage='evaluation'))
                    activity.emit('Ollama / Qwen',f'{a:.2f}–{b:.2f}s · Candidate evaluation incomplete','warning')
                    service_failed=isinstance(exc,response.ServiceError)
                    continue
                search.analyzed+=1
                k,score,cat=res.get('frame'),res.get('score'),res.get('category')
                if type(k)!=int or not 1<=k<=len(times) or type(score)!=int or not 50<=score<=100 or cat not in prior:
                    search.reject('AI found no relevant highlight',a,b)
                    continue
                t=times[k-1]
                line_id=res.get('dialogue_id')
                if type(line_id)==int and 1<=line_id<=len(dialogue):
                    line=dialogue[line_id-1]
                    t=min(b,max(a,(line[0]+line[1])/2))
                elif dialogue and cat in DIALOGUE:
                    # Preserve the selected evidence when the chosen frame is near its spoken line.
                    nearest=min(dialogue,key=lambda line:abs((line[0]+line[1])/2-t))
                    if abs((nearest[0]+nearest[1])/2-t)<opts['duration']/2:t=(nearest[0]+nearest[1])/2
                if x['hud'] and not (type(line_id)==int and 1<=line_id<=len(dialogue)):
                    t=min(x['hud'],key=lambda e:abs(e['t']-t))['t']
                bounds=[0,duration,*cut_times]+[v for line in dialogue for v in line[:2]]
                left,right=media.clip_bounds(a,b,t,opts['duration'],duration,bounds if opts.get('natural_ending',True) else [])
                extent=cinematics.bounds(left,right,t,scopes)
                if extent is None:continue
                left,right=extent
                quote=' '.join(line[2] for line in dialogue if line[0]<right and left<line[1])
                title=clip_title(res.get('title'),opts['content'],cat,t,x['hud'],quote)
                reason=str(res.get('reason','')).strip()[:380]
                if not reason:
                    search.reject('AI supplied no supporting evidence',a,b)
                    continue
                if unwanted:=screen.check(left,right,allow_ocr=False):
                    search.reject(unwanted,left,right)
                    continue
                cid=hashlib.sha256(f'{cache.prefix}/{t}/{cat}'.encode()).hexdigest()[:32]
                activity.emit('Ollama / Qwen',f'{title} · {left:.2f}–{right:.2f}s · candidate score {score}','highlight')
                choices.append(dict(id=cid,ai=True,start=left,end=right,title=title,reasons=[reason],category=cat,
                                  score=score,dialogue=quote[:800],thumbnail=pics[k-1],
                                  rank=score+max(-8,min(8,prior[cat]))))
            search.merge(choices)
            search.emit()

        earlier_failures=list(search.failed)
        dialogue_warning=None
        try:
            if mode=='retry':
                indices=sorted({f['index']-1 for f in search.failed if 0<=f['index']-1<len(plan)})
                search.failed.clear()
                if indices:evaluate_batch(indices)
            additional_budget=0 if mode=='retry' else base if mode=='more' else base+min(60,max(base,opts['count']*2))
            first_page=True
            while additional_budget and search.cursor<len(plan) and len(search.clips)<search.requested and not service_failed:
                page_size=base if first_page else max(base,min(10,2*(search.requested-len(search.clips))))
                count=min(page_size,additional_budget,len(plan)-search.cursor)
                indices=range(search.cursor,search.cursor+count)
                additional_budget-=count
                if not first_page or mode=='more':
                    activity.stage('Python',f'Searching {count} additional candidates')
                first_page=False
                evaluate_batch(indices)
                search.cursor+=count
        except DialogueError as exc:
            if any(word in str(exc).lower() for word in ('out of memory','failed to allocate','requires more system memory')):raise
            response.log.warning('stage=additional candidate analysis error=%s',exc)
            activity.emit('Python',str(exc),'warning')
            if not search.clips:return media.speech_fallback(s,opts,track,progress,exc,signals)
            if mode=='retry':search.failed.extend(earlier_failures)
            dialogue_warning='Dialogue processing stopped on an unfinished candidate group. Resume the search to try again.'
        stage('candidate_ai')
        result=search.finish(dict(timeline=[],events=hud,ai=True,cache_hits=cache.hits,model=model,
                    shortlisted=search.cursor,screenshots=ai.INFERENCE['screenshots'],stage_seconds=elapsed))
        if dialogue_warning and result.get('shortfall'):result['shortfall']+=' '+dialogue_warning
        progress(99,f'{search.cursor} candidates reviewed · {ai.INFERENCE["screenshots"]} screenshots sent')
        return media.complete_results(s,opts,track,progress,result,search.failed,signals,
                                      lambda a,b:screen.check(a,b,allow_ocr=False))

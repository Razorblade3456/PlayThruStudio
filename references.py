"""Local game profiles, screenshots and streaming HUD recognition."""
import base64
import collections
import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path

DEFAULTS = dict(threshold=.86, before=20, after=10, signals=False)
FULL = [0, 0, 1, 1]


def vision():
    try:
        os.environ.setdefault('OPENCV_IO_MAX_IMAGE_PIXELS','20000000')
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ValueError("Run SETUP_WINDOWS.bat to install OpenCV for reference detection.") from exc
    return cv2, np


@contextlib.contextmanager
def database(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(folder / 'library.sqlite3', timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS games(id TEXT PRIMARY KEY,name TEXT UNIQUE COLLATE NOCASE,settings TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS refs(id TEXT PRIMARY KEY,game TEXT REFERENCES games ON DELETE CASCADE,label TEXT,crop TEXT,region TEXT,image BLOB,thumb BLOB)")
        db.execute("CREATE TABLE IF NOT EXISTS video_refs(game TEXT REFERENCES games ON DELETE CASCADE, id TEXT, PRIMARY KEY(game,id))")
        columns={row[1] for row in db.execute('PRAGMA table_info(refs)')}
        if 'kind' not in columns:db.execute("ALTER TABLE refs ADD COLUMN kind TEXT NOT NULL DEFAULT 'positive'")
        if 'sensitivity' not in columns:db.execute("ALTER TABLE refs ADD COLUMN sensitivity REAL")
        if 'cleaner_options' not in columns:db.execute("ALTER TABLE refs ADD COLUMN cleaner_options TEXT NOT NULL DEFAULT '{}'")
        db.execute("CREATE TABLE IF NOT EXISTS prefs(active TEXT)")
        if not db.execute("SELECT 1 FROM prefs").fetchone():
            db.execute("INSERT INTO prefs VALUES ('general')")
            db.execute("INSERT INTO games VALUES ('valorant','Valorant',?)", (json.dumps(DEFAULTS),))
        yield db


def state(db):
    games = []
    for g in db.execute("SELECT * FROM games ORDER BY name COLLATE NOCASE"):
        refs = [dict(r) for r in db.execute("SELECT id,label,crop,region,kind,sensitivity,cleaner_options FROM refs WHERE game=? ORDER BY rowid", (g['id'],))]
        for r in refs:
            for key in ('crop','region','cleaner_options'):
                r[key] = json.loads(r[key])
        videos = [dict(id=r[0],label=r[0].split('_',1)[1]) for r in db.execute(
            "SELECT id FROM video_refs WHERE game=? ORDER BY rowid",(g['id'],))]
        games.append(dict(videos=videos,id=g['id'], name=g['name'], settings=json.loads(g['settings']), refs=refs))
    return dict(active=db.execute("SELECT active FROM prefs").fetchone()[0], games=games)


def rectangle(value):
    if not isinstance(value,list) or len(value)!=4:
        raise ValueError("Select a rectangle on the screenshot.")
    x,y,w,h = map(float,value)
    if not (0<=x<1 and 0<=y<1 and w>0 and h>0 and x+w<=1.000001 and y+h<=1.000001):
        raise ValueError("Selection must fit inside the screenshot.")
    return [x,y,w,h]


def section(image, rect):
    h,w = image.shape[:2]
    x,y,rw,rh = rect
    return image[round(y*h):round((y+rh)*h), round(x*w):round((x+rw)*w)]


def overlaps(a,b):
    return (min(a[0]+a[2],b[0]+b[2])-max(a[0],b[0])>1e-6
            and min(a[1]+a[3],b[1]+b[3])-max(a[1],b[1])>1e-6)


def cleaner_options(value):
    if not isinstance(value,dict):raise ValueError('Invalid Cleaner reference settings.')
    result={}
    for key in ('details','ignore'):
        areas=value.get(key,[])
        if not isinstance(areas,list) or len(areas)>6:raise ValueError('Use at most six areas of each type.')
        if areas:result[key]=[rectangle(area) for area in areas]
    if any(overlaps(a,b) for a in result.get('details',[]) for b in result.get('ignore',[])):
        raise ValueError('Distinctive and ignored areas must be separate.')
    details=result.get('details',[])
    if any(overlaps(a,b) for i,a in enumerate(details) for b in details[i+1:]):
        raise ValueError('Choose separate distinctive areas so each contributes independent evidence.')
    return result


def decode(raw):
    cv,np = vision()
    if not raw or len(raw)>12*1024**2:
        raise ValueError("Choose an image under 12 MB.")
    if not (raw.startswith(b'\x89PNG\r\n\x1a\n') or raw.startswith(b'\xff\xd8\xff') or raw[:4]==b'RIFF' and raw[8:12]==b'WEBP'):
        raise ValueError("Choose a PNG, JPG or WEBP screenshot.")
    try:
        image = cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_COLOR)
    except cv.error as exc:
        raise ValueError("Unreadable screenshot.") from exc
    if image is None or image.shape[0]*image.shape[1]>20000000:
        raise ValueError("Unreadable screenshot or image exceeds 20 megapixels.")
    return image


def title(value):
    name = str(value or '').strip()
    if not 1<=len(name)<=80:
        raise ValueError("Enter a name of 1 to 80 characters.")
    return name


def change(db, data):
    action = data.get('action')
    gid = data.get('game')
    game = db.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
    if action not in ('create','select') and not game:
        raise ValueError("Game profile no longer exists.")
    if action in ('create','rename'):
        name = title(data.get('name'))
        if name.casefold() in ('general mode','ai agent') or db.execute("SELECT 1 FROM games WHERE name=? AND id!=?", (name,gid if action=='rename' else '')).fetchone():
            raise ValueError("Choose a different profile name.")
        if action=='create':
            gid = uuid.uuid4().hex
            db.execute("INSERT INTO games VALUES (?,?,?)",(gid,name,json.dumps(DEFAULTS)))
            db.execute("UPDATE prefs SET active=?", (gid,))
        else:
            db.execute("UPDATE games SET name=? WHERE id=?", (name,gid))
    elif action=='select':
        if gid not in ('general','ai') and not game:
            raise ValueError("Unknown profile.")
        db.execute("UPDATE prefs SET active=?", (gid,))
    elif action=='delete':
        db.execute("DELETE FROM games WHERE id=?", (gid,))
        db.execute("UPDATE prefs SET active='general' WHERE active=?", (gid,))
    elif action in ('linkVideo','unlinkVideo'):
        if action=='linkVideo':
            import sequence_finder
            folder=Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
            if data['id'] not in sequence_finder.identifiers(folder):
                raise ValueError('Video reference is missing.')
            db.execute("INSERT OR IGNORE INTO video_refs VALUES (?,?)",(gid,data['id']))
        else:
            db.execute("DELETE FROM video_refs WHERE game=? AND id=?",(gid,data['id']))
    elif action=='settings':
        threshold,before,after = (float(data[k]) for k in ('threshold','before','after'))
        if not (.5<=threshold<=1 and 0<=before<=180 and 0<=after<=180 and .25<=before+after<=180):
            raise ValueError("Use a minimum match percentage of 50–100 and a total clip length of 0.25–180 seconds.")
        opts=dict(threshold=threshold,before=before,after=after,signals=data.get('signals') is True)
        db.execute("UPDATE games SET settings=? WHERE id=?", (json.dumps(opts),gid))
    elif action in ('saveRef','deleteRef'):
        rid = data.get('id')
        ref = db.execute("SELECT * FROM refs WHERE game=? AND id=?", (gid,rid)).fetchone()
        if rid and not ref:
            raise ValueError("Reference no longer exists.")
        if action=='deleteRef':
            db.execute("DELETE FROM refs WHERE game=? AND id=?", (gid,rid))
        else:
            cv,_ = vision()
            label = title(data.get('label'))
            crop,region = (rectangle(data[k]) for k in ('crop','region'))
            raw = ref['image'] if ref else base64.b64decode(data['image'],validate=True)
            image = decode(raw)
            patch = section(image,crop)
            if min(patch.shape[:2])<6 or cv.cvtColor(patch,cv.COLOR_BGR2GRAY).std()<5:
                raise ValueError("Crop a distinctive symbol at least 6 pixels across with visible contrast.")
            if region[2]<crop[2] or region[3]<crop[3]:
                raise ValueError("The scan region must be at least as large as the HUD crop.")
            scale = min(1,180/max(patch.shape[:2]))
            thumb = cv.imencode('.png',cv.resize(patch,(max(1,round(patch.shape[1]*scale)),max(1,round(patch.shape[0]*scale)))))[1].tobytes()
            kind=data.get('kind','positive')
            if kind not in ('positive','negative'):raise ValueError('Choose a reference type.')
            threshold=float(data['sensitivity']) if data.get('sensitivity') not in (None,'') else None
            if threshold is not None and not .5<=threshold<=1:raise ValueError('Enter a minimum match percentage between 50 and 100.')
            prior=json.loads(ref['cleaner_options']) if ref else {}
            options=cleaner_options(data.get('cleaner_options',prior)) if kind=='negative' else {}
            if options:
                # Catch unusable areas in the library, before they can abort a scan.
                prepare_cleaner_model(cv,image,crop,region,[],384,216,options)
            db.execute("INSERT INTO refs (id,game,label,crop,region,image,thumb,kind,sensitivity,cleaner_options) VALUES (?,?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(id) DO UPDATE SET label=excluded.label,crop=excluded.crop,region=excluded.region,"
                       "thumb=excluded.thumb,kind=excluded.kind,sensitivity=excluded.sensitivity,cleaner_options=excluded.cleaner_options",
                       (rid or uuid.uuid4().hex,gid,label,json.dumps(crop),json.dumps(region),raw,thumb,kind,threshold,json.dumps(options)))
    else:
        raise ValueError("Unknown library action.")
    return state(db)


def template_variants(image,crop,width,height,negative):
    cv,_=vision()
    patch=cv.cvtColor(section(image,crop),cv.COLOR_BGR2GRAY)
    variants=[];sizes=set()
    for factor in ((1,.9,1.1,.8,1.2) if negative else (.85,1,1.15)):
        w=round(width/image.shape[1]*patch.shape[1]*factor)
        h=round(height/image.shape[0]*patch.shape[0]*factor)
        if min(w,h)>=4 and (w,h) not in sizes:
            sizes.add((w,h))
            resized=cv.resize(patch,(w,h),interpolation=cv.INTER_AREA)
            if resized.std()>=4:variants.append(resized)
    if not variants:raise ValueError('Crop is too small at the scan resolution.')
    return variants


def match_variants(cv,frame,region,variants):
    roi=section(frame,region)
    best=(-1,None)
    for patch in variants:
        if any(a>b for a,b in zip(patch.shape,roi.shape)):continue
        _,score,_,point=cv.minMaxLoc(cv.matchTemplate(roi,patch,cv.TM_CCOEFF_NORMED))
        if score>best[0]:best=(score,(region,point,patch))
    return best


def prepare(db, gid, width, height, include_negative=False,negative_only=False,metadata=False):
    vision()
    game = db.execute("SELECT settings FROM games WHERE id=?", (gid,)).fetchone()
    if not game:
        raise ValueError("Unknown game profile.")
    templates = []
    for row in db.execute("SELECT * FROM refs WHERE game=?", (gid,)):
        if (negative_only and row['kind']!='negative') or (row['kind']=='negative' and not include_negative):continue
        item=prepare_template(row,width,height,negative_only)
        templates.append((*item,row['id'],row['kind'],row['sensitivity']) if include_negative or metadata else item)
    if not templates:
        raise ValueError("This profile has no references. Add one or switch to General Mode.")
    return json.loads(game[0]),templates


def prepare_template(row,width,height,negative,layouts=None):
    cv,_=vision()
    try:
        image=decode(row['image'])
        crop,region=json.loads(row['crop']),json.loads(row['region'])
        variants=template_variants(image,crop,width,height,negative)
        if layouts is not None:
            options=json.loads(row['cleaner_options']) if 'cleaner_options' in row.keys() else {}
            layouts[row['id']]=prepare_cleaner_model(cv,image,crop,region,variants,width,height,options)
        return row['label'],region,variants
    except (ValueError,cv.error) as exc:
        raise ValueError(f"Reference '{row['label']}': {exc} Edit or remove it in the library.") from exc


def highlights(events,duration,opts,count,signal):
    groups=[]
    for event in events:
        t=event['t']
        start=max(0,t-opts['before'])
        end=min(duration,t+opts['after'])
        start=min(start,max(0,end-.25))
        end=max(end,min(duration,start+.25))
        if groups and start<=groups[-1]['end']:
            last=groups[-1]
            if t-last['start']<=179.75 or end-last['start']<=180:
                last['events'].append(event)
                last['end']=min(last['start']+180,end)
                continue
            # Split dense sequences in the gap between adjacent event timestamps.
            boundary=(last['events'][-1]['t']+t)/2
            boundary=min(duration-.25, max(last['start']+.25,boundary))
            last['end']=min(last['end'],boundary)
            start=max(start,last['end'])
        groups.append(dict(start=start,end=end,events=[event]))
    for group in groups:
        hits=group['events']
        labels=collections.Counter(e['label'] for e in hits)
        group['reasons']=[f'{k} ×{v}' if v>1 else k for k,v in labels.items()]
        mean=sum(e['score'] for e in hits)/len(hits)
        if signal:
            mean=.85*mean+.15*sum(signal[min(len(signal)-1,int(e['t']))] for e in hits)/len(hits)
        group['score']=round(100*mean)
    return sorted(groups,key=lambda g:(-len(g['events']),-g['score'],g['start']))[:count]


def cleaner_samples(samples, match, frame_size, workers):
    """Reuse exact sampled pixels with an LRU bounded independently of video length."""
    limit = max(1, min(64, 8 * 1024**2 // frame_size))
    def cached(submit):
        recent = collections.OrderedDict()
        for raw in samples:
            if raw not in recent:
                recent[raw] = submit(raw)
                if len(recent) > limit:
                    recent.popitem(last=False)
            else:
                recent.move_to_end(raw)
            yield raw, recent[raw]
    if workers == 1:
        yield from cached(match)
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = collections.deque()
        for raw, future in cached(lambda frame: pool.submit(match, frame)):
            pending.append((raw, future))
            if len(pending) >= workers * 2:
                first, result = pending.popleft()
                yield first, result.result()
        for raw, result in pending:
            yield raw, result.result()


class CleanerCancelled(Exception):
    pass


def cleaner_layout_frame(cv,frame):
    return cv.resize(frame,(96,60),interpolation=cv.INTER_AREA).astype('float32')


def cleaner_layout_vectors(np,small):
    tiles=small.reshape(3,20,4,24).transpose(0,2,1,3).reshape(12,480)
    centered=tiles-tiles.mean(axis=1,keepdims=True)
    norm=np.linalg.norm(centered,axis=1)
    whole=(small-small.mean()).ravel()
    return whole/max(1,np.linalg.norm(whole)),centered/np.maximum(1,norm[:,None]),norm


def prepare_cleaner_layout(cv,image):
    _,np=vision()
    gray=cv.cvtColor(image,cv.COLOR_BGR2GRAY)
    small=cleaner_layout_frame(cv,gray)
    whole,tiles,norm=cleaner_layout_vectors(np,small)
    ranked=np.argsort(norm)
    anchors=ranked[-6:]
    dark=float((small<24).mean())>.94
    ring=cleaner_ring(cv,np,gray) if dark else None
    if ring is not None and (ring[-2]>.15 or ring[-1]<6):ring=None
    edges=cleaner_layout_vectors(np,edge_image(cv,small))[1]
    return dict(whole=whole,tiles=tiles,edges=edges,ring=ring,anchors=ranked[-9:],
                texture=texture_tiles(cv,np,gray))


def edge_image(cv,image):
    luma=image.astype('float32',copy=False)
    return cv.magnitude(cv.Sobel(luma,-1,1,0),cv.Sobel(luma,-1,0,1))


def edge_vector(cv,np,image):
    edges=edge_image(cv,image).ravel()
    edges-=edges.mean()
    length=np.linalg.norm(edges)
    return edges/max(1,length)


def texture_tiles(cv,np,image):
    """Compare fine detail separately from coarse lighting and shapes."""
    luma=cv.resize(image,(192,120),interpolation=cv.INTER_AREA).astype('float32')
    luma-=cv.GaussianBlur(luma,(7,7),1.4)
    tiles=luma.reshape(3,40,4,48).transpose(0,2,1,3).reshape(12,-1)
    return tiles/np.maximum(1,np.linalg.norm(tiles,axis=1,keepdims=True))


def prepare_cleaner_model(cv,image,crop,region,variants,width,height,options):
    _,np=vision()
    details=options.get('details',[])
    ignore=options.get('ignore',[])
    if ignore and not details:
        areas=[[x/4,y/3,.25,1/3] for y in range(3) for x in range(4)]
        gray=cv.cvtColor(image,cv.COLOR_BGR2GRAY)
        available=[(section(gray,a).std(),a) for a in areas if not any(overlaps(a,b) for b in ignore)]
        details=[a for contrast,a in sorted(available,reverse=True)[:4] if contrast>=5]
        if len(details)<2:raise ValueError('Leave at least two visible areas or select your own distinctive areas.')
    if details:
        zones=[]
        for area in details:
            x,y,w,h=area
            left,top=max(0,x-.06),max(0,y-.06)
            roi=[left,top,min(1,x+w+.06)-left,min(1,y+h+.06)-top]
            patches=template_variants(image,area,width,height,True)
            zones.append((roi,patches,{id(p):edge_vector(cv,np,p) for p in patches}))
        return dict(zones=zones,ignore=ignore)
    if crop==FULL and region==FULL:
        return dict(layout=prepare_cleaner_layout(cv,image))
    return dict(edges={id(p):edge_vector(cv,np,p) for p in variants})


def crop_evidence(cv,np,frame,location,edges):
    region,(x,y),patch=location
    h,w=patch.shape
    candidate=section(frame,region)[y:y+h,x:x+w]
    return float(edge_vector(cv,np,candidate)@edges[id(patch)])


def match_rectangle(frame,location):
    region,(x,y),patch=location
    h,w=frame.shape
    ph,pw=patch.shape
    return [(round(region[0]*w)+x)/w,(round(region[1]*h)+y)/h,pw/w,ph/h]


def cleaner_ring(cv,np,frame):
    small=cv.resize(frame,(192,120),interpolation=cv.INTER_AREA)
    if (small<24).mean()<.97:return None
    ys,xs=np.where(small>=max(50,float(small.max())*.38))
    if not 12<=len(xs)<=220:return None
    width,height=int(xs.max()-xs.min()+1),int(ys.max()-ys.min()+1)
    if min(width,height)<4 or max(width,height)>27:return None
    x=(int(xs.min()+xs.max()))/2;y=(int(ys.min()+ys.max()))/2
    dx,dy=(xs-x)/(width/2),(ys-y)/(height/2)
    center=float((dx*dx+dy*dy<.32).mean())
    sectors=len(np.unique(np.clip(((np.arctan2(dy,dx)+np.pi)*(4/np.pi)).astype(int),0,7)))
    return x,y,width,height,len(xs),center,sectors


def cleaner_threshold(configured, profile_default, adjustment=0):
    return max(.5,min(1,(configured or max(.90,profile_default))+adjustment))


def cleaner_minimum(data):
    try:minimum=float(data.get('minimum',.75))
    except (TypeError,ValueError):minimum=-1
    if not .20<=minimum<=.95:
        raise ValueError('Minimum review similarity must be between 20% and 95%.')
    return minimum


def cleaner_match_frame(cv,np,frame,templates,layouts,options,minimum):
    """Gate cheap comparisons before expensive matches and require independent evidence."""
    scores={};locations={};assessments={};shared={}
    for label,roi,variants,rid,kind,configured in templates:
        threshold=configured or options['threshold']
        key=(rid,label,kind,threshold)
        model=layouts[rid]
        score=None;location=None;strength=None;secondary=None
        reason='Distinctive visual evidence did not agree.'
        verified=False;hold=False
        if 'zones' in model:
            hits=[]
            for zone,patches,edges in model['zones']:
                raw,place=match_variants(cv,frame,zone,patches)
                if (place is not None and raw>=.68
                        and not any(overlaps(match_rectangle(frame,place),a) for a in model['ignore'])):
                    edge=crop_evidence(cv,np,frame,place,edges)
                    if edge>=.60:hits.append((raw,edge,place))
            required=len(model['zones'])//2+1
            if len(hits)>=required:
                hits.sort(key=lambda hit:-hit[0])
                score=sum(hit[0] for hit in hits[:required])/required
                secondary=sum(hit[1] for hit in hits[:required])/required
                location=hits[0][2]
                strength=score;verified=True
                reason=f'{len(hits)} distinctive areas agree in texture and edges.'
        elif 'layout' not in model:
            score,location=match_variants(cv,frame,roi,variants)
            if location is not None and score>=.62:
                secondary=crop_evidence(cv,np,frame,location,model['edges'])
                if secondary>=.58:
                    strength=score;verified=True
                    reason='The template and its edge pattern agree in the scan area.'
        else:
            layout=model['layout']
            if 'small' not in shared:
                small=cleaner_layout_frame(cv,frame)
                whole,tiles,_=cleaner_layout_vectors(np,small)
                shared.update(small=small,whole=whole,tiles=tiles)
            if layout['ring'] is not None:
                if 'ring' not in shared:
                    shared['ring']=cleaner_ring(cv,np,frame) if (shared['small']<24).mean()>.94 else None
                candidate=shared['ring']
                if candidate is not None:
                    x,y,w,h,count,center,sectors=candidate
                    rx,ry,rw,rh,rc,_,_=layout['ring']
                    if abs(x-rx)<=192*.075 and abs(y-ry)<=120*.075 and .5<=count/rc<=1.9:
                        shape=(min(w/rw,rw/w)+min(h/rh,rh/h))/2
                        hollow=max(0,1-center/.32)
                        secondary=.45*shape+.35*hollow+.20*sectors/8
                        score,location=match_variants(cv,frame,roi,variants)
                        verified=.65<=w/rw<=1.5 and .65<=h/rh<=1.5 and center<=.15 and sectors>=6
                        strength=max(.93,secondary) if verified else secondary
                        reason=('An isolated hollow indicator matches the reference geometry and position.' if verified
                                else 'A localized indicator agrees in position and size and needs review.')
            else:
                anchors=layout['anchors']
                luminance=(shared['tiles'][anchors]*layout['tiles'][anchors]).sum(axis=1)
                overall=float(shared['whole']@layout['whole'])
                # Luminance alone is a cheap rejection filter; it never makes a match.
                if overall>=.32 and (luminance>=.69).sum()>=3:
                    if 'edges' not in shared:
                        shared['edges']=cleaner_layout_vectors(np,edge_image(cv,shared['small']))[1]
                    pattern=(shared['edges'][anchors]*layout['edges'][anchors]).sum(axis=1)
                    agree=(luminance>=.72)&(pattern>=.64)
                    tiles=anchors[agree]
                    coherent=len(tiles)>=3 and np.unique(tiles//4).size>=2
                    if coherent or (luminance>=.78).sum()>=4:
                        if 'texture' not in shared:shared['texture']=texture_tiles(cv,np,frame)
                        detail=(shared['texture']*layout['texture']).sum(axis=1)
                        coarse=(shared['tiles']*layout['tiles']).sum(axis=1)
                        remaining=detail[coarse>=.94]
                        hold=bool((remaining>=.68).sum()>=2 and (remaining>=.86).any())
                        panel=np.flatnonzero((detail>=.80)&(coarse>=.65))
                        stable_panel=(len(panel)>=4 and np.ptp(panel//4)>=2 and np.unique(panel%4).size>=2)
                        distinct=np.flatnonzero(detail>=.70)
                        fine=len(distinct)>=3 and np.unique(distinct%4).size>=3
                        detailed=fine or (detail>=.60).sum()>=4 and (detail>=.68).sum()>=2
                        if stable_panel or (overall>=.45 and coherent and detailed):
                            if stable_panel:
                                secondary=float(np.sort(detail[panel])[-4:].mean())
                            else:
                                combined=.60*luminance[agree]+.40*pattern[agree]
                                secondary=float(np.sort(combined)[-4:].mean())
                            score,location=match_variants(cv,frame,roi,variants)
                            verified=stable_panel or fine or score>=.90
                            strength=max(score,secondary)
                            reason='Stable areas agree in layout, edges, and fine texture.'
        if location is not None:scores[key]=score;locations[key]=location
        if verified and strength>=threshold:
            state='accepted';confidence='strong'
        elif strength is not None and strength>=minimum:
            state='borderline';confidence='likely' if verified and strength>=max(.80,threshold-.10) else 'possible'
        else:
            state='rejected';confidence=None
        assessments[key]=dict(reference=rid,label=label,score=score,threshold=threshold,verified=verified,hold=hold,
                              state=state,reason=reason,secondary=secondary,confidence=confidence,
                              review_score=strength if strength is not None else -1)
    return scores,locations,assessments


def scan(studio,s,prepared,count,audio,progress,include_presence=False,scopes=None,seconds=None,fps=5,window=None,negative_only=False,diagnostics=None,skip_nonreference=False,cleaner_monitor=None,review=None):
    cv,np = vision()
    opts,templates,w,h=prepared
    left,right=window or (0,s['duration'])
    events=[]
    visible=set()
    open_events={}
    negatives=[]
    possible={}
    last_candidate={}
    pending_dips={}
    accepted_frames={}
    dip_limit=max(.25,1/fps)
    review_sink=review if review is not None else cleaner_monitor['possible'] if cleaner_monitor is not None else None
    def close_possible(identity,at):
        event=possible.pop(identity,None)
        last=last_candidate.pop(identity,at)
        at=min(at,last+1/fps)
        if event is None or at<=event['t']:return
        event['end']=at
        review_sink[identity].append(event)
    def samples(pipe):
        while True:
            raw=studio.exact_read(pipe,w*h)
            if len(raw)!=w*h:
                return
            yield raw
    def match(raw):
        frame=np.frombuffer(raw,np.uint8).reshape(h,w)
        if cleaner_monitor is not None:
            return cleaner_match_frame(cv,np,frame,templates,cleaner_monitor['layouts'],opts,cleaner_monitor['minimum'])
        best={};locations={}
        for item in templates:
            label,rect,variants=item[:3]
            identity,kind,threshold=item[3:] if len(item)>3 else (label,'positive',None)
            score,location=match_variants(cv,frame,rect,variants)
            if location is None:continue
            key=(identity,label,kind,threshold or opts['threshold'])
            if score>best.get(key,-1):
                best[key]=score
                if diagnostics is not None:locations[key]=location
        return best,locations,{}
    def frames(pipe):
        import activity
        activity.stage('OpenCV','Matching reference images in successive frames')
        import time
        i=0;last_image=-5;last_diagnostic=-10
        raw_samples=samples(pipe)
        matches=(cleaner_samples(raw_samples,match,w*h,cleaner_monitor['workers']) if cleaner_monitor is not None
                 else ((raw,match(raw)) for raw in raw_samples))
        for raw,(best,locations,assessments) in matches:
            if cleaner_monitor is not None:cleaner_monitor['check']()
            frame=np.frombuffer(raw,np.uint8).reshape(h,w)
            event_image=None
            def thumbnail():
                nonlocal event_image
                if event_image is None:
                    small=cv.resize(frame,(144,max(1,round(h*144/w))),interpolation=cv.INTER_AREA)
                    ok,jpeg=cv.imencode('.jpg',small,[cv.IMWRITE_JPEG_QUALITY,70])
                    if ok:event_image=base64.b64encode(jpeg).decode()
                return event_image
            at=min(left+i/fps,right)
            if cleaner_monitor is not None and (diagnostics is not None or review is not None):
                for key,entry in assessments.items():
                    identity=key[0];state=entry['state'];score=entry['review_score']
                    confidence=entry['confidence']
                    if diagnostics is not None:
                        counters=cleaner_monitor['counts'][identity]
                        counters['borderline' if confidence in ('likely','possible') else state]+=1
                    if confidence in ('likely','possible') and identity not in visible:
                        if identity in last_candidate and at-last_candidate[identity]>1/fps+dip_limit+1e-7:
                            close_possible(identity,at)
                        prior=possible.get(identity)
                        if prior is None:
                            possible[identity]=dict(t=at,label=key[1],reference=identity,score=score,
                                                    possible=True,confidence=confidence,reason=entry['reason'],image=thumbnail())
                        else:
                            if confidence=='likely':prior['confidence']='likely'
                            if score>prior['score']:prior.update(score=score,reason=entry['reason'])
                        last_candidate[identity]=at
                    elif (state=='accepted' or not entry['verified'] or score<cleaner_monitor['minimum']-.08
                          or at-last_candidate.get(identity,at)>dip_limit+1/fps+1e-7):
                        close_possible(identity,at)
                now=time.monotonic()
                if diagnostics is not None and assessments and now-cleaner_monitor['image']>=.65:
                    priority={'strong':3,'likely':2,'possible':1}
                    key=max(assessments,key=lambda key:(priority.get(assessments[key]['confidence'],0),best.get(key,-1)))
                    entry=assessments[key]
                    image=matching_frame(cv,np,frame,locations[key]) if key in locations else None
                    if image is None:
                        ok,encoded=cv.imencode('.jpg',cv.resize(frame,(256,max(1,round(h*256/w)))))
                        if ok:image=base64.b64encode(encoded).decode()
                    score_text=f"{entry['score']:.1%}" if entry['score'] is not None else 'unavailable'
                    activity.emit('OpenCV',f"{key[1]} · {at:.2f}s · {score_text} / {key[3]:.0%} · {entry['confidence'] or entry['state']}",
                                  'frame',image=image,cleaner_frame=dict(time=at,matches=list(assessments.values())))
                    cleaner_monitor['image']=now
            if diagnostics is not None and best:
                for key,score in best.items():
                    if cleaner_monitor is not None:cleaner_monitor['diagnostic_start'].setdefault(key[0],i)
                    if key[0] not in diagnostics or score>diagnostics[key[0]]['score']:
                        diagnostics[key[0]]=dict(label=key[1],score=score,time=at,threshold=key[3])
                now=time.monotonic()
                if cleaner_monitor is None and now-last_diagnostic>=1.5:
                    key=max(best,key=best.get)
                    image=matching_frame(cv,np,frame,locations[key])
                    activity.emit('OpenCV',f'{key[1]} · {at:.2f}s · {best[key]:.1%} similarity · threshold {key[3]:.0%}','frame',image=image)
                    last_diagnostic=now
            comparison=assessments if cleaner_monitor is not None else best
            fingerprint=None
            for key in comparison:
                _,label,kind,threshold=key
                entry=assessments.get(key)
                score=entry['review_score'] if entry is not None else best[key]
                accepted=entry['state']=='accepted' if entry is not None else score>=threshold
                if entry is not None and (accepted or entry['hold'] and key in accepted_frames):
                    if fingerprint is None:fingerprint=cleaner_layout_frame(cv,frame)
                    if accepted:accepted_frames[key]=fingerprint
                if entry is not None and (accepted or entry['verified'] and score>=threshold-.06):pending_dips.pop(key,None)
                if cleaner_monitor is not None and accepted and key in open_events:
                    open_events[key]['score']=max(open_events[key]['score'],round(score,4))
                if accepted and key not in visible:
                    event=dict(t=at,label=label,score=round(score,4))
                    if cleaner_monitor is not None:
                        event.update(reason=assessments[key]['reason'],confidence='strong',image=thumbnail())
                    if kind=='negative':
                        event['reference']=key[0]
                        if not window and cleaner_monitor is None:
                            if event_image is None:
                                small=cv.resize(frame,(144,max(1,round(h*144/w))),interpolation=cv.INTER_AREA)
                                ok,jpeg=cv.imencode('.jpg',small)
                                if ok:
                                    event_image=base64.b64encode(jpeg).decode()
                            if event_image is not None:event['image']=event_image
                    (negatives if kind=='negative' else events).append(event)
                    activity.emit('OpenCV',f'{kind.title()} reference: {label} · {left+i/fps:.2f}s · {score:.0%} similarity','highlight')
                    if cleaner_monitor is None and i-last_image>=fps*3:
                        sample=cv.resize(frame,(256,max(1,round(h*256/w))),interpolation=cv.INTER_AREA)
                        ok,encoded=cv.imencode('.jpg',sample)
                        if ok:activity.emit('OpenCV',f'{label} matched at {left+i/fps:.2f}s','frame',image=base64.b64encode(encoded).decode())
                        last_image=i
                    visible.add(key)
                    if include_presence or kind=='negative':open_events[key]=event
                elif not accepted and (score<threshold-.06 or entry is not None and not entry['verified']):
                    if cleaner_monitor is not None and key in open_events:
                        corroborated=entry['state']=='borderline' and score>=threshold-.14
                        # Two fine-detail anchors can bridge an animation
                        # transition, only while every gap frame supports it.
                        continuous=(entry['hold'] and key in accepted_frames
                                    and cv.matchTemplate(fingerprint,accepted_frames[key],cv.TM_CCOEFF_NORMED)[0,0]>=.94)
                        grace=1.8 if continuous else dip_limit
                        if (continuous or corroborated) and at-pending_dips.setdefault(key,at)<grace-1e-7:
                            continue
                    visible.discard(key)
                    accepted_frames.pop(key,None)
                    if key in open_events:
                        closed=open_events.pop(key)
                        closed['end']=pending_dips.pop(key,at)
                        if diagnostics is not None and kind=='negative':
                            activity.emit('OpenCV',f"{label}: {closed['t']:.2f}s–{closed['end']:.2f}s", 'detail')
            if (time.monotonic()-cleaner_monitor['progress']>=.4 if cleaner_monitor is not None else i%10==0):
                progress(min(86,2+84*i/fps/(right-left)),f"Scanning {'negative references' if negative_only else 'HUD'} · {len(negatives) if negative_only else len(events)} matches")
                if cleaner_monitor is not None:cleaner_monitor['progress']=time.monotonic()
            i+=1
        for identity in list(possible):close_possible(identity,min(left+i/fps,right))
        for key,event in open_events.items():event['end']=pending_dips.get(key,min(left+i/fps,right))
    studio.ff_stream([*(['-ss',str(left),'-t',str(right-left)] if window else []),*(['-skip_frame','noref'] if skip_nonreference else []),'-i',str(s['path']),'-map',f"0:{s['video_index']}",'-an','-vf',f'fps={fps}'+(':round=up' if negative_only else '')+f',scale={w}:{h}:flags=area,format=gray','-threads','1','-f','rawvideo','pipe:1'],frames)
    if negative_only:return [e for e in negatives if e.get('end',0)>e['t']]
    merged=[]
    for event in events:
        match=next((prior for prior in reversed(merged[-len(templates):]) if prior['label']==event['label'] and event['t']-prior['t']<.199),None)
        if match:
            match['score']=max(match['score'],event['score'])
            if 'end' in event:match['end']=max(match.get('end',0),event['end'])
        else:merged.append(event)
    events=merged
    if scopes is not None:events=[event for event in events if any(a<=event['t']<b for a,b in scopes)]
    signal=[]
    if events and opts['signals']:
        signal=studio.recording_signals(s,audio,lambda p,msg:progress(87+.11*p,f'{msg} · {len(events)} events'))['general']
    if scopes is None:
        clips=highlights(events,s['duration'],opts,count,signal)
    else:
        clips=[]
        for a,b in scopes:
            local=[event for event in events if a<=event['t']<b]
            for clip in highlights(local,s['duration'],opts,count,signal):
                clip['start']=max(a,clip['start']);clip['end']=min(b,clip['end'])
                if clip['end']-clip['start']>=.25:clips.append(clip)
        clips=sorted(clips,key=lambda c:(-len(c['events']),-c['score'],c['start']))[:count]
    if seconds is not None:
        for clip in clips:
            left,right=next(((a,b) for a,b in scopes or [(0,s['duration'])] if a<=clip['start']<b),(0,s['duration']))
            span=min(seconds,right-left)
            anchor=next((event['t'] for event in clip['events'] if left<=event['t']<right),clip['start'])
            preferred=max(clip['start'],anchor-span*.8)
            clip['start']=round(max(left,min(preferred,right-span)),3)
            clip['end']=round(min(right,clip['start']+span),3)
            clip['events']=[e for e in clip['events'] if clip['start']<=e['t']<=clip['end']]
            hits=collections.Counter(e['label'] for e in clip['events'])
            clip['reasons']=[f'{name} ×{count}' if count>1 else name for name,count in hits.items()]
        unique=[]
        for clip in clips:
            if not any(min(clip['end'],prior['end'])-max(clip['start'],prior['start'])>(clip['end']-clip['start'])*.75 for prior in unique):unique.append(clip)
        clips=unique
    return dict(clips=clips,events=events,negative_regions=[e for e in negatives if e.get('end',0)>e['t']],timeline=[],audio_used=bool(signal and audio is not None))



CLEANER_PRESETS={'fast':(384,2,10),'balanced':(480,4,15),'thorough':(720,8,24)}
# Bump when sampling, matching, refinement, or the cached result format changes.
CLEANER_CACHE_VERSION=20
CLEANER_CACHE_BYTES=64 * 1024**2


def matching_frame(cv,np,frame,location):
    rect,(x,y),patch=location
    h,w=frame.shape
    x+=round(rect[0]*w);y+=round(rect[1]*h)
    marked=cv.cvtColor(frame,cv.COLOR_GRAY2BGR)
    cv.rectangle(marked,(x,y),(x+patch.shape[1],y+patch.shape[0]),(110,160,255),max(1,w//220))
    marked=cv.resize(marked,(256,max(1,round(h*256/w))))
    preview=cv.resize(patch,(96,max(1,min(marked.shape[0],round(96*patch.shape[0]/patch.shape[1])))))
    composite=np.zeros((marked.shape[0],352,3),np.uint8)
    composite[:,:256]=marked;composite[:preview.shape[0],256:]=cv.cvtColor(preview,cv.COLOR_GRAY2BGR)
    ok,encoded=cv.imencode('.jpg',composite)
    return base64.b64encode(encoded).decode() if ok else None


def read_cleaner_cache(path):
    try:
        stat=path.stat()
        if stat.st_size>CLEANER_CACHE_BYTES:return None
        checksum,body=path.read_bytes().split(b'\n',1)
        if checksum!=hashlib.sha256(path.stem.encode()+body).hexdigest().encode():return None
        result=json.loads(body)
        if not isinstance(result,dict) or not isinstance(result.get('groups'),list):return None
        if time.time()-stat.st_mtime>=3600:
            with contextlib.suppress(OSError):os.utime(path,None)
        return result
    except (OSError,ValueError):
        return None


def write_cleaner_cache(folder,entries):
    folder.mkdir(parents=True,exist_ok=True)
    budget=CLEANER_CACHE_BYTES
    for path,result in entries:
        body=json.dumps(result,separators=(',',':')).encode()
        size=len(body)+65
        if size>budget:continue
        temp=folder/f'{path.stem}.{uuid.uuid4().hex}.partial'
        try:
            checksum=hashlib.sha256(path.stem.encode()+body).hexdigest().encode()
            temp.write_bytes(checksum+b'\n'+body)
            temp.replace(path)
            budget-=size
        finally:
            temp.unlink(missing_ok=True)
    files=[(path.stat(),path) for path in folder.glob('*.cache')]
    total=0
    for index,(stat,path) in enumerate(sorted(files,key=lambda item:item[0].st_mtime_ns,reverse=True)):
        total+=stat.st_size
        if index>=128 or total>CLEANER_CACHE_BYTES:path.unlink(missing_ok=True)
    # Legacy profile-wide caches cannot seed independent reference results.
    for path in folder.glob('*.json'):
        path.unlink(missing_ok=True)
    cutoff=time.time()-86400
    for path in folder.glob('*.partial'):
        with contextlib.suppress(FileNotFoundError):
            if path.stat().st_mtime<cutoff:path.unlink(missing_ok=True)


def cleaner_windows(region,duration):
    if region['end']-region['t']<=5:
        return [((max(0,region['t']-.7),min(duration,region['end']+.7)),None)]
    return [((max(0,region[key]-.7),min(duration,region[key]+.7)),key)
            for key in ('t','end') if 0<region[key]<duration]


def cleaner_distinct_sections(confirmed, possible):
    """Prefer the most supported interpretation of overlapping footage."""
    from bisect import bisect_left
    priority={'strong':0,'likely':1,'possible':2}
    ranked=sorted([*confirmed,*possible],key=lambda item:(
        bool(item.get('possible')),priority.get(item.get('confidence'),2),
        -(item['end']-item['t']),-item['score']))
    starts=[];chosen=[]
    for region in ranked:
        start,end=region['t'],region['end']
        index=bisect_left(starts,start)
        overlaps=[]
        if index and chosen[index-1]['end']>start:overlaps.append(chosen[index-1])
        while index<len(starts) and starts[index]<end:
            overlaps.append(chosen[index]);index+=1
        for item in overlaps:
            overlap=min(end,item['end'])-max(start,item['t'])
            if overlap>=.5*min(end-start,item['end']-item['t']):
                break
            if item['t']<=start:start=item['end']
            else:end=item['t']
        else:
            if end>start:
                index=bisect_left(starts,start)
                starts.insert(index,start)
                chosen.insert(index,{**region,'t':start,'end':end})
    return ([item for item in chosen if not item.get('possible')],
            [item for item in chosen if item.get('possible')])


def cleaner(studio,source,data,progress,cancel=None):
    """Sample negative references, then refine nearby boundaries only."""
    import activity
    started=time.monotonic()
    def check():
        if cancel is not None and cancel.is_set():raise CleanerCancelled('Footage Cleaner scan cancelled.')
    profile=data['profile']
    preset=data.get('preset','balanced')
    if preset not in CLEANER_PRESETS:raise ValueError('Choose Fast, Balanced or Thorough.')
    width,fps,refine=CLEANER_PRESETS[preset]
    sensitivity=float(data.get('sensitivity',0))
    minimum=cleaner_minimum(data)
    if not -.12<=sensitivity<=.12:raise ValueError('Invalid sensitivity adjustment.')
    scale=min(1,width/max(source['width'],source['height']))
    w,h=[max(1,round(source[k]*scale)) for k in ('width','height')]
    cv,_=vision()
    decoder=Path(studio.tool('ffmpeg'))
    decoder_stat=decoder.stat()
    shared=hashlib.sha256(json.dumps([CLEANER_CACHE_VERSION,str(source['path']),source['revision'],
        source['video_index'],source.get('codec'),source['duration'],profile,preset,
        fps,refine,w,h,minimum,cv.__version__,str(decoder),decoder_stat.st_size,decoder_stat.st_mtime_ns]).encode())
    folder=studio.CACHE/'cleaner'
    entries={};missing={};templates={};reference_ids=[];layouts={};thresholds={}
    with database(studio.DATA) as db:
        game=db.execute("SELECT settings FROM games WHERE id=?",(profile,)).fetchone()
        if not game:raise ValueError('This profile has no Negative References.')
        options=json.loads(game[0])
        rows=db.execute("SELECT id,label,crop,region,sensitivity,image,cleaner_options FROM refs "
                        "WHERE game=? AND kind='negative' ORDER BY rowid",(profile,))
        for row in rows:
            check()
            rid=row['id']
            reference_ids.append(rid)
            threshold=cleaner_threshold(row['sensitivity'],options['threshold'],sensitivity)
            thresholds[rid]=(row['label'],threshold)
            digest=shared.copy()
            digest.update(json.dumps([rid,row['label'],row['crop'],row['region'],threshold,row['cleaner_options']]).encode())
            digest.update(row['image'])
            path=folder/(digest.hexdigest()+'.cache')
            cached=read_cleaner_cache(path) if data.get('reuse') is not False else None
            if cached is None:
                missing[rid]=path
                templates[rid]=(*prepare_template(row,w,h,True,layouts),rid,'negative',threshold)
            else:entries[rid]=cached
            del row
        if not reference_ids:raise ValueError('This profile has no Negative References.')
    if entries:
        activity.emit('OpenCV',f'Reused results for {len(entries)} of {len(reference_ids)} negative references','cache')
    activity.emit('OpenCV',f'{len(reference_ids)} active references · '+', '.join(label for label,_ in thresholds.values()))
    diagnostics={}
    cpus=getattr(os,'process_cpu_count',os.cpu_count)() or 1
    workers=max(1,min(4,cpus//2))
    monitor=dict(image=-float('inf'),progress=-float('inf'),workers=workers,diagnostic_start={},minimum=minimum,
                 counts=collections.defaultdict(collections.Counter),
                 possible=collections.defaultdict(list),layouts=layouts,check=check)
    def detect(fps,window,callback,subset,review=None,review_floor=None):
        check()
        settings=monitor if review_floor is None else {**monitor,'minimum':review_floor}
        return scan(studio,source,(options,subset,w,h),0,None,callback,fps=fps,window=window,negative_only=True,diagnostics=diagnostics if window is None else None,
                    skip_nonreference=preset=='fast' and window is None and source.get('codec') in ('h264','hevc'),
                    cleaner_monitor=settings,review=review)
    sampling_started=time.monotonic()
    def coarse_progress(p,msg):
        elapsed=time.monotonic()-sampling_started
        fraction=max(0,min(1,(p-2)/84))
        remaining=elapsed*(1-fraction)/fraction if fraction>=.025 and elapsed>=3 else None
        activity.emit('OpenCV','Sampling estimate','cleaner_eta',remaining=remaining)
        eta=f' · about {round(remaining)}s left in sampling' if remaining is not None else ''
        progress(p*.85,msg+f' · {elapsed:.1f}s elapsed'+eta)
    coarse=detect(fps,None,coarse_progress,list(templates.values())) if missing else []
    activity.emit('OpenCV','Refining boundaries','cleaner_eta',remaining=None)
    if missing:progress(76,f'Sampled footage · {len(coarse)} matches to refine')
    duration=source['duration']
    plans=[(region,cleaner_windows(region,duration)) for region in coarse]
    requests=collections.defaultdict(list)
    for region,windows in plans:
        for window,_ in windows:requests[window].append(region['reference'])
    window_hits={}
    groups=collections.defaultdict(list)
    for index,(region,windows) in enumerate(plans):
        now=time.monotonic()
        if index==0 or now-monitor['progress']>=.4:
            progress(76+22*index/len(coarse),f'Refining boundaries · {index+1}/{len(coarse)}')
            monitor['progress']=now
        rid=region['reference']
        start=region['t']
        refined=[region]
        for window,key in windows:
            if window not in window_hits:
                wanted=dict.fromkeys(requests[window])
                matches=detect(refine,window,lambda *_:None,[templates[ref] for ref in wanted])
                by_reference=collections.defaultdict(list)
                for match in matches:by_reference[match['reference']].append(match)
                window_hits[window]=by_reference
            ranges=window_hits[window][rid]
            requests[window].remove(rid)
            if not requests[window]:del window_hits[window]
            if key is None:
                refined=[{**region,**item} for item in ranges
                         if item['t']<region['end']+.25 and item['end']>region['t']-.25]
                if not refined:
                    refined=[{**region,'possible':True,'confidence':'likely','reason':'Coarse match was not confirmed at the finer interval.'}]
                continue
            edge=region[key]
            candidates=[item for item in ranges if item['t']<=edge+.5 and item['end']>=edge-.5]
            if candidates:
                candidate=min(candidates,key=lambda item:abs(item[key]-edge))
                new=round(candidate[key],3)
                if (key=='t' and new<region['end']) or (key=='end' and new>region['t']):region[key]=new
                region['score']=max(region['score'],candidate['score'])
        groups[rid].append((start,refined))
    # Limit refinement per reference so incremental scans have the same
    # boundaries as force rescans with the same settings.
    likely=[]
    for values in monitor['possible'].values():
        qualified=[item for item in values if item['confidence']=='likely' and item['end']-item['t']>=2/fps-1e-7]
        likely.extend(sorted(qualified,key=lambda item:(-item['score'],-(item['end']-item['t'])))[:2])
    if likely:progress(98,'Refining likely match boundaries')
    for item in likely:
        rid=item['reference']
        floor=max(minimum,min(.65,item['score']-.12))
        for window,edge in cleaner_windows(item,duration):
            samples=collections.defaultdict(list)
            accepted=detect(refine,window,lambda *_:None,[templates[rid]],samples,floor)
            support=accepted+samples[rid]
            for key in (edge,) if edge else ('t','end'):
                at=item[key]
                nearby=[r for r in support if r['t']<item['end'] and r['end']>item['t'] and abs(r[key]-at)<=.5]
                if nearby:
                    chosen=min(nearby,key=lambda r:abs(r[key]-at))
                    item[key]=round(chosen[key],3)
                    if key=='t' and chosen.get('image'):item['image']=chosen['image']
    check()
    stat=source['path'].stat()
    if (stat.st_size,stat.st_mtime_ns)!=source['revision']:
        raise ValueError('The recording changed during the scan. Import it again before rescanning.')
    if missing:
        completed=[]
        for rid,path in missing.items():
            label,threshold=thresholds[rid]
            report=diagnostics.get(rid) or dict(label=label,threshold=threshold,score=None,time=None)
            report={**report,**monitor['counts'][rid]}
            entries[rid]=dict(groups=groups[rid],diagnostic=report,
                              diagnostic_start=monitor['diagnostic_start'].get(rid),
                              possible=monitor['possible'][rid])
            completed.append((path,entries[rid]))
        try:write_cleaner_cache(folder,completed)
        except OSError as exc:activity.emit('OpenCV',f'Could not cache scan results: {exc}','warning')
    # Restore the coarse scan's frame and reference ordering before merging.
    ordered=[(start,index,batch) for index,rid in enumerate(reference_ids)
             for start,batch in entries[rid]['groups']]
    ordered.sort(key=lambda item:item[:2])
    refined=sorted((region for _,_,batch in ordered for region in batch),key=lambda e:e['t'])
    possible=[region for region in refined if region.get('possible')]
    possible.extend(region for rid in reference_ids for region in entries[rid]['possible'])
    merged=[];last_by_label={}
    for region in refined:
        if region.get('possible'):continue
        prior=last_by_label.get(region['label'])
        if prior and prior['end']+.1>=region['t']:
            prior['end']=max(prior['end'],region['end'])
            prior['score']=max(prior['score'],region['score'])
        else:
            region=dict(region)
            merged.append(region);last_by_label[region['label']]=region
    reports=[entries[rid] for rid in reference_ids]
    # Exceptional stretches require a human check even when their visual
    # evidence stays strong. Never offer them to bulk removal.
    for region in merged:
        if region['end']-region['t']>45:
            region.update(possible=True,confidence='likely',reason='Unusually long match. Verify the full section before removal.')
            possible.append(region)
    merged=[region for region in merged if not region.get('possible')]
    merged,possible=cleaner_distinct_sections(merged,possible)
    accepted_by_ref=collections.Counter(region['reference'] for region in merged)
    return dict(negative_regions=merged,possible_regions=sorted(possible,key=lambda item:item['t']),
                diagnostics=[{**entry['diagnostic'],'sections':accepted_by_ref[rid]}
                             for rid,entry in zip(reference_ids,reports)],
                cached=not missing,elapsed=time.monotonic()-started)


def cleaner_test(studio,source,data):
    cv,np=vision()
    at=float(data['time'])
    if not 0<=at<=source['duration']:raise ValueError('Seek to a frame inside the recording.')
    preset=data.get('preset','balanced')
    if preset not in CLEANER_PRESETS:raise ValueError('Choose Fast, Balanced or Thorough.')
    sensitivity=float(data.get('sensitivity',0))
    if not -.12<=sensitivity<=.12:raise ValueError('Invalid sensitivity adjustment.')
    scale=min(1,CLEANER_PRESETS[preset][0]/max(source['width'],source['height']))
    w,h=[max(1,round(source[k]*scale)) for k in ('width','height')]
    templates=[];layouts={}
    with database(studio.DATA) as db:
        gid=data.get('profile')
        game=db.execute("SELECT settings FROM games WHERE id=?",(gid,)).fetchone()
        if game:
            default=json.loads(game[0])['threshold']
            for row in db.execute("SELECT * FROM refs WHERE game=? AND kind='negative' ORDER BY rowid",(gid,)):
                label,region,variants=prepare_template(row,w,h,True,layouts)
                threshold=cleaner_threshold(row['sensitivity'],default,sensitivity)
                templates.append((label,region,variants,row['id'],'negative',threshold))
    if not templates:raise ValueError('This profile has no Negative References.')
    seek=min(at,max(0,source['duration']-.000001))
    filters=(f'settb=AVTB,setpts=PTS-{round(seek*1_000_000)},'
             f'tpad=stop_mode=clone:stop_duration=1,fps=1:start_time=0:round=up:eof_action=pass,scale={w}:{h}:flags=area,format=gray')
    try:
        raw=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-copyts','-start_at_zero','-ss',f'{seek:.6f}',
            '-noaccurate_seek','-threads','2','-i',str(source['path']),'-map',f"0:{source['video_index']}",
            '-an','-vf',filters,'-frames:v','1','-threads','1','-f','rawvideo','pipe:1'],
            capture_output=True,timeout=12,check=True).stdout
    except subprocess.SubprocessError as exc:
        raise ValueError('FFmpeg could not examine the selected frame. Try seeking to a nearby frame.') from exc
    if len(raw)!=w*h:raise ValueError('No recording frame was found at this timestamp.')
    frame=np.frombuffer(raw,np.uint8).reshape(h,w)
    scores,locations,matches=cleaner_match_frame(cv,np,frame,templates,layouts,{'threshold':.86},cleaner_minimum(data))
    best=max(locations,key=scores.get) if locations else None
    return dict(time=at,matches=list(matches.values()),
                image=matching_frame(cv,np,frame,locations[best]) if best is not None else None)


def calibrate_reference(studio,data):
    """Score a labeled example with the same evidence used during a scan."""
    cv,_=vision()
    image=decode(base64.b64decode(data.get('image',''),validate=True))
    h,w=image.shape[:2]
    preset=data.get('preset','balanced')
    width=CLEANER_PRESETS.get(preset,CLEANER_PRESETS['balanced'])[0]
    scale=min(1,width/max(w,h))
    w,h=max(1,round(w*scale)),max(1,round(h*scale))
    with database(studio.DATA) as db:
        row=db.execute("SELECT refs.*, games.settings FROM refs JOIN games ON games.id=refs.game "
                       "WHERE refs.id=? AND refs.game=? AND refs.kind='negative'",
                       (data.get('reference'),data.get('profile'))).fetchone()
    if row is None:raise ValueError('Save this negative reference before calibrating it.')
    layouts={}
    label,roi,variants=prepare_template(row,w,h,True,layouts)
    options=json.loads(row['settings'])
    threshold=cleaner_threshold(row['sensitivity'],options['threshold'])
    frame=cv.resize(cv.cvtColor(image,cv.COLOR_BGR2GRAY),(w,h),interpolation=cv.INTER_AREA)
    _,np=vision()
    _,_,matches=cleaner_match_frame(cv,np,frame,[(label,roi,variants,row['id'],'negative',threshold)],layouts,options,cleaner_minimum({}))
    return next(iter(matches.values()))


def test_reference(studio,source,data):
    cv,np=vision()
    timestamp=float(data['time'])
    if not 0<=timestamp<source['duration']:raise ValueError('Seek to a frame inside the recording.')
    preset=data.get('preset','balanced')
    width=CLEANER_PRESETS.get(preset,CLEANER_PRESETS['balanced'])[0]
    scale=min(1,width/max(source['width'],source['height']))
    w,h=[max(1,round(source[k]*scale)) for k in ('width','height')]
    crop,roi=rectangle(data['crop']),rectangle(data['region'])
    image=decode(base64.b64decode(data['image'],validate=True))
    variants=template_variants(image,crop,w,h,True)
    output=studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-ss',str(timestamp),'-i',str(source['path']),
        '-map',f"0:{source['video_index']}",'-frames:v','1','-an','-vf',f'scale={w}:{h}:flags=area,format=gray',
        '-threads','1','-f','rawvideo','pipe:1'],capture_output=True,timeout=15,check=True).stdout
    if len(output)!=w*h:raise ValueError('Could not decode the selected recording frame.')
    frame=np.frombuffer(output,np.uint8).reshape(h,w)
    score,location=match_variants(cv,frame,roi,variants)
    if location is None:raise ValueError('The reference crop does not fit inside its scan region.')
    return dict(score=score,time=timestamp,image=matching_frame(cv,np,frame,location))

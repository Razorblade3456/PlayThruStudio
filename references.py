"""Local game profiles, screenshots and streaming HUD recognition."""
import base64
import collections
import contextlib
import json
import os
import sqlite3
import uuid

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
        db.execute("CREATE TABLE IF NOT EXISTS prefs(active TEXT)")
        if not db.execute("SELECT 1 FROM prefs").fetchone():
            db.execute("INSERT INTO prefs VALUES ('general')")
            db.execute("INSERT INTO games VALUES ('valorant','Valorant',?)", (json.dumps(DEFAULTS),))
        yield db


def state(db):
    games = []
    for g in db.execute("SELECT * FROM games ORDER BY name COLLATE NOCASE"):
        refs = [dict(r) for r in db.execute("SELECT id,label,crop,region FROM refs WHERE game=? ORDER BY rowid", (g['id'],))]
        for r in refs:
            for key in ('crop','region'):
                r[key] = json.loads(r[key])
        games.append(dict(id=g['id'], name=g['name'], settings=json.loads(g['settings']), refs=refs))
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
    elif action=='settings':
        threshold,before,after = (float(data[k]) for k in ('threshold','before','after'))
        if not (.5<=threshold<=1 and 0<=before<=180 and 0<=after<=180 and .25<=before+after<=180):
            raise ValueError("Use a threshold of 0.50–1 and a total clip length of 0.25–180 seconds.")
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
            db.execute("INSERT INTO refs VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label,crop=excluded.crop,region=excluded.region,thumb=excluded.thumb",(rid or uuid.uuid4().hex,gid,label,json.dumps(crop),json.dumps(region),raw,thumb))
    else:
        raise ValueError("Unknown library action.")
    return state(db)


def prepare(db, gid, width, height):
    cv,_ = vision()
    game = db.execute("SELECT settings FROM games WHERE id=?", (gid,)).fetchone()
    if not game:
        raise ValueError("Unknown game profile.")
    templates = []
    for row in db.execute("SELECT * FROM refs WHERE game=?", (gid,)):
        try:
            image = decode(row['image'])
            patch = cv.cvtColor(section(image,json.loads(row['crop'])),cv.COLOR_BGR2GRAY)
            variants = []
            for factor in (.85,1,1.15):
                w = round(width/image.shape[1]*patch.shape[1]*factor)
                h = round(height/image.shape[0]*patch.shape[0]*factor)
                if min(w,h)>=4:
                    resized=cv.resize(patch,(w,h),interpolation=cv.INTER_AREA)
                    if resized.std()>=4:
                        variants.append(resized)
            if not variants:
                raise ValueError("Crop is too small at the scan resolution.")
            templates.append((row['label'],json.loads(row['region']),variants))
        except (ValueError,cv.error) as exc:
            raise ValueError(f"Reference '{row['label']}': {exc} Edit or remove it in the library.") from exc
    if not templates:
        raise ValueError("This profile has no references. Add one or switch to General Mode.")
    return json.loads(game[0]),templates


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


def scan(studio,s,prepared,count,audio,progress,include_presence=False,scopes=None):
    cv,np = vision()
    opts,templates,w,h=prepared
    fps=5
    events=[]
    visible=set()
    open_events={}
    def frames(pipe):
        import activity
        activity.stage('OpenCV','Matching reference images in successive frames')
        i=0;last_image=-5
        while True:
            raw=studio.exact_read(pipe,w*h)
            if len(raw)!=w*h:
                break
            frame=np.frombuffer(raw,np.uint8).reshape(h,w)
            best={}
            for label,rect,variants in templates:
                roi=section(frame,rect)
                for patch in variants:
                    if any(a>b for a,b in zip(patch.shape,roi.shape)):
                        continue
                    score=cv.minMaxLoc(cv.matchTemplate(roi,patch,cv.TM_CCOEFF_NORMED))[1]
                    best[label]=max(best.get(label,0),score)
            for label,score in best.items():
                if score>=opts['threshold'] and label not in visible:
                    events.append(dict(t=min(i/fps,s['duration']),label=label,score=round(score,4)))
                    activity.emit('OpenCV',f'{label} · {i/fps:.2f}s · {score:.0%} similarity','highlight')
                    if i-last_image>=fps*3:
                        sample=cv.resize(frame,(256,max(1,round(h*256/w))),interpolation=cv.INTER_AREA)
                        ok,encoded=cv.imencode('.jpg',sample)
                        if ok:activity.emit('OpenCV',f'{label} matched at {i/fps:.2f}s','frame',image=base64.b64encode(encoded).decode())
                        last_image=i
                    visible.add(label)
                    if include_presence:open_events[label]=events[-1]
                elif score<opts['threshold']-.06:
                    visible.discard(label)
                    if label in open_events:open_events.pop(label)['end']=min(i/fps,s['duration'])
            if i%10==0:
                progress(min(86,2+84*i/fps/s['duration']),f'Scanning HUD · {len(events)} events')
            i+=1
        for event in open_events.values():event['end']=min(i/fps,s['duration'])
    studio.ff_stream(['-i',str(s['path']),'-map',f"0:{s['video_index']}",'-an','-vf',f'fps={fps},scale={w}:{h}:flags=area,format=gray','-threads','1','-f','rawvideo','pipe:1'],frames)
    import cinematics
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
    return dict(clips=clips,events=events,timeline=[],audio_used=bool(signal and audio is not None))


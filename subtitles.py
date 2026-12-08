"""Clip-scoped subtitle storage, detection and ASS export."""
import activity
import base64
from contextlib import closing
from difflib import SequenceMatcher
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading


DEFAULT_STYLE=dict(size=6,color='#ffffff',position=50,animation='pop',font='Arial',outline=7.5,outline_color='#000000')
FONTS=('Arial','Segoe UI','Tahoma','Verdana')


def key(source,start,end):
    path=Path(source['path']).resolve()
    stat=path.stat()
    return hashlib.sha256(f'{path}|{stat.st_size}|{stat.st_mtime_ns}|{source["video_index"]}|{start:.3f}|{end:.3f}'.encode()).hexdigest()


def validate(d,duration):
    style=d.get('style',{})
    if not isinstance(style,dict):raise ValueError('Invalid subtitle appearance.')
    style={**DEFAULT_STYLE,**style}
    size=float(style['size']);position=float(style['position']);color=str(style['color'])
    animation=style['animation'];font=style['font']
    outline=float(style['outline']);outline_color=str(style['outline_color'])
    if not (2<=size<=12 and 15<=position<=85 and re.fullmatch(r'#[0-9a-fA-F]{6}',color) and animation in ('pop','none')
            and font in FONTS and 0<=outline<=20 and re.fullmatch(r'#[0-9a-fA-F]{6}',outline_color)):
        raise ValueError('Choose a valid subtitle font, size, colors, outline, position and animation.')
    words=d.get('words',[])
    if not isinstance(words,list) or len(words)>3000:raise ValueError('Too many subtitle words.')
    cleaned=[]
    for i,word in enumerate(words,1):
        try:
            text=str(word['text']).strip()
            a,b=float(word['start']),float(word['end'])
        except (KeyError,TypeError,ValueError):raise ValueError(f'Enter valid text and times for word {i}.')
        if not 1<=len(text)<=100 or any(ch.isspace() or ord(ch)<32 for ch in text):
            raise ValueError(f'Enter a single word for row {i}.')
        if not (0<=a<b<=duration+.0006 and b-a>=.009):
            raise ValueError(f'Word {i} must have a start and end inside the clip.')
        cleaned.append(dict(text=text,start=round(a,3),end=min(duration,round(b,3))))
    cleaned.sort(key=lambda x:x['start'])
    if any(a['end']>b['start'] for a,b in zip(cleaned,cleaned[1:])):
        raise ValueError('Word times cannot overlap.')
    return dict(words=cleaned,style=dict(size=size,position=position,color=color,animation=animation,font=font,
                                        outline=outline,outline_color=outline_color))


def project(root,source,start,end,data=None):
    root.mkdir(parents=True,exist_ok=True)
    id=key(source,start,end)
    with closing(sqlite3.connect(root/'subtitles.sqlite3',timeout=10)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS clips(id TEXT PRIMARY KEY,document TEXT NOT NULL)')
        if data is not None:
            doc=validate(data,end-start)
            db.execute('INSERT OR REPLACE INTO clips VALUES (?,?)',(id,json.dumps(doc,ensure_ascii=False)))
            return doc
        row=db.execute('SELECT document FROM clips WHERE id=?',(id,)).fetchone()
    if row:
        document=json.loads(row[0]);document['style']={**DEFAULT_STYLE,**document['style']}
        return document
    return dict(words=[],style=preferred_style(root))


def preferred_style(root,style=None):
    root.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/'subtitles.sqlite3',timeout=10)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS preferences(id INTEGER PRIMARY KEY,style TEXT NOT NULL)')
        if style is not None:
            checked=validate(dict(style=style),0)['style']
            db.execute('INSERT OR REPLACE INTO preferences VALUES (1,?)',(json.dumps(checked),))
            return checked
        row=db.execute('SELECT style FROM preferences WHERE id=1').fetchone()
        return {**DEFAULT_STYLE,**json.loads(row[0])} if row else DEFAULT_STYLE.copy()


def normalized_words(words,duration):
    result=[]
    for text,a,b in sorted(words,key=lambda x:x[1]):
        tokens=text.split()
        if not tokens or not math.isfinite(a) or not math.isfinite(b):continue
        a=max(0,min(duration,a));b=max(a,min(duration,b))
        for i,token in enumerate(tokens):
            left=round(a+(b-a)*i/len(tokens),3)
            right=min(duration,round(a+(b-a)*(i+1)/len(tokens),3))
            if result:left=max(left,result[-1]['end'])
            if right-left>=.01:result.append(dict(text=token[:100],start=left,end=right))
    return result


def tesseract_path():
    for path in (shutil.which('tesseract'),
                 Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Tesseract-OCR/tesseract.exe',
                 Path.home()/'AppData/Local/Programs/Tesseract-OCR/tesseract.exe'):
        if path and Path(path).is_file():return str(path)
    raise ValueError('Install Tesseract OCR for Screen Detection. See the subtitle setup in README.txt.')


def region(value):
    if not isinstance(value,(list,tuple)):raise ValueError('Draw a region around the subtitles first.')
    try:x,y,w,h=map(float,value)
    except (ValueError,TypeError):raise ValueError('Draw a region around the subtitles first.')
    if not (x>=0 and y>=0 and w>=.01 and h>=.01 and x+w<=1.00001 and y+h<=1.00001):
        raise ValueError('Draw a region inside the video frame.')
    return x,y,w,h


def read_text(studio,exe,image,psm=6):
    import cv2
    ok,png=cv2.imencode('.png',image)
    if not ok:raise ValueError('Could not prepare a frame for OCR.')
    cmd=[exe,'stdin','stdout','-l','eng','--psm',str(psm),'tsv']
    try:
        p=studio.run_cmd(cmd,input=png.tobytes(),capture_output=True,timeout=12,
                         env={**os.environ,'OMP_THREAD_LIMIT':'1'})
    except subprocess.TimeoutExpired as exc:raise ValueError('Tesseract timed out. Try a tighter subtitle region.') from exc
    if p.returncode:
        raise ValueError('Tesseract could not read the frame. Check that English language data is installed.')
    words=[]
    for line in p.stdout.decode('utf-8','replace').splitlines()[1:]:
        cols=line.split('\t',11)
        if len(cols)==12 and cols[11].strip() and float(cols[10])>=25:words.append(cols[11].strip())
    text=' '.join(words)
    return text if any(c.isalnum() for c in text) else ''


def screen(studio,s,start,end,rect,progress):
    import cv2
    import numpy as np
    exe=tesseract_path()
    x,y,rw,rh=region(rect)
    x,y=int(x*s['width']),int(y*s['height'])
    cw=max(1,min(s['width']-x,round(rw*s['width'])))
    ch=max(1,min(s['height']-y,round(rh*s['height'])))
    scale=min(2,850/cw,280/ch)
    w,h=max(2,round(cw*scale)),max(2,round(ch*scale))
    fps=4;duration=end-start
    cues=[]
    def equivalent(a,b):
        aa=' '.join(a.casefold().split());bb=' '.join(b.casefold().split())
        return aa==bb or (min(len(aa),len(bb))>=12 and SequenceMatcher(None,aa,bb).ratio()>=.94)
    def read(pipe):
        previous=None;raw_text='';current='';onset=0.;pending=None;count=0
        while True:
            raw=studio.exact_read(pipe,w*h)
            if len(raw)!=w*h:break
            t=count/fps;count+=1
            frame=np.frombuffer(raw,np.uint8).reshape(h,w)
            mask=cv2.compare(frame,205,cv2.CMP_GT)
            if previous is None or cv2.mean(cv2.absdiff(previous,mask))[0]>.75 or count%8==0:
                if count==1:activity.stage('Tesseract OCR','Reading text from the selected screen region')
                raw_text=read_text(studio,exe,frame)
                previous=mask
            if equivalent(current,raw_text):pending=None
            elif pending and equivalent(pending[0],raw_text):
                text,change=pending
                if current:cues.append((current,onset,change))
                current=text;onset=change;pending=None
                activity.emit('Tesseract OCR',f'{change:.2f}s · {text or "Subtitle disappeared"}','transcript' if text else 'detail')
                if text:
                    ok,image=cv2.imencode('.jpg',frame)
                    if ok:activity.emit('Tesseract OCR',f'Subtitle frame at {t:.2f}s','frame',image=base64.b64encode(image).decode())
            else:pending=(raw_text,t)
            if count%4==0:progress(min(98,4+94*t/duration),'Reading the selected screen region')
        if current:cues.append((current,onset,duration))
    progress(4,'Reading the selected screen region')
    studio.ff_stream(['-ss',str(start),'-threads','2','-i',str(s['path']),'-map',f"0:{s['video_index']}",
                      '-an','-t',str(duration),'-vf',f'format=gray,crop={cw}:{ch}:{x}:{y}:exact=1,fps={fps},scale={w}:{h}',
                      '-threads','1','-pix_fmt','gray','-f','rawvideo','pipe:1'],read)
    return normalized_words(cues,duration)


def whisper(studio,s,start,end,audio,folder,progress):
    if audio is None:raise ValueError('Select an audio track for Whisper transcription.')
    model_path=folder/'whisper-small'
    if not (model_path/'model.bin').is_file():
        raise ValueError('Install Whisper Small in AI Setup before using Audio Detection.')
    request=dict(path=str(s['path']),start=start,end=end,audio=audio,model=str(model_path),ffmpeg=studio.tool('ffmpeg'))
    progress(12,'Transcribing the selected clip with Whisper')
    with tempfile.TemporaryFile() as err, studio.child(
        [sys.executable,'-u',str(Path(__file__).resolve()),'whisper'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,
        text=True,encoding='utf-8',
        env={**os.environ,'HF_HUB_OFFLINE':'1','PYTHONIOENCODING':'utf-8'}
    ) as p, p.stdout:
        expired=threading.Event()
        def timeout():
            if p.poll() is None:
                expired.set()
                p.kill()
        timer=threading.Timer(900,timeout)
        timer.start()
        words=None
        try:
            p.stdin.write(json.dumps(request))
            p.stdin.close()
            for line in p.stdout:
                message=json.loads(line)
                if 'activity' in message:
                    event=message['activity']
                    activity.emit(**event)
                    if 'position' in event:progress(min(97,12+85*event['position']/(end-start)),'Transcribing selected dialogue')
                elif 'words' in message:words=message['words']
            if p.wait() or words is None:
                if expired.is_set():raise ValueError('Whisper timed out. Try a shorter clip.')
                err.seek(0)
                raise ValueError(err.read().decode('utf-8','replace').strip() or 'Whisper could not transcribe this clip.')
        finally:
            timer.cancel()
            if p.poll() is None:p.kill()
    return words


def whisper_worker(d):
    import numpy as np
    try:from faster_whisper import WhisperModel
    except ImportError as exc:raise ValueError('Install the optional Whisper packages using SETUP_AI_WINDOWS.bat. Ollama is optional.') from exc
    command=[d['ffmpeg'],'-hide_banner','-nostdin','-v','error','-ss',str(d['start']),'-threads','2','-i',d['path'],
             '-t',str(d['end']-d['start']),'-map',f"0:{d['audio']}",'-vn','-ac','1','-ar','16000','-f','s16le','pipe:1']
    activity.stage('FFmpeg','Extracting audio for the selected clip')
    p=subprocess.run(command,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:raise ValueError('FFmpeg could not read the selected audio track.')
    wave=np.frombuffer(p.stdout,'<i2').astype(np.float32)/32768
    if not len(wave) or np.max(np.abs(wave))<.0001:return []
    model=WhisperModel(d['model'],device='cpu',compute_type='int8',cpu_threads=3,num_workers=1,local_files_only=True)
    activity.stage('Whisper','Decoding dialogue and word timestamps')
    seq,_=model.transcribe(wave,beam_size=1,vad_filter=True,condition_on_previous_text=False,word_timestamps=True)
    words=[]
    for seg in seq:
        activity.emit('Whisper',f'{seg.start:.2f}–{seg.end:.2f}s · {seg.text.strip()}','transcript',position=float(seg.end))
        words.extend((w.word,w.start,w.end) for w in (seg.words or []))
    return normalized_words(words,d['end']-d['start'])


def generate(studio,s,data,progress):
    a,b,_,_,audio=studio.render_options(s,data)
    method=data.get('method')
    from ai_analysis import Cache
    folder=Path(studio.ai_local.preferences(studio.DATA)['storage'])
    if method=='ocr':
        rect=region(data.get('region'))
        identity=json.dumps(rect)
        model=tesseract_path()
        stamp=Path(model).stat().st_mtime_ns
        compute=lambda:screen(studio,s,a,b,rect,progress)
    elif method=='whisper':
        if audio is None:raise ValueError('Select an audio track for Whisper transcription.')
        identity=str(audio)
        model=folder/'whisper-small'/'model.bin'
        stamp=model.stat().st_mtime_ns if model.is_file() else 0
        compute=lambda:whisper(studio,s,a,b,audio,folder,progress)
    else:raise ValueError('Select a subtitle detection method.')
    with closing(Cache(folder,s)) as cache:
        words=cache.get(f'subtitle/v1/{method}/{a:.6f}/{b:.6f}/{identity}/{stamp}',compute,{'type':'array'})
        return {'words':words}


def snapshot(studio,s,a,b,relative=None):
    t=(b-a)/2 if relative is None else float(relative)
    if not 0<=t<b-a:raise ValueError('Choose a frame time inside this clip.')
    cmd=[studio.tool('ffmpeg'),'-hide_banner','-nostdin','-v','error','-ss',str(a+t),'-i',str(s['path']),
         '-map',f"0:{s['video_index']}",'-frames:v','1','-vf','scale=800:560:force_original_aspect_ratio=decrease:force_divisible_by=2','-an','-c:v','mjpeg','-threads','1','-f','image2pipe','pipe:1']
    p=studio.run_cmd(cmd,capture_output=True,timeout=20)
    if p.returncode or not p.stdout:raise ValueError('Unable to show a frame from the selected clip.')
    return {'image':base64.b64encode(p.stdout).decode()}


def ass_time(seconds):
    hours,rem=divmod(round(seconds*100),360000)
    minutes,rem=divmod(rem,6000)
    sec,centi=divmod(rem,100)
    return f'{hours}:{minutes:02d}:{sec:02d}.{centi:02d}'


def ass(doc,w,h):
    style={**DEFAULT_STYLE,**doc['style']}
    color=style['color'][1:]
    bgr=color[4:6]+color[2:4]+color[:2]
    size=round(h*style['size']/100)
    outline=round(size*style['outline']/100,2)
    edge=style['outline_color'][1:]
    edge=edge[4:6]+edge[2:4]+edge[:2]
    y=round(h*style['position']/100)
    header=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Caption,{style['font']},{size},&H00{bgr},&H00{bgr},&H00{edge},&H00000000,-1,0,0,0,100,100,0,0,1,{outline},0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events=[]
    for word in doc['words']:
        text=word['text'].translate(str.maketrans({'{':'｛','}':'｝','\\':'＼'}))
        start,end=ass_time(word['start']),ass_time(word['end'])
        if end==start:continue
        anim=r'\fscx88\fscy88\t(0,55,\fscx105\fscy105)\t(55,135,\fscx100\fscy100)' if style['animation']=='pop' else ''
        events.append(f'Dialogue: 0,{start},{end},Caption,,0,0,0,,{{\\pos({w//2},{y}){anim}}}{text}')
    return header+'\n'.join(events)+'\n'


if __name__=='__main__':
    try:
        with activity.capture(lambda event:print(json.dumps({'activity':event}),flush=True)):
            print(json.dumps({'words':whisper_worker(json.load(sys.stdin))}))
    except Exception as exc:
        print(str(exc) or 'Whisper could not transcribe this clip.',file=sys.stderr)
        sys.exit(1)


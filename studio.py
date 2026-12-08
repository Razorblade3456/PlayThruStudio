"""PlayThru Studio — local-only gameplay clip editor (Python 3.10+)."""
from __future__ import annotations
import activity
import subtitles
import ai_local
import ai_worker
import references
import argparse, array, collections, contextlib, json, math, mimetypes, os, re, secrets, shutil, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('PLAYTHRU_DATA', str(Path.home() / 'PlayThruStudio')))
CACHE = DATA / 'cache'
EXPORTS = DATA / 'exports'
TOKEN = secrets.token_hex(24)
LOCK = threading.RLock()
JOBS = {}
CANCEL_AI = {}
AI_JOB_HISTORY = collections.deque()
AI_REQUESTS = {}
SOURCES = {}
MEDIA = {}
BUSY = threading.Lock()
TOOLS = {}
CREATE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def tool(name):
    if name in TOOLS: return TOOLS[name]
    for folder in (ROOT / 'bin', ROOT / 'ffmpeg' / 'bin'):
        p = folder / (name + ('.exe' if os.name == 'nt' else ''))
        if p.is_file(): TOOLS[name] = str(p); return str(p)
    p = shutil.which(name)
    if not p and os.name=='nt':
        packages=Path.home()/'AppData/Local/Microsoft/WinGet/Packages'
        found=sorted(packages.glob(f'Gyan.FFmpeg_*/*/bin/{name}.exe'),key=lambda f:f.stat().st_mtime,reverse=True)
        if found: p=str(found[0])
    if not p: raise ValueError(f'{name} not found. Install FFmpeg and restart PlayThru Studio.')
    TOOLS[name] = p
    return p


def run_cmd(args, **kwargs):
    return subprocess.run(args, creationflags=CREATE_FLAGS, **kwargs)


def probe(path):
    p = run_cmd([tool('ffprobe'), '-v','error','-show_format','-show_streams','-of','json',str(path)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode: raise ValueError('Cannot read video: ' + p.stderr[-700:])
    d = json.loads(p.stdout)
    videos = [s for s in d.get('streams',[]) if s.get('codec_type') == 'video' and not s.get('disposition',{}).get('attached_pic')]
    if not videos: raise ValueError('No video stream found.')
    v = videos[0]
    duration = float(d.get('format',{}).get('duration') or v.get('duration') or 0)
    if not math.isfinite(duration) or duration <= 0: raise ValueError('Recording has no readable duration. Try remuxing it in OBS.')
    audios = [{'index':s['index'],'codec':s.get('codec_name',''), 'channels':s.get('channels',0), 'title':s.get('tags',{}).get('title') or s.get('tags',{}).get('language') or ''} for s in d['streams'] if s.get('codec_type')=='audio']
    try:
        a,b = v.get('avg_frame_rate','0/1').split('/'); fps = round(float(a)/float(b),2)
    except (ValueError,ZeroDivisionError): fps = 0
    return {'name':Path(path).name,'duration':duration,'width':v['width'],'height':v['height'],'fps':fps,'video_index':v['index'],'audio':audios,'codec':v.get('codec_name','')}


def import_source(path):
    p = Path(path).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() not in ('.mp4','.mkv','.mov','.webm','.m4v'):
        raise ValueError('Choose an existing MP4, MKV, MOV, M4V or WebM recording.')
    info = probe(p); sid = uuid.uuid4().hex
    with LOCK: SOURCES[sid] = {'path':p, **info}
    return {'id':sid, **info}


def source_for(sid):
    with LOCK: s = SOURCES.get(sid)
    if not s: raise ValueError('Import a recording first.')
    return s


def audio_for(s, value):
    if value is None or value == '': return s['audio'][0]['index'] if s['audio'] else None
    if value == 'none': return None
    try: idx = int(value)
    except (ValueError, TypeError): raise ValueError('Invalid audio track.')
    if idx not in [a['index'] for a in s['audio']]: raise ValueError('Invalid audio track.')
    return idx


def exact_read(stream, n):
    parts = bytearray()
    while len(parts)<n:
        chunk=stream.read(n-len(parts))
        if not chunk: break
        parts.extend(chunk)
    return bytes(parts)


def ff_stream(args, process):
    activity.stage('FFmpeg','Decoding audio samples' if '-vn' in args else 'Decoding video frames')
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen([tool('ffmpeg'),'-hide_banner','-nostdin','-v','error',*args], stdout=subprocess.PIPE, stderr=err, creationflags=CREATE_FLAGS)
        try:
            process(p.stdout)
            p.stdout.close()
            rc=p.wait()
            if rc:
                err.seek(0); raise ValueError('FFmpeg analysis failed: '+err.read().decode('utf-8','replace')[-900:])
        finally:
            if p.poll() is None: p.kill(); p.wait()
            if p.stdout and not p.stdout.closed: p.stdout.close()


def percentile(vals, q):
    a=sorted(vals); return a[min(len(a)-1,int((len(a)-1)*q))] if a else 0


def normalize(vals, floor):
    lo=percentile(vals,.2); hi=percentile(vals,.95)
    span=max(hi-lo,floor)
    return [max(0,min(1,(x-lo)/span)) for x in vals]


def analyze(s, seconds=45, count=6, audio=None, progress=lambda *a:None, signals_only=False, signal_details=False):
    dur=s['duration']; n=max(1,math.ceil(dur)); fps=3; w,h=96,54
    motion=[0.0]*n; scene=[0.0]*n; power=[0.0]*n
    def video_pipe(pipe):
        last=None; hist_last=None; i=0
        while True:
            frame=exact_read(pipe,w*h)
            if len(frame)!=w*h: break
            sec=min(n-1,i//fps)
            hist=[0]*16
            for pixel in frame: hist[pixel>>4]+=1
            if last is not None:
                diff=sum(abs(a-b) for a,b in zip(frame,last))/(w*h*255)
                hd=sum(abs(a-b) for a,b in zip(hist,hist_last))/(2*w*h)
                motion[sec]=max(motion[sec],diff)
                scene[sec]=max(scene[sec],min(1, max(0,diff-.12)*2 + max(0,hd-.18)))
            last=frame; hist_last=hist; i+=1
            if i%30==0: progress(min(65,5+60*i/(fps*dur)),'Scanning movement and visual transitions')
    progress(2,'Scanning movement and visual transitions')
    ff_stream(['-i',str(s['path']),'-map',f"0:{s['video_index']}",'-an','-vf',f'fps={fps},scale={w}:{h}:flags=fast_bilinear,format=gray','-threads','1','-f','rawvideo','pipe:1'],video_pipe)
    if audio is not None:
        def audio_pipe(pipe):
            i=0
            while True:
                raw=exact_read(pipe,16000)
                if not raw: break
                raw=raw[:len(raw)//2*2]; a=array.array('h'); a.frombytes(raw)
                if sys.byteorder!='little': a.byteswap()
                if a and i<n: power[i]=math.sqrt(sum(x*x for x in a)/len(a))/32768
                i+=1
                if i%10==0: progress(min(93,65+28*i/dur),'Scanning audio intensity')
        progress(65,'Scanning audio intensity')
        ff_stream(['-i',str(s['path']),'-map',f'0:{audio}','-vn','-ac','1','-ar','8000','-f','s16le','pipe:1'],audio_pipe)
    m=normalize(motion,.035); c=normalize(scene,.12); a=normalize(power,.035)
    weight=(.48,.22,.30) if audio is not None else (.68,.32,0)
    scores=[weight[0]*x+weight[1]*y+weight[2]*z for x,y,z in zip(m,c,a)]
    if signal_details: return dict(general=scores,motion=m,scene=c,audio=a,power=power)
    if signals_only: return scores
    return rank_signals(dict(general=scores,motion=m,scene=c,audio=a),dur,seconds,count,audio,progress)


def rank_signals(signals,dur,seconds,count,audio=None,progress=lambda *a:None):
    scores,m,c,a=(signals[key] for key in ('general','motion','scene','audio'))
    n=len(scores)
    activity.stage('Python','Ranking highlight candidates from the measured activity')
    seconds=min(float(seconds),dur); stride=max(1,round(seconds/6)); max_start=max(0,dur-seconds)
    starts=sorted(set([float(x) for x in range(0, max(1,math.floor(max_start)+1),stride)]+[max_start]))
    def metrics(st):
        i=int(st); j=min(n,max(i+1,math.ceil(st+seconds))); seg=scores[i:j]
        avg=lambda x: sum(x[i:j])/(j-i)
        strength=.72*avg(scores)+.28*percentile(seg,.9)
        sig={'Motion':avg(m),'Scene change':avg(c),'Audio':avg(a)}
        return strength,sig
    ranked=sorted([(metrics(st),st) for st in starts],key=lambda x:(-x[0][0],x[1])); selected=[]
    for (score,sig),st in ranked:
        if any(max(0,min(st+seconds,x['end'])-max(st,x['start']))>seconds*.25 for x in selected): continue
        reasons=[k for k,v in sorted(sig.items(),key=lambda x:-x[1]) if v>=.12][:2]
        selected.append({'start':round(st,3),'end':round(st+seconds,3),'score':round(score*100),'reasons':reasons or ['Low signal / review manually']})
        activity.emit('Python',f'Highlight {st:.2f}–{st+seconds:.2f}s · score {round(score*100)}','highlight')
        if len(selected)>=count: break
    # Compact timeline (max 180 points), not probabilities.
    step=max(1,math.ceil(n/180)); timeline=[{'t':i,'score':round(max(scores[i:i+step])*100)} for i in range(0,n,step)]
    progress(99,'Ranking candidate clips')
    return {'clips':selected,'timeline':timeline,'audio_used':audio is not None,'low_signal':max(scores,default=0)<.18}


def render_options(s, data):
    try: start=float(data['start']); end=float(data['end'])
    except (KeyError,ValueError,TypeError): raise ValueError('Enter valid start and end times.')
    if not all(map(math.isfinite,(start,end))) or start<0 or end> s['duration']+.005 or end<=start or end-start<.25: raise ValueError('Clip must be at least 0.25 seconds and within the recording.')
    end=min(end,s['duration'])
    if end-start>180: raise ValueError('Version 1 supports clips up to 3 minutes.')
    layout=data.get('layout','horizontal'); framing=data.get('framing','fit')
    if layout not in ('horizontal','vertical') or framing not in ('fit','crop'): raise ValueError('Invalid framing.')
    return start,end,layout,framing,audio_for(s,data.get('audio'))


def render(s,data,preview=False,progress=lambda *a:None):
    start,end,layout,framing,audio=render_options(s,data); duration=end-start
    if preview: w,h=(540,960) if layout=='vertical' else (960,540)
    else: w,h=(1080,1920) if layout=='vertical' else (1920,1080)
    if framing=='crop': vf=f'scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h},setsar=1'
    else: vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'
    folder=CACHE if preview else EXPORTS; folder.mkdir(parents=True,exist_ok=True)
    mid=uuid.uuid4().hex; name=re.sub(r'[^\w.-]+','_',Path(s['name']).stem,flags=re.ASCII).strip('._')[:60] or 'gameplay'
    final=folder/(f'preview_{mid}.mp4' if preview else f'{name}_{int(start):06d}_{layout}_{mid[:8]}.mp4')
    tmp=final.with_suffix('.partial.mp4')
    args=[tool('ffmpeg'),'-hide_banner','-nostdin','-v','error','-y','-ss',f'{start:.6f}','-i',str(s['path']),'-t',f'{duration:.6f}','-map',f"0:{s['video_index']}"]
    subtitle_doc=subtitles.project(DATA,s,start,end) if data.get('subtitle_enabled') is True else None
    burn=bool(subtitle_doc and subtitle_doc['words'])
    if burn: vf+=',ass=captions.ass'
    if audio is None: args+=['-an']
    else: args+=['-map',f'0:{audio}','-c:a','aac','-b:a','192k' if preview else '256k','-ac','2']
    args+=['-vf',vf,'-filter_threads','2','-c:v','libx264','-threads','4','-preset','ultrafast' if preview else 'fast','-crf','26' if preview else '18','-pix_fmt','yuv420p']
    if preview: args+=['-r','30']
    args+=['-movflags','+faststart','-progress','pipe:1','-nostats',str(tmp.resolve())]
    activity.stage('FFmpeg',f'Encoding {layout} {"preview" if preview else "export"} · {w} × {h}')
    progress(1,'Encoding preview' if preview else 'Encoding high-quality MP4')
    try:
        with (tempfile.TemporaryDirectory(dir=folder) if burn else contextlib.nullcontext()) as work, tempfile.TemporaryFile() as err:
            if burn: (Path(work)/'captions.ass').write_text(subtitles.ass(subtitle_doc,w,h),encoding='utf-8-sig')
            p=subprocess.Popen(args,cwd=work,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',errors='replace',creationflags=CREATE_FLAGS)
            try:
                for line in p.stdout:
                    if line.startswith('out_time_us='):
                        try: progress(min(99,max(1,float(line.split('=',1)[1])/1e6/duration*100)), 'Encoding preview' if preview else 'Encoding high-quality MP4')
                        except ValueError: pass
                if p.wait():
                    err.seek(0); raise ValueError('Video export failed: '+err.read().decode('utf-8','replace')[-1200:])
            finally:
                if p.poll() is None: p.kill(); p.wait()
                p.stdout.close()
        if not tmp.is_file() or tmp.stat().st_size==0: raise ValueError('FFmpeg produced no output.')
        actual=probe(tmp)
        if (actual['width'],actual['height'])!=(w,h) or abs(actual['duration']-duration)>max(.25,2/max(s['fps'],1)) or (audio is not None and not actual['audio']): raise ValueError('Output verification failed.')
        tmp.replace(final)
    finally:
        if tmp.exists(): tmp.unlink()
    with LOCK: MEDIA[mid]=final
    return {'media':mid,'name':final.name,'path':str(final),'duration':actual['duration'],'width':w,'height':h,'size':final.stat().st_size}


def start_job(kind, data, previous=None):
    s=source_for(data.get('source'))
    if kind=='ai':
        opts=ai_local.options(data)
        packages=ai_local.AI_PACKAGES
        if opts['preset']!='Deep Analysis':packages={k:v for k,v in packages.items() if k!='scenedetect'}
        ai_local.require_packages(packages)
        audio=audio_for(s,data.get('audio'))
        cancel=threading.Event()
    elif kind=='analyze':
        try: seconds=int(data.get('seconds',45)); count=int(data.get('count',6))
        except (ValueError,TypeError): raise ValueError('Invalid scan settings.')
        if seconds not in (30,45,60) or not 1<=count<=12: raise ValueError('Invalid scan settings.')
        audio=audio_for(s,data.get('audio'))
        prepared=None
        profile=data.get('profile','general')
        if profile!='general':
            ratio=min(1,960/max(s['width'],s['height']))
            w,h=[max(1,round(s[k]*ratio)) for k in ('width','height')]
            with references.database(DATA) as db:
                opts,templates=references.prepare(db,profile,w,h)
            prepared=(opts,templates,w,h)
    else:
        render_options(s,data)
        if kind=='subtitles':
            if data.get('method')=='ocr':ai_local.require_packages(ai_local.VISION_PACKAGES)
            elif data.get('method')=='whisper':ai_local.require_packages(ai_local.WHISPER_PACKAGES)
    if not BUSY.acquire(blocking=False): raise ValueError('Another job is running. Wait for it to finish.')
    jid=uuid.uuid4().hex
    monitor=activity.begin(jid)
    with LOCK: JOBS[jid]={'state':'running','progress':0,'message':'Starting'}
    if kind=='ai':
        with LOCK:
            CANCEL_AI[jid]=cancel
            data=dict(data)
            AI_REQUESTS[jid]=data
            AI_JOB_HISTORY.append(jid)
            if len(AI_JOB_HISTORY)>4:
                old=AI_JOB_HISTORY.popleft()
                JOBS.pop(old,None)
                AI_REQUESTS.pop(old,None)
    def update(p,msg):
        monitor.update(p,msg)
        with LOCK: JOBS[jid].update(progress=round(p),message=msg)
    def worker():
        with activity.capture(monitor.add):process_job()
    def process_job():
        try:
            if kind=='ai':
                result=ai_worker.run(s,data,audio,DATA,update,cancel)
                if previous and result.get('analysis_error') and not result.get('model'):
                    verified=[clip for clip in previous.get('clips',[]) if clip.get('ai')]
                    if verified:
                        result.update(fallback_clips=result['clips'],clips=verified,failed=previous.get('failed',[]))
            elif kind=='subtitles': result=subtitles.generate(sys.modules[__name__],s,data,update)
            elif kind!='analyze': result=render(s,data,kind=='preview',update)
            elif prepared: result=references.scan(sys.modules[__name__],s,prepared,count,audio,update)
            else: result=analyze(s,seconds,count,audio,update)
            if result.get('analysis_error'):activity.emit('Python',result['analysis_error'],'warning')
            monitor.finish('done','Complete')
            with LOCK: JOBS[jid].update(state='done',progress=100,message='Complete',result=result)
        except ai_worker.Cancelled as e:
            monitor.finish('cancelled',str(e))
            with LOCK: JOBS[jid].update(state='cancelled',message=str(e))
        except Exception as e:
            monitor.finish('error',str(e))
            with LOCK: JOBS[jid].update(state='error',message=str(e))
        finally:
            with LOCK: CANCEL_AI.pop(jid,None)
            BUSY.release()
    threading.Thread(target=worker,daemon=True).start()
    return {'job':jid}


def pick_file():
    code='import tkinter as t; from tkinter import filedialog; r=t.Tk(); r.withdraw(); r.attributes("-topmost", True); print(filedialog.askopenfilename(title="Import gameplay recording",filetypes=[("Gameplay recordings","*.mp4 *.mkv *.mov *.webm *.m4v"),("All files","*.*")])); r.destroy()'
    p=run_cmd([sys.executable,'-c',code],capture_output=True,text=True,encoding='utf-8',errors='replace',env={**os.environ,'PYTHONIOENCODING':'utf-8'})
    if p.returncode: raise ValueError('Native file picker unavailable. Paste the full recording path instead.')
    return p.stdout.strip()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def valid_host(self): return self.headers.get('Host','') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def send_json(self,obj,status=200):
        b=json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(b)
    def send_file(self,p,download=False):
        if not p.is_file(): return self.send_error(404)
        size=p.stat().st_size; start=0; end=size-1; r=self.headers.get('Range'); status=200
        if r:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
            if not m or not any(m.groups()): return self.send_error(416)
            if not m[1]: start=max(0,size-int(m[2]))
            else: start=int(m[1]); end=min(end,int(m[2])) if m[2] else end
            if start>end or start>=size:
                self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.end_headers(); return
            status=206
        self.send_response(status); self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream'); self.send_header('Content-Length',str(end-start+1)); self.send_header('Accept-Ranges','bytes'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        if download: self.send_header('Content-Disposition',f'attachment; filename="{p.name}"')
        if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        try:
            with p.open('rb') as f:
                f.seek(start); remain=end-start+1
                while remain:
                    b=f.read(min(remain,256*1024))
                    if not b: break
                    self.wfile.write(b); remain-=len(b)
        except (BrokenPipeError,ConnectionResetError): pass
    def do_GET(self):
        if not self.valid_host(): return self.send_error(403)
        path=urlparse(self.path).path
        if path=='/':
            b=(ROOT/'web'/'index.html').read_text(encoding='utf-8').replace('__SESSION_TOKEN__',TOKEN).encode(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"); self.end_headers(); self.wfile.write(b); return
        if path in ('/style.css','/app.js','/library.js','/ai.js','/subtitles.js','/activity.js'): return self.send_file(ROOT/'web'/path[1:])
        if path.startswith('/media/') or path.startswith('/download/'):
            mid=path.split('/')[-1]
            with LOCK: p=MEDIA.get(mid)
            return self.send_file(p,path.startswith('/download/')) if p else self.send_error(404)
        if self.headers.get('X-Studio-Token')!=TOKEN: return self.send_error(403)
        if path=='/api/activity-resources':return self.send_json(activity.resources())
        if path.startswith('/api/activity/'):
            monitor=activity.find(path.rsplit('/',1)[-1])
            try:after=max(0,int(parse_qs(urlparse(self.path).query).get('after',[0])[0]))
            except ValueError:return self.send_json({'error':'Invalid activity cursor.'},400)
            return self.send_json(monitor.snapshot(after) if monitor else {'error':'Activity history expired.'},200 if monitor else 404)
        if path=='/api/ai-resources':
            try: return self.send_json(ai_local.resources())
            except ImportError: return self.send_json({'error':ai_local.repair_message(['psutil'])},400)
        if path=='/api/ai-status':
            try: return self.send_json(ai_local.status(DATA))
            except Exception as e: return self.send_json({'error':str(e)},400)
        if path=='/api/library':
            with references.database(DATA) as db: return self.send_json(references.state(db))
        match=re.fullmatch(r'/api/reference/([0-9a-f]{32})/(image|thumb)',path)
        if match:
            with references.database(DATA) as db:
                row=db.execute(f'SELECT {match[2]} FROM refs WHERE id=?',(match[1],)).fetchone()
            if not row: return self.send_error(404)
            import base64
            return self.send_json({'image':base64.b64encode(row[0]).decode('ascii')})
        if path=='/api/status':
            try: tool('ffmpeg'); tool('ffprobe'); ready=True; msg='FFmpeg ready'
            except ValueError as e: ready=False; msg=str(e)
            return self.send_json({'ready':ready,'message':msg,'exports':str(EXPORTS),**python_status()})
        if path.startswith('/api/job/'):
            with LOCK: job=JOBS.get(path.split('/')[-1]); result=dict(job) if job else None
            return self.send_json(result or {'error':'Job not found'},200 if result else 404)
        self.send_error(404)
    def do_POST(self):
        if not self.valid_host() or self.headers.get('X-Studio-Token')!=TOKEN: return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if n<0 or n>(17*1024**2 if self.path=='/api/library' else 1024**2 if self.path=='/api/subtitles/save' else 65536): raise ValueError('Request too large.')
            data=json.loads(self.rfile.read(n) or b'{}'); path=urlparse(self.path).path
            if path=='/api/library':
                with references.database(DATA) as db: result=references.change(db,data)
            elif path in ('/api/subtitles/load','/api/subtitles/save','/api/subtitles/frame'):
                s=source_for(data.get('source'))
                a,b,*_=render_options(s,data)
                if path.endswith('/frame'):
                    if not BUSY.acquire(blocking=False):raise ValueError('Wait for the current job to finish.')
                    try: result=subtitles.snapshot(sys.modules[__name__],s,a,b,data.get('frame_time'))
                    finally: BUSY.release()
                else:result=subtitles.project(DATA,s,a,b,data if path.endswith('/save') else None)
            elif path=='/api/ai-config': result=ai_local.configure(DATA,data)
            elif path=='/api/ai-retry':
                with LOCK:
                    jid=data.get('job')
                    previous=JOBS.get(jid,{}).get('result',{})
                    request=AI_REQUESTS.get(jid)
                if not request or not (previous.get('failed') or previous.get('analysis_error')):
                    raise ValueError('This retry is no longer available. Start a new scan to reuse its saved analysis.')
                result=start_job('ai',request,previous)
            elif path=='/api/ai-cancel':
                with LOCK:
                    flag=CANCEL_AI.get(data.get('job'))
                    if flag: flag.set()
                result={'cancelled':bool(flag)}
            elif path in ('/api/ai-probe','/api/ai-install'):
                if not BUSY.acquire(blocking=False):raise ValueError('Wait for the current job to finish.')
                try:
                    if path.endswith('probe'):result=ai_local.probe_model(data.get('model',''))
                    elif data.get('approved') is True:result=ai_local.install_model(DATA,data.get('model'))
                    else:raise ValueError('Download approval required.')
                finally:BUSY.release()
            elif path=='/api/import': result=import_source(data.get('path',''))
            elif path=='/api/pick':
                p=pick_file(); result=import_source(p) if p else {'cancelled':True}
            elif path in ('/api/analyze','/api/preview','/api/export','/api/ai','/api/subtitles'): result=start_job(path.rsplit('/',1)[-1],data)
            elif path=='/api/open-folder':
                EXPORTS.mkdir(parents=True,exist_ok=True)
                if os.name=='nt': os.startfile(str(EXPORTS))
                elif sys.platform=='darwin': subprocess.Popen(['open',str(EXPORTS)])
                else: subprocess.Popen(['xdg-open',str(EXPORTS)])
                result={'ok':True}
            else: return self.send_error(404)
            self.send_json(result)
        except Exception as e: self.send_json({'error':str(e)},400)


def python_status():
    missing=ai_local.missing_packages()
    return {'python':sys.executable,'missing':missing,
            'dependency_message':ai_local.repair_message(missing) if missing else ''}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--port',type=int,default=0)
    ap.add_argument('--no-browser',action='store_true')
    ap.add_argument('--check-dependencies',action='store_true')
    args=ap.parse_args()
    status=python_status()
    if args.check_dependencies:
        print('Python in use: '+status['python'])
        if status['missing']:print(status['dependency_message'],file=sys.stderr)
        try:
            tool('ffmpeg')
            tool('ffprobe')
        except ValueError as exc:
            print(exc,file=sys.stderr)
            raise SystemExit(1)
        if status['missing']:raise SystemExit(1)
        print('Python dependencies and FFmpeg are ready.')
        return
    CACHE.mkdir(parents=True,exist_ok=True); EXPORTS.mkdir(parents=True,exist_ok=True)
    # Remove old preview files only, never recordings or exports.
    for p in CACHE.glob('preview_*.mp4'):
        try:
            if time.time()-p.stat().st_mtime>7*86400: p.unlink()
        except OSError: pass
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    url=f'http://127.0.0.1:{server.server_port}/'; print(f'PlayThru Studio: {url}\nPython in use: {status["python"]}\nKeep this window open. Ctrl+C to stop.',flush=True)
    if status['missing']:print(status['dependency_message'],file=sys.stderr,flush=True)
    if not args.no_browser: threading.Timer(.3,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()

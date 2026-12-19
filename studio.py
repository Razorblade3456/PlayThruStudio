"""PlayThru Studio — local-only gameplay clip editor (Python 3.10+)."""
from __future__ import annotations
import git_updater
import frame_steps
import image_reveal
import text_overlays
import assistant_tools
import activity
import editor
import cinematics
import cleaner_export
import subtitles
import ai_local
import ai_worker
import references
import argparse, array, collections, contextlib, json, math, mimetypes, os, re, secrets, shutil, signal, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('PLAYTHRU_DATA', str(Path.home() / 'PlayThruStudio')))
CACHE = DATA / 'cache'
EXPORTS = DATA / 'exports'
SCREENSHOTS = EXPORTS / 'screenshots'
TOKEN = secrets.token_hex(24)
LOCK = threading.RLock()
JOBS = {}
CANCEL_AI = {}
CLEANER_JOBS = collections.OrderedDict()
CANCEL_CLEANER = {}
CLEANER_TEST_LOCK = threading.Lock()
AI_JOB_HISTORY = collections.deque()
ASSISTANT_JOB_HISTORY = collections.deque()
AI_REQUESTS = {}
SOURCES = {}
MEDIA = {}
BUSY = threading.Lock()
TOOLS = {}
CREATE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
CHILDREN = set()
STOPPING = threading.Event()
UPDATE_LOCK = threading.Lock()
UPDATE_PLAN = None
UPDATE_JOB = None
ACTIVE_JOB = None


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
    audios = [{'index':s['index'],'language':s.get('tags',{}).get('language',''),'default':bool(s.get('disposition',{}).get('default')), 'codec':s.get('codec_name',''), 'channels':s.get('channels',0), 'title':s.get('tags',{}).get('title') or s.get('tags',{}).get('language') or ''} for s in d['streams'] if s.get('codec_type')=='audio']
    try:
        a,b = v.get('avg_frame_rate','0/1').split('/'); fps = round(float(a)/float(b),2)
    except (ValueError,ZeroDivisionError): fps = 0
    return {'name':Path(path).name,'duration':duration,'width':v['width'],'height':v['height'],'fps':fps,'video_index':v['index'],'audio':audios,'codec':v.get('codec_name','')}


def import_source(path):
    p = Path(path).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() not in ('.mp4','.mkv','.mov','.webm','.m4v'):
        raise ValueError('Choose an existing MP4, MKV, MOV, M4V or WebM recording.')
    info = probe(p); sid = uuid.uuid4().hex
    stat=p.stat()
    with LOCK: SOURCES[sid] = {'path':p, 'revision':(stat.st_size,stat.st_mtime_ns), **info}
    with LOCK:MEDIA[sid]=p
    return {'id':sid,'path':str(p),'revision':[stat.st_size,stat.st_mtime_ns], **info}


def source_for(sid):
    with LOCK: s = SOURCES.get(sid)
    if not s: raise ValueError('Import a recording first.')
    try:stat=s['path'].stat()
    except OSError as exc:raise ValueError('The recording is no longer available. Import it again.') from exc
    if s.get('revision') is not None and (stat.st_size,stat.st_mtime_ns)!=s['revision']:
        raise ValueError('The recording changed on disk. Import it again to update its timeline and analysis.')
    return s


def save_frame(s, data):
    try:
        timestamp = float(data['time'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('Choose a recording timestamp before saving a frame.') from None
    if not math.isfinite(timestamp) or not 0 <= timestamp <= s['duration'] + .001:
        raise ValueError('The selected timestamp is outside the recording.')

    path, stream = s['path'], s['video_index']
    seek = min(timestamp, max(0, s['duration'] - .000001))
    if data.get('edited') is True:
        media = data.get('media')
        with LOCK:
            path = MEDIA.get(media)
        if path is None or path.parent != CACHE or path.name != f'preview_{media}.mp4':
            raise ValueError('The edited preview is no longer available.')
        preview = probe(path)
        stream = preview['video_index']
        seek = float(data['preview_time'])
        if not math.isfinite(seek) or not 0 <= seek <= preview['duration'] + .001:
            raise ValueError('The selected timestamp is outside the edited preview.')
        seek = min(seek, max(0, preview['duration'] - .000001))

    name = re.sub(r'[^\w. -]+', '_', Path(s['name']).stem).strip(' .')[:80] or 'recording'
    seconds, millis = divmod(round(timestamp * 1000), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    stamp = f'{hours:02d}-{minutes:02d}-{seconds:02d}.{millis:03d}'
    suffix = '-edited' if data.get('edited') is True else ''
    final = SCREENSHOTS / f'{name}_{stamp}{suffix}_{uuid.uuid4().hex}.png'
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    temporary = final.with_suffix('.partial')
    # Keep the pre-roll and round PTS up so the output at zero is the
    # source frame covering the requested time, including between VFR frames.
    # Extend EOF so the last frame is still available at the end of playback.
    filters = (f'settb=AVTB,setpts=PTS-{round(seek * 1_000_000)},'
               'tpad=stop_mode=clone:stop_duration=1,fps=1:start_time=0:round=up:eof_action=pass')
    args = [tool('ffmpeg'), '-hide_banner', '-nostdin', '-v', 'error',
            '-copyts', '-start_at_zero',
            '-ss', f'{seek:.6f}', '-noaccurate_seek', '-i', str(path),
            '-map', f'0:{stream}', '-an', '-sn', '-dn',
            '-vf', filters,
            '-frames:v', '1', '-c:v', 'png', '-compression_level', '3',
            '-f', 'image2', '-update', '1', str(temporary)]
    try:
        with child(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as process:
            try:
                _, error = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                raise ValueError('FFmpeg timed out while extracting the selected frame.') from None
        if process.returncode:
            detail = error.decode('utf-8', errors='replace').strip()
            raise ValueError('FFmpeg could not extract the selected frame. ' + detail[-500:])
        if not temporary.is_file() or not temporary.stat().st_size:
            raise ValueError('No video frame was found at the selected timestamp.')
        temporary.replace(final)
    finally:
        temporary.unlink(missing_ok=True)
    return {'name': final.name}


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


@contextlib.contextmanager
def child(args,**kwargs):
    with LOCK:
        if STOPPING.is_set():raise ValueError('Closing PlayThru Studio.')
        process=subprocess.Popen(args,creationflags=CREATE_FLAGS,**kwargs)
        CHILDREN.add(process)
    try:yield process
    finally:
        if process.poll() is None:process.kill()
        process.wait()
        with LOCK:CHILDREN.discard(process)


def stop_jobs():
    STOPPING.set()
    with LOCK:
        for flag in CANCEL_AI.values():flag.set()
        for flag in CANCEL_CLEANER.values():flag.set()
        for process in CHILDREN:
            if process.poll() is None:process.terminate()
        current=ACTIVE_JOB
    if current:current.join(timeout=12)


def ff_stream(args, process):
    activity.stage('FFmpeg','Decoding audio samples' if '-vn' in args else 'Decoding video frames')
    with tempfile.TemporaryFile() as err:
        with child([tool('ffmpeg'),'-hide_banner','-nostdin','-v','error',*args],stdout=subprocess.PIPE,stderr=err) as p, p.stdout:
            process(p.stdout)
            p.stdout.close()
            rc=p.wait()
            if rc:
                err.seek(0); raise ValueError('FFmpeg analysis failed: '+err.read().decode('utf-8','replace')[-900:])


def percentile(vals, q):
    a=sorted(vals); return a[min(len(a)-1,int((len(a)-1)*q))] if a else 0


def normalize(vals, floor):
    lo=percentile(vals,.2); hi=percentile(vals,.95)
    span=max(hi-lo,floor)
    return [max(0,min(1,(x-lo)/span)) for x in vals]


def analyze(s, seconds=45, count=6, audio=None, progress=lambda *a:None, signals_only=False, signal_details=False, include_quality=False, power_data=None):
    dur=s['duration']; n=max(1,math.ceil(dur)); fps=3; w,h=96,54
    motion=[0.0]*n; scene=[0.0]*n
    meter=None
    if include_quality:
        import ai_quality
        import numpy as np
        meter=ai_quality.Meter(fps)
    def video_pipe(pipe):
        last=None; hist_last=None; i=0
        while True:
            frame=exact_read(pipe,w*h)
            if len(frame)!=w*h: break
            if meter is not None:meter.feed(np.frombuffer(frame,np.uint8).reshape(h,w))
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
    power=audio_power(s,audio,progress) if power_data is None else power_data
    m=normalize(motion,.035); c=normalize(scene,.12); a=normalize(power,.035)
    weight=(.48,.22,.30) if audio is not None else (.68,.32,0)
    scores=[weight[0]*x+weight[1]*y+weight[2]*z for x,y,z in zip(m,c,a)]
    if signal_details:
        result=dict(general=scores,motion=m,scene=c,audio=a,power=power)
        if meter is not None:result['quality']=meter.finish()
        return result
    if signals_only: return scores
    return rank_signals(dict(general=scores,motion=m,scene=c,audio=a),dur,seconds,count,audio,progress)


def cached_signals(s,track,cache,progress):
    def analyze_recording():
        power=cache.peek(f'power/v1/{track}')
        return analyze(s,audio=track,progress=progress,signal_details=True,include_quality=True,power_data=power)
    return cache.get(f'hybrid/general/v1/{track}',analyze_recording)


def recording_signals(s,track,progress):
    # The original General ranking can still run without optional vision packages.
    if ai_local.missing_packages(ai_local.VISION_PACKAGES):
        return analyze(s,audio=track,progress=progress,signal_details=True)
    from ai_analysis import Cache
    with contextlib.closing(Cache(Path(ai_local.preferences(DATA)['storage']),s)) as cache:
        return cached_signals(s,track,cache,progress)


def audio_power(s,audio,progress):
    dur=s['duration'];n=max(1,math.ceil(dur));power=[0.0]*n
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
    return power


def rank_signals(signals,dur,seconds,count,audio=None,progress=lambda *a:None,scopes=None):
    scores,m,c,a=(signals[key] for key in ('general','motion','scene','audio'))
    n=len(scores)
    activity.stage('Python','Ranking highlight candidates from the measured activity')
    seconds=min(float(seconds),dur); stride=max(1,round(seconds/6)); max_start=max(0,dur-seconds)
    starts=sorted(set([float(x) for x in range(0, max(1,math.floor(max_start)+1),stride)]+[max_start]))
    def metrics(st,extent=seconds):
        i=int(st); j=min(n,max(i+1,math.ceil(st+extent))); seg=scores[i:j]
        avg=lambda x: sum(x[i:j])/(j-i)
        strength=.72*avg(scores)+.28*percentile(seg,.9)
        sig={'Motion':avg(m),'Scene change':avg(c),'Audio':avg(a)}
        return strength,sig
    if scopes is not None:
        choices=[]
        for left,right in scopes:
            span=min(seconds,right-left)
            local=[left,right-span]+[st for st in starts if left<=st and st+span<=right]
            for st in sorted(set(local)):
                choices.append((metrics(st,span),st,st+span))
        return rank_scoped(choices,count,scores)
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


def rank_scoped(choices,count,scores):
    clips=[]
    for (score,signals),a,b in sorted(choices,key=lambda c:(-c[0][0],c[1])):
        if any(a<c['end'] and c['start']<b for c in clips):continue
        reasons=[label for label,value in sorted(signals.items(),key=lambda x:-x[1]) if value>.12]
        clips.append(dict(start=a,end=b,score=round(score*100),reasons=reasons or ['Low activity']))
        activity.emit('Python',f'Highlight {a:.2f}–{b:.2f}s · score {round(score*100)}','highlight')
        if len(clips)==count:break
    step=max(1,math.ceil(len(scores)/180))
    return dict(clips=clips,timeline=[dict(t=i,score=round(max(scores[i:i+step])*100)) for i in range(0,len(scores),step)],
                low_signal=not clips or clips[0]['score']<10)


def encode(args,path,on_time=lambda t:None,cwd=None,check_timestamps=False):
    command=[tool('ffmpeg'),'-hide_banner','-nostdin','-v','warning' if check_timestamps else 'error','-y',*args,'-progress','pipe:1','-nostats',str(path.resolve())]
    with tempfile.TemporaryFile() as err, child(command,cwd=cwd,stdout=subprocess.PIPE,stderr=err,
                                              text=True,encoding='utf-8',errors='replace') as p, p.stdout:
        for line in p.stdout:
            if line.startswith('out_time_us='):
                try:elapsed=float(line.split('=',1)[1])/1e6
                except ValueError:continue
                on_time(elapsed)
        returncode=p.wait()
        if returncode or check_timestamps:
            err.seek(0)
            message=err.read().decode('utf-8','replace')
            if returncode:raise ValueError('Video export failed: '+message[-1200:])
            if warning:=re.search(r'^.*(?:non.monoton|invalid [pd]ts|corrupt|out of order).*$',message,re.I|re.M):
                raise ValueError('The copied streams reported unsafe timestamps or packets at a join. '+warning[0][-500:])


def enforce_footage(s,data,start,end):
    spans=cinematics.scope(DATA,s,data.get('footage'))
    if spans is not None and not any(a-.0005<=start<end<=b+.0005 for a,b in spans):
        raise ValueError('Keep the clip within one approved source range, or choose Entire Recording for a manual trim.')


def render_options(s, data):
    try: start=float(data['start']); end=float(data['end'])
    except (KeyError,ValueError,TypeError): raise ValueError('Enter valid start and end times.')
    if not all(map(math.isfinite,(start,end))) or start<0 or end> s['duration']+.005 or end<=start or end-start<.25: raise ValueError('Clip must be at least 0.25 seconds and within the recording.')
    end=min(end,s['duration'])
    if end-start>300 and data.get('cinematic_preview') is not True and data.get('manual_edit') is not True:
        raise ValueError('Choose a manual edit for ranges longer than 5 minutes.')
    layout=data.get('layout','horizontal'); framing=data.get('framing','fit')
    if layout not in ('horizontal','vertical') or framing not in ('fit','crop','blur'): raise ValueError('Invalid framing.')
    return start,end,layout,framing,audio_for(s,data.get('audio'))


def picture_zoom(vf,w,h,data):
    zoom=float(data.get('picture_zoom',1))
    if not 1<=zoom<=2:raise ValueError('Picture zoom must be between 1 and 2.')
    if zoom!=1:vf+=f',scale={round(w*zoom/2)*2}:{round(h*zoom/2)*2},crop={w}:{h}'
    return vf


def render(s,data,preview=False,progress=lambda *a:None,cancel=None):
    start,end,layout,framing,audio=render_options(s,data); duration=end-start
    if preview: w,h=(540,960) if layout=='vertical' else (960,540)
    else: w,h=(1080,1920) if layout=='vertical' else (1920,1080)
    if preview and data.get('quality') in (360,480,720):
        side=data['quality'];wide=round(side*16/9/2)*2
        w,h=(side,wide) if layout=='vertical' else (wide,side)
        if data.get('source_proxy'):
            scale=min(wide/s['width'],side/s['height'])
            w,h=[max(2,round(dim*scale/2)*2) for dim in (s['width'],s['height'])]
    if framing=='crop': vf=f'scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h},setsar=1'
    else: vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'
    if framing=='blur' and layout=='vertical': vf=editor.blurred_frame(w,h,data)
    vf=picture_zoom(vf,w,h,data)
    outline=None if preview else editor.reveal_outline(data,w,h,duration)
    clip_duration=duration
    if not preview:
        vf=editor.reveal_filter(vf,w,h,data,duration)
        duration=editor.reveal_duration(data,duration)
    reveals,output_duration=([],duration) if preview else image_reveal.plan(data,start,end,duration-clip_duration)
    folder=CACHE if preview else EXPORTS; folder.mkdir(parents=True,exist_ok=True)
    mid=uuid.uuid4().hex; name=re.sub(r'[^\w.-]+','_',Path(s['name']).stem,flags=re.ASCII).strip('._')[:60] or 'gameplay'
    final=folder/(f'preview_{mid}.mp4' if preview else f'{name}_{int(start):06d}_{layout}_{mid[:8]}.mp4')
    if not preview and (data.get('manual_edit') or data.get('manual_cuts') or data.get('cuts')):
        copied=editor.copy_manual_edit(sys.modules[__name__],s,data,start,end,w,h,audio,final,progress,cancel)
        if copied:
            with LOCK:MEDIA[mid]=final
            return dict(media=mid,name=final.name,path=str(final),duration=copied,size=final.stat().st_size,layout=layout,manual_joined=True)
    tmp=final.with_suffix('.partial.mp4')
    args=['-ss',f'{start:.6f}','-i',str(s['path']),'-t',f'{output_duration:.6f}','-map',f"0:{s['video_index']}"]
    subtitle_doc=editor.export_subtitles(subtitles,DATA,s,start,end,data) if data.get('subtitle_enabled') is True else None
    burn=bool(subtitle_doc and subtitle_doc['words'])
    suffix=',ass=captions.ass' if burn else ''
    text=None if preview else text_overlays.script(data,w,h,start,end,duration-clip_duration)
    if text:suffix+=',ass=overlays.ass'
    if audio is None: args+=['-an']
    else: args+=['-map',f'0:{audio}','-c:a','aac','-b:a','192k' if preview else '256k','-ac','2']
    volume=float(data.get('volume',1))
    if not 0<=volume<=1:raise ValueError('Invalid audio volume.')
    if audio is not None and volume!=1:args+=['-af',f'volume={volume}']
    args+=['-c:v','libx264','-threads','4','-preset','ultrafast' if preview else 'fast','-crf','26' if preview else '18','-pix_fmt','yuv420p']

    if preview: args+=['-r','30','-g','30']
    args+=['-movflags','+faststart']
    activity.stage('FFmpeg',f'Encoding {layout} {"preview" if preview else "export"} · {w} × {h}')
    progress(1,'Encoding preview' if preview else 'Encoding high-quality MP4')
    try:
        with (tempfile.TemporaryDirectory(dir=folder) if burn or outline or text or reveals else contextlib.nullcontext()) as work:
            if text:(Path(work)/'overlays.ass').write_text(text,encoding='utf-8-sig')
            if outline:(Path(work)/'reveal.ass').write_text(outline,encoding='utf-8-sig')
            if burn: (Path(work)/'captions.ass').write_text(subtitles.ass(editor.timed_subtitles(subtitle_doc,data),w,h),encoding='utf-8-sig')
            effect_index=image_reveal.add_inputs(DATA,args,reveals,1)
            if reveals:
                effects=image_reveal.filters(DATA,work,reveals,w,h,duration)
                args[args.index('-map')+1]='[imageout]'
                args+=['-filter_complex_threads','2','-filter_complex',
                       image_reveal.graph(f"[0:{s['video_index']}]{vf}",effects,suffix+'[imageout]')]
            else:args+=['-vf',vf+suffix,'-filter_threads','2']
            if not preview:editor.add_sound(args,data,duration,f'0:{audio}' if audio is not None else None,effect_index,image_reveal.audio_gain(reveals),image_reveal.reference_audio(reveals,duration))
            report=lambda t:progress(min(99,max(1,t/output_duration*100)), 'Encoding preview' if preview else 'Encoding high-quality MP4')
            if preview and data.get('quality') and os.name=='nt' and s['width']>=1920:
                try:encode(['-hwaccel','d3d11va',*args],tmp,report,cwd=work)
                except ValueError:
                    activity.emit('FFmpeg','Retrying proxy with software decoding','warning')
                    encode(args,tmp,report,cwd=work)
            else:encode(args,tmp,report,cwd=work)
        if not tmp.is_file() or tmp.stat().st_size==0: raise ValueError('FFmpeg produced no output.')
        actual=probe(tmp)
        tolerance=max(.25,2/max(s['fps'],1))
        if (actual['width'],actual['height'])!=(w,h) or abs(actual['duration']-output_duration)>tolerance or ((audio is not None or '[mixed]' in args) and not actual['audio']):
            raise ValueError('Output dimensions, duration or audio could not be verified.')
        if not preview:
            progress(99,'Checking export playback')
            info=cleaner_export.metadata(sys.modules[__name__],tmp,cancel)
            cleaner_export.validate_output(sys.modules[__name__],tmp,info,output_duration,[],cancel,tolerance)
        cleaner_export.check(cancel)
        tmp.replace(final)
    finally:
        if tmp.exists(): tmp.unlink()
    with LOCK: MEDIA[mid]=final
    return {'media':mid,'name':final.name,'path':str(final),'duration':actual['duration'],'width':w,'height':h,'size':final.stat().st_size}


def start_job(kind, data, previous=None):
    global ACTIVE_JOB
    if kind in ('export','mascot'):
        data={**data,'_sound_files':editor.resolve_sounds(DATA,data.get('sounds',[]))}
    if STOPPING.is_set():raise ValueError('PlayThru Studio is closing.')
    cleaner_request=data.get('request') if kind in ('cleaner','cleaner-export') else None
    if cleaner_request is not None and (not isinstance(cleaner_request,str) or not re.fullmatch(r'[0-9a-f]{32}',cleaner_request)):
        raise ValueError('Invalid Cleaner request ID.')
    if cleaner_request:
        with LOCK:
            for jid,info in CLEANER_JOBS.items():
                if info['request']==cleaner_request:return {'job':jid}
    s=None if kind=='compare-ai' else source_for(data.get('source'))
    scopes=None
    if kind in ('ai','analyze'):
        scopes=data.get('_scopes') if '_scopes' in data else cinematics.scope(DATA,s,data.get('footage'))
        if data.get('excluded_regions'):
            scopes=editor.remaining_ranges(scopes if scopes is not None else [(0,s['duration'])],data['excluded_regions'],s['duration'])
        data={**data,'_scopes':scopes}
    if kind=='ai':
        opts=ai_local.options(data)
        packages=ai_local.AI_PACKAGES
        if opts['preset']!='Deep Analysis':packages={k:v for k,v in packages.items() if k!='scenedetect'}
        ai_local.require_packages(packages)
        audio=audio_for(s,data.get('audio'))
        cancel=threading.Event()
    elif kind in assistant_tools.KINDS:
        if kind in ('thumbnail-ai','rank-ai'):assistant_tools.scopes(data,s['duration'])
    elif kind=='analyze':
        try: seconds=int(data.get('seconds',45)); count=int(data.get('count',6))
        except (ValueError,TypeError): raise ValueError('Invalid scan settings.')
        if not 1<=seconds<=300 or not 1<=count<=12: raise ValueError('Invalid scan settings.')
        audio=audio_for(s,data.get('audio'))
        prepared=None
        profile=data.get('profile','general')
        if profile!='general':
            ratio=min(1,960/max(s['width'],s['height']))
            w,h=[max(1,round(s[k]*ratio)) for k in ('width','height')]
            with references.database(DATA) as db:
                opts,templates=references.prepare(db,profile,w,h,metadata=True)
            prepared=(opts,templates,w,h)
    elif kind in ('cleaner','cleaner-export'):
        if kind=='cleaner':
            if not (data.get('profile') or data.get('sequence')):raise ValueError('Choose a game or sequence.')
        else:
            mode=data.get('mode','fast')
            if mode not in ('fast','precise'):raise ValueError('Choose Fast Export or Precise Export.')
            plan=cleaner_export.removal_plan(s['duration'],data.get('cuts',[]),data.get('manual_cuts',[]))
            scopes=cleaner_export.retained_ranges(s['duration'],[row[:2] for row in plan])
            fades={(a,b):fade for a,b,fade in plan if fade and a>0 and b<s['duration']}
    elif kind in ('cinematics','combine'):
        audio=audio_for(s,data.get('audio'))
        if kind=='cinematics':ai_local.require_packages({'scenedetect':'scenedetect',**ai_local.VISION_PACKAGES})
        else:scopes=cinematics.scope(DATA,s,'cutscenes')
    else:
        if kind!='preview' and data.get('cinematic_preview'):raise ValueError('Use Combine & export for complete cinematics.')
        if kind=='mascot' and data.get('mascot_whole'):data={**data,'start':0,'end':s['duration'],'cinematic_preview':True,'subtitle_enabled':False}
        start,end,*_=render_options(s,data)
        if not data.get('cinematic_preview'):enforce_footage(s,data,start,end)
        if kind=='subtitles':
            if end-start>300:raise ValueError('Generate subtitles in ranges up to 5 minutes.')
            if data.get('method')=='ocr':ai_local.require_packages(ai_local.VISION_PACKAGES)
            elif data.get('method')=='whisper':ai_local.require_packages(ai_local.WHISPER_PACKAGES)
    with LOCK:
        if cleaner_request:
            for jid,info in CLEANER_JOBS.items():
                if info['request']==cleaner_request:return {'job':jid}
        if not BUSY.acquire(blocking=False): raise ValueError('Another job is running. Wait for it to finish.')
        jid=uuid.uuid4().hex
        monitor=activity.begin(jid)
        JOBS[jid]={'state':'running','progress':0,'message':'Starting'}
        if kind in assistant_tools.KINDS:
            ASSISTANT_JOB_HISTORY.append(jid)
            if len(ASSISTANT_JOB_HISTORY)>4:JOBS.pop(ASSISTANT_JOB_HISTORY.popleft(),None)
        if kind in ('cleaner','cleaner-export'):
            cancel=threading.Event()
            CANCEL_CLEANER[jid]=cancel
        if kind in ('cleaner','cleaner-export'):
            media={**s,'id':data['source'],'path':str(s['path'])}
            CLEANER_JOBS[jid]={'request':cleaner_request,'source':media,'profile':data.get('profile'),'kind':kind}
            same_kind=[key for key,info in CLEANER_JOBS.items() if info['kind']==kind]
            for old in same_kind[:-3]:
                CLEANER_JOBS.pop(old,None)
                JOBS.pop(old,None)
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
    if kind in ('export','mascot',*assistant_tools.KINDS) or kind=='preview' and data.get('quality'):
        cancel=threading.Event()
        with LOCK:CANCEL_AI[jid]=cancel
    def update(p,msg):
        if kind in ('export','mascot') and cancel.is_set():raise ai_worker.Cancelled('Export cancelled.')
        if kind=='preview' and data.get('quality') and cancel.is_set():raise ai_worker.Cancelled('Preview cancelled.')
        monitor.update(p,msg)
        with LOCK: JOBS[jid].update(progress=round(p),message=msg)
    def render_progress(p,msg):
        joining=kind in ('export','mascot') and (data.get('cuts') or data.get('manual_cuts'))
        update(p*.65 if joining else p,msg)
    def worker():
        with activity.capture(monitor.add):process_job()
    def process_job():
        try:
            if kind=='ai':
                result=ai_worker.run(s,data,audio,DATA,update,cancel)
                if previous and result.get('analysis_error') and not result.get('model'):
                    verified=[clip for clip in previous.get('clips',[]) if clip.get('ai')]
                    if verified:
                        result.update(fallback_clips=result['clips'],clips=verified)
                    for key in ('failed','search','shortfall','deep_seen'):
                        if key in previous:result[key]=previous[key]
            elif kind=='preview' and data.get('quality'):
                result=editor.cached_preview(sys.modules[__name__],s,data,update)
            elif kind=='mascot':
                import mascot
                result=mascot.export(sys.modules[__name__],s,data,render_progress,cancel)
            elif kind in assistant_tools.KINDS:result=assistant_tools.run(sys.modules[__name__],s,data,kind,update,cancel)
            elif kind=='cleaner':
                import sequence_finder
                result=sequence_finder.run(sys.modules[__name__],s,data,update,cancel)
            elif kind=='cleaner-export':result=cleaner_export.export(sys.modules[__name__],s,scopes,mode,update,cancel,fades)
            elif kind=='cinematics':result=cinematics.detect(sys.modules[__name__],DATA,s,data,audio,update)
            elif kind=='combine':result=cinematics.combine(sys.modules[__name__],s,scopes,audio,update)
            elif kind=='subtitles': result=subtitles.generate(sys.modules[__name__],s,data,update)
            elif kind!='analyze': result=render(s,data,kind=='preview',render_progress,cancel if kind=='export' else None)
            elif prepared: result=references.scan(sys.modules[__name__],s,prepared,count,audio,update,scopes=scopes,seconds=seconds if 'seconds' in data else None)
            else:result=rank_signals(recording_signals(s,audio,update),s['duration'],seconds,count,audio,update,scopes)
            if kind in ('export','mascot') and (data.get('cuts') or data.get('manual_cuts')) and not result.get('manual_joined') and not (data.get('mascot') or {}).get('transparent'):
                result=editor.cut_export(sys.modules[__name__],result,data,update,cancel)
            if kind in ('ai','analyze') and data.get('natural_ending') and result.get('clips'):
                editor.natural_endings(sys.modules[__name__],s,result['clips'],data.get('_scopes'),update)
            if result.get('analysis_error'):activity.emit('Python',result['analysis_error'],'warning')
            monitor.finish('done','Complete')
            with LOCK: JOBS[jid].update(state='done',progress=100,message='Complete',result=result)
        except (ai_worker.Cancelled,references.CleanerCancelled,cleaner_export.Cancelled) as e:
            monitor.finish('cancelled',str(e))
            with LOCK: JOBS[jid].update(state='cancelled',message=str(e))
        except Exception as e:
            if kind=='cleaner':print(f'Footage Cleaner scan {jid} failed: {e}',file=sys.stderr,flush=True)
            monitor.finish('error',str(e))
            with LOCK: JOBS[jid].update(state='error',message=str(e))
        finally:
            with LOCK:
                CANCEL_AI.pop(jid,None)
                CANCEL_CLEANER.pop(jid,None)
            BUSY.release()
    with LOCK:
        ACTIVE_JOB=threading.Thread(target=worker,daemon=True)
        ACTIVE_JOB.start()
    return {'job':jid}


SOUND_LOCK=threading.Lock()
REFERENCE_PREVIEW_LOCK=threading.Lock()


VIDEO_TYPES='*.mp4 *.mkv *.mov *.webm *.m4v'
IMAGE_TYPES='*.png *.jpg *.jpeg *.webp'
SOUND_TYPES='*.mp3 *.wav *.ogg *.m4a'
PICKERS={'video':VIDEO_TYPES,'media':VIDEO_TYPES+' '+IMAGE_TYPES,'image':IMAGE_TYPES,
         'sound':SOUND_TYPES,'audio':SOUND_TYPES+' *.flac *.aac *.opus '+VIDEO_TYPES}


def pick_files(kind,multiple=False):
    if kind not in PICKERS:raise ValueError('Unsupported file type.')
    code="""import json,sys,tkinter as t
from tkinter import filedialog
r=t.Tk()
r.withdraw()
r.attributes('-topmost',True)
pick=filedialog.askopenfilenames if sys.argv[3]=='1' else filedialog.askopenfilename
value=pick(title='Choose '+sys.argv[1],filetypes=[('Supported files',sys.argv[2]),('All files','*.*')])
print(json.dumps(value))
r.destroy()"""
    p=run_cmd([sys.executable,'-c',code,kind,PICKERS[kind],str(int(multiple))],
              capture_output=True,text=True,encoding='utf8')
    if p.returncode:raise ValueError('Could not open the file browser.')
    files=json.loads(p.stdout)
    return files if multiple else ([files] if files else [])


def pick_file(media=False):
    return next(iter(pick_files('media' if media else 'video')),'')


def choose_media(data):
    import base64
    kind=data['kind']
    files=pick_files(kind,data.get('multiple') is True)
    if not data.get('contents'):return files
    if kind not in ('image','sound'):raise ValueError('Unsupported import.')
    result=[]
    for file in files:
        path=Path(file)
        if path.stat().st_size>12*1024**2:raise ValueError('Choose files under 12 MB.')
        result.append(dict(name=path.name,encoded=base64.b64encode(path.read_bytes()).decode()))
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def valid_host(self): return self.headers.get('Host','') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
    def send_json(self,obj,status=200):
        b=json.dumps(obj).encode()
        try:
            self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(b)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            # A disconnected poll or start acknowledgement does not fail its job.
            pass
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
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass
    def do_GET(self):
        if not self.valid_host(): return self.send_error(403)
        path=urlparse(self.path).path
        if path=='/':
            b=(ROOT/'web'/'index.html').read_text(encoding='utf-8').replace('__SESSION_TOKEN__',TOKEN).encode(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self' data:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"); self.end_headers(); self.wfile.write(b); return
        if path in ('/style.css','/theme.css','/theme.js','/arcade.woff','/reel.svg','/app.js','/library.js','/ai.js','/subtitles.js','/activity.js','/cinematics.js','/flick.js','/mascot.js','/editor.js','/reveal.js','/editor-ui.js','/timeline-tools.js','/overview.js','/segments.js','/shorts-text.js','/image-reveal.js','/assistant.js','/settings.js','/sounds.js','/cleaner-ranges.js','/negative.js'): return self.send_file(ROOT/'web'/path[1:])
        if path.startswith('/reveal-video/'):
            try:source=image_reveal.video_asset(DATA,path.rsplit('/',1)[-1])
            except ValueError:return self.send_error(404)
            return self.send_file(source['path'])
        if path.startswith('/sound-media/'):

            sound=path.rsplit('/',1)[-1]
            file=editor.sound_path(DATA,sound)
            return self.send_file(file) if file else self.send_error(404)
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
        if path=='/api/update-status':
            report=DATA/'updates'/'status.json'
            try:status=json.loads(report.read_text(encoding='utf-8')) if report.is_file() else None
            except (OSError,ValueError):status=None
            try:commit=git_updater.revision(ROOT)
            except (ValueError,OSError,subprocess.SubprocessError):commit=''
            last=DATA/'updates'/'last-check.json'
            try:checked=json.loads(last.read_text(encoding='utf-8')) if last.is_file() else None
            except (OSError,ValueError):checked=None
            return self.send_json(dict(version=git_updater.VERSION,commit=commit,report=status,plan=UPDATE_PLAN,last=checked))
        if path=='/api/status':
            try: tool('ffmpeg'); tool('ffprobe'); ready=True; msg='FFmpeg ready'
            except ValueError as e: ready=False; msg=str(e)
            return self.send_json({'ready':ready,'message':msg,'exports':str(EXPORTS),'version':git_updater.VERSION,**python_status()})
        match=re.fullmatch(r'/api/cleaner-(job|result)/([0-9a-f]{32})',path)
        if match:
            with LOCK:
                info=CLEANER_JOBS.get(match[2])
                job=JOBS.get(match[2],{}).copy() if info else {}
            if not job:return self.send_json({'error':'This Cleaner scan is no longer available.'},404)
            result=job.pop('result',None)
            if match[1]=='job':
                if info['kind']=='cleaner-export' and result is not None:job['result']=result
                return self.send_json({**job,'job':match[2],**info})
            if info['kind']=='cleaner-export':return self.send_json({'error':'Use export job status for this result.'},404)
            if result is None:return self.send_json({'error':job['message']},409)
            try:offset=max(0,int(parse_qs(urlparse(self.path).query).get('offset',['0'])[0]))
            except ValueError:return self.send_json({'error':'Invalid result page.'},400)
            regions=sorted(result['negative_regions']+result.get('possible_regions',[]),key=lambda item:item['t'])
            page={'negative_regions':regions[offset:offset+64],
                  'next':offset+64 if offset+64<len(regions) else None}
            if offset==0:page.update({k:v for k,v in result.items() if k not in ('negative_regions','possible_regions')})
            return self.send_json(page)
        if path.startswith('/api/job/'):
            with LOCK: job=JOBS.get(path.split('/')[-1]); result=dict(job) if job else None
            return self.send_json(result or {'error':'Job not found'},200 if result else 404)
        self.send_error(404)
    def do_POST(self):
        if not self.valid_host() or self.headers.get('X-Studio-Token')!=TOKEN: return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if n<0 or n>(17*1024**2 if self.path in ('/api/library','/api/mascot','/api/mascot-library','/api/reference-test','/api/cleaner-calibrate','/api/editor-projects','/api/sound-library','/api/image-reveal-import') else 2*1024**2 if self.path in ('/api/subtitles/save','/api/compare-ai','/api/export') else 65536): raise ValueError('Request too large.')
            data=json.loads(self.rfile.read(n) or b'{}'); path=urlparse(self.path).path
            if path=='/api/library':
                with references.database(DATA) as db: result=references.change(db,data)
            elif path=='/api/cleaner-cancel':
                with LOCK:
                    flag=CANCEL_CLEANER.get(data.get('job'))
                    if flag:flag.set()
                result={'cancelled':bool(flag)}
            elif path=='/api/choose-media':
                result=choose_media(data)
            elif path=='/api/match-reference':
                import sequence_finder
                result=sequence_finder.save_reference(sys.modules[__name__],data)
            elif path=='/api/sequences':
                import sequence_finder
                result=sequence_finder.library(sys.modules[__name__])
            elif path=='/api/cleaner-test':
                if not CLEANER_TEST_LOCK.acquire(blocking=False):raise ValueError('A Cleaner frame test is already running.')
                try:result=references.cleaner_test(sys.modules[__name__],source_for(data.get('source')),data)
                finally:CLEANER_TEST_LOCK.release()
            elif path=='/api/cleaner-calibrate':
                if not CLEANER_TEST_LOCK.acquire(blocking=False):raise ValueError('A Cleaner frame test is already running.')
                try:result=references.calibrate_reference(sys.modules[__name__],data)
                finally:CLEANER_TEST_LOCK.release()
            elif path=='/api/reference-test':
                if not BUSY.acquire(blocking=False):raise ValueError('Wait for the current job to finish.')
                try:result=references.test_reference(sys.modules[__name__],source_for(data.get('source')),data)
                finally:BUSY.release()
            elif path=='/api/subtitles/style':result=subtitles.preferred_style(DATA,data['style'])
            elif path in ('/api/subtitles/load','/api/subtitles/save','/api/subtitles/frame','/api/subtitles/audio'):
                s=source_for(data.get('source'))
                a,b,*_=render_options(s,data)
                enforce_footage(s,data,a,b)
                if path.endswith(('/frame','/audio')):
                    if not BUSY.acquire(blocking=False):raise ValueError('Wait for the current job to finish.')
                    try: result=subtitles.audition(sys.modules[__name__],s,a,b,audio_for(s,data.get('audio'))) if path.endswith('/audio') else subtitles.snapshot(sys.modules[__name__],s,a,b,data.get('frame_time'),data.get('thumbnail') is True)
                    finally: BUSY.release()
                else:result=subtitles.project(DATA,s,a,b,data if path.endswith('/save') else None)
            elif path in ('/api/cinematics-load','/api/cinematics-save'):
                s=source_for(data.get('source'))
                if path.endswith('-save') and not isinstance(data.get('regions'),list):raise ValueError('Provide cinematic regions to save.')
                result=cinematics.reviewed(DATA,s,data['regions'] if path.endswith('-save') else None)
            elif path=='/api/ai-config': result=ai_local.configure(DATA,data)
            elif path in ('/api/ai-retry','/api/ai-more'):
                with LOCK:
                    jid=data.get('job')
                    previous=JOBS.get(jid,{}).get('result',{})
                    request=AI_REQUESTS.get(jid)
                more=path.endswith('-more')
                available=(previous.get('search',{}).get('can_continue') if more else
                           previous.get('failed') or previous.get('analysis_error'))
                if not request or not available:
                    raise ValueError('This search is no longer available. A new scan can reuse its cached analysis.')
                request={**request,'_search_previous':previous,'_search_mode':'more' if more else 'retry' if previous.get('search') else ''}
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
            elif path=='/api/reveal-video':
                selected=data.get('path') or pick_file(media=True)
                if selected and Path(selected).suffix.lower() in ('.png','.jpg','.jpeg','.webp'):
                    import base64 as b64
                    image=Path(selected)
                    if image.stat().st_size>12*1024*1024:raise ValueError('Choose an image under 12 MB.')
                    result=dict(image_reveal.store(DATA,{'image':b64.b64encode(image.read_bytes()).decode()}),kind='image',name=image.name)
                else:result=image_reveal.store_video(sys.modules[__name__],selected) if selected else {'cancelled':True}
            elif path=='/api/reveal-video-proxy':
                if not REFERENCE_PREVIEW_LOCK.acquire(blocking=False):
                    raise ValueError('Wait for the current reference video preview.')
                try:
                    if STOPPING.is_set():raise ValueError('Studio is restarting.')
                    result=image_reveal.video_proxy(sys.modules[__name__],data)
                finally:REFERENCE_PREVIEW_LOCK.release()
            elif path=='/api/image-reveal-import':
                result=image_reveal.store(DATA,data)
            elif path=='/api/image-reveal-preview':
                result=image_reveal.preview(DATA,data)
            elif path=='/api/frame-step':
                result=frame_steps.steps(sys.modules[__name__],source_for(data.get('source')),data)
            elif path=='/api/text-preview':
                if not BUSY.acquire(blocking=False):raise ValueError('Text preview is available after the current job.')
                try:result=text_overlays.preview(sys.modules[__name__],data)
                finally:BUSY.release()
            elif path=='/api/save-frame':
                result=save_frame(source_for(data.get('source')),data)
            elif path=='/api/pick':
                p=pick_file(); result=import_source(p) if p else {'cancelled':True}
            elif path in ('/api/analyze','/api/preview','/api/export','/api/ai','/api/subtitles','/api/cinematics','/api/combine','/api/mascot','/api/cleaner','/api/cleaner-export','/api/thumbnail-ai','/api/rank-ai','/api/compare-ai','/api/verify-match-ai'):
                if path in ('/api/ai','/api/analyze'):data={key:value for key,value in data.items() if not key.startswith('_')}
                result=start_job(path.rsplit('/',1)[-1],data)
            elif path=='/api/mascot-library':
                path=DATA/'mascot-library.json'
                with LOCK:
                    if data:
                        if not all(isinstance(data.get(k),t) for k,t in [('actors',list),('motions',list),('presets',dict)]):raise ValueError('Invalid mascot library.')
                        DATA.mkdir(parents=True,exist_ok=True)
                        tmp=path.with_suffix('.partial')
                        tmp.write_text(json.dumps(data),encoding='utf8');tmp.replace(path)
                    result=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
            elif path=='/api/sound-video':
                selected=data.get('path') or pick_file()
                result=import_source(selected) if selected else {'cancelled':True}
            elif path=='/api/sound-audition':
                with SOUND_LOCK:
                    if STOPPING.is_set():raise ValueError('Studio is restarting.')
                    source=source_for(data.get('source'))
                    CACHE.mkdir(parents=True,exist_ok=True)
                    identifier=uuid.uuid4().hex
                    target=CACHE/f'sound-audition-{identifier}.wav'
                    try:editor.extract_wave(sys.modules[__name__],source,data,target)
                    except Exception:
                        target.unlink(missing_ok=True)
                        raise
                    with LOCK:
                        MEDIA[identifier]=target
                        previous=[(key,file) for key,file in MEDIA.items() if file.name.startswith('sound-audition-') and file.parent==CACHE]
                        for key,file in previous[:-3]:
                            MEDIA.pop(key,None)
                            try:file.unlink(missing_ok=True)
                            except OSError:pass
                    result={'media':identifier}
            elif path=='/api/sound-library':
                with SOUND_LOCK:
                    if STOPPING.is_set() and data:raise ValueError('Studio is restarting.')
                    result=editor.sound_library(sys.modules[__name__],data)
            elif path=='/api/editor-projects':
                with LOCK:
                    if 'edit' in data and STOPPING.is_set():raise ValueError('Studio is restarting. This edit could not be saved.')
                    result=editor.projects(DATA,data)
            elif path=='/api/existing-preview':
                result=editor.cached_preview(sys.modules[__name__],source_for(data.get('source')),data,lambda *_:None,existing_only=True)
            elif path=='/api/editor-window':
                if not BUSY.acquire(blocking=False):raise ValueError('Timeline sampling is available after the current job.')
                try:result=editor.window(sys.modules[__name__],source_for(data.get('source')),data)
                finally:BUSY.release()
            elif path=='/api/update-check':
                global UPDATE_PLAN, UPDATE_JOB
                if STOPPING.is_set() or not UPDATE_LOCK.acquire(blocking=False):
                    raise ValueError('An update operation is already running.')
                try:
                    UPDATE_PLAN=None
                    UPDATE_PLAN=git_updater.check_update(ROOT)
                    folder=DATA/'updates'
                    folder.mkdir(parents=True,exist_ok=True)
                    git_updater.write_status(folder/'last-check.json',**UPDATE_PLAN)
                    result=UPDATE_PLAN
                finally:UPDATE_LOCK.release()
            elif path=='/api/update-install':
                if not UPDATE_LOCK.acquire(blocking=False):
                    raise ValueError('Wait for the current update check.')
                try:
                    if not UPDATE_PLAN or data.get('commit')!=UPDATE_PLAN['after'] or not UPDATE_PLAN['available']:
                        raise ValueError('Check for updates before installing.')
                    if STOPPING.is_set() or not BUSY.acquire(blocking=False):
                        raise ValueError('Wait for the current job to finish before updating.')
                    try:
                        with contextlib.ExitStack() as operations:
                            for gate in (SOUND_LOCK,REFERENCE_PREVIEW_LOCK):
                                if not gate.acquire(blocking=False):
                                    raise ValueError('Finish preparing audio and reference previews before updating.')
                                operations.callback(gate.release)
                            with LOCK:
                                UPDATE_JOB=git_updater.prepare(ROOT,DATA,UPDATE_PLAN,self.server.server_port)
                                STOPPING.set()
                    except Exception:
                        BUSY.release()
                        raise
                    self.send_json({'restarting':True})
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                    return
                finally:UPDATE_LOCK.release()
            elif path=='/api/shutdown':
                STOPPING.set()
                self.send_json({'closing':True})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            elif path=='/api/open-folder':
                folder=SCREENSHOTS if data.get('screenshots') is True else EXPORTS
                folder.mkdir(parents=True,exist_ok=True)
                if os.name=='nt': os.startfile(str(folder))
                elif sys.platform=='darwin': subprocess.Popen(['open',str(folder)])
                else: subprocess.Popen(['xdg-open',str(folder)])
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
    ap.add_argument('--check-core',action='store_true')
    args=ap.parse_args()
    status=python_status()
    if args.check_core:
        ai_local.require_packages(ai_local.VISION_PACKAGES)
        tool('ffmpeg');tool('ffprobe')
        return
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
    if hasattr(signal,'SIGBREAK'):
        def break_handler(*_):raise KeyboardInterrupt
        signal.signal(signal.SIGBREAK,break_handler)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop_jobs()
        server.server_close()
        for path in set(MEDIA.values())-{s['path'] for s in SOURCES.values()}:
            if path.parent==CACHE and path.name.startswith('preview_'):
                try:path.unlink(missing_ok=True)
                except OSError:pass

        if UPDATE_JOB is not None:(UPDATE_JOB/'ready').touch()

if __name__=='__main__':
    sys.modules['studio']=sys.modules[__name__]
    main()

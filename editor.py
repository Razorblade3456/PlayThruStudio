"""Bounded local preview media and edit decisions."""
import base64
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
import uuid


def cached_preview(studio,s,d,progress,existing_only=False):
    quality=int(d['quality'])
    if quality not in (360,480,720):raise ValueError('Unsupported proxy resolution.')
    a,b,layout,framing,track=studio.render_options(s,d)
    key=json.dumps([str(s['path']),s['revision'],a,b,layout,framing,track,quality,d.get('picture_zoom',1),bool(d.get('source_proxy'))])
    mid=hashlib.sha256(key.encode()).hexdigest()
    folder=studio.CACHE/'proxies'
    if not existing_only:folder.mkdir(exist_ok=True,parents=True)
    path=folder/(mid+'.mp4')
    if existing_only:
        with studio.LOCK:
            if path.is_file():
                studio.MEDIA[mid]=path
                return dict(media=mid)
        return {}
    if not path.exists():
        r=studio.render(s,{**d,'volume':1,'subtitle_enabled':False},True,progress)
        if r['size']>512*1024**2:return r
        with studio.LOCK:tmp=studio.MEDIA.pop(r['media'])
        try:tmp.replace(path)
        finally:tmp.unlink(missing_ok=True)
    os.utime(path,None)
    total=0
    for p in sorted(folder.glob('*.mp4'),key=lambda f:f.stat().st_mtime,reverse=True):
        total+=p.stat().st_size
        if total>512*1024**2 and p!=path:
            try:p.unlink()
            except OSError:continue
            with studio.LOCK:studio.MEDIA.pop(p.stem,None)
    with studio.LOCK:studio.MEDIA[mid]=path
    return dict(media=mid)


def window(studio,s,d):
    import numpy as np
    a=max(0,min(float(d['at']),max(0,s['duration']-.05)))
    span=min(12,s['duration']-a)
    track=studio.audio_for(s,d.get('audio'))
    args=[studio.tool('ffmpeg'),'-v','error','-threads','2','-ss',str(a),'-i',str(s['path'])]
    def run(flags):
        p=studio.run_cmd(args+flags,capture_output=True,timeout=20)
        if p.returncode:raise ValueError('Could not sample this timeline window.')
        return p.stdout
    pic=run(['-map',f"0:{s['video_index']}",'-an','-frames:v','1','-vf','scale=144:144:force_original_aspect_ratio=decrease','-c:v','mjpeg','-f','image2pipe','pipe:1'])
    levels=[]
    if track is not None:
        raw=run(['-t',str(span),'-map',f'0:{track}','-vn','-ac','1','-ar','2000','-f','s16le','pipe:1'])
        samples=np.frombuffer(raw,'<i2').astype(float)
        levels=[round(float(np.abs(v).max())/32768,3) if len(v) else 0 for v in np.array_split(samples,96)]
    return dict(image=base64.b64encode(pic).decode(),levels=levels,start=a,end=a+span)


def projects(folder,data):
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/'editor-projects.json'
    entries=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    if 'edit' in data:
        name=str(data['name'])[:200]
        entries[name]=data['edit']
        tmp=path.with_suffix('.partial')
        tmp.write_text(json.dumps(entries),encoding='utf8');tmp.replace(path)
    return entries
def add_sound(args, data, duration, audio_index, effect_index, dry_gain="", reference=()):
    """Apply the inserted silence and mix cues without extra media files."""
    reveal=data.get('reveal') or {}
    hold=freeze_seconds(reveal)
    split=float(reveal.get('time',0))
    cues=[]
    for cue in (data.get('sound'), {'type':reveal['sound'],'time':split} if reveal.get('sound') else None):
        if not cue:continue
        start=float(cue['time'])
        if cue is data.get('sound') and start>split:start+=hold
        if not 0<=start<duration:continue
        frequency={'Chime':880,'Tap':330}.get(cue['type'])
        if frequency is None:raise ValueError('Choose a supported sound effect.')
        cues.append(f"if(between(t,{start},{start+.18}),0.125*sin(2*PI*{frequency}*(t-{start}))*min(1,max(0,({start+.18}-t)/.14)),0)")
    placed=data.get('_sound_files',[])
    if not cues and not placed and not reference and not (audio_index and (hold or dry_gain)):return
    filters=[];mix=[];inputs=[]
    src=max(i for i,arg in enumerate(args) if arg=='-i')+2
    if cues:
        signal='+'.join(cues)
        inputs+=['-f','lavfi','-i',f"aevalsrc='{signal}':s=48000:d={duration}"]
        mix.append(f'[{effect_index}:a]')
    for index,item in enumerate(placed,effect_index+len(mix)):
        path,start,volume=item[:3]
        limit=item[3] if len(item)>3 else None
        if start>split:start+=hold
        if not 0<=start<duration:continue
        lane=f'custom{index}'
        input_no=effect_index+len(mix)
        inputs+=['-i',str(path)]
        trim=f'atrim=duration={limit},' if limit else ''
        filters.append(f'[{input_no}:a]{trim}asetpts=PTS-STARTPTS,volume={volume},adelay={round(start*1000)}:all=1,apad=whole_dur={duration}[{lane}]')
        mix.append(f'[{lane}]')
    args[src:src]=inputs
    for expression,label in reference:
        filters.append(f'{expression}[{label}]')
        mix.append(f'[{label}]')
    if audio_index:
        args[args.index(audio_index)]='[mixed]'
        if '-af' in args:
            i=args.index('-af');del args[i:i+2]
        dry=f'[{audio_index}]'
        if hold:
            original=duration-hold
            if split>0:
                filters.append(f'{dry}atrim=duration={original},asetpts=PTS-STARTPTS,asplit[pre][post];'
                               f'[pre]atrim=end={split},apad=pad_dur={hold}[gap];'
                               f'[post]atrim=start={split},asetpts=PTS-STARTPTS[tail];[gap][tail]concat=n=2:v=0:a=1[held]')
            else:
                filters.append(f'{dry}atrim=duration={original},adelay={round(hold*1000)}:all=1[held]')
            dry='[held]'
        volume=float(data.get('volume',1))
        gain=f"volume='{volume}*({dry_gain})':eval=frame" if dry_gain else f'volume={volume}'
        if mix:filters.append(f'{dry}{gain}[dry];[dry]{''.join(mix)}amix=inputs={1+len(mix)}:normalize=0[mixed]')
        else:filters.append(f'{dry}{gain}[mixed]')
    elif mix:
        if '-an' in args:args.remove('-an')
        filters.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0[mixed]")
        args+=['-map','[mixed]','-c:a','aac','-b:a','256k']
    if filters:
        graph=';'.join(filters)
        if '-filter_complex' in args:args[args.index('-filter_complex')+1]+=';'+graph
        else:args+=['-filter_complex',graph]


def freeze_seconds(reveal):
    if not reveal.get('freeze'):return 0
    length=float(reveal.get('freeze_duration',2))
    if not .25<=length<=10:raise ValueError('Choose a freeze duration between 0.25 and 10 seconds.')
    return length


def export_subtitles(subtitles,root,source,start,end,data):
    left,right=data.get('subtitle_range',(start,end))
    if not start<=left<right<=end+.005:raise ValueError('Check the subtitle range.')
    doc=subtitles.project(root,source,left,right)
    if left==start:return doc
    def shift(word):
        item={**word,'start':word['start']+left-start,'end':word['end']+left-start}
        if word.get('parts'):item['parts']=list(map(shift,word['parts']))
        return item
    return {**doc,'words':list(map(shift,doc['words']))}


def timed_subtitles(doc,data):
    r=data.get('reveal') or {}
    hold=freeze_seconds(r)
    if not hold:return doc
    split=float(r['time'])
    return {**doc,'words':[{**w,'start':w['start']+(hold if w['start']>split else 0),
                           'end':w['end']+(hold if w['end']>split else 0)} for w in doc['words']]}


def reveal_options(data,duration):
    r=data.get('reveal')
    if not r:return None
    x,y,w,h=map(float,r['rect'])
    start,length,zoom=map(float,(r['time'],r['duration'],r['zoom']))
    if not (0<=x<x+w<=1.000001 and 0<=y<y+h<=1.000001 and
            0<=start<duration and .25<=length<=10 and math.isfinite(zoom) and zoom>=1):
        raise ValueError('Select a valid reveal area and time inside the clip.')
    return r,x,y,w,h,start,length,min(zoom,3)


def reveal_duration(data,duration):
    r=reveal_options(data,duration)
    return duration+freeze_seconds(r[0]) if r else duration


def reveal_filter(vf,width,height,data,duration):
    r=reveal_options(data,duration)
    if not r:return vf
    options,x,y,w,h,start,length,zoom=r
    hold=freeze_seconds(options)
    if hold:
        vf+=f",trim=duration={duration},setpts='PTS+if(gt(T,{start}),{hold}/TB,0)',fps=30,tpad=stop_mode=clone:stop_duration={hold},trim=duration={duration+hold}"
        length=max(length,hold)
    if options.get('outline'):
        vf+=',ass=reveal.ass'
    if zoom>1:
        ramp=f"clip(min((t-{start})/0.35,({start+length}-t)/0.35),0,1)"
        z=f"(1+{zoom-1}*({ramp})*({ramp})*(3-2*({ramp})))"
        vf+=f",scale=w='ceil({width}*{z}/2)*2':h='ceil({height}*{z}/2)*2':eval=frame,crop={width}:{height}:'clip(iw*{x+w/2}-ow/2,0,iw-ow)':'clip(ih*{y+h/2}-oh/2,0,ih-oh)',setsar=1"
    return vf


def reveal_outline(data,width,height,duration):
    """Build a small timed vector outline rendered with the existing ASS filter."""
    import re
    r=reveal_options(data,duration)
    if not r or not r[0].get('outline'):return None
    from subtitles import ass,ass_time,DEFAULT_STYLE
    options,x,y,w,h,start,length,_=r
    color=str(options.get('outline_color','#ffdf91'))
    thickness=float(options.get('outline_width',.3))
    rounding=float(options.get('outline_rounding',0))
    if not re.fullmatch(r'#[a-fA-F0-9]{6}',color) or not (.1<=thickness<=2 and 0<=rounding<=100):
        raise ValueError('Check the reveal outline appearance.')
    x,y,w,h=[round(v) for v in (x*width,y*height,w*width,h*height)]
    line=min(w/2,h/2,max(1,round(height*thickness/100)))
    radius=min(w,h)*rounding/200
    def path(left,top,right,bottom,radius,reverse=False):
        def coords(*values):
            return ' '.join(str(round(right+left-v if reverse and i%2==0 else v)) for i,v in enumerate(values))
        l,t,r,b=left,top,right,bottom
        k=radius*.55228475
        return ' '.join([
            'm '+coords(l+radius,t),'l '+coords(r-radius,t),
            'b '+coords(r-radius+k,t,r,t+radius-k,r,t+radius),
            'l '+coords(r,b-radius),'b '+coords(r,b-radius+k,r-radius+k,b,r-radius,b),
            'l '+coords(l+radius,b),'b '+coords(l+radius-k,b,l,b-radius+k,l,b-radius),
            'l '+coords(l,t+radius),'b '+coords(l,t+radius-k,l+radius-k,t,l+radius,t)])
    shape=path(0,0,w,h,radius)
    if w>line*2 and h>line*2:shape+=' '+path(line,line,w-line,h-line,max(0,radius-line),True)
    color=color[5:7]+color[3:5]+color[1:3]
    length=max(length,freeze_seconds(options))
    tags=rf'{{\an7\pos({x},{y})\bord0\shad0\1c&H{color}&\1a&H29&\p1}}'
    return ass({'style':DEFAULT_STYLE,'words':[]},width,height)+f'Dialogue: 0,{ass_time(start)},{ass_time(start+length)},Caption,,0,0,0,,{tags}{shape}\n'


def natural_endings(studio,source,clips,scopes,progress):
    """Look for a scene cut just after the target, within the allowed footage."""
    import re
    progress(98,'Looking for nearby scene endings')
    for clip in clips:
        end=clip['end']
        boundary=next((b for a,b in scopes or [(0,source['duration'])] if a<=clip['start']<b),end)
        span=min(4,boundary-end,clip['start']+300-end)
        if span<.3:continue
        try:
            result=studio.run_cmd([studio.tool('ffmpeg'),'-hide_banner','-nostdin','-ss',str(max(0,end-.4)),
                '-t',str(span+.4),'-i',str(source['path']),'-map',f"0:{source['video_index']}",'-an',
                '-vf',"fps=8,scale=192:-2,select='gt(scene,0.28)',showinfo",'-f','null','-'],
                capture_output=True,timeout=12)
        except (OSError,subprocess.TimeoutExpired):continue
        for match in re.findall(rb'pts_time:([0-9.]+)',result.stderr):
            cut=max(0,end-.4)+float(match)
            if end+.05<cut<=end+span:
                if not any(end<=other['start']<cut for other in clips if other is not clip):
                    clip['end']=round(cut,3)
                break


def blur_sigma(width,data):
    amount=float(data.get('blur',15))
    if not 1<=amount<=30:raise ValueError('Choose a blur intensity from 1 to 30.')
    return round(width*amount/600,2)


def blurred_frame(width,height,data):
    sigma=blur_sigma(width,data)
    return (f'split[sharp][back];[back]scale={width}:{height}:force_original_aspect_ratio=increase:'
            f'force_divisible_by=2,crop={width}:{height},gblur=sigma={sigma},setsar=1[soft];'
            f'[sharp]scale={width}:{height}:force_original_aspect_ratio=decrease:'
            'force_divisible_by=2,setsar=1[front];[soft][front]overlay=(W-w)/2:(H-h)/2')


def sound_path(root,identifier):
    import re
    if not isinstance(identifier,str) or not re.fullmatch(r'[0-9a-f]{32}',identifier):return None
    return next((p for p in (root/'sounds').glob(identifier+'.*') if p.suffix in ('.mp3','.wav','.ogg','.m4a')),None)


def extract_wave(studio,source,data,path):
    import wave
    try:start,end=float(data['start']),float(data['end'])
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError('Enter valid audio start and end times.') from exc
    if not 0<=start<end<=source['duration']+.001 or not .05<=end-start<=300:
        raise ValueError('Choose an audio range from 0.05 seconds to five minutes.')
    if not source['audio']:raise ValueError('This video has no audio tracks.')
    track=next((a for a in source['audio'] if a['default']),source['audio'][0])
    try:
        studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-nostdin','-y','-ss',str(start),
            '-i',str(source['path']),'-map',f"0:{track['index']}",'-vn','-t',str(end-start),
            '-c:a','pcm_s16le','-ar','48000','-ac','2','-f','wav',str(path)],capture_output=True,timeout=45,check=True)
        with wave.open(str(path),'rb') as audio:
            duration=audio.getnframes()/audio.getframerate()
        if abs(duration-(end-start))>.12 or duration<=0:
            raise ValueError('The selected range extends past the video’s audio.')
    except (wave.Error,subprocess.SubprocessError,OSError) as exc:
        raise ValueError('Could not extract playable audio from this video.') from exc
    return duration


def sound_library(studio,data):
    root=studio.DATA
    folder=root/'sounds';catalog=folder/'library.json'
    entries=json.loads(catalog.read_text(encoding='utf8')) if catalog.exists() else {}
    action=data.get('action')
    if not action:return list(entries.values())
    identifier=data.get('id')
    if action in ('usage','placed'):
        path=folder/'usage.json'
        counts=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        if action=='placed':
            if identifier not in ('Chime','Tap') and identifier not in entries:
                raise ValueError('This sound is no longer in the library.')
            counts[identifier]=counts.get(identifier,0)+1
            folder.mkdir(parents=True,exist_ok=True)
            temp=path.with_suffix('.partial')
            try:
                temp.write_text(json.dumps(counts),encoding='utf8')
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        return counts
    added=None
    if action=='extract':
        name=str(data.get('name','')).strip()
        if not 1<=len(name)<=80:raise ValueError('Enter a sound name up to 80 characters.')
        source=studio.source_for(data.get('source'))
        folder.mkdir(parents=True,exist_ok=True)
        identifier=uuid.uuid4().hex
        with tempfile.TemporaryDirectory(dir=folder) as work:
            output=Path(work)/'sound.wav'
            duration=extract_wave(studio,source,data,output)
            added=folder/(identifier+'.wav')
            output.replace(added)
        entries[identifier]=dict(id=identifier,name=name,category='',favorite=False,duration=duration)
    elif action=='import':
        suffix=Path(str(data.get('filename',''))).suffix.lower()
        if suffix not in ('.mp3','.wav','.ogg','.m4a'):raise ValueError('Use MP3, WAV, OGG or M4A.')
        raw=base64.b64decode(data['file'],validate=True)
        if not 0<len(raw)<=12*1024**2:raise ValueError('Choose a sound up to 12 MiB.')
        folder.mkdir(parents=True,exist_ok=True)
        identifier=uuid.uuid4().hex
        path=folder/(identifier+suffix)
        try:
            path.write_bytes(raw)
            result=studio.run_cmd([studio.tool('ffprobe'),'-v','error','-select_streams','a:0',
                '-show_entries','stream=codec_type:format=duration','-of','json',str(path)],capture_output=True,timeout=12,check=True)
            info=json.loads(result.stdout)
            if not info.get('streams') or not 0<float(info['format']['duration'])<=300:
                raise ValueError('Choose an audio file up to five minutes long.')
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):
            path.unlink(missing_ok=True)
            raise ValueError('Could not read this sound. Choose a supported audio file up to five minutes long.') from None
        entries[identifier]=dict(id=identifier,name=Path(data['filename']).stem[:80],category='',favorite=False,
                                 duration=float(info['format']['duration']))
    elif identifier not in entries:raise ValueError('This sound is no longer in the library.')
    elif action=='delete':
        # Keep assets used by existing projects and hide them from the library.
        entries.pop(identifier)
    elif action=='edit':
        name=str(data.get('name','')).strip()
        if not 1<=len(name)<=80:raise ValueError('Enter a sound name up to 80 characters.')
        entries[identifier].update(name=name,category=str(data.get('category','')).strip()[:60],favorite=data.get('favorite') is True)
    else:raise ValueError('Unknown sound library action.')
    tmp=catalog.with_suffix('.partial')
    try:
        tmp.write_text(json.dumps(entries,ensure_ascii=False),encoding='utf8')
        tmp.replace(catalog)
    except OSError:
        if added:added.unlink(missing_ok=True)
        raise
    finally:tmp.unlink(missing_ok=True)
    return list(entries.values())


def resolve_sounds(root,cues):
    if not isinstance(cues,list) or len(cues)>24:raise ValueError('Use no more than 24 placed sounds per clip.')
    result=[]
    for cue in cues:
        path=sound_path(root,cue.get('id'))
        time,volume=float(cue['time']),float(cue['volume'])
        if not path:raise ValueError('A placed sound file is missing.')
        if not math.isfinite(time) or not 0<=volume<=1:raise ValueError('Check sound times and volume.')
        limit=float(cue['limit']) if cue.get('limit') is not None else None
        if limit is not None and not .05<=limit<=300:raise ValueError('Check the placed sound duration.')
        result.append((path,time,volume,limit))
    return result


def remaining_ranges(spans,cuts,duration):
    if not isinstance(cuts,list) or len(cuts)>40:raise ValueError('Use no more than 40 removed ranges.')
    ranges=list(spans)
    for cut in cuts:
        a,b=map(float,cut)
        if not 0<=a<b<=duration+.005:raise ValueError('Check the unwanted footage boundaries.')
        updated=[]
        for left,right in ranges:
            if b<=left or a>=right:updated.append((left,right))
            else:
                if a-left>=.04:updated.append((left,a))
                if right-b>=.04:updated.append((b,right))
        ranges=updated
    return ranges


def copy_manual_edit(studio,source,data,start,end,width,height,audio,final,progress,cancel):
    """Copy an effect-free edit when all of its requested cuts are safe keyframes."""
    if (width,height)!=(source['width'],source['height']) or data.get('framing')=='blur':
        return None
    effects=('text_overlays','image_reveals','subtitle_enabled','reveal','sound','sounds','_sound_files')
    if any(data.get(name) for name in effects) or data.get('volume',1)!=1 or data.get('picture_zoom',1)!=1:
        return None
    original_audio=source['audio']
    if len(original_audio)>1 or (original_audio and audio!=original_audio[0]['index']):
        return None
    clean=studio.cleaner_export
    cuts=clean.removal_plan(source['duration'],data.get('cuts',[]),data.get('manual_cuts',[]))
    if any(fade for _,_,fade in cuts):return None
    spans=[(start,end)]
    for a,b,_ in cuts:
        spans=remaining_ranges(spans,[(a,b)],source['duration'])
    if not spans:raise ValueError('The removals cover the entire selected clip.')
    expected=sum(b-a for a,b in spans)
    original=clean.metadata(studio,source['path'],cancel)['streams']
    video=next((s for s in original if s['index']==source['video_index']),{})
    if video.get('codec_name')!='h264' or video.get('pix_fmt')!='yuv420p' or video.get('sample_aspect_ratio') not in (None,'1:1'):
        return None
    with tempfile.TemporaryDirectory(prefix='manual-copy-',dir=final.parent) as folder:
        work=Path(folder)
        target=work/'clip.mp4'
        try:
            if spans==[(0,source['duration'])]:
                info,_=clean.copy_recording(studio,source,original,target,progress,cancel)
                joins=[]
            else:
                plan=clean.copy_plan(studio,source,spans,original,cancel)
                if any(abs(item['start']-a)>.001 or abs(item['end']-b)>.001 for item,(a,b) in zip(plan,spans)):
                    return None
                info,_,_,joins,_=clean.copy_ranges(studio,source,original,spans,work,target,progress,cancel)
            clean.validate_output(studio,target,info,expected,joins,cancel)
        except ValueError:
            return None
        clean.check(cancel)
        stat=source['path'].stat()
        if (stat.st_size,stat.st_mtime_ns)!=source['revision']:
            raise ValueError('The recording changed during export. Import it again.')
        target.replace(final)
    return float(info['format']['duration'])


def cut_export(studio,result,data,progress,cancel=None):
    """Join retained ranges from the rendered clip, preserving its effect timing."""
    path=Path(result['path'])
    temporary=path.with_suffix('.cuts.partial.mp4')
    try:
        start,end=map(float,(data['start'],data['end']))
        info=studio.probe(path)
        reveal=data.get('reveal') or {}
        hold=freeze_seconds(reveal)
        split=float(reveal.get('time',0))
        cuts=[]
        fades={}
        for group,manual in ((data.get('cuts',[]),False),(data.get('manual_cuts',[]),True)):
            if not isinstance(group,list) or len(group)>40:raise ValueError('Use up to 40 removals of each type.')
            for cut in group:
                if not isinstance(cut,(list,tuple)) or len(cut)!=(3 if manual else 2):
                    raise ValueError('Check the removal timestamps and transition.')
                left,right=map(float,cut[:2])
                if not math.isfinite(left) or not math.isfinite(right) or not 0<=left<right:
                    raise ValueError('Check the removal timestamps.')
                a,b=max(left,start)-start,min(right,end)-start
                if b<=a:continue
                # A Freeze at the beginning of a removed section belongs to that section.
                a+=hold if a>split else 0
                b+=hold if b>split else 0
                cuts.append((a,b))
                if manual:
                    fade=float(cut[2])
                    if not math.isfinite(fade) or not 0<=fade<=4:raise ValueError('Choose a fade from 0 to 4 seconds.')
                    if fade:fades[a,b]=fade/2
        if not cuts:return result
        # Fade the actual join even when another removal extends the gap.
        merged=[]
        for left,right in sorted(cuts):
            fade=fades.get((left,right),0)
            if merged and left<=merged[-1][1]:
                a,b,prior=merged[-1]
                merged[-1]=(a,max(right,b),max(prior,fade))
            else:merged.append((left,right,fade))
        fades={(a,b):f for a,b,f in merged}
        cuts=[(a,b) for a,b,_ in merged]
        spans=[(0,info['duration'])]
        for a,b in cuts:
            b=min(b,info['duration'])
            if a<b:spans=remaining_ranges(spans,[(a,b)],info['duration'])
        if not spans:raise ValueError('The removals cover the entire selected clip.')
        progress(65,'Joining retained footage')
        filters=[];streams=[]
        for i,(a,b) in enumerate(spans):
            length=b-a
            incoming=fades.get((spans[i-1][1],a),0) if i else 0
            outgoing=fades.get((b,spans[i+1][0]),0) if i+1<len(spans) else 0
            fade_in,fade_out=min(incoming,length/2),min(outgoing,length/2)
            video=f'[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS'
            if fade_in:video+=f',fade=t=in:st=0:d={fade_in}'
            if fade_out:video+=f',fade=t=out:st={length-fade_out}:d={fade_out}'
            filters.append(video+f'[v{i}]')
            streams.append(f'[v{i}]')
            if info['audio']:
                filters.append(f'[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]')
                streams.append(f'[a{i}]')
        has_audio=bool(info['audio'])
        filters.append(f'{"".join(streams)}concat=n={len(spans)}:v=1:a={int(has_audio)}[video]'+('[audio]' if has_audio else ''))
        args=['-i',str(path),'-filter_complex_threads','2','-filter_complex',';'.join(filters),'-map','[video]','-c:v','libx264','-threads','4','-preset','fast','-crf','18']
        if has_audio:args+=['-map','[audio]','-c:a','aac','-b:a','256k']
        total=sum(b-a for a,b in spans)
        def joining(at):
            studio.cleaner_export.check(cancel)
            progress(65+min(33,33*max(0,at)/total),'Joining edited sections')
        studio.encode(args+['-movflags','+faststart'],temporary,joining)
        checked=studio.probe(temporary)
        durations=[b-a for a,b in spans]
        if has_audio and not checked['audio']:raise ValueError('The retained clip lost its audio track.')
        joins=[sum(durations[:i]) for i in range(1,len(durations))]
        info=studio.cleaner_export.metadata(studio,temporary,cancel)
        if has_audio and data.get('manual_cuts'):
            original=studio.cleaner_export.metadata(studio,path,cancel)
            studio.cleaner_export.verify_audio(studio,temporary,info,original['streams'],cancel,check_sync=True)
        studio.cleaner_export.validate_output(studio,temporary,info,sum(durations),joins,cancel,.25)
        studio.cleaner_export.check(cancel)
        temporary.replace(path)
        return {**result,'duration':checked['duration'],'size':path.stat().st_size}
    except Exception:
        path.unlink(missing_ok=True)
        with studio.LOCK:studio.MEDIA.pop(result['media'],None)
        raise
    finally:temporary.unlink(missing_ok=True)

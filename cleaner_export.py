"""Footage Cleaner exports. Stream-copy only independently decodable ranges."""
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid
from fractions import Fraction

import activity


MAX_SHIFT = .25
EPSILON = .000002


class Cancelled(Exception):
    pass


class AudioError(ValueError):
    def __init__(self,message,track=None):
        super().__init__(message)
        self.track=track


def check(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled('Footage Cleaner export cancelled.')


def capture(studio, args, cancel, timeout=25, strict=False):
    deadline = time.monotonic() + timeout
    with studio.child(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        while True:
            check(cancel)
            if time.monotonic() >= deadline:
                raise ValueError('FFmpeg media inspection took too long.')
            try:
                output, error = process.communicate(timeout=.25)
                break
            except subprocess.TimeoutExpired:
                continue
        if process.returncode or (strict and error.strip()):
            raise ValueError(error.decode('utf-8','replace').strip()[-500:] or 'FFmpeg could not read this media.')
    return output


def metadata(studio, path, cancel):
    return json.loads(capture(studio,[studio.tool('ffprobe'),'-v','error','-show_streams','-show_format',
                                    '-of','json',str(path)],cancel))


def video_packets(studio, path, index, windows, cancel):
    intervals=','.join(f'{max(0,start):.6f}%{end:.6f}' if end is not None else f'{max(0,start):.6f}%'
                       for start,end in windows)
    fields='packet=pts,dts,pos,size,flags'
    args=[studio.tool('ffprobe'),'-v','error','-select_streams',str(index),'-read_intervals',intervals,
          '-show_packets','-show_entries',fields,'-of','json',str(path)]
    records=json.loads(capture(studio,args,cancel))['packets']
    by_dts={int(p['dts']):p for p in records if 'pts' in p and 'dts' in p and 'pos' in p and 'D' not in p.get('flags','')}
    return [by_dts[dts] for dts in sorted(by_dts)]


def packet_bytes(file, packet):
    file.seek(int(packet['pos']))
    return file.read(int(packet['size']))


def idr(data, length_size):
    pos=0
    while pos+length_size<len(data):
        length=int.from_bytes(data[pos:pos+length_size],'big')
        pos+=length_size
        if length<1 or pos+length>len(data):return False
        if data[pos]&31==5:return True
        pos+=length
    return False


def copy_plan(studio, source, spans, streams, cancel):
    video=next(s for s in streams if s['index']==source['video_index'])
    if (video['codec_name']!='h264' or video.get('is_avc')!='true'
            or float(video.get('start_time',0))!=0):
        raise ValueError('This stream layout needs precise encoding for compatible joins.')
    base=Fraction(video['time_base'])
    size=int(video['nal_length_size'])
    duration=source['duration']
    tolerance=min(MAX_SHIFT,1/max(1,source['fps']))
    boundaries=sorted({a for a,_ in spans}|{b for _,b in spans if b<duration-EPSILON})
    windows=[(t-MAX_SHIFT-.05,t+MAX_SHIFT+.20) for t in boundaries]
    packets=video_packets(studio,source['path'],source['video_index'],windows,cancel)
    keys=[p for p in packets if 'K' in p.get('flags','')]
    previous={int(p['dts']):prior for prior,p in zip(packets,packets[1:])}
    def pts(p):return float(int(p['pts'])*base)
    plan=[]
    with source['path'].open('rb') as recording:
        for left,right in spans:
            starts=[p for p in keys if left-EPSILON<=pts(p)<=left+tolerance]
            stops=[p for p in keys if right-tolerance<=pts(p)<=right+EPSILON]
            if not starts or (not stops and right<duration-EPSILON):
                raise ValueError('A removal boundary is more than one frame from a safe keyframe.')
            first=min(starts,key=pts)
            first_data=packet_bytes(recording,first)
            if not idr(first_data,size):
                raise ValueError('A retained section does not start with an independent H.264 frame.')
            start=pts(first)
            stop=max(stops,key=pts) if right<duration-EPSILON else None
            end=pts(stop) if stop else duration
            if end<=start or end-start<.04:
                raise ValueError('A retained section would be lost at the available keyframes.')
            part={'start':start,'end':end,'inpoint':math.ceil(int(first['pts'])*base*1_000_000)/1_000_000,
                  'first':hashlib.sha256(first_data).digest()}
            if stop is not None:
                stop_dts=int(stop['dts'])
                tail=previous.get(stop_dts)
                if tail is None or not idr(packet_bytes(recording,stop),size):
                    raise ValueError('A removal starts inside an open group of frames.')
                if (stop_dts-int(tail['dts']))*base>.15 or any(
                        pts(p)>=end for p in packets
                        if stop_dts-1/base<int(p['dts'])<stop_dts):
                    raise ValueError('Reordered frames cross a proposed cut.')
                part.update(outpoint=math.floor(stop_dts*base*1_000_000)/1_000_000,
                            last=hashlib.sha256(packet_bytes(recording,tail)).digest())
            plan.append(part)
    return plan


def verify_copy(studio, temp, info, original, plan, padding, cancel):
    vid=next(s for s in info['streams'] if s['codec_type']=='video')
    src=next(s for s in original if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic'))
    if any(vid.get(k)!=src.get(k) for k in ('codec_name','width','height')):
        raise ValueError('The copied output changed video format.')
    # FFprobe's inferred r_frame_rate can change when an audio join nudges a
    # timestamp. For constant-rate sources verify the actual retained frame count.
    if src.get('r_frame_rate')==src.get('avg_frame_rate') and src.get('avg_frame_rate') not in (None,'0/0') and vid.get('nb_frames'):
        rate=Fraction(src['avg_frame_rate'])
        frame_count=round(sum(p['end']-p['start'] for p in plan)*rate)
        if abs(int(vid['nb_frames'])-frame_count)>1:
            raise ValueError('The copied output did not preserve the expected video frames.')
    expected=0
    joins=[]
    for part in plan:
        joins.append(expected)
        expected+=part['end']-part['start']+padding
    expected-=padding
    if abs(float(info['format']['duration'])-expected)>.12:
        raise ValueError('The copied output did not match the planned duration.')
    windows=[(at-.09,at+.18) for at in joins]
    if plan[-1].get('last'):windows.append((expected-.12,None))
    output=video_packets(studio,temp,vid['index'],windows,cancel)
    base=float(Fraction(vid['time_base']))
    with temp.open('rb') as file:
        for i,(at,part) in enumerate(zip(joins,plan)):
            near=[j for j,p in enumerate(output) if 'K' in p.get('flags','') and abs(int(p['pts'])*base-at)<=.08]
            found=next((j for j in near if hashlib.sha256(packet_bytes(file,output[j])).digest()==part['first']),None)
            if found is None or (i==0 and found!=0):
                raise ValueError('The copied output did not start on the planned frames.')
            if i and (not found or hashlib.sha256(packet_bytes(file,output[found-1])).digest()!=plan[i-1]['last']):
                raise ValueError('The copy included unexpected frames at a join.')
        if plan[-1].get('last') and hashlib.sha256(packet_bytes(file,output[-1])).digest()!=plan[-1]['last']:
            raise ValueError('The copied output retained unexpected frames at the end.')


def quote_path(path):
    return "'" + path.as_posix().replace("'", "'\\''") + "'"


def copy_ranges(studio, source, streams, spans, work, target, progress, cancel):
    plan=copy_plan(studio,source,spans,streams,cancel)
    audio=[s for s in streams if s['codec_type']=='audio']
    transcode={i for i,s in enumerate(audio) if s['codec_name']!='aac' or s.get('profile') not in ('LC','HE-AAC','HE-AACv2')}
    # Allow an AAC packet of preroll for copied tracks, with the same offset for every stream.
    def attempt(convert):
        padding=max((1024/int(s['sample_rate']) for i,s in enumerate(audio) if i not in convert),default=0)
        return copy_with_audio(studio,source,streams,spans,plan,padding,audio,convert,work,target,progress,cancel)
    try:
        return attempt(transcode)
    except ValueError as exc:
        audio_failure=isinstance(exc,AudioError) or audio_diagnostic(str(exc))
        timestamp_failure='unsafe timestamps' in str(exc) and '[vost' not in str(exc)
        if len(transcode)<len(audio) and (audio_failure or timestamp_failure):
            activity.emit('FFmpeg','Retrying the audio as AAC while copying the original video.','warning')
            target.unlink(missing_ok=True)
            stream=re.search(r'\[aost#0:(\d+)/copy',str(exc))
            track=getattr(exc,'track',None)
            if track is None and stream:track=int(stream[1])-1
            retry_tracks=(transcode|{track} if track in range(len(audio)) and track not in transcode else set(range(len(audio))))
            try:return attempt(retry_tracks)
            except ValueError as retry:
                if isinstance(retry,AudioError) or audio_diagnostic(str(retry)):
                    raise AudioError(f'Could not preserve playable audio. {retry}') from retry
                raise
        if audio_failure:
            raise AudioError(f'Could not preserve playable audio. {exc}') from exc
        raise


def audio_diagnostic(message):
    return bool(re.search(r'\[(?:aost|aist|af#|aac\s)|audio stream|audio track',message,re.I))


def copy_with_audio(studio,source,streams,spans,plan,padding,audio,convert,work,target,progress,cancel):
    total=sum(part['end']-part['start'] for part in plan)+padding*(len(plan)-1)
    listing=work/'copy.ffconcat'
    lines=['ffconcat version 1.0']
    for part in plan:
        lines.extend([f'file {quote_path(source["path"])}',f'inpoint {part["inpoint"]:.6f}'])
        if 'outpoint' in part:lines.append(f'outpoint {part["outpoint"]:.6f}')
        lines.append(f'duration {part["end"]-part["start"]+padding:.6f}')
    listing.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    message='Fast Export · video copy, converting audio to AAC' if convert else 'Fast Export · stream copy'
    progress(3,message)
    def copying(at):
        check(cancel)
        progress(min(96,3+93*max(0,at)/total),message)
    timestamps=['-copyts'] if convert or plan[0]['start']>0 else []
    maps=['-map',f"0:{source['video_index']}"]
    for stream in audio:
        maps+=['-map',f"0:{stream['index']}"]
    codecs=['-c','copy']
    for index in sorted(convert):
        codecs+=[f'-c:a:{index}','aac',f'-b:a:{index}','256k',
                 f'-filter:a:{index}','aresample=async=1:first_pts=0']
    studio.encode([*timestamps,'-f','concat','-safe','0','-auto_convert','0','-i',str(listing),
                   *maps,*codecs,'-avoid_negative_ts','disabled'],
                  target,copying,check_timestamps=True)
    check(cancel)
    progress(97,'Fast Export · verifying keyframes and audio tracks')
    info=metadata(studio,target,cancel)
    verify_audio(studio,target,info,streams,cancel,converted=convert,check_sync=True)
    verify_copy(studio,target,info,streams,plan,padding,cancel)
    adjustment=sum((b-a)-(p['end']-p['start']) for (a,b),p in zip(spans,plan))
    joins=[sum(part['end']-part['start']+padding for part in plan[:i]) for i in range(1,len(plan))]
    return info,adjustment,bool(convert),joins,total


def verify_audio(studio,target,info,source,cancel,converted=None,check_sync=False):
    original=[s for s in source if s['codec_type']=='audio']
    output=[s for s in info['streams'] if s['codec_type']=='audio']
    if len(output)!=len(original):
        raise AudioError(f'Expected {len(original)} audio tracks but the cleaned file contains {len(output)}.')
    if not output:return
    video=next(s for s in info['streams'] if s['codec_type']=='video')
    for i,(a,b) in enumerate(zip(original,output)):
        reencoded=converted is None or i in converted
        if (b['codec_name']!=('aac' if reencoded else a['codec_name']) or b['channels']!=a['channels']
                or (not reencoded and b['sample_rate']!=a['sample_rate'])):
            raise AudioError(f'Audio track {i+1} did not preserve its expected format.',i)
        if check_sync:
            try:
                aligned=(abs(float(b['start_time'])-float(video['start_time']))<=.075
                         and abs(float(b['duration'])-float(video['duration']))<=.09)
            except (KeyError,ValueError):
                aligned=False
            if not aligned:raise AudioError(f'Audio track {i+1} and video did not stay aligned.',i)
    duration=float(info['format']['duration'])
    intervals=','.join(f'{at:.6f}%+0.65' for at in (0,duration/2) if at==0 or duration>1.3)
    args=[studio.tool('ffprobe'),'-v','error','-err_detect','explode','-select_streams','a',
          '-read_intervals',intervals,'-show_frames','-show_entries','frame=stream_index,nb_samples',
          '-of','json',str(target)]
    try:
        decoded=json.loads(capture(studio,args,cancel,strict=True))
    except ValueError as exc:
        raise AudioError('The export contains audio that FFmpeg could not decode.') from exc
    playable={frame['stream_index'] for frame in decoded.get('frames',[]) if frame.get('nb_samples',0)>0}
    for i,stream in enumerate(output):
        if stream['index'] not in playable:
            raise AudioError(f'Audio track {i+1} contains no decodable samples in the cleaned recording.',i)


SOFTWARE=['libx264','-preset','fast','-crf','18','-threads','4']
HARDWARE=[
    ['h264_nvenc','-preset','p5','-rc','vbr','-cq','18','-b:v','0'],
    ['h264_qsv','-global_quality','18'],
    ['h264_amf','-quality','quality','-rc','cqp','-qp_i','18','-qp_p','18','-qp_b','18'],
]


def choose_encoder(studio, source, spans, total, cancel):
    if total<90 or source['width']%2 or source['height']%2:return SOFTWARE
    left,right=max(spans,key=lambda pair:pair[1]-pair[0])
    duration=min(3,right-left)
    if duration<2:return SOFTWARE
    args=[studio.tool('ffmpeg'),'-hide_banner','-nostdin','-v','error','-ss',f'{left:.6f}',
          '-i',str(source['path']),'-t',str(duration),'-map',f"0:{source['video_index']}",'-an']
    def timed(codec):
        start=time.monotonic()
        try:capture(studio,[*args,'-c:v',*codec,'-pix_fmt','yuv420p','-f','null','-'],cancel,12)
        except ValueError:return float('inf')
        return time.monotonic()-start
    baseline=timed(SOFTWARE)
    for codec in HARDWARE:
        seconds=timed(codec)
        if math.isfinite(seconds) and seconds<baseline*.80:return codec
    return SOFTWARE


def precise_ranges(studio, source, streams, spans, work, target, progress, cancel, codec, fades=None):
    total=sum(b-a for a,b in spans)
    message=f'Precise Export · re-encoding video with {codec[0]}'
    entries=[]
    elapsed=0
    for i,(a,b) in enumerate(spans,1):
        check(cancel)
        part=work/f'part-{i:03d}.mkv'
        stage=f'{message} · section {i} of {len(spans)}'
        def encoding(at):
            check(cancel)
            progress(min(93,93*(elapsed+max(0,at))/total),stage)
        video=f'trim=start={a:.6f}:end={b:.6f},setpts=PTS-{a:.6f}/TB,scale=trunc(iw/2)*2:trunc(ih/2)*2'
        if fades:
            incoming=min(fades.get((spans[i-2][1],a),0),b-a)/2 if i>1 else 0
            outgoing=min(fades.get((b,spans[i][0]),0),b-a)/2 if i<len(spans) else 0
            if incoming:video+=f',fade=t=in:st=0:d={incoming}'
            if outgoing:video+=f',fade=t=out:st={b-a-outgoing}:d={outgoing}'
        audio=(f'atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-{a:.6f}/TB,'
               f'aresample=async=1:first_pts=0,apad=whole_dur={b-a:.6f}')
        studio.encode(['-copyts','-start_at_zero','-ss',f'{max(0,a-1):.6f}','-i',str(source['path']),
                       '-map',f"0:{source['video_index']}",'-map','0:a?','-af',audio,'-c:a','pcm_s16le',
                       '-vf',video,'-filter_threads','2',
                       '-c:v',*codec,'-pix_fmt','yuv420p','-fps_mode','passthrough'],part,
                      encoding)
        entries.extend([f"file '{part.name}'",f'duration {b-a:.6f}'])
        elapsed+=b-a
    listing=work/'precise.ffconcat'
    listing.write_text('\n'.join(entries)+'\n',encoding='ascii')
    check(cancel)
    progress(95,'Precise Export · joining sections and encoding all audio tracks')
    studio.encode(['-f','concat','-safe','1','-i',listing.name,'-map','0:v:0','-map','0:a?',
                   '-c:v','copy','-c:a','aac','-b:a','256k'],target,lambda _:check(cancel),cwd=work)
    info=metadata(studio,target,cancel)
    verify_audio(studio,target,info,streams,cancel,check_sync=True)
    if abs(float(info['format']['duration'])-total)>max(.15,len(spans)/max(1,source['fps'])):
        raise ValueError('The cleaned recording failed precise duration verification.')
    return info


def removal_plan(duration, confirmed, manual):
    """Union original-time edits, keeping a single transition for each join."""
    rows=[]
    for group,size in ((confirmed,2),(manual,3)):
        if not isinstance(group,list) or len(group)>40:
            raise ValueError('Use up to 40 manual and 40 confirmed removals.')
        for row in group:
            if not isinstance(row,(list,tuple)) or len(row)!=size:
                raise ValueError('Invalid removal or transition.')
            a,b=map(float,row[:2])
            fade=float(row[2]) if size==3 else 0
            if not 0<=a<b<=duration+.005 or a>=duration or not 0<=fade<=4:
                raise ValueError('Check removal boundaries and transition length.')
            rows.append((a,min(b,duration),fade))
    merged=[]
    for a,b,fade in sorted(rows):
        if merged and a<=merged[-1][1]:
            left,right,prior=merged[-1]
            merged[-1]=(left,max(right,b),max(prior,fade))
        else:merged.append((a,b,fade))
    return merged


def retained_ranges(duration, cuts):
    """Subtract the union of explicit cuts from the entire source timeline."""
    if not isinstance(cuts,list) or len(cuts)>80:
        raise ValueError('Use no more than 80 removal sections.')
    ordered=[]
    for cut in cuts:
        try:a,b=map(float,cut)
        except (TypeError,ValueError):raise ValueError('Check the removal timestamps.') from None
        if not 0<=a<b<=duration+.005 or a>=duration:
            raise ValueError('Check the removal timestamps.')
        ordered.append((a,min(b,duration)))
    retained=[]
    head=0
    for a,b in sorted(ordered):
        if a>head:retained.append((head,a))
        head=max(head,b)
    if head<duration:retained.append((head,duration))
    if not retained:raise ValueError('The selected sections remove the entire recording. Keep some footage to export.')
    return retained


def copy_recording(studio, source, original, target, progress, cancel):
    """Remux a no-cut export without the restrictions needed at joins."""
    audio=[stream for stream in original if stream['codec_type']=='audio']
    convert={i for i,stream in enumerate(audio) if stream['codec_name'] not in ('aac','mp3','ac3','eac3','alac','opus')}
    args=['-i',str(source['path']),'-map',f"0:{source['video_index']}"]
    for stream in audio:args+=['-map',f"0:{stream['index']}"]
    codecs=['-c','copy']
    for i in sorted(convert):codecs+= [f'-c:a:{i}','aac',f'-b:a:{i}','256k']
    def copying(at):
        check(cancel)
        progress(min(96,3+93*max(0,at)/source['duration']),'Fast Export · copying the full recording')
    studio.encode([*args,*codecs],target,copying,check_timestamps=True)
    info=metadata(studio,target,cancel)
    video=next(s for s in original if s['index']==source['video_index'])
    copied=next(s for s in info['streams'] if s['codec_type']=='video')
    for track,(before,after) in enumerate(zip(audio,(s for s in info['streams'] if s['codec_type']=='audio')),1):
        def offset(stream,picture):
            return float(stream.get('start_time',0))-float(picture.get('start_time',0))
        if abs(offset(after,copied)-offset(before,video))>.10:
            raise AudioError(f'Audio track {track} changed its offset from the video.')
    verify_audio(studio,target,info,original,cancel,converted=convert)
    return info,bool(convert)


def validate_output(studio,target,info,expected,joins,cancel,tolerance=.15):
    video=next((s for s in info['streams'] if s['codec_type']=='video' and s.get('width',0)>0),None)
    if video is None:raise ValueError('The export has no usable video stream.')
    duration=float(info.get('format',{}).get('duration',0))
    if not math.isfinite(duration) or abs(duration-expected)>tolerance:
        raise ValueError(f'Expected {expected:.3f} seconds, but the export contains {duration:.3f} seconds.')
    # A complete audio track can conceal truncated picture in the container duration.
    if video.get('duration') not in (None,'N/A'):
        picture=float(video['duration'])
        if not math.isfinite(picture) or abs(picture-expected)>tolerance:
            raise ValueError(f'Expected {expected:.3f} seconds of video, found {picture:.3f}.')
    # Decode short outputs in full and check the start, each join and the
    # tail of long outputs. Stream copy additionally verifies packet identity.
    windows=[(0,duration)] if duration<=20 else [(0,.75),*((max(0,j-.35),.85) for j in joins),(max(0,duration-.85),.85)]
    for start,length in windows:
        args=[studio.tool('ffmpeg'),'-nostdin','-v','error','-xerror','-ss',f'{start:.6f}',
              '-t',f'{length:.6f}','-i',str(target),'-map','0:v:0','-map','0:a?',
              '-vf','settb=1/1000,setpts=N*10','-fps_mode','passthrough','-enc_time_base:v','1:1000',
              '-af','asetpts=N/SR/TB',
              '-abort_on','empty_output','-f','null','-']
        try:capture(studio,args,cancel,strict=True)
        except ValueError as exc:raise ValueError(f'The export failed playback verification near {start:.3f} seconds. {exc}') from exc


def export(studio,source,spans,mode,progress,cancel=None,fades=None):
    check(cancel)
    original=metadata(studio,source['path'],cancel)['streams']
    mid=uuid.uuid4().hex
    name=re.sub(r'[^\w.-]+','_',Path(source['name']).stem).strip('._')[:60] or 'recording'
    studio.EXPORTS.mkdir(parents=True,exist_ok=True)
    final=studio.EXPORTS/f'{name}_Cleaned_{mid}.mp4'
    def show_method(method):
        activity.stage('FFmpeg',method)
        activity.emit('FFmpeg',method,'cleaner_export',method=method,path=str(final.resolve()))
    fallback=None
    shift=0
    converted=False
    expected=sum(b-a for a,b in spans)
    full=spans==[(0,source['duration'])]
    joins=[sum(b-a for a,b in spans[:i]) for i in range(1,len(spans))]
    with tempfile.TemporaryDirectory(prefix='playthru-cleaner-',dir=studio.EXPORTS) as scratch:
        work=Path(scratch)
        target=work/'cleaned.mp4'
        info=None
        if (mode=='fast' and not fades) or full:
            show_method('Fast Export · stream copy')
            progress(1,'Fast Export · checking copy compatibility and keyframes')
            try:
                if full:info,converted=copy_recording(studio,source,original,target,progress,cancel)
                else:info,shift,converted,joins_copy,copy_duration=copy_ranges(studio,source,original,spans,work,target,progress,cancel)
                adjusted_joins=[] if full else joins_copy
                progress(98,'Checking cleaned video duration and playback')
                validate_output(studio,target,info,expected if full else copy_duration,adjusted_joins,cancel)
            except AudioError:
                raise
            except (ValueError,KeyError,StopIteration) as exc:
                fallback=str(exc)
                activity.emit('FFmpeg',f'Precise fallback · {fallback}','warning')
                target.unlink(missing_ok=True)
                info=None;shift=0
        if info is None:
            show_method('Precise Export · re-encoding')
            progress(1,'Precise Export · checking video encoders')
            codec=choose_encoder(studio,source,spans,sum(b-a for a,b in spans),cancel)
            show_method(f'Precise Export · {codec[0]}')
            try:
                info=precise_ranges(studio,source,original,spans,work,target,progress,cancel,codec,fades)
            except AudioError:
                raise
            except ValueError:
                if codec==SOFTWARE:raise
                activity.emit('FFmpeg','Hardware encoding failed. Retrying with software encoding.','warning')
                codec=SOFTWARE
                show_method(f'Precise Export · {codec[0]}')
                info=precise_ranges(studio,source,original,spans,work,target,progress,cancel,codec,fades)
            progress(98,'Checking cleaned video duration and playback')
            validate_output(studio,target,info,expected,joins,cancel)
            method=f'Precise Export · video re-encoded with {codec[0]}'
        else:method='Fast Export · video copied, audio converted to AAC' if converted else 'Fast Export · original streams copied'
        check(cancel)
        stat=source['path'].stat()
        if (stat.st_size,stat.st_mtime_ns)!=source['revision']:
            raise ValueError('The recording changed during export. Import it again.')
        target.replace(final)
    with studio.LOCK:studio.MEDIA[mid]=final
    show_method(method)
    return dict(media=mid,name=final.name,path=str(final),size=final.stat().st_size,
                duration=float(info['format']['duration']),expected_duration=expected,method=method,fallback=fallback,alignment=shift,
                audio_tracks=sum(s['codec_type']=='audio' for s in info['streams']))

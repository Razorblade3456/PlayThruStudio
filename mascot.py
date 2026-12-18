"""Composite client-rendered mascot sprites at 12 fps without storing frame sequences."""
import base64
import math
import uuid
import text_overlays
import image_reveal
from pathlib import Path

import cv2
import numpy as np


def export(studio,s,d,progress,cancel):
    a,b,layout,framing,track=studio.render_options(s,d)
    duration=studio.editor.reveal_duration(d,b-a) if not d["mascot"].get("transparent") else b-a
    m=d['mascot']
    studio.activity.stage('Python','Preparing mascot animation frames')
    raw=base64.b64decode(m['atlas'],validate=True)
    if raw[:8]!=b'\x89PNG\r\n\x1a\n' or int.from_bytes(raw[16:20],'big')!=1536 or not 128<=int.from_bytes(raw[20:24],'big')<=4096:
        raise ValueError('Invalid mascot sprite sheet.')
    sheet=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_UNCHANGED)
    if sheet is None or sheet.ndim!=3 or sheet.shape[2]!=4:raise ValueError('Mascot artwork requires transparency.')
    order=m['frames']
    if len(order)!=math.ceil(duration*12) or any(type(i)!=int or not 0<=i<sheet.shape[0]//128*12 for i in order):raise ValueError('Invalid mascot timeline.')
    alpha=m.get('transparent') is True
    reveals,output_duration=([],duration) if alpha else image_reveal.plan(d,a,b,duration-(b-a))
    w,h=(1080,1920) if layout=='vertical' else (1920,1080)
    size=float(m['size']);x=float(m['x']);y=float(m['y'])
    if not (.08<=size<=.6 and 0<=x<=1 and 0<=y<=1):raise ValueError('Invalid mascot placement.')
    floating=float(m.get('flickFloat',0))
    if not 0<=floating<=1:raise ValueError('Invalid Flick floating intensity.')
    shifted=np.empty((128,128,4),dtype=sheet.dtype) if floating else None
    folder=studio.EXPORTS;folder.mkdir(parents=True,exist_ok=True)
    mid=uuid.uuid4().hex
    out=folder/(f'mascot_{mid[:10]}.'+('mov' if alpha else 'mp4'))
    tmp=out.with_suffix('.partial'+out.suffix)
    args=[studio.tool('ffmpeg'),'-v','error','-y','-f','rawvideo','-pix_fmt','bgra','-s','128x128','-r','12','-i','pipe:0']
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder) as work:
        if alpha:args+=['-c:v','qtrle','-pix_fmt','argb']
        else:
            args+=['-ss',str(a),'-i',str(s['path'])]
            vf=(f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}' if framing=='crop' else f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2')
            if framing=='blur' and layout=='vertical':vf=studio.editor.blurred_frame(w,h,d)
            vf=studio.picture_zoom(vf,w,h,d)
            outline=studio.editor.reveal_outline(d,w,h,b-a)
            if outline:(Path(work)/'reveal.ass').write_text(outline,encoding='utf-8-sig')
            vf=studio.editor.reveal_filter(vf,w,h,d,b-a)
            side=round(min(w,h)*size)
            base=f"[1:{s['video_index']}]{vf},setsar=1"
            effect_index=image_reveal.add_inputs(studio.DATA,args,reveals,2)
            if reveals:base=image_reveal.graph(base,image_reveal.filters(studio.DATA,work,reveals,w,h,duration))
            graph=f"{base}[base];[0:v]scale={side}:{side}[sprite];[base][sprite]overlay=(W-w)*{x}:(H-h)*{y}"
            if d.get('subtitle_enabled'):
                doc=studio.editor.export_subtitles(studio.subtitles,studio.DATA,s,a,b,d)
                (Path(work)/'words.ass').write_text(studio.subtitles.ass(studio.editor.timed_subtitles(doc,d),w,h),encoding='utf-8-sig')
                graph+=',ass=words.ass'
            text=text_overlays.script(d,w,h,a,b,duration-(b-a))
            if text:
                (Path(work)/'overlays.ass').write_text(text,encoding='utf-8-sig')
                graph+=',ass=overlays.ass'
            args+=['-filter_complex_threads','2','-filter_complex',graph+'[out]','-map','[out]','-c:v','libx264','-threads','4','-crf','18','-pix_fmt','yuv420p']
            if track is not None and 'volume' in d:args+=['-af',f"volume={min(1,max(0,float(d['volume'])))}"]
            if track is not None:args+=['-map',f'1:{track}','-c:a','aac','-b:a','256k']
        if not alpha:studio.editor.add_sound(args,d,duration,f'1:{track}' if track is not None else None,effect_index,image_reveal.audio_gain(reveals),image_reveal.reference_audio(reveals,duration))
        args+=['-t',str(output_duration),str(tmp.resolve())]
        studio.activity.stage('FFmpeg','Rendering mascot' + (' with corrected subtitles' if d.get('subtitle_enabled') else ''))
        try:
            with tempfile.TemporaryFile() as err, studio.child(args,cwd=work,stdin=-1,stderr=err) as p, p.stdin:
                for j,index in enumerate(order[:math.ceil(output_duration*12)]):
                    if cancel.is_set():raise studio.ai_worker.Cancelled('Mascot export cancelled.')
                    row,col=divmod(index,12)
                    frame=sheet[row*128:(row+1)*128,col*128:(col+1)*128]
                    if shifted is not None:
                        # Match the preview's rounded, continuous 48-frame hover cycle.
                        dy=math.floor(.5+floating*5*math.sin(j*2*math.pi/48))
                        if dy:
                            shifted.fill(0)
                            if dy>0:
                                shifted[dy:]=frame[:-dy]
                            else:
                                shifted[:dy]=frame[-dy:]
                            frame=shifted
                    p.stdin.write(frame.tobytes())
                    if j%12==0:progress(99*j/min(len(order),math.ceil(output_duration*12)),'Rendering mascot')
                p.stdin.close()
                if p.wait():raise ValueError('FFmpeg could not render the mascot.')
            if cancel.is_set():raise studio.ai_worker.Cancelled('Mascot export cancelled.')
            info=studio.probe(tmp)
            if abs(info['duration']-output_duration)>.25 or (not alpha and (track is not None or '[mixed]' in args) and not info['audio']):
                raise ValueError('Mascot export duration or audio could not be verified.')
            progress(99,'Checking export playback')
            media=studio.cleaner_export.metadata(studio,tmp,cancel)
            studio.cleaner_export.validate_output(studio,tmp,media,output_duration,[],cancel,.25)
            studio.cleaner_export.check(cancel)
            tmp.replace(out)
        finally:tmp.unlink(missing_ok=True)
    with studio.LOCK:studio.MEDIA[mid]=out
    return dict(media=mid,name=out.name,path=str(out),size=out.stat().st_size)

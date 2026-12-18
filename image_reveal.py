"""Validate imported artwork and share its reveal composition across preview and export."""
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import uuid


def asset(folder,key):
    if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key):
        raise ValueError('Choose an imported image.')
    path=folder/'image-reveals'/f'{key}.png'
    if not path.is_file():raise ValueError('The imported image is missing. Replace it to continue.')
    return path


def store_video(studio,path):
    source=studio.import_source(path)
    revision=source['revision']
    identifier=hashlib.sha256(json.dumps([source['path'],revision]).encode()).hexdigest()
    folder=studio.DATA/'image-reveals';folder.mkdir(parents=True,exist_ok=True)
    manifest=folder/(identifier+'.video.json')
    temporary=folder/(uuid.uuid4().hex+'.partial')
    try:
        temporary.write_text(json.dumps(source),encoding='utf-8')
        temporary.replace(manifest)
    finally:temporary.unlink(missing_ok=True)
    return {'asset':identifier,'kind':'video','name':source['name'],'duration':source['duration'],
            'has_audio':bool(source['audio'])}


def video_asset(folder,identifier):
    if not isinstance(identifier,str) or not re.fullmatch('[0-9a-f]{64}',identifier):
        raise ValueError('Choose an imported reference video.')
    try:
        source=json.loads((folder/'image-reveals'/(identifier+'.video.json')).read_text(encoding='utf-8'))
        path=Path(source['path']);stat=path.stat()
    except (OSError,ValueError,KeyError) as exc:
        raise ValueError('The reference video is missing. Replace it to continue.') from exc
    if [stat.st_size,stat.st_mtime_ns]!=source['revision']:
        raise ValueError('The reference video changed on disk. Import it again.')
    return {**source,'path':path}


def video_range(row,source):
    start=number(row,'mediaStart',0,0,source['duration'])
    end=number(row,'mediaEnd',min(source['duration'],start+3),0,source['duration'])
    if end-start<.05:raise ValueError('Choose at least 0.05 seconds of reference video.')
    return start,end


def video_proxy(studio,data):
    source=video_asset(studio.DATA,data['asset'])
    start,end=video_range(data,source)
    end=min(end,start+300)
    key=hashlib.sha256(f"{data['asset']}:{start}:{end}".encode()).hexdigest()
    folder=studio.CACHE/'media-reveal';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(key+'.mp4')
    if not path.is_file():
        temporary=path.with_suffix('.partial.mp4')
        try:
            studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-nostdin','-y','-ss',str(start),
                '-i',str(source['path']),'-t',str(end-start),'-map',f"0:{source['video_index']}",'-map','0:a:0?',
                '-vf','scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2',
                '-c:v','libx264','-preset','ultrafast','-crf','24','-threads','2','-pix_fmt','yuv420p',
                '-c:a','aac','-movflags','+faststart',str(temporary)],timeout=120,check=True,capture_output=True)
            temporary.replace(path)
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError('Could not prepare a playable reference preview.') from exc
        finally:temporary.unlink(missing_ok=True)
    path.touch()
    with studio.LOCK:
        studio.MEDIA[key]=path
        for stale in sorted(folder.glob('*.mp4'),key=lambda file:file.stat().st_mtime,reverse=True)[4:]:
            try:stale.unlink()
            except OSError:continue
            studio.MEDIA.pop(stale.stem,None)
    return {'media':key,'start':start,'end':end}


def read(raw):
    import cv2 as cv
    import numpy as np
    image=cv.imdecode(np.frombuffer(raw,np.uint8),cv.IMREAD_UNCHANGED)
    if image is None or image.dtype!=np.uint8 or image.size>40_000_000:
        raise ValueError('Choose a readable PNG, JPG, or WebP image under 10 megapixels.')
    if image.ndim==2:return cv.cvtColor(image,cv.COLOR_GRAY2BGRA)
    if image.shape[2]==3:return cv.cvtColor(image,cv.COLOR_BGR2BGRA)
    if image.shape[2]==4:return image
    raise ValueError('Unsupported image colors.')


def store(folder,data):
    try:raw=base64.b64decode(data.get('image',''),validate=True)
    except (ValueError,TypeError):raise ValueError('Choose a readable PNG, JPG, or WebP image.') from None
    if not (raw.startswith((b'\x89PNG\r\n\x1a\n',b'\xff\xd8\xff')) or raw[:4]==b'RIFF' and raw[8:12]==b'WEBP'):
        raise ValueError('Choose a PNG, JPG, or WebP image.')
    key=hashlib.sha256(raw).hexdigest()
    import cv2 as cv
    image=read(raw)
    if image.shape[0]*image.shape[1]>10_000_000:raise ValueError('Use an image under 10 megapixels.')
    path=folder/'image-reveals'/f'{key}.png'
    if not path.is_file():
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name(f'{key}-{uuid.uuid4().hex}.partial')
        try:
            ok,png=cv.imencode('.png',image,[cv.IMWRITE_PNG_COMPRESSION,2])
            if not ok:raise ValueError('Could not store the image.')
            temporary.write_bytes(png.tobytes())
            temporary.replace(path)
        finally:temporary.unlink(missing_ok=True)
    return {'asset':key}


def number(row,name,default,low,high):
    value=float(row.get(name,default))
    if not math.isfinite(value) or not low<=value<=high:raise ValueError(f'Invalid Image Reveal {name}.')
    return value


def options(row):
    fit=row.get('fit','fit')
    if fit not in ('fit','fill'):raise ValueError('Choose Fit or Fill for Image Reveal.')
    size=float(row.get('size',1))
    if not math.isfinite(size) or size<.15:raise ValueError('Invalid Image Reveal size.')
    return dict(fit=fit,blur=row.get('blur',True) is True,x=number(row,'x',.5,0,1),
                y=number(row,'y',.5,0,1),size=min(size,3))


def canvas(folder,row,w,h):
    import cv2 as cv
    import numpy as np
    image=read(asset(folder,row.get('asset')).read_bytes())
    cfg=options(row)
    ih,iw=image.shape[:2]
    def place(target,mode,size,x,y):
        factor=(max if mode=='fill' else min)(w/iw,h/ih)*size
        rw,rh=max(1,round(iw*factor)),max(1,round(ih*factor))
        left,top=round(w*x-rw/2),round(h*y-rh/2)
        a,b,c,d=max(0,left),max(0,top),min(w,left+rw),min(h,top+rh)
        if a>=c or b>=d:return
        # Render the viewport directly, avoiding an oversized intermediate when filling.
        m=np.array([[rw/iw,0,left-a],[0,rh/ih,top-b]],np.float64)
        pixels=cv.warpAffine(image,m,(c-a,d-b),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        alpha=pixels[:,:,3:4].astype(np.float32)/255
        target[b:d,a:c]=pixels[:,:,:3]*alpha+target[b:d,a:c]*(1-alpha)
    output=np.zeros((h,w,3),np.uint8)
    if cfg['blur'] and h>w:
        from editor import blur_sigma
        place(output,'fill',1,.5,.5)
        sigma=blur_sigma(w,{'blur':row.get('blur_strength',15)})
        scale=min(1,4/max(4,sigma))
        if scale<1:
            small=cv.resize(output,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv.INTER_AREA)
            output=cv.resize(cv.GaussianBlur(small,(0,0),sigma*scale,borderType=cv.BORDER_REPLICATE),(w,h))
        else:
            output=cv.GaussianBlur(output,(0,0),sigma,borderType=cv.BORDER_REPLICATE)
    place(output,cfg['fit'],cfg['size'],cfg['x'],cfg['y'])
    return output


def preview(folder,row):
    import cv2 as cv
    vertical=row.get('layout')=='vertical'
    image=canvas(folder,row,360 if vertical else 640,640 if vertical else 360)
    ok,encoded=cv.imencode('.jpg',image,[cv.IMWRITE_JPEG_QUALITY,91])
    if not ok:raise ValueError('Could not display Image Reveal.')
    return {'image':base64.b64encode(encoded).decode('ascii')}


def plan(data,start,end,hold=0):
    rows=data.get('image_reveals',[])
    if not isinstance(rows,list) or len(rows)>12:raise ValueError('Use up to 12 image reveals.')
    split=float((data.get('reveal') or {}).get('time',0))
    def clock(t):
        relative=t-start
        return relative+(hold if relative>split else 0)
    timed=[]
    duration=end-start+hold
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Invalid image reveal.')
        a=number(row,'start',0,0,1e8);b=number(row,'end',0,0,1e8)
        if b<=a:raise ValueError('Image Reveal must end after it starts.')
        if b<=start or a>=end:continue
        if any(left<=max(a,start) and right>=min(b,end) for left,right,*_ in [*data.get('manual_cuts',[]),*data.get('cuts',[])]):
            continue
        tail=row.get('tail') is True
        fades=number(row,'fade',.5,0,5)
        audio=row.get('audio','keep')
        if audio not in ('keep','fade','mute'):raise ValueError('Choose how Image Reveal handles audio.')
        left,right=clock(max(start,a)),clock(min(end,b))
        fade=min(fades,(right-left)/(1 if tail else 2))
        timed.append(dict(row={**row,'blur_strength':data.get('blur',15)},a=left,b=right,fade=fade,
                          tail=tail,audio=audio,skip=max(0,start-a)))
        if tail:duration=min(duration,right)
    return [row for row in timed if row['a']<duration],duration


def opacity_expression(row):
    a,b,f=row['a'],row['b'],row['fade']
    body='1'
    if f:
        body=f'clip((t-{a:.9f})/{f:.9f},0,1)'
        if not row['tail']:body=f'min({body},clip(({b:.9f}-t)/{f:.9f},0,1))'
    return f'if(between(t,{a:.9f},{b:.9f}),{body},0)'


def audio_gain(rows):
    parts=[]
    for row in rows:
        if row['audio']=='mute':parts.append(f"not(between(t,{row['a']:.9f},{row['b']:.9f}))")
        if row['audio']=='fade':parts.append(f"(1-({opacity_expression(row)}))")
        level=number(row['row'],'originalVolume',1,0,1)
        if level<1:parts.append(f"(1-{1-level}*({opacity_expression(row)}))")
    return '*'.join(parts)


def add_inputs(folder,args,rows,first):
    """Insert scoped reference inputs before output options and map their stream indexes."""
    inputs=[]
    for row in rows:
        layer=row['row']
        if layer.get('kind')!='video':continue
        source=video_asset(folder,layer.get('asset'))
        a,b=video_range(layer,source)
        a=min(b-.05,a+row['skip'])
        length=min(b-a,row['b']-row['a'])
        row.update(source=source,input=first,media_length=length)
        inputs.extend(['-ss',str(a),'-t',str(length),'-i',str(source['path'])])
        first+=1
    if inputs:
        index=max(i for i,arg in enumerate(args) if arg=='-i')+2
        args[index:index]=inputs
    return first


def reference_audio(rows,duration):
    filters=[]
    for i,row in enumerate(rows):
        source=row.get('source')
        if not source or not source['audio']:continue
        volume=number(row['row'],'mediaVolume',0,0,1)
        if not volume:continue
        index=source['audio'][0]['index']
        fade=min(row['fade'],row['media_length'])
        tail='' if row['tail'] or not fade else f",afade=t=out:st={row['b']-row['a']-fade}:d={fade}"
        intro=f',afade=t=in:st=0:d={fade}' if fade else ''
        expression=(f"[{row['input']}:{index}]aresample=48000,asetpts=PTS-STARTPTS,volume={volume}"
                    f"{intro}{tail},adelay={round(row['a']*1000)}:all=1,apad=whole_dur={duration}")
        filters.append((expression,f'referenceAudio{i}'))
    return filters


def video_canvas(row,index,w,h):
    from editor import blur_sigma
    layer,source=row['row'],row['source']
    cfg=options(layer)
    iw,ih=source['width'],source['height']
    factor=(max if cfg['fit']=='fill' else min)(w/iw,h/ih)*cfg['size']
    rw,rh=max(2,round(iw*factor)),max(2,round(ih*factor))
    x,y=round(w*cfg['x']-rw/2),round(h*cfg['y']-rh/2)
    front,back=f'irfront{index}',f'irback{index}'
    foreground=f'irsharp{index}';background=f'irsoft{index}'
    if cfg['blur'] and h>w:
        sigma=blur_sigma(w,{'blur':layer.get('blur_strength',15)})
        fill=(f'scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,'
              f'crop={w}:{h},gblur=sigma={sigma}')
    else:fill=f'scale={w}:{h},drawbox=color=black:t=fill'
    return (f"[{row['input']}:{source['video_index']}]setpts=PTS-STARTPTS,split[{front}][{back}];"
            f"[{back}]{fill},setsar=1[{background}];"
            f"[{front}]scale={rw}:{rh},setsar=1[{foreground}];"
            f"[{background}][{foreground}]overlay=x={x}:y={y}:format=auto:shortest=1")


def filters(folder,work,rows,w,h,duration):
    import cv2 as cv
    result=[]
    for i,row in enumerate(rows):
        a,b,f=row['a'],row['b'],row['fade']
        if 'source' in row:
            source=video_canvas(row,i,w,h)+f",format=rgba,tpad=stop_mode=clone:stop_duration={b-a:.6f}"
            if f:
                source+=f',fade=t=in:st=0:d={f:.9f}:alpha=1'
                if not row['tail']:source+=f',fade=t=out:st={b-a-f:.9f}:d={f:.9f}:alpha=1'
            source+=f',setpts=PTS-STARTPTS+{a:.9f}/TB'
            result.append((source,f"overlay=eof_action=pass:enable='gte(t,{a:.9f})*lt(t,{b:.9f})'"))
            continue
        name=f'image-reveal-{i}.png'
        if not cv.imwrite(str(Path(work)/name),canvas(folder,row['row'],w,h)):
            raise ValueError('Could not prepare the Media Reveal for export.')
        source=f'movie={name},format=rgba,tpad=stop_mode=clone:stop_duration={duration:.6f},setpts=PTS-STARTPTS'
        if f:
            source+=f',fade=t=in:st={a:.9f}:d={f:.9f}:alpha=1'
            if not row['tail']:source+=f',fade=t=out:st={b-f:.9f}:d={f:.9f}:alpha=1'
        result.append((source,f"overlay=eof_action=pass:enable='between(t,{a:.9f},{b:.9f})'"))
    return result


def graph(base,steps,suffix=''):
    chain=[]
    for i,(source,overlay) in enumerate(steps):
        chain.append(f'{base}[irbase{i}];{source}[irimage{i}]')
        base=f'[irbase{i}][irimage{i}]{overlay}'
    return ';'.join([*chain,base+suffix])

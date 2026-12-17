"""Decode an aligned flash and tone after trimming, at each proxy size and final resolution."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import numpy as np
from ai_fixture import studio
import editor

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    studio.CACHE=root/'cache';studio.EXPORTS=root/'exports'
    file=root/'sync.mkv'
    ff=studio.tool('ffmpeg')
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i',"color=black:s=1280x720:r=30:d=3,drawbox=color=white:t=fill:enable='between(t,1.5,1.7)'",
                    '-f','lavfi','-i',"aevalsrc=if(between(t\\,1.5\\,1.7)\\,0.4*sin(2*PI*800*t)\\,0):s=48000:d=3",'-c:v','libx264','-threads','2','-c:a','aac',str(file)],check=True)
    s=studio.source_for(studio.import_source(file)['id'])
    for q in (360,480,720,None,"blur"):
        d=dict(start=.25,end=2.75,quality=q,volume=.5)
        if q=="blur":
            r=studio.render(s,{**d,"layout":"vertical","framing":"blur"})
        elif q:
            r=editor.cached_preview(studio,s,d,lambda *_:None)
        else:r=studio.render(s,d)
        path=studio.MEDIA[r['media']]
        def read(flags):
            return studio.run_cmd([ff,'-v','error','-i',str(path),*flags,'pipe:1'],capture_output=True,check=True).stdout
        gray=np.frombuffer(read(['-an','-vf','scale=1:1,format=gray','-f','rawvideo']),np.uint8)
        audio=np.frombuffer(read(['-vn','-ac','1','-ar','48000','-f','s16le']),'<i2').astype(float)
        visual=np.where(gray>170)[0][0]/30
        sound=np.where(abs(audio)>1200)[0][0]/48000
        assert abs(visual-sound)<.065,(q,visual,sound)
        print(q or 'export','AV offset ms',round(1000*(visual-sound),2))
        if q=="blur":
            top=np.frombuffer(read(['-an','-vf','crop=1080:200:0:100,scale=1:1,format=gray','-f','rawvideo']),np.uint8)
            assert np.where(top>170)[0][0]==np.where(gray>170)[0][0]
    import cinematics
    result=cinematics.combine(studio,s,[(0,.4),(.9,3)],s['audio'][0]['index'],lambda *_:None,label='Cleaned')
    path=studio.MEDIA[result['media']]
    gray=np.frombuffer(read(['-an','-vf','scale=1:1,format=gray','-f','rawvideo']),np.uint8)
    pcm=np.frombuffer(read(['-vn','-ac','1','-ar','48000','-f','s16le']),'<i2').astype(float)
    flash=np.where(gray>170)[0][0]/30
    tone=np.where(abs(pcm)>1200)[0][0]/48000
    assert abs(flash-1)<.07 and abs(flash-tone)<.065,(flash,tone)
    print('PASS cleaned recording shifted flash and tone together; AV offset ms',round(1000*(flash-tone),2))
    # Motion and sound after a one-second hold must move by the same amount.
    hold=dict(rect=[.25,.25,.5,.5],time=.75,duration=2,zoom=1,freeze=True,freeze_duration=1,sound='Tap')
    studio.DATA=root
    studio.subtitles.project(root,s,.25,2.75,{'words':[{'text':'AFTER','start':1.25,'end':1.45}]})
    result=studio.render(s,dict(start=.25,end=2.75,layout='vertical',framing='blur',reveal=hold,subtitle_enabled=True))
    path=studio.MEDIA[result['media']]
    assert abs(studio.probe(path)['duration']-3.5)<.07
    samples=np.frombuffer(read(['-vn','-ac','1','-ar','48000','-f','s16le']),'<i2').astype(float)
    assert max(abs(samples[int(.77*48000):int(.87*48000)]))>1000
    assert max(abs(samples[48000:int(1.72*48000)]))<100
    sound=np.where(abs(samples[int(1.8*48000):])>2000)[0][0]/48000+1.8
    assert abs(sound-2.25)<.065,sound
    frames=np.frombuffer(read(['-an','-vf','crop=1080:200:0:100,scale=1:1,format=gray','-f','rawvideo']),np.uint8)
    assert abs(np.where(frames>170)[0][0]/30-sound)<.065
    def dark_letters(t):
        frame=studio.run_cmd([ff,'-v','error','-ss',str(t),'-i',str(path),'-frames:v','1','-vf','crop=480:120:300:900,scale=120:30,format=gray','-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
        return sum(40<p<200 for p in frame)
    assert dark_letters(2.34)>dark_letters(2.52)+10
    print('PASS inserted silence, reveal sound and shifted subtitle; resumed audio at',round(sound,3),'s')
    # A bright full-frame fixture exposes black edges after off-center zoom.
    flat=root/'flat.mp4'
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i','color=gray:s=640x360:r=30:d=1.5','-c:v','libx264',str(flat)],check=True)
    flat_source=studio.source_for(studio.import_source(flat)['id'])
    for zoom in (1,2,3):
        style=dict(rect=[.72,.72,.18,.2],time=0,duration=1.5,zoom=zoom,outline=True,
                   outline_color='#22eedd',outline_width=1.4,outline_rounding=75)
        result=studio.render(flat_source,dict(start=0,end=1.5,framing='crop',reveal=style))
        path=studio.MEDIA[result['media']]
        rgb=studio.run_cmd([ff,'-v','error','-ss','0.7','-i',str(path),'-frames:v','1',
                            '-vf','scale=320:180','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
        frame=np.frombuffer(rgb,np.uint8).reshape(180,320,3)
        assert frame[[0,-1]].max(axis=-1).min()>75 and frame[:,[0,-1]].max(axis=-1).min()>75,zoom
        if zoom==1:
            cyan=lambda pixel:int(pixel[1])-int(pixel[0])>80
            assert not cyan(frame[131,232]) and cyan(frame[131,259]) and not cyan(frame[148,259])
    print('PASS 1x, 2x and 3x exports without added black edges; rounded outline has transparent corners and center')
    # Different colored targets let us measure the translated center from decoded output.
    target=root/'targets.mp4'
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i',
        'color=gray:s=640x360:r=30:d=1.2,drawbox=x=416:y=216:w=32:h=18:color=red:t=fill,drawbox=x=32:y=18:w=32:h=18:color=blue:t=fill,drawbox=x=304:y=171:w=32:h=18:color=lime:t=fill,drawbox=x=304:y=18:w=32:h=18:color=yellow:t=fill',
        '-c:v','libx264',str(target)],check=True)
    target_source=studio.source_for(studio.import_source(target)['id'])
    for x,y,color,zoom in ((.65,.6,'red',2),(.65,.6,'red',3),(.05,.05,'blue',3),(.475,.475,'green',2),(.475,.05,'yellow',3)):
        style=dict(rect=[x,y,.05,.05],time=0,duration=1.2,zoom=zoom,outline=False)
        r=studio.render(target_source,dict(start=0,end=1.2,framing='crop',reveal=style))
        raw=studio.run_cmd([ff,'-v','error','-ss','0.6','-i',r['path'],'-frames:v','1','-vf','scale=320:180',
                            '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
        image=np.frombuffer(raw,np.uint8).reshape(180,320,3).astype(int)
        red,green,blue=image.transpose(2,0,1)
        mask={'red':(red>150)&(green<80)&(blue<80),'blue':(blue>150)&(red<80)&(green<80),
              'green':(green>150)&(red<80)&(blue<80),'yellow':(red>150)&(green>150)&(blue<80)}
        yy,xx=np.where(mask[color])
        expected=lambda c:c*zoom-max(0,min(zoom-1,c*zoom-.5))
        assert abs(xx.mean()/320-expected(x+.025))<.012 and abs(yy.mean()/180-expected(y+.025))<.015,(x,y,zoom,xx.mean(),yy.mean())
    print('PASS measured 2x and 3x center, edge and corner object targeting')
    cut=[{'start':0,'end':1.15}]
    editor.natural_endings(studio,s,cut,[(0,2)],lambda *_:None)
    assert 1.4<cut[0]['end']<1.7,cut
    print('PASS natural cut search stays inside allowed footage')
    sample=Path('.venv/hybrid-podium.mp4')
    if not sample.exists():
        sample=root/'proxy-sample.mp4'
        studio.run_cmd([ff,'-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=24:d=11',
                        '-c:v','libx264','-threads','2','-preset','ultrafast',str(sample)],check=True)
    real=studio.source_for(studio.import_source(sample)['id'])
    d=dict(start=0,end=10,quality=480)
    for cycle in range(2):
        t=time.perf_counter();r=editor.cached_preview(studio,real,d,lambda *_:None)
        print('proxy',sample.name,cycle,round(time.perf_counter()-t,5),'s',studio.MEDIA[r['media']].stat().st_size,'bytes')
    long=Path('.venv/v1-hour/silent-hour.mkv')
    if long.exists():
        s=studio.source_for(studio.import_source(long)['id'])
        d=editor.window(studio,s,dict(at=3590,audio='none'))
        assert d['image'] and 3590<=d['end']<=3600
        print('PASS one-hour MKV late seek')

    from unittest.mock import patch
    hd=root/'hd.mp4'
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i','testsrc2=s=1920x1080:r=24:d=1','-c:v','libx264','-threads','2','-preset','ultrafast',str(hd)],check=True)
    hd_source=studio.source_for(studio.import_source(hd)['id'])
    opts=dict(start=0,end=1,quality=360)
    studio.render(hd_source,opts,True)
    methods=[];encode=studio.encode
    def unavailable(args,*rest,**kwargs):
        methods.append('-hwaccel' in args)
        if methods[-1]:raise ValueError('Unavailable device in fallback test')
        return encode(args,*rest,**kwargs)
    with patch.object(studio,'encode',unavailable):
        result=studio.render(hd_source,opts,True)
    assert methods==[True,False] and studio.probe(result['path'])['height']==360
    print('PASS Windows HD proxy and software retry after injected device unavailability')

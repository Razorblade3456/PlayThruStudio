"""Controlled negative-reference reliability checks with FFmpeg and OpenCV."""
from pathlib import Path
import tempfile,time,subprocess,base64
from test_references import fixture,reference,screenshot,studio,cv2,np
import references

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);studio.DATA=root;studio.CACHE=root/'cache'
    path=root/'fixture.mp4';img=screenshot()
    second=img.copy();second[24:48,40:64]=np.rot90(img[24:48,40:64])
    ff=studio.tool('ffmpeg')
    src=root/'scaled.mp4'
    frames=[]
    for i in range(100):
        frame=np.full_like(img,45)
        chosen=img if 30<=i<33 or 40<=i<68 else second if 76<=i<90 else None
        if chosen is not None:
            frame[24:48,40:64]=chosen[24:48,40:64]
            cv2.putText(frame,'Tip '+str(i//5),(90,80),0,.7,(255,255,255),2)
            if i>=40:frame=np.minimum(frame.astype(np.uint16)+20,255).astype(np.uint8)
        frames.append(cv2.resize(frame,(640,360)).tobytes())
    subprocess.run([ff,'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','640x360','-r','20','-i','pipe:0','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(src)],input=b''.join(frames),check=True)
    with references.database(root) as db:
        references.change(db,reference(img,kind='negative',label='Loading A'))
        references.change(db,reference(second,kind='negative',label='Loading B'))
    source=studio.source_for(studio.import_source(src)['id'])
    legacy=studio.run_cmd([ff,'-v','error','-i',str(src),'-an','-vf','fps=2,scale=320:180,format=gray',
        '-f','rawvideo','pipe:1'],capture_output=True,check=True).stdout
    samples=np.frombuffer(legacy,np.uint8).reshape(-1,180,320)
    template=references.template_variants(img,[40/320,24/180,24/320,24/180],320,180,False)
    scores=[references.match_variants(cv2,frame,[.05,.05,.25,.30],template)[0] for frame in samples]
    assert scores[3]<.84 and scores[4]>.84,scores
    print('legacy 2 fps missed short screen at 1.50s; score at corresponding sample',round(scores[3],3),flush=True)
    opts=dict(profile='valorant',preset='thorough',reuse=False)
    def run(data=opts):
        t=time.perf_counter()
        result=references.cleaner(studio,source,data,lambda *_:None)
        bounds=[(r['label'],round(r['t'],3),round(r['end'],3)) for r in result['negative_regions']]
        print(data['preset'],'cached',result['cached'],round(time.perf_counter()-t,3),bounds,flush=True)
        return result,bounds
    _,baseline=run({**opts,'preset':'fast'})
    assert 2<=len(baseline)<=3,baseline
    result,detected=run()
    expected=[('Loading A',1.50,1.65),('Loading A',2,3.4),('Loading B',3.8,4.5)]
    assert len(detected)==len(expected),detected
    assert all(a[0]==b[0] and abs(a[1]-b[1])<.13 and abs(a[2]-b[2])<.13 for a,b in zip(detected,expected))
    for _ in range(2):assert run()[1]==detected
    cached,again=run({**opts,'reuse':True})
    assert cached['cached'] and again==detected
    with references.database(root) as db: 
        rows=references.state(db)['games'][0]['refs']
        references.change(db,dict(action='deleteRef',game='valorant',id=rows[-1]['id']))
    invalidated,again=run({**opts,'reuse':True})
    assert not invalidated['cached'] and len(again)==2
    data=reference(img,kind='negative')
    score=references.test_reference(studio,source,dict(data,time=2.5))
    blank=references.test_reference(studio,source,dict(data,time=.5))
    assert score['score']>.9 and blank['score']<.5
    print('PASS frame score',round(score['score'],3),'blank',round(blank['score'],3),flush=True)
    with references.database(root) as db:
        references.change(db,dict(action='create',name='No matches'))
        gid=references.state(db)['active']
        references.change(db,reference(img,game=gid,kind='negative',region=[.7,.65,.25,.30]))
    empty,_=run({**opts,'profile':gid})
    assert not empty['negative_regions'] and empty['diagnostics'][0]['score']<.84
    print('PASS no-match report',empty['diagnostics'],flush=True)
    assessment=root/'long.mp4'
    png=root/'loading.png';cv2.imwrite(str(png),img)
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i','color=0x222222:s=320x180:r=2:d=3606','-loop','1','-framerate','2','-i',str(png),
        '-filter_complex',"[0:v][1:v]overlay=enable='between(t,3602,3604.9)'",'-t','3606','-c:v','libx264','-preset','ultrafast','-threads','2',str(assessment)],check=True)
    media=studio.source_for(studio.import_source(assessment)['id'])
    t=time.perf_counter()
    late=references.cleaner(studio,media,{**opts,'preset':'fast'},lambda *_:None)['negative_regions']
    print('long 3606 s',round(time.perf_counter()-t,3),[(r['t'],r['end']) for r in late],flush=True)
    assert len(late)==1 and abs(late[0]['t']-3602)<.21 and abs(late[0]['end']-3605)<.21

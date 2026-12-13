"""Controlled negative-reference reliability checks with FFmpeg and OpenCV."""
from pathlib import Path
from unittest.mock import patch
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
    assert invalidated['cached'] and len(again)==2
    with references.database(root) as db:
        references.change(db,reference(second,kind='negative',label='Loading B'))
    with patch.object(references,'prepare_template',wraps=references.prepare_template) as prepare:
        incremental,again=run({**opts,'reuse':True})
        assert not incremental['cached'] and again==detected
        assert [call.args[0]['label'] for call in prepare.call_args_list]==['Loading B']
    forced,_=run()
    assert incremental['negative_regions']==forced['negative_regions']
    assert incremental['diagnostics']==forced['diagnostics']
    for cached_file in (studio.CACHE/'cleaner').glob('*.cache'):
        cached_file.write_bytes(b'interrupted cache entry')
    restored,again=run({**opts,'reuse':True})
    assert not restored['cached'] and again==detected
    adjusted,_=run({**opts,'reuse':True,'sensitivity':.02})
    assert not adjusted['cached'] and [row['threshold'] for row in adjusted['diagnostics']]==[.92,.92]
    assert run({**opts,'reuse':True})[0]['cached']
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
    studio.run_cmd([ff,'-v','error','-f','lavfi','-i','color=0x222222:s=320x180:r=2:d=10806','-loop','1','-framerate','2','-i',str(png),
        '-filter_complex',"[0:v][1:v]overlay=enable='between(t,10802,10804.9)'",'-t','10806','-c:v','libx264','-preset','ultrafast','-threads','2',str(assessment)],check=True)
    media=studio.source_for(studio.import_source(assessment)['id'])
    t=time.perf_counter()
    late=references.cleaner(studio,media,{**opts,'preset':'fast'},lambda *_:None)['negative_regions']
    print('long 10806 s',round(time.perf_counter()-t,3),[(r['t'],r['end']) for r in late],flush=True)
    assert len(late)==1 and abs(late[0]['t']-10802)<.21 and abs(late[0]['end']-10805)<.21

    ring=np.zeros_like(img)
    cv2.circle(ring,(280,160),10,(220,220,220),3)
    with references.database(root) as db:
        references.change(db,dict(action='create',name='Loading indicator'))
        ring_profile=references.state(db)['active']
        references.change(db,reference(ring,game=ring_profile,kind='negative',label='Loading ring',
                                       crop=[0,0,1,1],region=[0,0,1,1]))
    ring_path=root/'ring.mp4'
    def ring_frames():
        for i in range(100):
            frame=np.zeros_like(ring)
            if 20<=i<60:
                shade=140+i%40*2
                cv2.ellipse(frame,(300,160),(10,10),i*21,0,315,(shade,shade,shade),3)
            if 68<=i<80:
                cv2.circle(frame,(300,160),8,(190,190,190),-1)
            yield frame.tobytes()
    subprocess.run([ff,'-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','20',
        '-i','pipe:0','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(ring_path)],
        input=b''.join(ring_frames()),check=True)
    ring_source=studio.source_for(studio.import_source(ring_path)['id'])
    ring_settings=dict(profile=ring_profile,preset='thorough',reuse=False)
    ring_result=references.cleaner(studio,ring_source,ring_settings,lambda *_:None)
    found=ring_result['negative_regions']
    assert len(found)==1 and abs(found[0]['t']-1)<.12 and abs(found[0]['end']-3)<.12,found
    assert not ring_result['possible_regions']
    sensitive_settings={**ring_settings,'minimum':.40}
    sensitive_result=references.cleaner(studio,ring_source,sensitive_settings,lambda *_:None)
    assert sensitive_result['negative_regions']==found
    assert any(r['t']<=3.6<r['end'] for r in sensitive_result['possible_regions'])
    assert all(r['confidence'] in ('likely','possible') and r['score']>=.40 and r['image']
               for r in sensitive_result['possible_regions'])
    strict_review={**ring_settings,'minimum':.95,'reuse':True}
    strict_result=references.cleaner(studio,ring_source,strict_review,lambda *_:None)
    assert not strict_result['cached'] and not strict_result['possible_regions']
    assert strict_result['negative_regions']==found
    assert references.cleaner(studio,ring_source,strict_review,lambda *_:None)['cached']
    for at,status in [(0,'rejected'),(1.6,'accepted'),(3.6,'rejected')]:
        match=references.cleaner_test(studio,ring_source,{**ring_settings,'time':at})['matches'][0]
        assert match['state']==status,match
    assert references.cleaner_test(studio,ring_source,{**sensitive_settings,'time':3.6})['matches'][0]['state']=='borderline'
    print('PASS shifted, rotating, varying-brightness ring; blank and solid mark excluded from automatic removal',flush=True)

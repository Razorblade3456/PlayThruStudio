"""Synthetic recording integration tests."""
import sys, tempfile, unittest, subprocess, array
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio
class StudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.root=Path(cls.tmp.name)
        studio.CACHE=cls.root/'cache'; studio.EXPORTS=cls.root/'exports'
        cls.mkv=cls.root/'OBS sample with spaces.mkv'; cls.mp4=cls.root/'silent.mp4'
        # Use PCM fixture tracks so AAC export is tested independently of fixture generation.
        base=[studio.tool('ffmpeg'),'-nostdin','-v','error','-y']
        video=cls.root/'fixture-video.mp4'
        subprocess.run(base+['-f','lavfi','-i',"testsrc2=s=320x180:r=12:d=90,drawbox=color=0x182438:t=fill:enable='lt(t,30)+gte(t,60)'",'-c:v','libx264','-threads','2','-preset','ultrafast',str(video)],check=True,timeout=60)
        tracks=[]
        for i,signal in enumerate(["aevalsrc=0.25*sin(2*PI*440*t)*between(t\\,30\\,60):s=16000:d=90","sine=frequency=880:sample_rate=16000:duration=90"]):
            path=cls.root/f'track-{i}.wav'
            subprocess.run(base+['-f','lavfi','-i',signal,'-c:a','pcm_s16le',str(path)],check=True,timeout=60)
            tracks.extend(['-i',str(path)])
        subprocess.run(base+['-i',str(video),*tracks,'-map','0:v','-map','1:a','-map','2:a','-c','copy',str(cls.mkv)],check=True,timeout=60)
        subprocess.run([studio.tool('ffmpeg'),'-v','error','-y','-f','lavfi','-i','testsrc2=s=320x180:r=24:d=4','-an','-c:v','libx264','-threads','2',str(cls.mp4)],check=True,capture_output=True)
        cls.source=studio.source_for(studio.import_source(cls.mkv)['id'])
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def test_import_and_rank(self):
        self.assertEqual(len(self.source['audio']),2)
        r=studio.analyze(self.source,30,3,self.source['audio'][0]['index'])
        self.assertTrue(r['audio_used']); self.assertGreater(r['clips'][0]['score'],r['clips'][-1]['score']); self.assertLessEqual(abs(r['clips'][0]['start']-30),5)
        print('Top candidate:',r['clips'][0])
    def test_horizontal_preview_and_export(self):
        d=dict(start=30,end=60,layout='horizontal',framing='fit',audio=self.source['audio'][0]['index'])
        p=studio.render(self.source,d,True); self.assertEqual((p['width'],p['height']),(960,540)); self.assertAlmostEqual(p['duration'],30,delta=.25)
        e=studio.render(self.source,d); info=studio.probe(e['path']); self.assertEqual((info['width'],info['height']),(1920,1080)); self.assertEqual(len(info['audio']),1); self.assertAlmostEqual(info['duration'],30,delta=.25)
        subprocess.run([studio.tool('ffmpeg'),'-v','error','-xerror','-i',e['path'],'-f','null','-'],check=True,capture_output=True)
        print('Horizontal export:',info['duration'],'s',e['size'],'bytes')
    def test_vertical_crop_and_fit_audio(self):
        d=dict(start=35.25,end=38.75,layout='vertical',framing='crop',audio=self.source['audio'][1]['index'])
        e=studio.render(self.source,d); info=studio.probe(e['path']); self.assertEqual((info['width'],info['height']),(1080,1920)); self.assertEqual(len(info['audio']),1); self.assertAlmostEqual(info['duration'],3.5,delta=.25)
        pcm=subprocess.run([studio.tool('ffmpeg'),'-v','error','-i',e['path'],'-map','0:a:0','-t','1','-ac','1','-ar','8000','-f','s16le','-'],capture_output=True,check=True).stdout
        a=array.array('h'); a.frombytes(pcm); hz=sum(x<=0<y for x,y in zip(a,a[1:])); self.assertTrue(820<hz<940,hz)
        d['framing']='fit'; p=studio.render(self.source,d,True); self.assertEqual((p['width'],p['height']),(540,960))
        subprocess.run([studio.tool('ffmpeg'),'-v','error','-xerror','-i',e['path'],'-f','null','-'],check=True,capture_output=True)
        print('Vertical export:',info['duration'],'s; selected audio ~',hz,'Hz')
    def test_silent_short_and_validation(self):
        s=studio.source_for(studio.import_source(self.mp4)['id']); self.assertFalse(s['audio']); r=studio.analyze(s,45,6,None); self.assertEqual(len(r['clips']),1); self.assertAlmostEqual(r['clips'][0]['end'],4,delta=.1)
        p=studio.render(s,dict(start=0,end=2,layout='vertical',framing='fit'),True); self.assertFalse(studio.probe(p['path'])['audio'])
        with self.assertRaises(ValueError): studio.render_options(s,dict(start=3,end=9))
        with self.assertRaises(ValueError): studio.render_options(s,dict(start=0,end=2,audio=999))
        with self.assertRaises(ValueError): studio.import_source(self.root/'missing.mkv')
if __name__=='__main__': unittest.main()

"""Reference library and end-to-end scan fixtures. No downloaded game assets."""
import base64
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio
import references as refs


def screenshot():
    image=np.full((180,320,3),45,np.uint8)
    rng=np.random.default_rng(7)
    tile=cv2.resize(rng.integers(0,255,(8,8),dtype=np.uint8),(24,24),interpolation=cv2.INTER_NEAREST)
    image[24:48,40:64]=tile[:,:,None]
    return image


def payload(image,ext='.png'):
    return base64.b64encode(cv2.imencode(ext,image)[1]).decode()


def reference(frame,**changes):
    return dict(dict(action='saveRef',game='valorant',label='Kill',image=payload(frame),
                     crop=[40/320,24/180,24/320,24/180],region=[.05,.05,.25,.30]),**changes)


def fixture(path,scale=1):
    img=screenshot()
    frames=[]
    for i in range(40):
        frame=np.full_like(img,45)
        frame[24:48,180:204]=img[24:48,40:64]  # true symbol outside ROI
        frame[24:48,40:64]=np.rot90(img[24:48,40:64])  # unrelated symbol
        if i<6 or 10<=i<14 or i>=38:
            size=28 if i>=38 else 24
            frame[24:24+size,40:40+size]=cv2.resize(img[24:48,40:64],(size,size))
        frames.append(cv2.resize(frame,(320*scale,180*scale)).tobytes())
    subprocess.run([studio.tool('ffmpeg'),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{320*scale}x{180*scale}','-r','5','-i','-','-f','lavfi','-i','sine=frequency=440:duration=8','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(path)],input=b''.join(frames),check=True)


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.addCleanup(patch.stopall)
        patch.object(studio,'DATA',self.root).start()

    def change(self,**d):
        with refs.database(self.root) as db:
            return refs.change(db,d)

    def test_library(self):
        with refs.database(self.root) as db:
            initial=refs.state(db)
        self.assertEqual(initial['active'],'general')
        self.assertEqual(initial['games'][0]['refs'],[])
        gid=self.change(action='create',name='Game B')['active']
        self.change(action='rename',game=gid,name='Another Game')
        for ext in ['.jpg','.webp','.png']:
            self.change(**reference(screenshot(),game=gid,image=payload(screenshot(),ext)))
        state=self.change(action='select',game=gid)
        game=next(g for g in state['games'] if g['id']==gid)
        self.assertEqual(game['name'],'Another Game')
        self.assertEqual(len(game['refs']),3)
        rid=game['refs'][0]['id']
        self.change(action='saveRef',id=rid,game=gid,label='Victory',crop=[.125,.14,.07,.12],region=[0,0,.5,.5])
        self.change(action='deleteRef',game=gid,id=rid)
        with self.assertRaisesRegex(ValueError,'no references'),refs.database(self.root) as db:
            refs.prepare(db,'valorant',320,180)
        with self.assertRaises(ValueError):
            self.change(**reference(screenshot(),image='aW52YWxpZA=='))
        with self.assertRaises(ValueError):
            self.change(**reference(screenshot(),id='missing'))
        with refs.database(self.root) as db:
            db.execute("UPDATE refs SET image=x'00' WHERE game=?",(gid,))
        with self.assertRaisesRegex(ValueError,'Edit or remove'),refs.database(self.root) as db:
            refs.prepare(db,gid,320,180)
        self.assertEqual(self.change(action='delete',game=gid)['active'],'general')

    def test_general_dispatch_matches_original_analyzer(self):
        path=self.root/'general.mp4'
        fixture(path)
        self.change(action='select',game='valorant')
        imported=studio.import_source(path)
        source=studio.source_for(imported['id'])
        audio=source['audio'][0]['index']
        expected=studio.analyze(source,45,6,audio)
        for extra in [{},{'profile':'general'}]:
            jid=studio.start_job('analyze',dict(source=imported['id'],**extra))['job']
            deadline=time.monotonic()+30
            while studio.JOBS[jid]['state']=='running' and time.monotonic()<deadline:
                time.sleep(.03)
            self.assertEqual(studio.JOBS[jid].get('result'),expected)

    def test_dense_sequence_respects_editor_limits(self):
        events=[dict(t=i/5,label='Kill',score=.96) for i in range(2001)]
        for before,after in [(20,10),(0,180),(180,0)]:
            result=refs.highlights(events,400,dict(before=before,after=after),12,[])
            ordered=sorted(result,key=lambda clip:clip['start'])
            self.assertEqual(sum(len(c['events']) for c in ordered),len(events))
            for i,c in enumerate(ordered):
                self.assertGreaterEqual(c['end']-c['start'],.25)
                self.assertLessEqual(c['end']-c['start'],180)
                self.assertTrue(all(c['start']<=e['t']<=c['end'] for e in c['events']))
                if i:self.assertGreaterEqual(c['start'],ordered[i-1]['end'])

    def test_hybrid_hud_cache_respects_selected_profile_and_edits(self):
        from ai_analysis import Cache
        from ai_hybrid import reference_events
        from contextlib import closing
        path=self.root/'hud.mp4'
        fixture(path)
        self.change(**reference(screenshot()))
        other=self.change(action='create',name='Other')['active']
        self.change(**reference(screenshot(),game=other,label='Ace'))
        s=studio.source_for(studio.import_source(path)['id'])
        with closing(Cache(self.root,s)) as cache:
            def scan(game):return reference_events(self.root,s,game,cache,lambda *args:None)
            first=scan('valorant')
            self.assertEqual([(x['t'],x['label']) for x in first],[(0,'Kill'),(2,'Kill'),(7.6,'Kill')])
            self.assertEqual([x['end'] for x in first],[1.2,2.8,8.0])
            self.assertEqual(scan('valorant'),first)
            self.assertEqual(cache.hits,1)
            self.assertTrue(all(x['label']=='Ace' for x in scan(other)))
            with refs.database(self.root) as db:
                db.execute("UPDATE refs SET label='Victory' WHERE game='valorant'")
            self.assertTrue(all(x['label']=='Victory' for x in scan('valorant')))
            self.assertEqual(cache.hits,1)

    def test_scan_formats_sizes_and_events(self):
        self.change(**reference(screenshot()))
        self.change(**reference(screenshot()))  # same event, alternate reference
        other=self.change(action='create',name='Other')['active']
        self.change(**reference(screenshot(),game=other,label='Ace'))
        for scale,ext in [(1,'mp4'),(2,'mkv')]:
            self.change(action='settings',game='valorant',threshold=.84,before=1,after=1,signals=scale==2)
            path=self.root/f'fixture.{ext}'
            fixture(path,scale)
            source=studio.import_source(path)
            job=studio.start_job('analyze',dict(source=source['id'],profile='valorant'))['job']
            deadline=time.monotonic()+45
            while studio.JOBS[job]['state']=='running' and time.monotonic()<deadline:
                time.sleep(.03)
            self.assertEqual(studio.JOBS[job]['state'],'done',studio.JOBS[job])
            result=studio.JOBS[job]['result']
            self.assertEqual([(e['t'],e['label']) for e in result['events']],[(0,'Kill'),(2,'Kill'),(7.6,'Kill')])
            self.assertTrue(all(e['score']>=.84 for e in result['events']))
            self.assertEqual(result['clips'][0]['reasons'],['Kill ×2'])
            self.assertEqual((result['clips'][0]['start'],result['clips'][0]['end']),(0,3))
            self.assertAlmostEqual(result['clips'][1]['end'],source['duration'])
            self.assertEqual(result['audio_used'],scale==2)


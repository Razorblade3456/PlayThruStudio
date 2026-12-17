"""Cleaner-only calibration, visual evidence and held-out footage checks."""
import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import references
import studio
from test_references import cv2, np, reference


def screenshot():
    rng=np.random.default_rng(88)
    y,x=np.mgrid[:180,:320]
    level=(36+x*.19+y*.27).astype(np.uint8)
    image=np.repeat(level[:,:,None],3,axis=2)
    for row in range(3):
        for col in range(4):
            for _ in range(8):
                cx,cy=col*80+int(rng.integers(7,72)),row*60+int(rng.integers(5,52))
                cv2.circle(image,(cx,cy),int(rng.integers(2,7)),(180,205,220),1)
    return image


def animated(image, text, brightness=1):
    variant=image.copy()
    cv2.rectangle(variant,(84,66),(233,111),(12,17,20),-1)
    cv2.putText(variant,text,(90,95),0,.64,(210,220,230),2)
    return cv2.convertScaleAbs(variant,alpha=brightness,beta=8)


def looks_alike(image):
    # Same gradients and palette, with the distinct outlines in new places.
    result=np.empty_like(image)
    for y in range(3):
        for x in range(4):
            tile=image[(2-y)*60:(3-y)*60,x*80:(x+1)*80].astype('float32')
            original=image[y*60:(y+1)*60,x*80:(x+1)*80]
            result[y*60:(y+1)*60,x*80:(x+1)*80]=np.clip(tile+np.median(original)-np.median(tile),0,255)
    return result


class CleanerReliabilityTest(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.addCleanup(patch.stopall)
        patch.object(studio,'DATA',self.root).start()
        patch.object(studio,'CACHE',self.root/'cache').start()
        self.ref=screenshot()
        self.distractor=looks_alike(self.ref)

    def save(self,**extra):
        with references.database(self.root) as db:
            state=references.change(db,reference(self.ref,kind='negative',label='Loading',
                                                crop=[0,0,1,1],region=[0,0,1,1],**extra))
        return state['games'][0]['refs'][-1]

    def example(self,ref,image):
        raw=cv2.imencode('.png',image)[1]
        return references.calibrate_reference(studio,dict(profile='valorant',reference=ref['id'],
                                                          image=base64.b64encode(raw).decode()))

    def fixture(self,name,sections,resolution=(640,360),finish=8):
        path=self.root/name
        def sample(t):
            for a,b,draw in sections:
                if a<=t<b:return draw(t)
            return self.distractor
        payload=b''.join(cv2.resize(sample(i/20),resolution).tobytes() for i in range(finish*20))
        studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-f','rawvideo','-pix_fmt','bgr24',
                        '-s',f'{resolution[0]}x{resolution[1]}','-r','20','-i','pipe:0',
                        '-an','-c:v','libx264','-threads','2','-preset','ultrafast',str(path)],
                       input=payload,check=True,capture_output=True)
        return studio.source_for(studio.import_source(path)['id'])

    def test_combined_profile_scan(self):
        import sequence_finder
        import threading
        self.save()
        source=self.fixture('combined.mkv',[(1,3,lambda _:self.ref),
                            (4,6,lambda t:cv2.flip(self.ref,int(t*2)%2))])
        def scan(**opts):
            return sequence_finder.run(studio,source,dict(profile='valorant',**opts),
                                       lambda *_:None,threading.Event())
        video=scan(saveSequence=True,start=4,end=6,name='Intro')['savedSequence']
        for reuse in (False,True):
            hits=scan(reuse=reuse)['negative_regions']
            self.assertTrue(any(h['label']=='Loading' and abs(h['t']-1)<.2 for h in hits),hits)
            self.assertTrue(any(h['reference']==video and h['t']==4 and h['end']==6 for h in hits))
        with references.database(self.root) as db:
            state=references.change(db,dict(action='create',name='Other'))
            self.assertFalse(next(g for g in state['games'] if g['name']=='Other')['videos'])
            references.change(db,dict(action='unlinkVideo',game='valorant',id=video))
        self.assertFalse(any(h.get('video') for h in scan()['negative_regions']))

    def test_calibration_and_held_out_animation(self):
        ref=self.save(cleaner_options={'details':[[.03,.03,.19,.27],[.74,.69,.22,.26]],
                                       'ignore':[[.26,.35,.47,.28]]})
        positives=[self.example(ref,animated(self.ref,'First text',.65)),self.example(ref,self.ref)]
        negatives=[self.example(ref,self.distractor),self.example(ref,np.zeros_like(self.ref))]
        self.assertTrue(all(e['verified'] for e in positives),positives)
        self.assertTrue(all(not e['verified'] for e in negatives),negatives)
        lower=max([.45]+[e['review_score'] for e in negatives if e['verified']])
        upper=min(e['review_score'] for e in positives)
        threshold=round((lower+upper)/2,2)
        with references.database(self.root) as db:
            references.change(db,dict(action='saveRef',game='valorant',kind='negative',id=ref['id'],label='Loading',
                                      crop=[0,0,1,1],region=[0,0,1,1],sensitivity=threshold,
                                      cleaner_options=ref['cleaner_options']))
        source=self.fixture('heldout.mp4',[(1,1.25,lambda _:self.ref),
                                          (2,5,lambda t:animated(self.ref,'New '+str(round(t,1)),.81+.10*(int(t*20)%2))),
                                          (6,7,lambda t:animated(self.ref,'Next chapter',.56))])
        data=dict(profile='valorant',preset='thorough',reuse=False)
        for _ in range(2):
            result=references.cleaner(studio,source,data,lambda *_:None)
            bounds=[(e['t'],e['end']) for e in result['negative_regions']]
            self.assertEqual(len(bounds),3,bounds)
            for (actual_start,actual_end),(start,end) in zip(bounds,[(1,1.25),(2,5),(6,7)]):
                self.assertAlmostEqual(actual_start,start,delta=.12)
                self.assertAlmostEqual(actual_end,end,delta=.12)

    def test_default_layout_rejects_lookalike_and_keeps_animated_screen(self):
        self.save()
        templates=references.template_variants(self.ref,references.FULL,320,180,True)
        raw,_=references.match_variants(cv2,cv2.cvtColor(self.distractor,cv2.COLOR_BGR2GRAY),references.FULL,templates)
        self.assertGreater(raw,.40)
        source=self.fixture('layout.mp4',[(1,1.25,lambda _:self.ref),
                                         (2,5,lambda t:animated(self.ref,'Chapter '+str(round(t,1)),.7)),
                                         (6,7,lambda _:np.zeros_like(self.ref))])
        result=references.cleaner(studio,source,dict(profile='valorant',preset='thorough',minimum=.20),lambda *_:None)
        bounds=[(e['t'],e['end']) for e in result['negative_regions']]
        self.assertEqual(len(bounds),2,bounds)
        for (actual_start,actual_end),(start,end) in zip(bounds,[(1,1.25),(2,5)]):
            self.assertAlmostEqual(actual_start,start,delta=.12)
            self.assertAlmostEqual(actual_end,end,delta=.12)
        self.assertFalse(result['possible_regions'])

    def test_unusually_long_and_same_label_reference_states(self):
        self.save()
        with references.database(self.root) as db:
            references.change(db,reference(animated(self.ref,'Alternate state',.8),kind='negative',
                                            label='Loading',crop=[0,0,1,1],region=[0,0,1,1]))
        image=self.root/'long.png'
        cv2.imwrite(str(image),self.ref)
        path=self.root/'long.mp4'
        studio.run_cmd([studio.tool('ffmpeg'),'-v','error','-loop','1','-framerate','8','-i',str(image),'-t','47',
                        '-c:v','libx264','-threads','2','-preset','ultrafast',str(path)],check=True,capture_output=True)
        source=studio.source_for(studio.import_source(path)['id'])
        result=references.cleaner(studio,source,dict(profile='valorant',preset='fast'),lambda *_:None)
        self.assertFalse(result['negative_regions'])
        self.assertEqual(len(result['possible_regions']),1,result['possible_regions'])
        self.assertIn('Unusually long',result['possible_regions'][0]['reason'])



class CleanerReviewSectionsTest(unittest.TestCase):
    def test_prefers_confirmed_sections_and_keeps_distinct_ranges(self):
        strong=dict(t=4,end=8,reference='first',score=.87,confidence='strong')
        duplicate=dict(t=4.1,end=7.9,reference='alternate',score=.92,confidence='strong')
        review=dict(t=7.9,end=9,reference='third',score=.73,confidence='likely',possible=True)
        same_review=dict(t=4,end=8,reference='another',score=.70,confidence='possible',possible=True)
        separate=dict(t=12,end=13,reference='third',score=.64,confidence='possible',possible=True)
        confirmed,possible=references.cleaner_distinct_sections(
            [duplicate,strong],[review,same_review,separate])
        self.assertEqual(confirmed,[strong])
        self.assertEqual(possible,[{**review,'t':8},separate])
        self.assertEqual(references.cleaner_minimum({}),.75)
        self.assertEqual(references.cleaner_minimum({'minimum':.40}),.40)


    def test_cleaner_defaults_preserve_calibrated_and_stricter_thresholds(self):
        self.assertEqual(references.cleaner_threshold(None,.86),.90)
        self.assertEqual(references.cleaner_threshold(.83,.86),.83)
        self.assertEqual(references.cleaner_threshold(None,.94),.94)

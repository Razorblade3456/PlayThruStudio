"""Exercise real FFmpeg overlays and the bounded assistant evidence pipeline."""
import base64
import json
import math
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import assistant_tools
import mascot
import studio
import subtitles
import text_overlays


class ShortsToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory=tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root=Path(directory.name)
        path=cls.root/'source.mp4'
        cls.ff=[studio.tool('ffmpeg'),'-v','error']
        studio.run_cmd(cls.ff+['-f','lavfi','-i','color=gray:s=320x180:r=30:d=4',
            '-f','lavfi','-i','sine=f=660:r=48000:d=4','-c:v','libx264','-threads','2','-c:a','aac',str(path)],check=True)
        cls.id=studio.import_source(path)['id']
        cls.source=studio.source_for(cls.id)

    def frame(self,file,at):
        raw=studio.run_cmd(self.ff+['-ss',str(at),'-i',file,'-frames:v','1','-c:v','png','-f','image2pipe','-'],
                           check=True,capture_output=True).stdout
        return cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)

    def test_render_and_trim_in_both_layouts(self):
        first=dict(text='First line\nSecond line',start=.5,end=1.35,x=.5,y=.24,color='#ffdd00',font='Arial',bold=True,size=.09)
        second=dict(text='Separate overlay',start=1,end=2.6,x=.5,y=.69,color='#ff0000',italic=True,size=.09,outline=.07,opacity=.5)
        with patch.multiple(studio,DATA=self.root,EXPORTS=self.root/'exports',CACHE=self.root/'cache'):
            for layout,framing in [('horizontal','fit'),('vertical','blur')]:
                data=dict(start=.4,end=2,layout=layout,framing=framing,audio=1,text_overlays=[first,second])
                result=studio.render(self.source,data)
                meta=studio.probe(result['path'])
                self.assertEqual((meta['width'],meta['height']),(1080,1920) if layout=='vertical' else (1920,1080))
                self.assertTrue(meta['audio'])
                frame=self.frame(result['path'],.8)
                b,g,r=[c.astype(int) for c in cv2.split(frame)]
                yellow=(r>120)&(g>105)&(b<90)&(g-b>45)
                red=(r>130)&(r-g>80)&(r-b>80)
                self.assertAlmostEqual(np.where(yellow)[0].mean()/frame.shape[0],.24,delta=.03)
                self.assertAlmostEqual(np.where(red)[0].mean()/frame.shape[0],.69,delta=.03)
                later=self.frame(result['path'],1.2)
                self.assertFalse(((later[:,:,2]>170)&(later[:,:,1]>150)&(later[:,:,0]<60)).any())
                png=self.frame(studio.render(self.source,data,preview=True)['path'],.8)
                self.assertFalse(((png[:,:,2]>170)&(png[:,:,1]<80)).any(), 'Text must remain a live preview layer')

    def test_mascot_subtitles_and_freeze_keep_text_timed(self):
        atlas=np.zeros((128,1536,4),np.uint8)
        atlas[10:70,10:70]=[255,0,0,255]
        _,encoded=cv2.imencode('.png',atlas)
        data=dict(start=.5,end=2.5,layout='vertical',framing='fit',audio=1,subtitle_enabled=True,
            reveal=dict(rect=[.1,.1,.3,.3],time=.5,duration=.8,zoom=1.2,freeze=True,freeze_duration=.5,outline=False),
            mascot=dict(atlas=base64.b64encode(encoded).decode(),frames=[0]*math.ceil(2.5*12),size=.13,x=0,y=0),
            text_overlays=[dict(text='After the freeze',start=1.1,end=2.1,color='#ff0000',font='Arial',size=.08)])
        with patch.multiple(studio,DATA=self.root,EXPORTS=self.root/'exports'):
            subtitles.project(self.root,self.source,.5,2.5,dict(words=[dict(text='Game dialogue',start=.1,end=1)]))
            result=mascot.export(studio,self.source,data,lambda *_:None,threading.Event())
        self.assertTrue(studio.probe(result['path'])['audio'])
        self.assertAlmostEqual(studio.probe(result['path'])['duration'],2.5,delta=.10)
        before=self.frame(result['path'],.85);after=self.frame(result['path'],1.3)
        self.assertFalse(((before[:,:,2]>180)&(before[:,:,1]<70)).any())
        self.assertTrue(((after[:,:,2]>180)&(after[:,:,1]<70)).any())

    def test_preview_still_has_transparent_background_and_export_coordinates(self):
        overlay=dict(text='Studio',x=.45,y=.25,color='#ffdd00',bold=True,size=.08,fadeIn=.3)
        frame=text_overlays.preview(studio,dict(layout='vertical',overlay=overlay))
        rgba=cv2.imdecode(np.frombuffer(base64.b64decode(frame['image']),np.uint8),cv2.IMREAD_UNCHANGED)
        self.assertEqual(rgba.shape,(1920,1080,4))
        self.assertEqual(int(rgba[0,0,3]),0)
        y,x=np.where(rgba[:,:,3]>200)
        self.assertAlmostEqual(y.mean()/1920,.25,delta=.025)
        self.assertAlmostEqual(x.mean()/1080,.45,delta=.025)

    def test_pending_text_matches_source_timestamps_after_freeze(self):
        payload=dict(reveal=dict(time=.5),text_overlays=[dict(text='Hi {Studio} \\N',start=4.7,end=6,fadeIn=.15)])
        document=text_overlays.script(payload,1080,1920,4,5.4,.7)
        self.assertIn('0:00:01.40,0:00:02.10',document)
        self.assertIn(r'\fad(150,0)',document)

    def test_manual_comparison_deduplicates_and_uses_no_source(self):
        entries=[]
        for color in [(0,0,255),(0,0,255),(255,0,0)]:
            image=np.full((96,144,3),color,np.uint8)
            _,raw=cv2.imencode('.jpg',image)
            entries.append(base64.b64encode(raw).decode())
        assistant_tools.CACHE.clear()
        model='qwen3-vl:2b-instruct'
        def evaluate(_model,points,_prompt,expected,_cancel):
            self.assertEqual([label for label,_ in points],['1','3'])
            return {i:dict(score=5+i,category='Color',reason='Clear contrast.') for i in expected}
        with patch.multiple(studio,DATA=self.root),patch('assistant_tools.ai_local.rpc',return_value={'models':[{'name':model}]}),patch('assistant_tools.ai_local.local_model',return_value='digest'),patch('assistant_tools.evaluate',side_effect=evaluate) as review:
            data=dict(images=entries)
            result=assistant_tools.run(studio,None,data,'compare-ai',lambda *_:None,threading.Event())
            self.assertEqual([row['index'] for row in result['items']],[2,0])
            self.assertEqual(assistant_tools.run(studio,None,data,'compare-ai',lambda *_:None,threading.Event()),result)
            self.assertEqual(review.call_count,1)

    def test_rank_uses_only_existing_clip_frames_and_caches(self):
        events=[]
        model='qwen3-vl:2b-instruct'
        raw=assistant_tools.frame(studio,self.source,1,threading.Event())
        def infer(endpoint,body=None,timeout=0,cancel=None):
            if endpoint=='tags':return {'models':[{'name':model}]}
            if endpoint=='show':return {'capabilities':['vision']}
            events.append((body['prompt'],len(body['images'])))
            return {'response':json.dumps({str(len(events)):dict(score=8.2,category='Action',reason='Visible movement.')})}
        def frame(_studio,_source,at,_cancel):
            events_frames.append(at)
            return raw
        events_frames=[]
        assistant_tools.CACHE.clear()
        with patch.object(studio,'DATA',self.root),patch('assistant_tools.ai_local.rpc',side_effect=infer),patch('assistant_tools.frame',side_effect=frame),patch('assistant_tools.ai_local.local_model',return_value='digest'):
            result=assistant_tools.run(studio,self.source,dict(ranges=[[.1,1],[2,3]]),'rank-ai',lambda *_:None,threading.Event())
            cached=assistant_tools.run(studio,self.source,dict(ranges=[[.1,1],[2,3]]),'rank-ai',lambda *_:None,threading.Event())
        self.assertEqual(result,cached)
        self.assertEqual([row['score'] for row in result['items']],[8.2,8.2])
        self.assertEqual(events_frames,[.28,.748,2.2,2.72])
        self.assertEqual([count for _,count in events],[1,1])

import base64
import math
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import frame_steps
import image_reveal
import mascot
import studio
import subtitles


class ImageRevealTest(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        context=patch.multiple(studio,DATA=self.root,EXPORTS=self.root/'exports',SCREENSHOTS=self.root/'shots')
        context.start();self.addCleanup(context.stop)
        self.ff=[studio.tool('ffmpeg'),'-v','error']
        path=self.root/'source.mp4'
        studio.run_cmd(self.ff+['-f','lavfi','-i','color=blue:s=320x180:r=30:d=4',
            '-f','lavfi','-i','sine=frequency=720:sample_rate=48000:duration=4',
            '-c:v','libx264','-c:a','aac','-threads','2',str(path)],check=True)
        self.source=studio.source_for(studio.import_source(path)['id'])
        self.red=self.asset('.png',(0,0,255))
        self.green=self.asset('.webp',(0,255,0))

    def asset(self,extension,color):
        source=np.zeros((100,160,3),np.uint8);source[:]=color
        ok,bitmap=cv2.imencode(extension,source);self.assertTrue(ok)
        return image_reveal.store(self.root,{'image':base64.b64encode(bitmap).decode()})['asset']

    def pixel(self,path,at):
        raw=studio.run_cmd(self.ff+['-ss',str(at),'-i',path,'-frames:v','1','-c:v','png','-f','image2pipe','-'],
                           check=True,capture_output=True).stdout
        result=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        return result[result.shape[0]//2,int(result.shape[1]*.35)].astype(int)

    def volume(self,path,at):
        raw=studio.run_cmd(self.ff+['-ss',str(at),'-i',path,'-t','0.10','-map','0:a','-f','s16le','-'],
                           check=True,capture_output=True).stdout
        return np.std(np.frombuffer(raw,np.int16))

    def test_preview_multiple_reveals_audio_and_end_on_image(self):
        self.asset('.jpg',(1,5,19))
        first=dict(asset=self.red,start=.5,end=2,fade=.4,audio='fade',fit='fill')
        second=dict(asset=self.green,start=2.2,end=3.4,fade=.2,audio='mute',tail=True,fit='fit',blur=True)
        preview=image_reveal.preview(self.root,{**second,'layout':'vertical'})
        image=cv2.imdecode(np.frombuffer(base64.b64decode(preview['image']),np.uint8),cv2.IMREAD_COLOR)
        self.assertGreater(image[320,180,1],230)
        result=studio.render(self.source,dict(start=0,end=4,layout='vertical',framing='blur',picture_zoom=1.1,
                                               audio=1,image_reveals=[first,second],sound={'type':'Tap','time':.2}))
        path=result['path']
        self.assertAlmostEqual(result['duration'],3.4,delta=.067)
        self.assertGreater(self.pixel(path,.3)[0],220)
        blue,_,red=self.pixel(path,.72)
        self.assertGreater(blue,45);self.assertGreater(red,45)
        self.assertGreater(self.pixel(path,1.1)[2],230)
        self.assertGreater(self.pixel(path,2.07)[0],220)
        self.assertGreater(self.pixel(path,3.3)[1],230)
        self.assertGreater(self.volume(path,.25),500)
        self.assertLess(self.volume(path,.72),self.volume(path,.25)*.85)
        self.assertLess(self.volume(path,1.1),20)
        self.assertLess(self.volume(path,2.9),20)

    def test_reveal_mascot_freeze_subtitles_and_multiple_text_layers(self):
        atlas=np.zeros((128,1536,4),np.uint8);atlas[15:50,15:45]=[255,255,255,255]
        _,encoded=cv2.imencode('.png',atlas)
        subtitles.project(self.root,self.source,0,3,dict(words=[dict(text='Dialogue',start=.3,end=2)]))
        reveals=[dict(asset=self.red,start=1,end=2,fade=0),dict(asset=self.green,start=2.2,end=2.8,fade=.1)]
        payload=dict(start=0,end=3,layout='horizontal',framing='fit',audio=1,subtitle_enabled=True,
            reveal=dict(rect=[.1,.1,.3,.3],time=.5,duration=.8,zoom=1.2,freeze=True,freeze_duration=.5,outline=False),
            mascot=dict(atlas=base64.b64encode(encoded).decode(),frames=[0]*math.ceil(3.5*12),size=.13,x=0,y=0),
            image_reveals=reveals,text_overlays=[dict(text='Short',start=.1,end=2.8,y=.2),
                                                 dict(text='Second',start=.5,end=2.5,y=.8)])
        result=mascot.export(studio,self.source,payload,lambda *_:None,threading.Event())
        self.assertTrue(studio.probe(result['path'])['audio'])
        self.assertGreater(self.pixel(result['path'],1.25)[0],220)
        self.assertGreater(self.pixel(result['path'],1.75)[2],220)
        self.assertGreater(self.pixel(result['path'],3.05)[1],220)

    def test_vfr_step_and_save_at_exact_timestamp(self):
        path=self.root/'vfr.mp4'
        studio.run_cmd(self.ff+['-f','lavfi','-i','testsrc2=s=320x180:r=10:d=1.3',
            '-vf',"select='eq(n,0)+eq(n,1)+eq(n,4)+eq(n,9)+eq(n,11)'",'-fps_mode','vfr','-c:v','libx264',str(path)],check=True)
        source=studio.source_for(studio.import_source(path)['id'])
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.1,direction=1))['time'],.4)
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.48,direction=-1))['time'],.1)
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.4,direction=-1))['time'],.1)
        shot=studio.save_frame(source,dict(time=.4))
        captured=cv2.imread(str(studio.SCREENSHOTS/shot['name']))
        self.assertEqual(captured.shape[:2],(180,320))
        self.assertTrue(np.all(captured[90,112].astype(int)==self.pixel(str(path),.4)))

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
import editor
import mascot
import studio
import subtitles
import text_overlays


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

    def test_flick_hover_preserves_alpha_and_animation_frame_order(self):
        atlas=np.zeros((128,1536,4),np.uint8)
        atlas[22:25,10:14]=[20,40,80,160]
        atlas[22:25,138:142]=[30,50,90,200]
        _,encoded=cv2.imencode('.png',atlas)
        payload=dict(start=0,end=4,mascot=dict(
            atlas=base64.b64encode(encoded).decode(),frames=[0,1]*24,
            size=.2,x=0,y=1,transparent=True,flickFloat=1))
        result=mascot.export(studio,self.source,payload,lambda *_:None,threading.Event())
        raw=studio.run_cmd(self.ff+['-i',result['path'],'-pix_fmt','bgra','-f','rawvideo','-'],
                           check=True,capture_output=True).stdout
        frames=np.frombuffer(raw,np.uint8).reshape(48,128,128,4)
        for index,y,opacity in [(0,22,160),(1,23,200),(12,27,160),(24,22,160),(36,17,160)]:
            rows,columns=np.where(frames[index,:,:,3])
            self.assertEqual((rows.min(),rows.max(),columns.min(),columns.max()),(y,y+2,10,13))
            self.assertTrue(np.all(frames[index,rows,columns,3]==opacity))

    def test_ripple_join_fades_keep_source_timed_effects(self):
        payload=dict(start=0,end=4,layout='horizontal',framing='fit',audio=1,volume=0,
            manual_cuts=[[1,2,.5],[3.2,3.5,0]],sound={'type':'Chime','time':2.6},
            image_reveals=[dict(asset=self.red,start=1,end=1.6,fade=0),
                           dict(asset=self.green,start=2.4,end=3.25,fade=0)])
        before=self.source['path'].stat()
        result=editor.cut_export(studio,studio.render(self.source,payload),payload,lambda *_:None)
        self.assertAlmostEqual(result['duration'],2.7,delta=.05)
        self.assertGreater(self.pixel(result['path'],.5)[0],220)
        self.assertLess(self.pixel(result['path'],.96).max(),95)
        self.assertLess(self.pixel(result['path'],1).max(),40)
        self.assertGreater(self.pixel(result['path'],1.63)[1],220)
        self.assertGreater(self.pixel(result['path'],2.35)[0],220)
        self.assertLess(self.volume(result['path'],1.47),40)
        self.assertGreater(self.volume(result['path'],1.64),250)
        after=self.source['path'].stat()
        self.assertEqual((before.st_size,before.st_mtime_ns),(after.st_size,after.st_mtime_ns))

    def test_portrait_reveal_fills_background_by_default(self):
        item=dict(asset=self.green,start=.5,end=2.5,fade=.15,fit='fit',x=.55,y=.47)
        preview=image_reveal.preview(self.root,{**item,'layout':'vertical','blur_strength':15})
        image=cv2.imdecode(np.frombuffer(base64.b64decode(preview['image']),np.uint8),cv2.IMREAD_COLOR)
        self.assertGreater(image[20,180,1],220)
        portrait=studio.render(self.source,dict(start=0,end=3,layout='vertical',audio=1,image_reveals=[item]))
        frame=studio.run_cmd(self.ff+['-ss','1.2','-i',portrait['path'],'-frames:v','1','-c:v','png','-f','image2pipe','-'],
                             check=True,capture_output=True).stdout
        export=cv2.imdecode(np.frombuffer(frame,np.uint8),cv2.IMREAD_COLOR)
        self.assertGreater(export[60,540,1],220)
        self.assertGreater(export[960,540,1],220)
        landscape=image_reveal.canvas(self.root,item,640,360)
        self.assertEqual(landscape.shape[:2],(360,640))
        self.assertGreater(landscape[180,320,1],220)

    def test_video_reveal_uses_trimmed_reference_and_optional_audio(self):
        reference=self.root/'reference.mp4'
        studio.run_cmd(self.ff+['-f','lavfi','-i','color=red:s=320x180:r=30:d=1',
            '-f','lavfi','-i','color=lime:s=320x180:r=30:d=1',
            '-f','lavfi','-i','sine=frequency=500:sample_rate=48000:duration=2',
            '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-map','2:a',
            '-c:v','libx264','-c:a','aac','-threads','2',str(reference)],check=True)
        imported=image_reveal.store_video(studio,reference)
        saved=image_reveal.video_asset(self.root,imported['asset'])
        self.assertEqual(saved['path'],reference)
        with patch.object(studio,'CACHE',self.root/'cache'):
            proxy=image_reveal.video_proxy(studio,{**imported,'mediaStart':1.2,'mediaEnd':1.8})
            self.assertAlmostEqual(studio.probe(studio.MEDIA[proxy['media']])['duration'],.6,delta=.055)
        layer={**imported,'start':.5,'end':2.7,'mediaStart':1.2,'mediaEnd':1.8,
               'fade':.25,'originalVolume':0,'mediaVolume':.8}
        result=studio.render(self.source,dict(start=0,end=3,layout='vertical',audio='none',image_reveals=[layer]))
        self.assertAlmostEqual(result['duration'],3,delta=.055)
        self.assertGreater(self.pixel(result['path'],.25)[0],200)
        self.assertGreater(self.pixel(result['path'],1.05)[1],210)
        self.assertGreater(self.pixel(result['path'],2.1)[1],210)
        self.assertGreater(self.volume(result['path'],.88),250)
        self.assertLess(self.volume(result['path'],1.6),30)
        self.assertGreater(self.pixel(result['path'],2.88)[0],200)

    def test_extract_sound_library_wav_from_video(self):
        source=dict(self.source,id=studio.import_source(self.source['path'])['id'])
        entries=editor.sound_library(studio,dict(action='extract',source=source['id'],
                                                  start=.45,end=1.35,name='Reference sound'))
        sound=entries[0]
        self.assertAlmostEqual(sound['duration'],.9,places=3)
        output=editor.sound_path(self.root,sound['id'])
        self.assertEqual(output.suffix,'.wav')
        self.assertGreater(self.volume(str(output),.2),300)
        listed=editor.sound_library(studio,{**sound,'action':'edit','category':'Effects','favorite':True})
        self.assertTrue(listed[0]['favorite'])
        self.assertEqual(editor.sound_library(studio,dict(action='usage')),{})
        for identifier in ('Tap',sound['id'],'Tap'):
            editor.sound_library(studio,dict(action='placed',id=identifier))
        self.assertEqual(editor.sound_library(studio,dict(action='usage')),{'Tap':2,sound['id']:1})

    def test_numeric_type_size_keeps_same_output_pixels_between_layouts(self):
        data=dict(text_overlays=[dict(text='Headline',whole=True,pointSize=24)])
        for width,height in [(1920,1080),(1080,1920)]:
            script=text_overlays.script(data,width,height,0,2)
            self.assertIn('Style: Text0,Arial,81.000,',script)
        old=dict(text_overlays=[dict(text='Legacy',whole=True,size=.075)])
        self.assertIn('Style: Text0,Arial,144.000,',text_overlays.script(old,1080,1920,0,2))

    def test_legacy_reveal_zoom_clamps_in_preview_and_vertical_export(self):
        image=np.zeros((100,160,3),np.uint8)
        image[:,:80]=(0,0,235)
        image[:,80:]=(0,235,0)
        _,encoded=cv2.imencode('.png',image)
        asset=image_reveal.store(self.root,{'image':base64.b64encode(encoded).decode()})['asset']
        layer=dict(asset=asset,start=.5,end=1.8,fade=.15,fit='fit',x=.64,y=.48,size=3)
        legacy={**layer,'size':8}
        for layout,width,height in [('vertical',360,640),('horizontal',640,360)]:
            self.assertEqual(image_reveal.preview(self.root,{**layer,'layout':layout}),
                             image_reveal.preview(self.root,{**legacy,'layout':layout}))
            full=image_reveal.canvas(self.root,layer,width,height)
            normal=image_reveal.canvas(self.root,{**layer,'size':1},width,height)
            self.assertFalse(np.array_equal(full,normal))
        focal=dict(time=.2,duration=.75,rect=[.45,.4,.2,.2],zoom=7,outline=False)
        self.assertEqual(editor.reveal_options({'reveal':focal},2)[-1],3)
        result=studio.render(self.source,dict(start=0,end=2,layout='vertical',framing='blur',
                                               audio=1,image_reveals=[legacy],reveal=focal))
        self.assertAlmostEqual(result['duration'],2,delta=.05)
        self.assertTrue(studio.probe(result['path'])['audio'])
        raw=studio.run_cmd(self.ff+['-ss','1.2','-i',result['path'],'-frames:v','1','-c:v','png','-f','image2pipe','-'],
                           check=True,capture_output=True).stdout
        export=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        self.assertEqual(export.shape[:2],(1920,1080))
        expected=image_reveal.canvas(self.root,{**legacy,'blur_strength':15},1080,1920)
        for x,y in [(120,60),(210,950),(880,950)]:
            self.assertLess(np.abs(export[y,x].astype(int)-expected[y,x]).max(),10)

    def test_manual_keyframe_cut_copies_original_frames(self):
        path=self.root/'keyframes.mp4'
        studio.run_cmd(self.ff+['-f','lavfi','-i','color=blue:s=1920x1080:r=12:d=4',
            '-f','lavfi','-i','sine=frequency=720:sample_rate=48000:duration=4',
            '-c:v','libx264','-preset','ultrafast','-g','12','-sc_threshold','0','-bf','0',
            '-c:a','aac','-threads','2',str(path)],check=True)
        source=studio.source_for(studio.import_source(path)['id'])
        result=studio.render(source,dict(start=0,end=4,audio=1,manual_edit=True,manual_cuts=[[1,2,0]]))
        self.assertTrue(result.get('manual_joined'))
        self.assertAlmostEqual(result['duration'],3,delta=.045)
        self.assertGreater(self.volume(result['path'],1.5),500)

    def test_rich_text_preview_and_export_use_same_placement(self):
        first=dict(text='Morning\nBrief',whole=True,x=.16,y=.25,align='left',spacing=1.35,tracking=.09,
                   color='#ff0000',marks=[dict(start=0,end=7,bold=True),dict(start=8,end=13,italic=True)])
        second=dict(text='Next',whole=True,x=.84,y=.70,align='right',size=.065,color='#00ff00')
        preview=text_overlays.preview(studio,dict(layout='horizontal',overlay=first))
        alpha=cv2.imdecode(np.frombuffer(base64.b64decode(preview['image']),np.uint8),cv2.IMREAD_UNCHANGED)[:,:,3]
        result=studio.render(self.source,dict(start=0,end=1,audio=1,text_overlays=[first,second]))
        raw=studio.run_cmd(self.ff+['-ss','0.5','-i',result['path'],'-frames:v','1','-c:v','png','-f','image2pipe','-'],
                           check=True,capture_output=True).stdout
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        red=(image[:,:,2]>170)&(image[:,:,1]<45)
        green=(image[:,:,1]>170)&(image[:,:,2]<45)
        y,x=np.where(alpha>230)
        ry,rx=np.where(red)
        self.assertLess(abs(y.mean()-ry.mean()),12)
        self.assertLess(abs(x.mean()-rx.mean()),12)
        gy,gx=np.where(green)
        self.assertGreater(gx.mean(),1300)
        self.assertGreater(gy.mean(),680)

    def test_vfr_step_and_save_at_exact_timestamp(self):
        path=self.root/'vfr.mp4'
        studio.run_cmd(self.ff+['-f','lavfi','-i','testsrc2=s=320x180:r=10:d=1.3',
            '-vf',"select='eq(n,0)+eq(n,1)+eq(n,4)+eq(n,9)+eq(n,11)'",'-fps_mode','vfr','-c:v','libx264',str(path)],check=True)
        source=studio.source_for(studio.import_source(path)['id'])
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.1,direction=1))['time'],.4)
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.48,direction=0))['time'],.4)
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.48,direction=-1))['time'],.1)
        self.assertAlmostEqual(frame_steps.steps(studio,source,dict(time=.4,direction=-1))['time'],.1)
        shot=studio.save_frame(source,dict(time=.4))
        captured=cv2.imread(str(studio.SCREENSHOTS/shot['name']))
        self.assertEqual(captured.shape[:2],(180,320))
        self.assertTrue(np.all(captured[90,112].astype(int)==self.pixel(str(path),.4)))

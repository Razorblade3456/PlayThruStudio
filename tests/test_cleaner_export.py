import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

import cleaner_export
import studio


class CleanerExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name)
        cls.video=cls.root/"Recording's original.mp4"
        cls.ff=[studio.tool('ffmpeg'),'-nostdin','-v','error']
        studio.run_cmd(cls.ff+[
            '-f','lavfi','-i',("testsrc2=s=320x180:r=30:d=12,drawbox=x=0:y=0:w=iw:h=ih:"
                            "color=white:t=fill:enable='between(t,.5,.59)+between(t,4.9,4.99)+between(t,8.9,8.99)'"),
            '-f','lavfi','-i',"aevalsrc='sin(2*PI*440*t)*(between(t,.5,.6)+between(t,4.9,5)+between(t,8.9,9))':s=48000:d=12",
            '-f','lavfi','-i',"aevalsrc='sin(2*PI*880*t)*(between(t,.5,.6)+between(t,4.9,5)+between(t,8.9,9))':s=44100:d=12",
            '-map','0:v','-map','1:a','-map','2:a','-c:v','libx264','-threads','2',
            '-g','30','-keyint_min','30','-sc_threshold','0','-c:a','aac','-ac:a:1','2',
            '-metadata:s:a:0','language=eng','-metadata:s:a:1','language=jpn',str(cls.video),
        ],check=True,capture_output=True)
        cls.s=studio.source_for(studio.import_source(cls.video)['id'])

    def md5_frames(self,path):
        output=studio.run_cmd(self.ff+['-xerror','-i',str(path),'-map','0:v:0',
            '-fps_mode','passthrough','-f','framemd5','-'],check=True,capture_output=True,text=True).stdout
        return [row.rsplit(',',1)[-1].strip() for row in output.splitlines() if not row.startswith('#')]

    def streams(self,path):
        result=studio.run_cmd([studio.tool('ffprobe'),'-v','error','-show_streams','-of','json',str(path)],
                              check=True,capture_output=True,text=True)
        return json.loads(result.stdout)['streams']

    def remove(self,cuts,mode,cancel=None,progress=lambda *_:None):
        spans=cleaner_export.retained_ranges(self.s['duration'],cuts)
        with patch.object(studio,'EXPORTS',self.root/'out'):
            return cleaner_export.export(studio,self.s,spans,mode,progress,cancel)

    def test_full_edit_roundtrip_and_overlapping_fade(self):
        import editor
        project=dict(segments=dict(splits=[2,4],cuts=[[2,4,.6]]),cuts=[[3,5],[8,9]])
        editor.projects(self.root,dict(name='Mixed edit',edit=project))
        saved=editor.projects(self.root,{})['Mixed edit']
        self.assertEqual(saved,project)
        plan=cleaner_export.removal_plan(12,saved['cuts'],saved['segments']['cuts'])
        self.assertEqual(plan,[(2,5,.6),(8,9,0)])
        spans=cleaner_export.retained_ranges(12,[row[:2] for row in plan])
        with patch.object(studio,'EXPORTS',self.root/'out'):
            result=cleaner_export.export(studio,self.s,spans,'fast',lambda *_:None,fades={(2,5):.6})
        streams=self.streams(result['path'])
        self.assertEqual([s['codec_type'] for s in streams],['video','audio','audio'])
        for stream in streams:self.assertAlmostEqual(float(stream['duration']),8,delta=.06)
        frame=studio.run_cmd(self.ff+['-ss','2','-i',result['path'],'-frames:v','1',
            '-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True).stdout
        self.assertLess(sum(frame)/len(frame),12)

    def test_keyframe_copy_preserves_frames_and_both_audio_tracks(self):
        before=self.video.stat()
        input_frames=self.md5_frames(self.video)
        result=self.remove([(2,4),(6,8)],'fast')
        self.assertTrue(result['method'].startswith('Fast'),result)
        self.assertEqual(self.md5_frames(result['path']),
                         input_frames[:60]+input_frames[120:180]+input_frames[240:])
        self.assertAlmostEqual(result['duration'],8,delta=.09)
        streams=self.streams(result['path'])
        self.assertEqual([(s['codec_name'],s['channels'],s['sample_rate'],s['tags']['language'])
                          for s in streams[1:]],[('aac',1,'48000','eng'),('aac',2,'44100','jpn')])
        self.assertTrue(all(abs(float(s['duration'])-result['duration'])<.08 for s in streams))
        self.assert_synced(result['path'])
        self.assertEqual((self.video.stat().st_size,self.video.stat().st_mtime_ns),(before.st_size,before.st_mtime_ns))

    def test_precise_fallback_and_explicit_mode(self):
        for mode in ('fast','precise'):
            result=self.remove([(2.41,4.61),(6.41,8.61)],mode)
            self.assertTrue(result['method'].startswith('Precise'),result)
            self.assertEqual(bool(result['fallback']),mode=='fast')
            self.assertAlmostEqual(result['duration'],7.6,delta=.08)
            self.assertEqual(len(self.md5_frames(result['path'])),228)
            self.assertEqual(len(self.streams(result['path'])),3)
            self.assert_synced(result['path'])

    def test_incompatible_audio_is_converted_with_video_and_aac_copied(self):
        mixed=self.root/'mixed.mov'
        studio.run_cmd(self.ff+['-i',str(self.video),'-map','0','-c','copy','-c:a:1','pcm_s16le',str(mixed)],
                       check=True,capture_output=True)
        source=studio.source_for(studio.import_source(mixed)['id'])
        with patch.object(studio,'EXPORTS',self.root/'out'):
            result=cleaner_export.export(studio,source,[(0,2),(4,6),(8,12)],'fast',lambda *_:None)
        self.assertIn('video copied, audio converted',result['method'],result)
        self.assertEqual([s['codec_name'] for s in self.streams(result['path'])],['h264','aac','aac'])
        frames=self.md5_frames(self.video)
        self.assertEqual(self.md5_frames(result['path']),frames[:60]+frames[120:180]+frames[240:])
        self.assertAlmostEqual(result['duration'],8,delta=.09)
        self.assert_synced(result['path'])
        def audio_hashes(path):
            result=studio.run_cmd([studio.tool('ffprobe'),'-v','error','-select_streams','a:0','-show_packets',
                                   '-show_data_hash','sha256','-show_entries','packet=data_hash','-of','json',str(path)],
                                  check=True,capture_output=True,text=True)
            return {p['data_hash'] for p in json.loads(result.stdout)['packets'] if 'data_hash' in p}
        self.assertTrue(audio_hashes(result['path']) <= audio_hashes(mixed))

    def test_missing_or_undecodable_audio_is_an_error(self):
        info=cleaner_export.metadata(studio,self.video,None)
        empty={**info,'streams':info['streams'][:1]}
        with self.assertRaisesRegex(cleaner_export.AudioError,'Expected 2 audio tracks'):
            cleaner_export.verify_audio(studio,self.video,empty,info['streams'],None)
        with patch.object(cleaner_export,'capture',return_value=b'{"frames":[]}'):
            with self.assertRaisesRegex(cleaner_export.AudioError,'no decodable samples'):
                cleaner_export.verify_audio(studio,self.video,info,info['streams'],None,converted=set())

    def test_audio_failure_does_not_reencode_or_publish_video(self):
        out=self.root/'out'
        existing=set(out.glob('*.mp4'))
        with patch.object(cleaner_export,'verify_audio',side_effect=cleaner_export.AudioError('Audio track 1 is unreadable.',0)), \
             patch.object(cleaner_export,'precise_ranges') as precise:
            with self.assertRaisesRegex(cleaner_export.AudioError,'Could not preserve playable audio'):
                self.remove([(2,4)],'fast')
            precise.assert_not_called()
        self.assertEqual(set(out.glob('*.mp4')),existing)

    def test_video_timestamp_failure_after_audio_retry_uses_precise_fallback(self):
        first=ValueError('unsafe timestamps [aost#0:1/copy] Non-monotonic DTS')
        second=ValueError('unsafe timestamps [vost#0:0/copy] Non-monotonic DTS')
        with patch.object(cleaner_export,'copy_with_audio',side_effect=[first,second]) as copied:
            result=self.remove([(2,4)],'fast')
        self.assertEqual(copied.call_count,2)
        self.assertIn('[vost',result['fallback'])
        self.assertTrue(result['method'].startswith('Precise'))
        self.assertAlmostEqual(result['duration'],10,delta=.09)
        self.assertEqual(result['audio_tracks'],2)

    def test_fast_leading_and_trailing_cuts(self):
        frames=self.md5_frames(self.video)
        for cuts,expected,adjustment in (
            ([(0,1.97)],frames[60:],.03),
            ([(5.03,6.97),(10.03,12)],frames[:150]+frames[210:300],.09),
        ):
            result=self.remove(cuts,'fast')
            self.assertTrue(result['method'].startswith('Fast'),result)
            self.assertAlmostEqual(result['alignment'],adjustment,places=5)
            self.assertEqual(self.md5_frames(result['path']),expected)

    def assert_synced(self,path):
        video=studio.run_cmd(self.ff+['-i',path,'-an','-vf','scale=1:1,format=gray',
                                    '-fps_mode','passthrough','-f','rawvideo','-'],check=True,capture_output=True).stdout
        stamps=studio.run_cmd([studio.tool('ffprobe'),'-v','error','-select_streams','v:0','-show_frames',
                              '-show_entries','frame=best_effort_timestamp_time','-of','json',path],
                              check=True,capture_output=True,text=True).stdout
        pts=[float(f['best_effort_timestamp_time']) for f in json.loads(stamps)['frames']]
        self.assertEqual(len(video),len(pts))
        flashes=[pts[i] for i,value in enumerate(video) if value>225 and (i==0 or video[i-1]<=225)]
        self.assertEqual(len(flashes),3)
        for channel in range(2):
            analysis=studio.run_cmd([studio.tool('ffmpeg'),'-hide_banner','-i',path,'-map',f'0:a:{channel}',
                                     '-af','silencedetect=n=-25dB:d=0.08','-f','null','-'],
                                    check=True,capture_output=True,text=True)
            beeps=[float(t) for t in re.findall(r'silence_end: ([\d.]+)',analysis.stderr) if float(t)<pts[-1]-.05]
            self.assertEqual(len(beeps),3)
            for flash,beep in zip(flashes,beeps):self.assertAlmostEqual(flash,beep,delta=.065)

    def test_full_recording_export_and_overlapping_removals(self):
        full=self.remove([],'fast')
        self.assertIn('streams copied',full['method'])
        self.assertEqual(self.md5_frames(full['path']),self.md5_frames(self.video))
        self.assertAlmostEqual(full['duration'],12,delta=.05)
        self.assertEqual(full['audio_tracks'],2)
        cuts=[(6,8),(3,4),(2,3.5)]
        result=self.remove(cuts,'fast')
        self.assertAlmostEqual(result['expected_duration'],8,delta=.00001)
        self.assertAlmostEqual(result['duration'],8,delta=.09)
        self.assertEqual(cleaner_export.retained_ranges(12,[(.01,11.99)]),[(0,.01),(11.99,12)])
        with self.assertRaisesRegex(ValueError,'entire recording'):
            cleaner_export.retained_ranges(12,[(3,12),(0,4)])

    def test_validation_rejects_a_playable_but_short_file(self):
        info=cleaner_export.metadata(studio,self.video,None)
        with self.assertRaisesRegex(ValueError,'Expected 4848'):
            cleaner_export.validate_output(studio,self.video,info,4848,[],None)

    def test_audio_cannot_mask_truncated_video(self):
        info=cleaner_export.metadata(studio,self.video,None)
        video=next(s for s in info['streams'] if s['codec_type']=='video')
        video['duration']='0.25'
        with self.assertRaisesRegex(ValueError,'seconds of video'):
            cleaner_export.validate_output(studio,self.video,info,float(info['format']['duration']),[],None)

    def test_cancellation_removes_unpublished_output(self):
        cancel=threading.Event()
        output=self.root/'out'
        before=set(output.glob('*'))
        def stop_at_copy(progress,_):
            if progress>=3:cancel.set()
        with self.assertRaises(cleaner_export.Cancelled):
            self.remove([(2,4)],'fast',cancel,stop_at_copy)
        self.assertEqual(set(output.glob('*')),before)

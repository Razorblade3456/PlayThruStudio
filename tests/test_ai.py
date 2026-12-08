"""Offline AI contract, media and preference regression checks."""
import contextlib
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ai_local as ai
import ai_analysis as analysis
import ai_worker
import ai_hybrid
import studio


class AgentTests(unittest.TestCase):
    def test_ai_preflight_names_missing_package_and_active_python(self):
        import sys
        find_spec=ai.importlib.util.find_spec
        with patch.object(ai.importlib.util,'find_spec',side_effect=lambda name: None if name=='psutil' else find_spec(name)), \
                patch.object(studio,'source_for',return_value={'audio':[]}):
            self.assertIn('psutil',studio.python_status()['missing'])
            with self.assertRaises(ValueError) as error:
                studio.start_job('ai',dict(content='Gameplay',preset='Express',categories=['Action Moments']))
        self.assertIn('psutil',str(error.exception))
        self.assertIn('SETUP_WINDOWS.bat',str(error.exception))
        self.assertIn(sys.executable,str(error.exception))

    def test_hybrid_quiet_dialogue_and_reference_priority(self):
        opts=ai.options(dict(content='Movie',preset='Express',categories=['Emotional Moments'],
                             candidate_count=1,duration=8,instructions='Find the quiet goodbye'))
        hot=[1.0]*12+[0.0]*12
        s=dict(duration=24)
        signals=dict(general=hot,motion=hot,scene=hot,audio=hot,power=[.02]*24)
        quiet=ai_hybrid.shortlist(s,signals,opts,[[15,18,'This is goodbye.']],[])
        self.assertEqual(len(quiet),1)
        self.assertLessEqual(quiet[0]['start'],16)
        self.assertGreaterEqual(quiet[0]['end'],17)
        event=dict(t=5,score=.93,label='Victory')
        hud=ai_hybrid.shortlist(s,signals,opts,[],[event])
        self.assertEqual(hud[0]['hud'],[event])
        mixed={**opts,'categories':['Action Moments','Relaxing Moments'],'candidate_count':3}
        spans=ai_hybrid.shortlist(s,signals,mixed,[],[])
        self.assertEqual(len(spans),3)
        self.assertTrue(all(a['end']-b['start']<=1.45 for a,b in zip(spans,spans[1:])))

    def test_hybrid_preset_defaults(self):
        data=dict(content='Gameplay',categories=['Action Moments'])
        for preset,want in ai.HYBRID.items():
            opts=ai.options({**data,'preset':preset})
            self.assertEqual((opts['candidate_count'],opts['frame_count']),want)
        with self.assertRaises(ValueError):
            ai.options({**data,'preset':'Express','frame_count':7})

    def test_hybrid_generic_titles_use_grounded_evidence(self):
        title=ai_hybrid.clip_title
        self.assertEqual(title('Gameplay','Gameplay','Custom',15,[dict(label='Victory')],''),'Victory')
        self.assertEqual(title('Movie','Movie','Emotional Moments',9,[],'I waited for you.'),'I waited for you.')
        self.assertEqual(title('Frame 2','Movie','Cinematic Moments',73,[],''),'Cinematic Moments · 01:13')

    def test_hybrid_reserves_post_cut_coverage_for_quiet_reveals(self):
        opts=ai.options(dict(content='Gameplay',preset='Express',categories=['Custom'],
                             candidate_count=2,duration=8,instructions='Find the reveal'))
        activity=[.55]*30
        activity[13:19]=[.04]*6
        scene=[0.0]*30
        scene[13]=scene[19]=1
        signals=dict(general=activity,motion=activity,audio=activity,scene=scene,power=activity)
        result=ai_hybrid.shortlist(dict(duration=30),signals,opts,[],[])
        self.assertTrue(any(c['start']==13 and c['end']==19 for c in result))

    def test_ai_job_history_bounds_thumbnail_retention(self):
        data=dict(preset='Fast',content='Other',categories=['Funny Moments'])
        with patch.object(studio,'JOBS',{}), patch.object(studio,'AI_JOB_HISTORY',studio.collections.deque()), \
                patch.object(studio,'source_for',return_value={'audio':[]}), \
                patch.object(ai_worker,'run',return_value={'clips':[]}):
            ids=[]
            for _ in range(6):
                ids.append(studio.start_job('ai',data)['job'])
                deadline=time.monotonic()+5
                while studio.BUSY.locked() and time.monotonic()<deadline:time.sleep(.01)
                self.assertEqual(studio.JOBS[ids[-1]]['state'],'done')
            self.assertEqual(list(studio.JOBS),ids[-4:])

    def test_pressure_resumes_on_smaller_model(self):
        attempts=[]
        messages=[]
        def attempt(source,opts,audio,folder,progress,cancel):
            attempts.append((opts['resolved_model'],opts['low_memory']))
            if len(attempts)==1:raise ai_worker.MemoryPressure('ranking')
            return {'cache_hits':9}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ai,'local_model'), \
                patch.object(ai,'unload_models') as unload, \
                patch.object(ai_worker,'available_ram',return_value=6*1024**3), \
                patch.object(ai_worker,'run_worker',side_effect=attempt):
            result=ai_worker.run({},dict(preset='Balanced'),None,Path(tmp),
                                 lambda _,msg:messages.append(msg),threading.Event())
        self.assertEqual(attempts,[('qwen3-vl:4b-instruct',False),('qwen3-vl:2b-instruct',True)])
        self.assertIn('Switched',result['fallback'])
        self.assertEqual(result['cache_hits'],9)
        self.assertTrue(any('Waiting' in m for m in messages))
        self.assertEqual(unload.call_count,3)

    def test_preferences_and_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cfg=ai.configure(root,dict(action='settings',storage=str(root/'cache'),model='qwen3-vl:2b-instruct'))
            self.assertEqual(cfg['storage'],str(root/'cache'))
            vote=dict(action='feedback',id='a'*32,title='Homecoming',category='Emotional Moments',rating='Love It')
            ai.configure(root,vote);ai.configure(root,{**vote,'rating':'Skip'})
            self.assertEqual([x['rating'] for x in ai.preferences(root)['feedback']],['Skip'])
            self.assertEqual(ai.configure(root,dict(action='reset'))['feedback'],[])
            with self.assertRaises(ValueError):ai.validate_name('qwen:cloud')

    def test_validated_options_and_bounds(self):
        data=dict(categories=['Custom','Funny Moments'],content='Other',preset='Fast',duration=8,count=2,instructions='Find racing cars')
        self.assertEqual(ai.options(data),{**data,'candidate_count':20,'frame_count':3,'speech_mode':'auto','reference':''})
        for changes in [dict(categories=[]),dict(instructions=''),dict(duration=float('nan')),dict(count=13)]:
            with self.assertRaises(ValueError):ai.options({**data,**changes})
        spans=analysis.windows([0,1,2,4,500,3600],80)
        self.assertEqual(spans[0][0],0);self.assertEqual(spans[-1][1],3600)
        self.assertTrue(all(b-a<=80 and b>a for a,b in spans))
        for t in [0,1.5,6,23.95]:
            a,b=analysis.clip_bounds(0,24,t,6,24,[0,8,16,24])
            self.assertTrue(0<=a<=t<=b<=24 and .25<=b-a<=180)

    def test_persistent_cache_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);file=root/'sample.mkv';file.write_bytes(b'first')
            source=dict(path=file,video_index=0)
            with contextlib.closing(analysis.Cache(root,source)) as c:self.assertEqual(c.get('scene',lambda:[1]),[1])
            with contextlib.closing(analysis.Cache(root,source)) as c:self.assertEqual(c.get('scene',lambda:1/0),[1])
            file.write_bytes(b'second')
            with contextlib.closing(analysis.Cache(root,source)) as c:self.assertEqual(c.get('scene',lambda:[2]),[2])


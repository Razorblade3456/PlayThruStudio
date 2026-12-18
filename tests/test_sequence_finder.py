"""Full-sequence matching and season scans with and without sound."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import sequence_finder
import studio


class SequenceTest(unittest.TestCase):
    def test_animation_volume_silent_episode_and_wrong_visuals(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.multiple(studio, DATA=root, CACHE=root/'cache'):
                self.check_episodes(root)

    def check_episodes(self, root):
        video = root/'episode.mp4'
        silent = root/'silent.mp4'
        intro = root/'intro.mp4'
        ff = [studio.tool('ffmpeg'), '-v', 'error']
        studio.run_cmd(ff+[
            '-f','lavfi','-i','testsrc2=s=320x180:r=20:d=4',
            '-f','lavfi','-i','aevalsrc=sin(2*PI*(300+t*80)*t):s=16000:d=4',
            '-filter_complex','[0:v]split=4[a][b][c][d];[a]negate[v1];[c]hflip[v3];'
            '[v1][b][v3][d]concat=n=4:v=1:a=0[v];[1:a]aloop=loop=3:size=64000[s]',
            '-map','[v]','-map','[s]','-c:v','libx264','-g','20','-bf','0','-c:a','aac',str(video)
        ],check=True)
        studio.run_cmd(ff+['-i',str(video),'-an','-c:v','copy',str(silent)],check=True)
        studio.run_cmd(ff+['-ss','4','-i',str(video),'-t','4','-c:v','copy',
                           '-af','volume=0.1',str(intro)],check=True)
        source = studio.source_for(studio.import_source(video)['id'])
        cancel = threading.Event()

        def scan(**options):
            return sequence_finder.run(studio,source,options,lambda *_:None,cancel)

        for data in [dict(start=4,end=8),dict(videoPath=str(intro))]:
            item = scan(saveSequence=True,name='Intro',**data)['savedSequence']
            result = scan(sequence=item,episodes=str(silent))
            self.assertEqual(len(result['episodes']),2)
            for episode in result['episodes']:
                self.assertEqual([(hit['t'],hit['end']) for hit in episode['regions']],[(4,8),(12,16)])
        self.assertEqual(len(sequence_finder.library(studio)),2)
        wav=root/'theme.wav'
        studio.run_cmd(ff+['-i',str(intro),'-vn',str(wav)],check=True)
        sequence_finder.save_reference(studio,dict(method='audio',path=str(wav),profile='valorant'))
        audio=scan(profile='valorant',episodes=str(silent))['episodes']
        self.assertEqual([h['t'] for h in audio[0]['regions']],[0,4,8,12])
        self.assertFalse(audio[1]['regions'])
        for n in (4,7):
            studio.run_cmd(ff+['-ss',str(n),'-i',str(video),'-frames:v','1',str(root/f'{n}.png')],check=True)
        sequence_finder.save_reference(studio,dict(method='pair',startImage=str(root/'4.png'),
            endImage=str(root/'7.png'),expected=3,profile='valorant'))
        mixed=scan(profile='valorant')['negative_regions']
        pairs=[hit for hit in mixed if 'screenshots' in hit['reason']]
        self.assertEqual(len(pairs),2,pairs)
        for hit,at in zip(pairs,[4,12]):
            self.assertAlmostEqual(hit['t'],at,delta=.2)
            self.assertAlmostEqual(hit['end'],at+3,delta=.2)
        self.assertTrue(all(hit['possible'] for hit in mixed))
        self.assertEqual(mixed,scan(profile='valorant')['negative_regions'])
        # The two methods also coexist with a normal screenshot in one Cleaner run.
        import base64, references
        with references.database(root) as db:
            references.change(db,dict(action='saveRef',game='valorant',kind='negative',
                label='Screen',image=base64.b64encode((root/'4.png').read_bytes()).decode(),
                crop=[0,0,1,1],region=[0,0,1,1]))
        result=scan(profile='valorant')
        self.assertEqual(result['diagnostics'][0]['label'],'Screen')
        self.assertEqual(sum(h.get('video',False) for h in result['negative_regions']),6)
        cancel.set()
        with self.assertRaises(studio.cleaner_export.Cancelled):
            scan(sequence=item)

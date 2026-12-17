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
        cancel.set()
        with self.assertRaises(studio.cleaner_export.Cancelled):
            scan(sequence=item)

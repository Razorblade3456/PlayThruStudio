import tempfile
from pathlib import Path
import unittest
from test_studio import studio
import subtitles


class SubtitleTests(unittest.TestCase):
    def test_default_style_and_clip_key(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);p=root/'source.mp4';p.touch()
            source=dict(path=p,video_index=0)
            self.assertEqual(subtitles.project(root,source,1,4)['style'],subtitles.DEFAULT_STYLE)
            original={'words':[{'text':'Go','start':.25,'end':.5}]}
            saved=subtitles.project(root,source,1,4,original)
            self.assertEqual(subtitles.project(root,source,1,4),saved)
            self.assertEqual(subtitles.project(root,source,1,5)['words'],[])
            p.write_bytes(b'new recording at same path')
            self.assertEqual(subtitles.project(root,source,1,4)['words'],[])

    def test_overlap_bounds_and_single_word_validation(self):
        good={'text':'Go','start':.5,'end':1}
        repaired=subtitles.validate({'words':[dict(text='Go',start=-2,end=1),dict(text='',start=0,end=4),dict(text='Next',start=.9,end=5)]},4)
        self.assertEqual(repaired['words'],[dict(text='Go',start=0,end=1),dict(text='Next',start=1,end=4)])
        self.assertEqual(subtitles.validate({'words':[{**good,'text':'Two words!'}]},4)['words'][0]['text'],'Two words!')
        with self.assertRaises(ValueError):subtitles.region([0,0,1.5,1])

    def test_ass_style_and_render_control_escaping(self):
        words=[dict(text='{\\blur99}Go',start=.6,end=1.45)]
        doc=subtitles.validate(dict(words=words,style=dict(color='#123456',position=40)),6)
        script=subtitles.ass(doc,1080,1920)
        self.assertIn('PlayResY: 1920',script)
        self.assertIn('&H00563412',script)
        self.assertIn(r'\pos(540,768)',script)
        self.assertIn(r'\t(0,55',script)
        self.assertIn('0:00:00.60,0:00:01.45',script)
        self.assertNotIn(r'{\blur99}',script)

    def test_word_timing_is_clipped_and_monotonic(self):
        words=subtitles.normalized_words([('GOOD JOB',.1,1.1),('Next',1.05,2.5)],2)
        self.assertEqual(words,[dict(text='GOOD',start=.1,end=.6),
                                dict(text='JOB',start=.6,end=1.1),
                                dict(text='Next',start=1.1,end=2)])


"""Response framing, bounded retries and cache corruption regression tests."""
import contextlib
import json
from pathlib import Path
import tempfile
import unittest

from test_ai import analysis,ai_worker,studio
import ai_response as response


SCHEMA=analysis.obj({'title':{'type':'string'},'frame':{'type':'integer','enum':[0,1,2]}})


class RecoveryTests(unittest.TestCase):
    def test_stream_is_assembled_only_on_completion(self):
        self.assertEqual(response.assemble([dict(response='{"title":"',done=False),
                              dict(response='match","frame":2}',done=True,done_reason='stop')])['response'],
                         '{"title":"match","frame":2}')
        with self.assertRaisesRegex(response.ResponseError,'completion record'):
            response.assemble([dict(response='{"title":"',done=False)])

    def test_bounded_retries_for_truncated_and_bad_shape(self):
        replies=iter([dict(done=True,done_reason='length',response='{"title":"cut'),
                      dict(done=True,done_reason='stop',response='{"title":"x","frame":77}'),
                      dict(done=True,done_reason='stop',response='{"title":"good","frame":1}')])
        requests=[]
        def fake(*args):
            requests.append(args)
            return next(replies)
        with self.assertLogs(response.log,level='WARNING') as logs:
            out=response.structured(fake,'local','first prompt',SCHEMA,['same picture'],True,1,'candidate 4','short prompt')
        self.assertEqual(out['title'],'good')
        self.assertEqual([req[-1] for req in requests],[640,768,896])
        self.assertTrue(all(req[2]==['same picture'] for req in requests))
        self.assertIn('short prompt',requests[-1][1])
        self.assertIn('length',' '.join(logs.output))
        with self.assertRaises(response.ResponseError):
            response.structured(lambda *args:dict(done=True,response='{"title":"cut'),
                                'local','prompt',SCHEMA,[],True,0,'candidate 5')

    def test_corrupt_json_and_wrong_cached_schema_are_recomputed(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);path=root/'input.mp4';path.write_bytes(b'fixture')
            with contextlib.closing(analysis.Cache(root,dict(path=path,video_index=0))) as cache:
                good=dict(title='Verified',frame=1)
                for bad in ['{"title":"bad',json.dumps(dict(title='bad',frame=-1))]:
                    with cache.db:cache.db.execute('INSERT OR REPLACE INTO artifacts VALUES (?,?)',(cache.prefix+'/eval',bad))
                    with self.assertLogs(response.log,level='WARNING'):
                        self.assertEqual(cache.get('eval',lambda:good,SCHEMA),good)
                    self.assertEqual(cache.get('eval',lambda:self.fail('invalid cache recovery'),SCHEMA),good)

    def test_partial_ai_and_general_fallback_are_distinct(self):
        signals={k:[.1]*25 for k in ('general','motion','scene','audio')}
        opts=dict(duration=6,count=2)
        failed=[dict(index=1,start=0,end=6,stage='evaluation')]
        existing=dict(ai=True,start=0,end=6)
        result=analysis.complete_results(dict(duration=25),opts,None,lambda *args:None,dict(clips=[existing]),failed,signals)
        self.assertEqual(result['clips'],[existing])
        self.assertTrue(all(c.get('general_fallback') for c in result['fallback_clips']))
        result=analysis.complete_results(dict(duration=25),opts,None,lambda *args:None,dict(clips=[]),failed,signals)
        self.assertTrue(result['clips'])
        self.assertTrue(all(c.get('general_fallback') and not c.get('ai') for c in result['clips']))


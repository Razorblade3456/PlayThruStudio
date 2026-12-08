import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import activity
from highlight_search import Search


def clip(a,b,rank):
    return dict(ai=True,start=a,end=b,rank=rank)


class HighlightSearchTest(unittest.TestCase):
    def test_continuation_retains_accepted_clips_and_reports_shortfall(self):
        search=Search(5,10,6)
        search.merge([clip(0,6,70),clip(4,10,60),clip(10,16,55)])
        search.cursor=4
        search.analyzed=3
        previous=search.finish({})
        self.assertEqual(len(previous['clips']),2)
        self.assertTrue(previous['search']['can_continue'])
        self.assertIn('2 of 5',previous['shortfall'])

        resumed=Search(5,10,6,previous)
        resumed.extra=2
        resumed.cursor=6
        resumed.merge([clip(5,8,95),clip(20,26,70)])
        monitor=activity.Monitor()
        with activity.capture(monitor.add):
            result=resumed.finish({})
        self.assertEqual(result['clips'][:2],previous['clips'])
        self.assertEqual(result['search']['rejected'],2)
        self.assertEqual(monitor.snapshot(0)['search']['accepted'],3)
        self.assertFalse(result['search']['can_continue'])
        self.assertIn('No more suitable',result['shortfall'])

    def test_met_count_stops_searching(self):
        search=Search(1,10,6)
        search.merge([clip(0,6,10),clip(15,21,90)])
        result=search.finish({})
        self.assertNotIn('shortfall',result)
        self.assertFalse(result['search']['can_continue'])
        self.assertEqual(result['clips'],[clip(15,21,90)])


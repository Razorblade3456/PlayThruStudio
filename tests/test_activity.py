import unittest

import activity


class ActivityTests(unittest.TestCase):
    def test_bounded_log_images_cursor_and_completion(self):
        monitor=activity.Monitor()
        with activity.capture(monitor.add):
            activity.stage('OpenCV','Matching references')
            for i in range(130):
                activity.emit('OpenCV',f'Match {i}','highlight',image='example')
            activity.emit('Python','Reused transcript','cache')
        monitor.update(72,'Ranking')
        live=monitor.snapshot(0)
        self.assertEqual(live['tool'],'OpenCV')
        self.assertEqual(live['progress'],72)
        self.assertEqual(live['cache_hits'],1)
        self.assertEqual(len(live['events']),activity.MAX_EVENTS)
        self.assertEqual(len(live['images']),activity.MAX_IMAGES)
        self.assertEqual([x['sequence'] for x in live['images']],[129,130,131])
        self.assertEqual(monitor.snapshot(live['cursor'])['events'],[])
        monitor.finish('error','Fixture failure')
        finished=monitor.snapshot(live['cursor'])
        self.assertEqual(finished['status'],'error')
        self.assertEqual(finished['events'][0]['kind'],'error')
        self.assertIsNone(finished['remaining'])

    def test_large_screenshot_is_not_retained(self):
        monitor=activity.Monitor()
        with activity.capture(monitor.add):
            activity.emit('Ollama / Qwen','Screenshot','screenshot',image='a'*(activity.MAX_IMAGE_SIZE+1))
        self.assertEqual(monitor.snapshot(0)['images'],[])
        self.assertNotIn('image',monitor.snapshot(0)['events'][0])

    def test_cleaner_frame_keeps_its_assessment_when_log_rolls_over(self):
        monitor=activity.Monitor()
        frame=dict(time=171,matches=[dict(label='Loading ring',state='accepted',score=.23,threshold=.86)])
        with activity.capture(monitor.add):
            activity.emit('OpenCV','Examined frame','frame',image='example',cleaner_frame=frame)
            for _ in range(activity.MAX_EVENTS):
                activity.emit('OpenCV','More scan activity')
            activity.emit('OpenCV','Sampling estimate','cleaner_eta',remaining=30)
        status=monitor.snapshot(0)
        self.assertEqual(status['images'][0]['cleaner_frame'],frame)
        self.assertEqual(status['remaining'],30)


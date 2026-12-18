import json
import unittest
from unittest.mock import patch

import studio


class ImportPickerTest(unittest.TestCase):
    @patch.object(studio, 'run_cmd')
    def test_native_picker_routes(self, run):
        run.return_value.returncode = 0
        path = 'C:/My Videos/Café.mp4'
        run.return_value.stdout = json.dumps(path)
        self.assertEqual(studio.pick_file(), path)
        self.assertEqual(studio.pick_file(media=True), path)
        for kind in ('video', 'image', 'media', 'sound', 'audio'):
            for multiple in (False, True):
                files = [path, 'second'] if multiple else [path]
                run.return_value.stdout = json.dumps(files if multiple else path)
                data = dict(kind=kind, multiple=multiple)
                self.assertEqual(studio.choose_media(data), files)
                self.assertEqual(run.call_args.args[0][-3:], [kind, studio.PICKERS[kind], str(int(multiple))])
                run.return_value.stdout = '[]' if multiple else '""'
                self.assertEqual(studio.choose_media(data), [])

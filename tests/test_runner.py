"""tools/run/runner.py tests on synthetic data (no core, no game data).
Run: python -m unittest discover -s tests"""
import glob
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'run'))
import runner  # noqa: E402

SCENARIOS = os.path.join(HERE, '..', 'tools', 'run', 'scenarios')


def write_json(d, obj):
    path = os.path.join(d, 's.json')
    with open(path, 'w') as f:
        json.dump(obj, f)
    return path


class LoadScenario(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            s = runner.load_scenario(write_json(d, {'end': 10, 'presses': [[1, 3, 0]], 'shots': {'10': '704x480'},
                                                    'states': [5]}))
        self.assertEqual(s, {'end': 10, 'presses': [[1, 3, 0]], 'shots': {10: '704x480'}, 'states': [5], 'load': None})

    def test_rejects(self):
        bad = [{}, {'end': -1}, {'end': 5, 'presses': [[1, 2]]}, {'end': 5, 'shots': {'6': None}},
               {'end': 5, 'states': [9]}]
        with tempfile.TemporaryDirectory() as d:
            for obj in bad:
                with self.assertRaises(ValueError, msg=obj):
                    runner.load_scenario(write_json(d, obj))

    def test_repo_scenarios_load(self):
        files = sorted(glob.glob(os.path.join(SCENARIOS, '*.json')))
        self.assertGreaterEqual(len(files), 8)
        for f in files:
            s = runner.load_scenario(f)
            self.assertIsNone(s['load'], f)  # repo scenarios are cold boots
            self.assertTrue(s['shots'], f)


class Pressed(unittest.TestCase):
    def test_window_is_half_open(self):
        p = [[10, 12, 3]]
        self.assertEqual([runner.pressed(p, n, 3) for n in (9, 10, 11, 12)], [False, True, True, False])
        self.assertFalse(runner.pressed(p, 10, 0))


class ToImage(unittest.TestCase):
    def test_xrgb8888_with_pitch_padding(self):
        raw = bytes([0x30, 0x20, 0x10, 0, 0xFF, 0xFF, 0xFF, 0, 9, 9, 9, 9])  # 2 px BGRX + 4 pad bytes
        img = runner.to_image(raw, 2, 1, 12, 1)
        self.assertEqual(list(img.getpixel((x, 0)) for x in range(2)), [(0x10, 0x20, 0x30), (255, 255, 255)])

    def test_rgb565(self):
        raw = (0xF800).to_bytes(2, 'little') + (0x001F).to_bytes(2, 'little')
        img = runner.to_image(raw, 2, 1, 4, 2)
        self.assertEqual(img.getpixel((0, 0))[0], 255)
        self.assertEqual(img.getpixel((1, 0))[2], 255)


class CheckShots(unittest.TestCase):
    scenario = {'shots': {5: '704x480', 7: None}}

    def test_ok(self):
        taken = [{'frame': 5, 'width': 704, 'height': 480}, {'frame': 7, 'width': 352, 'height': 240}]
        self.assertIsNone(runner.check_shots(self.scenario, taken))

    def test_missing_and_wrong_size(self):
        self.assertIn('no frame output', runner.check_shots(self.scenario, [{'frame': 5, 'width': 704, 'height': 480}]))
        taken = [{'frame': 5, 'width': 704, 'height': 240}, {'frame': 7, 'width': 1, 'height': 1}]
        self.assertIn('expected 704x480', runner.check_shots(self.scenario, taken))


class FreshSystemDir(unittest.TestCase):
    def test_bios_and_fixed_rtc(self):
        with tempfile.TemporaryDirectory() as bios, tempfile.TemporaryDirectory() as parent:
            for f in runner.BIOS:
                open(os.path.join(bios, f), 'wb').close()
            d = runner.fresh_system_dir(bios, parent, '/x/My Game.cue')
            self.assertEqual(sorted(os.listdir(d)), sorted(list(runner.BIOS) + ['My Game.smpc']))
            with open(os.path.join(d, 'My Game.smpc'), 'rb') as f:
                self.assertEqual(f.read(), runner.FIXED_RTC)


if __name__ == '__main__':
    unittest.main()

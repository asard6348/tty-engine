import os
import unittest
from unittest import mock

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "30")

from ttyengine import launcher


class CatchupTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        patcher = mock.patch.object(launcher.time, 'perf_counter', lambda: self.now[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.w = launcher.World(autoreg=False)
        self.w.scene.framerate = 30
        self.w.last_tick = self.now[0]
        self.interval = 1.0 / 30

    def test_disabled_by_default(self):
        self.now[0] += 0.2
        self.assertTrue(self.w.tick_ready())
        self.assertEqual(self.w.catchup_steps(), 0)

    def test_lag_becomes_extra_steps(self):
        self.w.catchup = 4
        self.now[0] += self.interval * 3.5
        self.assertTrue(self.w.tick_ready())
        self.assertEqual(self.w.catchup_steps(), 1)
        self.assertEqual(self.w.catchup_steps(), 0)

    def test_steps_are_capped(self):
        self.w.catchup = 2
        self.now[0] += 0.45
        self.assertTrue(self.w.tick_ready())
        self.assertEqual(self.w.catchup_steps(), 2)

    def test_hitch_is_ignored(self):
        self.w.catchup = 4
        self.now[0] += 3.0
        self.assertTrue(self.w.tick_ready())
        self.assertEqual(self.w.catchup_steps(), 0)

    def test_on_time_frames_add_no_lag(self):
        self.w.catchup = 4
        for _ in range(10):
            self.now[0] += self.interval * 1.001
            self.assertTrue(self.w.tick_ready())
            self.assertEqual(self.w.catchup_steps(), 0)


if __name__ == '__main__':
    unittest.main()

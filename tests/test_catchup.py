import unittest
from unittest import mock

from ttyengine import launcher


class CatchupTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        patcher = mock.patch.object(launcher.time, 'perf_counter', lambda: self.now[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.w = launcher.World(autoreg=False)
        self.w.scene.framerate = 30
        self.interval = 1.0 / 30
        self.w.catchup_steps()

    def frame(self, length):
        self.now[0] += length
        return self.w.catchup_steps()

    def test_disabled_by_default(self):
        self.assertEqual(self.frame(0.2), 0)

    def test_on_time_frames_add_nothing(self):
        self.w.catchup = 8
        self.w.catchup_steps()
        for _ in range(60):
            self.assertEqual(self.frame(self.interval), 0)
        for _ in range(60):
            self.assertEqual(self.frame(self.interval * 1.03), 0)

    def test_game_time_follows_wall_time(self):
        self.w.catchup = 8
        self.w.catchup_steps()
        steps = 0
        wall = 0.0
        for _ in range(100):
            steps += 1 + self.frame(self.interval * 2.5)
            wall += self.interval * 2.5
        self.assertAlmostEqual(steps * self.interval, wall, delta=self.interval * 2)

    def test_unreachable_lag_is_dropped_not_banked(self):
        self.w.catchup = 2
        self.w.catchup_steps()
        for _ in range(20):
            self.assertEqual(self.frame(self.interval * 6), 2)
        total = sum(self.frame(self.interval) for _ in range(30))
        self.assertLessEqual(total, 1)

    def test_hitch_is_ignored(self):
        self.w.catchup = 8
        self.w.catchup_steps()
        self.assertEqual(self.frame(3.0), 0)
        self.assertEqual(self.frame(self.interval), 0)

    def test_expensive_steps_disable_catchup(self):
        self.w.catchup = 8
        self.w.catchup_steps()
        self.w._step_cost = self.interval
        self.assertEqual(self.frame(self.interval * 3), 0)


if __name__ == '__main__':
    unittest.main()

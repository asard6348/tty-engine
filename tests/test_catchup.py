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

    def play(self, works, base=0.004, cost=0.004):
        w = self.w
        interval = self.interval
        paid = []
        ticks = 0
        lengths = []
        for extra in works:
            start = self.now[0]
            steps = w.catchup_steps()
            paid.append(steps)
            if steps:
                w._step_cost = cost if w._step_cost == 0.0 else w._step_cost * 0.7 + cost * 0.3
            ticks += 1 + steps
            work = base + steps * cost + extra
            self.now[0] = start + work
            slack = interval - work
            w._spent = steps * cost
            w.note_slack(slack)
            if slack > 0:
                self.now[0] += slack
            lengths.append(self.now[0] - start)
        return paid, ticks, lengths

    def test_disabled_by_default(self):
        paid, ticks, _ = self.play([0.0, 0.2, 0.0, 0.0])
        self.assertEqual(sum(paid), 0)

    def test_on_time_frames_add_nothing(self):
        self.w.catchup = 8
        paid, _, _ = self.play([0.0] * 120)
        self.assertEqual(sum(paid), 0)

    def test_a_hitch_is_paid_back_without_lengthening_any_frame(self):
        self.w.catchup = 8
        paid, ticks, lengths = self.play([0.0] * 40 + [0.15] + [0.0] * 60)
        self.assertGreaterEqual(sum(paid), 3)
        self.assertLessEqual(max(paid), 1 if sum(paid) < 4 else 2)
        after = lengths[42:]
        self.assertLessEqual(max(after), self.interval * 1.01)

    def test_payment_is_spread_over_frames(self):
        self.w.catchup = 8
        paid, _, _ = self.play([0.0] * 40 + [0.2] + [0.0] * 40)
        self.assertLessEqual(max(paid), 2)
        self.assertGreaterEqual(sum(1 for n in paid if n), 3)

    def test_game_time_returns_to_wall_time_after_a_hitch(self):
        self.w.catchup = 8
        count = 200
        paid, ticks, lengths = self.play([0.0] * 50 + [0.12] + [0.0] * (count - 51))
        wall = sum(lengths)
        self.assertAlmostEqual(ticks * self.interval, wall, delta=self.interval * 2.5)

    def test_overload_is_dropped_not_banked(self):
        self.w.catchup = 8
        paid, _, lengths = self.play([0.05] * 60, base=0.004, cost=0.05)
        self.assertEqual(sum(paid[10:]), 0)
        tail, _, _ = self.play([0.0] * 60)
        self.assertLessEqual(sum(tail), 2)

    def test_steps_that_do_not_fit_are_not_run(self):
        self.w.catchup = 8
        paid, _, lengths = self.play([0.0] * 30 + [0.1] + [0.0] * 30, base=0.004, cost=self.interval)
        self.assertEqual(sum(paid[32:]), 0)

    def test_debt_is_capped_by_the_catchup_setting(self):
        self.w.catchup = 2
        paid, _, _ = self.play([0.0] * 40 + [0.45] + [0.0] * 40)
        self.assertLessEqual(sum(paid), 2)

    def test_no_step_runs_before_there_is_idle_time_to_measure_it(self):
        self.w.catchup = 8
        self.w._slack = 0.0
        self.w._owed = 5.0
        self.now[0] += self.interval
        self.assertEqual(self.w.catchup_steps(), 0)

    def test_paying_does_not_shrink_the_idle_time_it_is_paid_from(self):
        self.w.catchup = 8
        self.w.note_slack(0.010)
        self.w._spent = 0.006
        self.w.note_slack(0.004)
        self.assertGreater(self.w._slack, 0.0095)
        self.assertEqual(self.w._spent, 0.0)

    def test_busy_frames_do_not_erase_the_idle_time_estimate_at_once(self):
        self.w.catchup = 8
        for _ in range(10):
            self.w.note_slack(0.010)
        for _ in range(5):
            self.w.note_slack(-0.02)
        self.assertGreater(self.w._slack, 0.0095)

    def test_lasting_overload_erases_the_idle_time_estimate(self):
        self.w.catchup = 8
        for _ in range(10):
            self.w.note_slack(0.010)
        for _ in range(30):
            self.w.note_slack(-0.02)
        self.assertLess(self.w._slack, 0.001)

    def test_long_stall_is_ignored(self):
        self.w.catchup = 8
        paid, _, _ = self.play([0.0] * 20 + [3.0] + [0.0] * 20)
        self.assertEqual(sum(paid), 0)


if __name__ == '__main__':
    unittest.main()

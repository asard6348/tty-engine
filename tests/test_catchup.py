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
        self.w._catchup_steps()

    def play(self, works, base=0.004, cost=0.004):
        w = self.w
        interval = self.interval
        paid = []
        ticks = 0
        starts = []
        for extra in works:
            if self.now[0] - w.last_tick < interval:
                self.now[0] = w.last_tick + interval + 1e-9
            w._tick_ready()
            start = self.now[0]
            steps = w._catchup_steps()
            paid.append(steps)
            w._note_cost(cost)
            ticks += 1 + steps
            self.now[0] = start + base + steps * cost + extra
            starts.append(start)
        starts.append(self.now[0])
        lengths = [b - a for a, b in zip(starts, starts[1:])]
        return paid, ticks, lengths

    def test_disabled_by_default(self):
        paid, ticks, _ = self.play([0.0, 0.2, 0.0, 0.0])
        self.assertEqual(sum(paid), 0)

    def test_on_time_frames_add_nothing(self):
        self.w.catchup = 8
        paid, _, _ = self.play([0.0] * 120)
        self.assertEqual(sum(paid), 0)

    def test_a_hitch_is_paid_back_in_small_parts(self):
        self.w.catchup = 8
        paid, ticks, lengths = self.play([0.0] * 40 + [0.15] + [0.0] * 80)
        self.assertGreaterEqual(sum(paid), 3)
        self.assertLessEqual(max(paid), 1)
        self.assertFalse(any(a and b for a, b in zip(paid, paid[1:])))
        self.assertLessEqual(max(lengths[42:]), self.interval * 1.01)

    def test_speed_never_jumps_far_above_real_time(self):
        self.w.catchup = 8
        paid, ticks, lengths = self.play([0.0] * 30 + [0.3] + [0.0] * 120)
        for i in range(30, len(paid) - 9):
            window = sum(1 + n for n in paid[i:i + 9]) * self.interval
            self.assertLessEqual(window / sum(lengths[i:i + 9]), 1.45)

    def test_game_time_returns_to_wall_time_after_a_hitch(self):
        self.w.catchup = 8
        count = 250
        paid, ticks, lengths = self.play([0.0] * 50 + [0.12] + [0.0] * (count - 51))
        wall = sum(lengths)
        self.assertAlmostEqual(ticks * self.interval, wall, delta=self.interval * 1.5)

    def test_random_spikes_keep_game_time_on_wall_time(self):
        import random
        self.w.catchup = 8
        rng = random.Random(5)
        works = [rng.uniform(0.02, 0.06) if rng.random() < 0.15 else 0.0 for _ in range(1500)]
        paid, ticks, lengths = self.play(works, base=0.008, cost=0.008)
        self.assertGreater(ticks * self.interval / sum(lengths), 0.985)
        self.assertLess(ticks * self.interval / sum(lengths), 1.015)

    def test_overload_is_dropped_not_banked(self):
        self.w.catchup = 8
        paid, _, lengths = self.play([0.05] * 60, base=0.004, cost=0.05)
        self.assertLessEqual(sum(paid[10:]), 1)
        tail, _, _ = self.play([0.0] * 60)
        self.assertLessEqual(sum(tail), 2)

    def test_steps_that_cost_a_whole_frame_are_not_run(self):
        self.w.catchup = 8
        paid, _, lengths = self.play([0.0] * 30 + [0.1] + [0.0] * 30, base=0.004, cost=self.interval)
        self.assertLessEqual(sum(paid[32:]), 1)

    def test_debt_is_capped_by_the_catchup_setting(self):
        self.w.catchup = 2
        paid, _, _ = self.play([0.0] * 40 + [0.45] + [0.0] * 80)
        self.assertLessEqual(sum(paid), 3)

    def test_quick_frames_after_a_hitch_are_credited(self):
        self.w.catchup = 8
        self.w._step_cost = 0.004
        self.now[0] += self.interval * 4
        self.w._catchup_steps()
        owed = self.w._owed
        self.now[0] += self.interval * 0.2
        self.w._catchup_steps()
        self.assertLess(self.w._owed, owed - 0.5)

    def test_a_late_frame_is_not_followed_by_a_rushed_one(self):
        self.w.catchup = 8
        self.now[0] += self.interval * 2.2
        self.assertTrue(self.w._tick_ready())
        self.now[0] += self.interval * 0.3
        self.assertFalse(self.w._tick_ready())
        self.now[0] += self.interval * 0.8
        self.assertTrue(self.w._tick_ready())

    def test_without_catchup_a_late_frame_is_still_followed_by_a_rushed_one(self):
        self.now[0] += self.interval * 2.5
        self.assertTrue(self.w._tick_ready())
        self.now[0] += self.interval * 0.3
        self.assertTrue(self.w._tick_ready())

    def test_small_lateness_keeps_the_frame_grid(self):
        self.w.catchup = 8
        start = self.w.last_tick
        for n in range(1, 40):
            self.now[0] = start + n * self.interval + 0.001
            self.assertTrue(self.w._tick_ready())
        self.assertAlmostEqual(self.w.last_tick, start + 39 * self.interval, places=6)

    def test_one_huge_step_does_not_make_steps_look_unaffordable(self):
        for _ in range(30):
            self.w._note_cost(0.004)
        for _ in range(3):
            self.w._note_cost(0.3)
        self.assertLess(self.w._step_cost, self.interval * 0.8)

    def test_a_lasting_rise_in_step_cost_is_followed(self):
        for _ in range(30):
            self.w._note_cost(0.004)
        for _ in range(200):
            self.w._note_cost(0.03)
        self.assertGreater(self.w._step_cost, 0.025)

    def test_cheaper_steps_are_followed_quickly(self):
        for _ in range(30):
            self.w._note_cost(0.03)
        for _ in range(15):
            self.w._note_cost(0.004)
        self.assertLess(self.w._step_cost, 0.006)

    def test_a_suspend_sized_stall_is_ignored(self):
        self.w.catchup = 500
        paid, _, _ = self.play([0.0] * 20 + [8.0] + [0.0] * 40)
        self.assertEqual(sum(paid), 0)

    def test_a_long_stall_in_a_healthy_game_is_paid_back_gently(self):
        self.w.catchup = 500
        paid, ticks, lengths = self.play([0.0] * 30 + [1.5] + [0.0] * 600)
        owed = round(1.5 / self.interval)
        self.assertGreaterEqual(sum(paid), owed * 0.9)
        self.assertLessEqual(max(paid), 1)
        for i in range(31, len(paid) - 9):
            window = sum(1 + n for n in paid[i:i + 9]) * self.interval
            self.assertLessEqual(window / sum(lengths[i:i + 9]), 1.45)

    def frames(self, count, length):
        for _ in range(count):
            self.now[0] += length
            self.w._catchup_steps()

    def test_a_long_stall_in_a_struggling_game_is_ignored(self):
        self.w.catchup = 500
        self.frames(40, self.interval * 3)
        self.now[0] += 1.5
        self.w._catchup_steps()
        self.assertEqual(self.w._owed, 0.0)

    def test_a_long_stall_in_a_healthy_game_is_owed(self):
        self.w.catchup = 500
        self.frames(40, self.interval)
        self.now[0] += 1.5
        self.w._catchup_steps()
        self.assertGreater(self.w._owed, 1.4 / self.interval)

    def test_a_stall_does_not_make_the_game_look_struggling(self):
        self.w.catchup = 500
        self.frames(40, self.interval)
        for _ in range(3):
            self.now[0] += 2.0
            self.w._catchup_steps()
            self.frames(2, self.interval)
        self.now[0] += 1.5
        self.w._catchup_steps()
        self.assertGreater(self.w._owed, 1.0 / self.interval)

    def test_the_payback_is_still_limited_by_the_setting(self):
        self.w.catchup = 20
        paid, _, _ = self.play([0.0] * 30 + [1.5] + [0.0] * 300)
        self.assertLessEqual(sum(paid), 21)


if __name__ == '__main__':
    unittest.main()

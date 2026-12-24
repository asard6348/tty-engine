import os
import random
import unittest

os.environ.setdefault("COLUMNS", "140")
os.environ.setdefault("LINES", "45")

from ttyengine import broadphase as bp_mod
from ttyengine import scene as scene_mod

SHAPES = ["O", "#", "##\n##", "###\n# #\n###", "@@@@@@", "#\n#\n#\n#"]


class Counts:
    reconciled = 0
    rebuilt = 0


def counting():
    orig_reconcile = bp_mod.Broadphase._reconcile
    orig_rebuild = bp_mod.Broadphase._rebuild

    def reconcile(self, solids):
        ok = orig_reconcile(self, solids)
        if ok:
            Counts.reconciled += 1
        return ok

    def rebuild(self, solids):
        Counts.rebuilt += 1
        return orig_rebuild(self, solids)

    bp_mod.Broadphase._reconcile = reconcile
    bp_mod.Broadphase._rebuild = rebuild
    return orig_reconcile, orig_rebuild


def scenario(seed, grid):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 140, 45, 140, 45
    sc._broad.grid = sc._broad.grid if grid else None
    objs = []

    def spawn():
        o = sc.obj().create(rng.choice(SHAPES), rng.randint(-60, 60), rng.randint(-20, 20), dynamic=rng.random() < 0.5)
        objs.append(o)

    for _ in range(rng.randint(10, 40)):
        spawn()
    for step in range(60):
        live = [o for o in objs if o in sc.objs]
        roll = rng.random()
        if roll < 0.35 and live:
            o = rng.choice(live)
            o.physics.solid = not o.physics.solid
        elif roll < 0.5 and live:
            for o in rng.sample(live, min(len(live), rng.randint(2, 9))):
                o.physics.solid = False
            for o in rng.sample(live, min(len(live), rng.randint(2, 9))):
                o.physics.solid = True
        elif roll < 0.6 and len(live) > 5:
            rng.choice(live).discard()
        elif roll < 0.7:
            spawn()
        elif roll < 0.85 and live:
            o = rng.choice(live)
            o.transform.x = o.transform.x + rng.randint(-12, 12)
            o.transform.y = o.transform.y + rng.randint(-6, 6)
        elif roll < 0.9:
            shuffled = list(sc.physics.solids)
            rng.shuffle(shuffled)
            sc.physics.solids = shuffled
        elif roll < 0.93 and sc.physics.solids:
            sc.physics.solids = sc.physics.solids + [rng.choice(sc.physics.solids)]
        elif roll < 0.945:
            extra = sc.obj().create(rng.choice(SHAPES), rng.randint(-60, 60), rng.randint(-20, 20), dynamic=False, solid=False)
            objs.append(extra)
            sc.physics.solids = sc.physics.solids + [extra, extra]
        elif roll < 0.96 and sc.physics.solids:
            sc.physics.solids = sc.physics.solids[: len(sc.physics.solids) // 2]
        fresh = bp_mod.Broadphase(sc)
        if not grid:
            fresh.grid = None
        for _ in range(4):
            x0 = rng.randint(-70, 60)
            y0 = rng.randint(-25, 20)
            args = (x0, x0 + rng.randint(0, 40), y0, y0 + rng.randint(0, 25))
            skip = rng.choice(live) if live and rng.random() < 0.5 else None
            got = sc._broad.near(*args, skip)
            want = fresh.near(*args, skip)
            yield seed, step, [id(o) for o in got] == [id(o) for o in want]


class Reconcile(unittest.TestCase):
    def run_all(self, grid):
        orig = counting()
        try:
            Counts.reconciled = Counts.rebuilt = 0
            for seed in range(40):
                for s, step, same in scenario(seed, grid):
                    self.assertTrue(same, (seed, step))
            self.assertGreater(Counts.reconciled, 100)
            self.assertGreater(Counts.rebuilt, 5)
        finally:
            bp_mod.Broadphase._reconcile, bp_mod.Broadphase._rebuild = orig

    def test_incremental_update_matches_a_fresh_rebuild_native_grid(self):
        if bp_mod.Grid is None:
            self.skipTest("no native grid")
        self.run_all(True)

    def test_incremental_update_matches_a_fresh_rebuild_python_cells(self):
        self.run_all(False)

    def test_duplicate_entries_keep_the_first_position(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 140, 45, 140, 45
        base = sc.obj().create("#", 30, 0, dynamic=False)
        e = sc.obj().create("#", 0, 0, dynamic=False, solid=False)
        x = sc.obj().create("#", 1, 0, dynamic=False, solid=False)
        sc._broad.near(-50, 50, -5, 5)
        sc.physics.solids = [base, e, x, e]
        found = sc._broad.near(-10, 10, -5, 5)
        fresh = bp_mod.Broadphase(sc)
        self.assertEqual([id(o) for o in found], [id(o) for o in fresh.near(-10, 10, -5, 5)])
        self.assertEqual([id(o) for o in found], [id(e), id(x)])


if __name__ == "__main__":
    unittest.main()

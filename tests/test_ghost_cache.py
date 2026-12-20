import importlib
import os
import random
import sys
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

sys.path.insert(0, os.path.dirname(__file__))

from test_native import build_world, snapshot

phys_mod = importlib.import_module("ttyengine.components.physics")

try:
    from ttyengine import _native
except ImportError:
    _native = None

SHAPES = ["O", "#", "##", "##\n##", "###\n###"]


def run(seed, native, frames=70):
    sc = build_world(seed, 24, SHAPES, native, False)
    rng = random.Random(seed + 100)
    saved = phys_mod._nat_mod
    if not native:
        phys_mod._nat_mod = None
    states = []
    try:
        for frame in range(frames):
            bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]
            if frame == 10:
                for _ in range(12):
                    a, b = rng.sample(bodies, 2)
                    a._ghosts.append(b)
                    b._ghosts.append(a)
            if frame == 25:
                fresh = sc.obj().create("##", rng.randint(-40, 40), 5, dynamic=True, solid=True)
                for b in rng.sample(bodies, 8):
                    b._ghosts.append(fresh)
                    fresh._ghosts.append(b)
            if frame == 30:
                late = sc.obj().create("##", -20, 3)
                for b in rng.sample(bodies, 8):
                    b._ghosts.append(late)
            if frame == 36:
                late.add(phys_mod.physics, dynamic=True, solid=True)
            if frame == 40:
                for o in bodies:
                    o._ghosts[:] = [g for g in o._ghosts if rng.random() < 0.4]
            if frame == 50:
                bodies[3].discard()
            sc.tick(True)
            states.append(snapshot(sc))
    finally:
        phys_mod._nat_mod = saved
    return states


@unittest.skipIf(_native is None or phys_mod._nat_mod is None, "native core is off")
class GhostCacheTests(unittest.TestCase):
    def test_ghost_lists_edited_in_place_are_seen_by_native(self):
        for seed in range(10):
            self.assertEqual(run(seed, True), run(seed, False), "seed %d" % seed)

    def test_cache_is_reused_when_nothing_changed(self):
        sc = build_world(1, 10, SHAPES, True, False)
        a = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic][0]
        a._ghosts.append(sc.objs[0])
        sc.tick(True)
        first = a.physics._nres
        sc.tick(True)
        self.assertIs(a.physics._nres, first)


if __name__ == "__main__":
    unittest.main()

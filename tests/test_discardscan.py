import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "140")
os.environ.setdefault("LINES", "45")

from ttyengine import scene as scene_mod

physics_mod = importlib.import_module("ttyengine.components.physics")

SHAPES = ["O", "#", "##\n##", "###\n# #\n###", "@@@@@@"]


def run(seed, native):
    saved = physics_mod._nat_mod
    if not native:
        physics_mod._nat_mod = None
    try:
        rng = random.Random(seed)
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 140, 45, 140, 45
        sc.camera.transform.x, sc.camera.transform.y = -70, 22
        sc.physics.gravity = (0, -1)
        sc.obj().create("#" * 130, -65, -20, dynamic=False, solid=True)
        bodies = []

        def spawn():
            o = sc.obj().create(rng.choice(SHAPES), rng.randint(-50, 50), rng.randint(-10, 20), dynamic=True)
            o.physics.xvel = rng.choice([-3, -1, 2, 4])
            bodies.append(o)

        for _ in range(rng.randint(14, 30)):
            spawn()
        trace = []
        for step in range(50):
            live = [o for o in bodies if o in sc.objs]
            if len(live) > 3 and rng.random() < 0.6:
                a, b = rng.sample(live, 2)
                a.physics.ghost(b)
                if rng.random() < 0.5:
                    b.physics.ghost(a)
            if len(live) > 4 and rng.random() < 0.5:
                rng.choice(live).discard()
                for _ in range(rng.randint(0, 2)):
                    spawn()
            sc.tick(True)
            trace.append(tuple(
                (o.transform.x, o.transform.y, o.physics._xvel, o.physics._yvel, len(o._ghosts))
                for o in sc.objs if getattr(o, "physics", None) is not None))
        return trace
    finally:
        physics_mod._nat_mod = saved


class DiscardScan(unittest.TestCase):
    def test_native_matches_python_when_ghosted_objects_are_discarded_and_slots_reused(self):
        for seed in range(60):
            self.assertEqual(run(seed, True), run(seed, False), seed)

    def test_discarding_an_object_unghosts_it_everywhere(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 40, 20, 40, 20
        a = sc.obj().create("O", 0, 0, dynamic=True)
        b = sc.obj().create("O", 5, 0, dynamic=True)
        c = sc.obj().create("O", 9, 0, dynamic=True)
        a.physics.ghost(b)
        a.physics.ghost(c)
        b.physics.ghost(a)
        b.discard()
        self.assertEqual(len(a._ghosts), 1)
        self.assertIs(a._ghosts[0], c)


if __name__ == "__main__":
    unittest.main()

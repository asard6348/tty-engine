import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

P = importlib.import_module("ttyengine.components.physics")

SHAPES = ["O", "##", "##\n##", "@@@", "o\no", "###\n# #\n###"]


def build(seed, native, callback_kind, count=40):
    saved = P._nat_mod
    if not native:
        P._nat_mod = None
    try:
        rng = random.Random(seed)
        crng = random.Random(seed + 1000)
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
        sc.camera.transform.x, sc.camera.transform.y = -50, 20
        sc.physics.gravity = (0, -1)
        sc.obj().create("#" * 90, -45, -15, dynamic=False, solid=True)
        sc.obj().create("#\n#\n#\n#\n#\n#", -30, -14, dynamic=False, solid=True)
        bodies = []
        for _ in range(count):
            body = sc.obj().create(rng.choice(SHAPES), rng.randint(-40, 40), rng.randint(-10, 15), dynamic=True,
                                   bounciness=rng.choice([0, 0.4, 0.8]))
            body.physics.xvel = rng.choice([-2, -1, 0, 1, 2])
            body.physics.yvel = rng.choice([0, 3, 6])
            bodies.append(body)

        def touch(partner, *args):
            roll = crng.random()
            live = [o for o in sc.objs if hasattr(o, "physics") and o.physics.dynamic]
            if callback_kind == "scene":
                if roll < 0.15:
                    sc.physics.gravity = (0, crng.choice([-1, -2, 0, -0.5]))
                elif roll < 0.25:
                    sc.physics.drag = crng.choice([1, 0.99, 0.9])
                elif roll < 0.3:
                    sc.physics.bouncethreshold = crng.choice([0.1, 1, 3])
            elif callback_kind == "structure":
                if roll < 0.12:
                    sc.obj().create(crng.choice(SHAPES), crng.randint(-40, 40), crng.randint(0, 15), dynamic=True)
                elif roll < 0.2 and len(live) > 5:
                    crng.choice(live).discard()
                elif roll < 0.26:
                    sc.obj().create("##", crng.randint(-40, 40), crng.randint(-10, 10), dynamic=False, solid=True)
                elif roll < 0.3 and live:
                    victim = crng.choice(live)
                    victim.physics.solid = not victim.physics.solid
            elif callback_kind == "bodies":
                if live:
                    other = crng.choice(live)
                    if roll < 0.2:
                        other.physics.xvel = crng.choice([-3, 0, 4])
                    elif roll < 0.3:
                        other.transform.x += crng.choice([-1, 1])
                    elif roll < 0.38:
                        other.physics.dynamic = not other.physics.dynamic
                    elif roll < 0.45:
                        other.physics.mass = crng.choice([1, 2, 0.5])
                    elif roll < 0.5:
                        other.physics.ghost(crng.choice(live))
        for body in bodies[::3]:
            body.physics.ontouch(touch)
        return sc, bodies
    finally:
        P._nat_mod = saved


def snap(sc):
    return [(o.transform.x, o.transform.y, o.physics.xvel, o.physics.yvel, o.physics.dynamic, o.physics.solid)
            for o in sc.objs if hasattr(o, "physics")]


class Counting:
    def __init__(self, name):
        self.name = name
        self.calls = 0

    def __enter__(self):
        self.original = getattr(P, self.name) if self.name.startswith("_nat") and not self.name.startswith("_nsync") else None
        if self.name == "_nsync":
            self.original = P.physics._nsync
            owner = self

            def counted(body, world):
                owner.calls += 1
                return owner.original(body, world)
            P.physics._nsync = counted
        else:
            owner = self

            def counted(*args):
                owner.calls += 1
                return owner.original(*args)
            setattr(P, self.name, counted)
        return self

    def __exit__(self, *exc):
        if self.name == "_nsync":
            P.physics._nsync = self.original
        else:
            setattr(P, self.name, self.original)


@unittest.skipIf(P._nat_mod is None, "native extension not built")
class NativeSyncTests(unittest.TestCase):
    def check(self, kind, seeds, ticks=50):
        for seed in seeds:
            a, b = build(seed, True, kind), build(seed, False, kind)
            for n in range(ticks):
                a[0].tick(True)
                saved = P._nat_mod
                P._nat_mod = None
                try:
                    b[0].tick(True)
                finally:
                    P._nat_mod = saved
                self.assertEqual(snap(a[0]), snap(b[0]), (kind, seed, n))

    def test_callbacks_that_change_scene_settings(self):
        self.check("scene", range(8))

    def test_callbacks_that_create_and_remove_objects(self):
        self.check("structure", range(10))

    def test_callbacks_that_edit_other_bodies(self):
        self.check("bodies", range(10))

    def test_callbacks_do_not_force_full_refreshes(self):
        sc, bodies = build(3, True, "none")
        with Counting("_nat_refresh") as c:
            for _ in range(60):
                sc.tick(True)
        self.assertLessEqual(c.calls, 1)

    def test_new_and_removed_objects_do_not_force_full_refreshes(self):
        sc, bodies = build(4, True, "none")
        sc.tick(True)
        with Counting("_nat_refresh") as c:
            for n in range(60):
                if n % 4 == 0:
                    sc.obj().create("o", n % 30, 10, dynamic=True)
                if n % 6 == 3:
                    bodies[n // 6].discard()
                sc.tick(True)
        self.assertEqual(c.calls, 0)

    def test_bodies_without_native_support_are_not_resynced_every_step(self):
        sc, bodies = build(5, True, "none", count=20)
        for body in bodies:
            body.transform.onchange(lambda *a: None)
        sc.tick(True)
        with Counting("_nsync") as c:
            for _ in range(30):
                sc.tick(True)
        self.assertLess(c.calls, 60)


if __name__ == "__main__":
    unittest.main()

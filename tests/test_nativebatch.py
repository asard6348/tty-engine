import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

P = importlib.import_module("ttyengine.components.physics")


def build(seed, native, count=40, hook=None):
    saved = P._nat_mod
    if not native:
        P._nat_mod = None
    try:
        rng = random.Random(seed)
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
        sc.camera.transform.x, sc.camera.transform.y = -50, 20
        sc.physics.gravity = (0, -1)
        sc.obj().create("#" * 90, -45, -15, dynamic=False, solid=True)
        sc.obj().create("#\n#\n#\n#\n#\n#", -30, -14, dynamic=False, solid=True)
        bodies = []
        for _ in range(count):
            shape = rng.choice(["O", "##\n##", "@@@", "o\no"])
            body = sc.obj().create(shape, rng.randint(-40, 40), rng.randint(-10, 15), dynamic=True,
                                   bounciness=rng.choice([0, 0.4, 0.8]), friction=rng.choice([0, 0.3]))
            body.physics.xvel = rng.choice([-2, -1, 0, 1, 2])
            body.physics.yvel = rng.choice([0, 3, 6])
            bodies.append(body)
        if hook is not None:
            hook(sc, bodies, rng)
        return sc, bodies
    finally:
        P._nat_mod = saved


def state(bodies):
    return [(b.transform.x, b.transform.y, b.physics.xvel, b.physics.yvel, b.physics.avel,
             b.physics.touch, b.physics.sides, b.physics._depenskip, b.physics._good) for b in bodies]


def exact(bodies):
    return repr(state(bodies))


class Counter:
    def __enter__(self):
        self.total = 0
        self.fallback = 0
        self.original = scene_mod._nat_run

        def counting(sc, objs, start):
            found = self.original(sc, objs, start)
            if found is not None:
                self.total += found[0] - start
                self.fallback += found[1] != 0
            return found
        scene_mod._nat_run = counting
        return self

    def __exit__(self, *exc):
        scene_mod._nat_run = self.original


@unittest.skipIf(P._nat_mod is None, "native extension not built")
class NativeBatchTests(unittest.TestCase):
    def pair(self, seed, ticks, hook=None, count=40, between=None):
        a, ba = build(seed, True, count, hook)
        b, bb = build(seed, False, count, hook)
        for n in range(ticks):
            if between is not None:
                between(n, a, ba)
                between(n, b, bb)
            a.tick(True)
            b.tick(True)
            self.assertEqual(state(ba), state(bb), (seed, n))
        return a, ba

    def test_random_scenes_match_the_python_path(self):
        with Counter() as c:
            for seed in range(12):
                self.pair(seed, 50, count=random.Random(seed).choice([5, 40, 90]))
        self.assertGreater(c.total, 5000)

    def test_instance_override_is_called_for_every_tick(self):
        sc, bodies = build(1, True, 20)
        calls = []
        for body in bodies:
            real = body.physics.physics
            body.physics.physics = (lambda real: lambda *a, **k: (calls.append(1), real(*a, **k))[1])(real)
        for _ in range(5):
            sc.tick(True)
        self.assertEqual(len(calls), 100)

    def test_class_patch_is_called_for_every_body(self):
        sc, bodies = build(2, True, 20)
        real = P.physics.physics
        calls = []

        def spy(self, *a, **k):
            calls.append(1)
            return real(self, *a, **k)
        P.physics.physics = spy
        try:
            for _ in range(4):
                sc.tick(True)
        finally:
            P.physics.physics = real
        self.assertEqual(len(calls), 80)

    def test_remote_objects_are_left_alone(self):
        def hook(sc, bodies, rng):
            for body in bodies[::3]:
                body._remote = True
        start = [b.transform.y for b in build(3, True, 40, hook)[1][::3]]
        a, ba = self.pair(3, 30, hook)
        end = [b.transform.y for b in ba[::3]]
        self.assertGreater(sum(1 for u, v in zip(start, end) if u == v), 5)

    def test_callbacks_that_edit_the_scene_match(self):
        def hook(sc, bodies, rng):
            def touch(partner, *a):
                if rng.random() < 0.3:
                    partner.transform.x += 1
                if rng.random() < 0.1:
                    partner.physics.yvel = 5
            for body in bodies[::4]:
                body.physics.ontouch(touch)
        with Counter() as c:
            for seed in range(8):
                self.pair(seed + 20, 40, hook)
        self.assertGreater(c.total, 1000)
        self.assertGreater(c.fallback, 0)

    def test_callbacks_that_toggle_dynamic_and_remove_match(self):
        def hook(sc, bodies, rng):
            def touch(partner, *a):
                sc._flips = getattr(sc, "_flips", 0) + 1
                if sc._flips % 7 == 0:
                    partner.physics.dynamic = not partner.physics.dynamic
                if sc._flips % 23 == 0:
                    partner.discard()
            for body in bodies[::5]:
                body.physics.ontouch(touch)
        for seed in range(8):
            a, ba = build(seed + 40, True, 40, hook)
            b, bb = build(seed + 40, False, 40, hook)
            for n in range(40):
                a.tick(True)
                b.tick(True)
                live_a = [(o.transform.x, o.transform.y) for o in a.objs if hasattr(o, "physics")]
                live_b = [(o.transform.x, o.transform.y) for o in b.objs if hasattr(o, "physics")]
                self.assertEqual(live_a, live_b, (seed, n))

    def test_edits_between_ticks_match(self):
        def between(n, sc, bodies):
            if n % 5 == 2:
                bodies[n % len(bodies)].physics.xvel = 3
            if n % 7 == 3:
                bodies[(n * 3) % len(bodies)].transform.y += 2
            if n % 11 == 4:
                bodies[(n * 5) % len(bodies)].physics.bounciness = 0.9
            if n == 20:
                sc.physics.gravity = (0, -2)
        for seed in range(6):
            self.pair(seed + 60, 40, between=between)

    def test_solid_axes_scene_still_uses_the_old_path(self):
        sc, bodies = build(5, True, 20)
        sc.axes = 4
        sc.physics.solidaxes = ("w",)
        with Counter() as c:
            for _ in range(5):
                sc.tick(True)
        self.assertEqual(c.total, 0)

    def test_a_moved_body_gets_a_new_revision(self):
        sc, bodies = build(9, True, 40)
        for _ in range(30):
            before = [(b.transform.x, b.transform.y, b.transform._rev) for b in bodies]
            sc.tick(True)
            for b, (x, y, rev) in zip(bodies, before):
                if (b.transform.x, b.transform.y) != (x, y):
                    self.assertNotEqual(b.transform._rev, rev)

    def test_batch_matches_the_per_body_native_path_exactly(self):
        original = scene_mod._nat_run
        for seed in range(10):
            a, ba = build(seed + 80, True, 60)
            b, bb = build(seed + 80, True, 60)
            for n in range(40):
                a.tick(True)
                scene_mod._nat_run = lambda *args: None
                try:
                    b.tick(True)
                finally:
                    scene_mod._nat_run = original
                self.assertEqual(exact(ba), exact(bb), (seed, n))


if __name__ == "__main__":
    unittest.main()

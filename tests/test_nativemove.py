import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

compositor_mod = importlib.import_module("ttyengine.compositor")

TEXTS = ["#", "##\n##", "\x1b[31m##\x1b[0m", "@@\n@@\n@@", "ab c", "\x1b[32;44m@@\x1b[0m#", "██\n░▒"]


class Spy:
    def __init__(self, canvas):
        self.canvas = canvas
        self.tried = 0
        self.moved = 0

    def __getattr__(self, name):
        found = getattr(self.canvas, name)
        if name != "store_move":
            return found

        def counted(*args):
            result = found(*args)
            self.tried += 1
            self.moved += result is not None
            return result
        return counted


def build(seed, native, count):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    sc.camera.transform.x, sc.camera.transform.y = -50, 20
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    objs = []
    for _ in range(count):
        o = sc.obj().create(rng.choice(TEXTS), rng.randint(-45, 45), rng.randint(-18, 18), dynamic=False, solid=False)
        if rng.random() < 0.2:
            o.transform.z = rng.randint(-2, 3)
        objs.append(o)
    return sc, objs, rng


def mutate(sc, objs, rng, frame):
    for o in rng.sample(objs, min(len(objs), rng.choice([1, 2, 4, 9]))):
        t = o.transform
        what = rng.random()
        if what < 0.5:
            t.x += rng.choice([-2, -1, -0.4, 0.3, 1, 3])
        elif what < 0.66:
            t.y += rng.choice([-2, -1, -0.4, 0.3, 1, 3])
        elif what < 0.72:
            t.rtext = rng.choice(TEXTS)
        elif what < 0.78:
            t.z = rng.randint(-2, 3)
        elif what < 0.84:
            t.show = not t.show
        elif what < 0.88:
            t.vx = rng.choice([0, 0.5, 1.5])
        elif what < 0.92:
            t.fg = rng.choice([None, (200, 10, 10), "green"])
        elif what < 0.95:
            t.rotation = rng.choice([0, 90, 33.3])
        else:
            t.renderspaces = not t.renderspaces
    roll = rng.random()
    if roll < 0.1:
        sc.camera.transform.x += rng.choice([-1, 1])
    elif roll < 0.13:
        sc.camera.transform.y += rng.choice([-1, 1])
    elif roll < 0.16:
        sc.bgcolor = rng.choice([(0, 0, 0), (16, 32, 48), (250, 250, 250)])
    elif roll < 0.19:
        sc.ambient = rng.choice([1, 0.5, 1])


@unittest.skipIf(compositor_mod._nat is None, "native extension not built")
class NativeMoveTests(unittest.TestCase):
    def pair(self, seed, frames, count):
        sides = [build(seed, native, count) for native in (True, False)]
        spy = None
        for frame in range(frames):
            outputs = []
            for sc, objs, rng in sides:
                mutate(sc, objs, rng, frame)
                outputs.append(sc.render(autobg=seed % 5 != 0))
                sc.tick(True)
            comp = sides[0][0].compositor
            if spy is None and comp._canvas is not None:
                spy = comp._canvas = Spy(comp._canvas)
            self.assertEqual(outputs[0], outputs[1], (seed, frame))
        self.assertEqual(sides[0][0].compositor.front, sides[1][0].compositor.front, seed)
        return spy

    def test_random_moving_scenes(self):
        tried = moved = 0
        for seed in range(50):
            spy = self.pair(seed, 60, random.Random(seed).choice([40, 70, 120]))
            if spy is not None:
                tried += spy.tried
                moved += spy.moved
        self.assertGreater(moved, 500)
        self.assertGreater(tried, moved)

    def test_plain_motion_takes_the_fast_path(self):
        sc, objs, rng = build(3, True, 60)
        sc.render()
        spy = sc.compositor._canvas = Spy(sc.compositor._canvas)
        for step in range(30):
            objs[step].transform.x += 1
            sc.render()
        self.assertEqual(spy.moved, 30)

    def test_lit_scene_uses_the_ordinary_path(self):
        sc, objs, rng = build(4, True, 60)
        sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 9})
        sc.ambient = 0.4
        sc.render()
        spy = sc.compositor._canvas = Spy(sc.compositor._canvas)
        for step in range(20):
            objs[step].transform.x += 1
            sc.render()
        self.assertEqual(spy.moved, 0)

    def test_tinted_object_uses_the_ordinary_path(self):
        sc, objs, rng = build(5, True, 60)
        for o in objs[:10]:
            o.transform.fg = (200, 10, 10)
        sc.render()
        spy = sc.compositor._canvas = Spy(sc.compositor._canvas)
        for step in range(10):
            objs[step].transform.x += 1
            sc.render()
        self.assertEqual(spy.moved, 0)

    def test_light_with_full_ambient_uses_the_ordinary_path(self):
        sc, objs, rng = build(6, True, 60)
        sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 9})
        sc.ambient = 1
        sc.render()
        spy = sc.compositor._canvas = Spy(sc.compositor._canvas)
        for step in range(20):
            objs[step].transform.x += 1
            sc.render()
        self.assertEqual(spy.moved, 0)

    def test_switching_modes_after_fast_moves_stays_identical(self):
        for seed in range(12):
            sides = [build(seed, native, 80) for native in (True, False)]
            for frame in range(70):
                outputs = []
                for sc, objs, rng in sides:
                    for o in rng.sample(objs, 5):
                        o.transform.x += rng.choice([-1, 1, 2])
                        o.transform.y += rng.choice([-1, 0, 1])
                    if frame == 25 and sc is sides[0][0]:
                        sc.compositor.native = False
                    if frame == 40 and sc is sides[0][0]:
                        sc.compositor.native = True
                    if frame == 30:
                        sc.obj().create("*", 3, 3, dynamic=False, solid=False, light={"radius": 8})
                        sc.ambient = 0.5
                    if frame == 55:
                        sc.ambient = 1
                    outputs.append(sc.render())
                self.assertEqual(outputs[0], outputs[1], (seed, frame))

    def test_light_removed_after_the_mirror_was_built(self):
        for seed in range(10):
            sides = [build(seed, native, 70) for native in (True, False)]
            lamps = [sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 9}) for sc, _, _ in sides]
            for sc, _, _ in sides:
                sc.ambient = 0.4
            for frame in range(60):
                outputs = []
                for (sc, objs, rng), lamp in zip(sides, lamps):
                    if frame == 20:
                        lamp.discard()
                        sc.ambient = 1
                    if frame == 40:
                        sc.ambient = 0.3
                    for o in rng.sample(objs, 4):
                        o.transform.x += rng.choice([-1, 1, 2])
                    outputs.append(sc.render())
                self.assertEqual(outputs[0], outputs[1], (seed, frame))


if __name__ == "__main__":
    unittest.main()

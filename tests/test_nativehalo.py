import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

compositor_mod = importlib.import_module("ttyengine.compositor")

TEXTS = ["x", "#", "##\n##", "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "██\n░▒", "ab c", "\x1b[38;2;9;8;7mq\x1b[0m", "\x1b[1mB\x1b[0m"]
COLORS = [None, "red", "yellow", (255, 128, 0), (0, 90, 255), (255, 255, 255), (10, 200, 30)]


def build(seed, native, solid=0.3):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    sc.camera.transform.x, sc.camera.transform.y = -50, 20
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    if rng.random() < 0.3:
        sc.view.x, sc.view.y = rng.choice([(4, 2), (10, 5)])
        sc.view.width, sc.view.height = 70, 28
    if rng.random() < 0.5:
        sc.bgcolor = rng.choice([(16, 32, 48), (255, 255, 255), (90, 0, 0)])
    span = rng.choice([(8, 5), (20, 9), (40, 16)])
    objs = []
    for _ in range(rng.choice([6, 25, 70])):
        x, y = rng.randint(-span[0], span[0]), rng.randint(-span[1], span[1])
        kwargs = {}
        roll = rng.random()
        if roll < 0.2:
            kwargs.update(alpha=rng.choice([0.3, 0.5, 0.8]))
            if rng.random() < 0.5:
                kwargs["bg"] = rng.choice([(40, 80, 160), (200, 30, 30)])
            if rng.random() < 0.5:
                kwargs["fg"] = rng.choice([(255, 0, 0), (0, 255, 0)])
            if rng.random() < 0.5:
                kwargs["bgalpha"] = rng.choice([0.3, 0.7])
        elif roll < 0.3:
            kwargs["bg"] = (60, 60, 60)
        objs.append(sc.obj().create(rng.choice(TEXTS), x, y, dynamic=False, solid=rng.random() < solid, **kwargs))
        if rng.random() < 0.2:
            objs[-1].transform.z = rng.randint(-2, 3)
    lamps = []
    for _ in range(rng.choice([1, 1, 2, 3])):
        setting = {"radius": rng.choice([4, 8, 14]), "glow": True}
        color = rng.choice(COLORS)
        if color is not None:
            setting["color"] = color
        o = sc.obj().create("*", rng.randint(-span[0], span[0]), rng.randint(-span[1], span[1]),
                            dynamic=False, solid=False, light=setting)
        o.light.glow = True
        lamps.append(o)
        if rng.random() < 0.7:
            o.light.mix = rng.choice([0.0, 0.2, 0.35, 0.8, 1.0])
    sc.ambient = rng.choice([0.2, 0.5, 1.0])
    return sc, objs, lamps, rng


def mutate(sc, objs, lamps, rng, frame):
    roll = rng.random()
    if roll < 0.5:
        o = rng.choice(lamps)
        o.transform.x += rng.randint(-2, 2)
        o.transform.y += rng.randint(-1, 1)
    elif roll < 0.58:
        sc.camera.transform.x += rng.choice([-1, 1])
    elif roll < 0.62:
        o = rng.choice(lamps)
        o.light.on = not o.light.on
    elif roll < 0.67:
        o = rng.choice(lamps)
        o.light.mix = rng.choice([0.0, 0.3, 0.9, 1.0])
    elif roll < 0.7:
        o = rng.choice(lamps)
        o.light.color = rng.choice(COLORS[1:])
    elif roll < 0.73:
        sc.bgcolor = rng.choice([(0, 0, 0), (16, 32, 48), (250, 250, 250)])
    if frame % 4 == 0:
        for o in rng.sample(objs, min(len(objs), 3)):
            o.transform.x += rng.randint(-2, 2)


@unittest.skipIf(compositor_mod._nat is None, "native extension not built")
class NativeHaloTests(unittest.TestCase):
    def pair(self, seed, frames, tilt=False):
        sides = [build(seed, native) for native in (True, False)]
        used = 0
        self.glowed = 0
        for frame in range(frames):
            outputs = []
            for sc, objs, lamps, rng in sides:
                if tilt and frame == frames // 3:
                    sc.camera.transform.yrotation = 12
                mutate(sc, objs, lamps, rng, frame)
                outputs.append(sc.render(autobg=seed % 5 != 0))
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], (seed, frame))
            used += sides[0][0].compositor._front_native
            self.glowed += bool(sides[0][0].compositor.glows)
        self.assertEqual(sides[0][0].compositor.front, sides[1][0].compositor.front, seed)
        return used

    def test_random_glowing_scenes(self):
        used = total = glowed = 0
        for seed in range(50):
            used += self.pair(seed, 40)
            glowed += self.glowed
            total += 40
        self.assertEqual(used, total)
        self.assertGreater(glowed, total * 0.8)

    def test_glow_with_tilted_camera(self):
        for seed in range(12):
            self.pair(seed, 30, tilt=True)

    def test_halo_with_mirror_store(self):
        sc, objs, lamps, rng = build(7, True, solid=0)
        for _ in range(60):
            objs.append(sc.obj().create("#", rng.randint(-30, 30), rng.randint(-12, 12), dynamic=False, solid=False))
        for frame in range(40):
            objs[frame % 5].transform.x += 1
            sc.render()
            sc.tick(True)
        self.assertTrue(sc.compositor._mirrors)
        self.assertTrue(sc.compositor._front_native)
        self.assertTrue(sc.compositor.glows)
        self.assertTrue(any(l.light.glowing() for l in lamps))

    def test_glass_cell_and_identical_plain_cell_share_one_halo(self):
        def scene(native, plain=None, lit=True):
            sc = scene_mod.Scene()
            sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
            sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity = -50, 20, (0, 0)
            sc.compositor.native = native
            sc.ambient = 1
            lamp = sc.obj().create("*", 0, 0, dynamic=False, solid=False,
                                   light={"radius": 12, "glow": True, "color": "yellow", "affect": lambda o: False})
            lamp.light.glow = True
            lamp.light.on = lit
            sc.obj().create("x", -2, 0, dynamic=False, solid=False, alpha=0.5, fg=(255, 0, 0)).transform.z = 1
            if plain is not None:
                sc.obj().create(plain, 2, 0, dynamic=False, solid=False)
            return sc

        probe = scene(False, lit=False)
        probe.render(autobg=True)
        row = probe.compositor.front[20]
        cell = next(c for c in row if c is not None and c[0] == "x")
        self.assertTrue(cell[1].startswith("\x1b[48;2;0;0;0m"))
        plain = cell[1][len("\x1b[48;2;0;0;0m"):] + "x" + "\x1b[0m"
        outputs = []
        for native in (True, False):
            sc = scene(native, plain)
            outputs.append([sc.render(autobg=True), sc.compositor.front])
        self.assertEqual(outputs[0], outputs[1])
        self.assertTrue(sc.compositor.glows)
        self.assertEqual([c[0] for c in outputs[0][1][20] if c is not None].count("x"), 2)

    def test_error_in_halo_leaves_frame_intact(self):
        found = []
        for native in (True, False):
            sc, objs, lamps, rng = build(3, native)
            first = sc.render()
            before = sc.compositor.front
            real = sc.compositor.tint

            def broken(*args):
                raise KeyError("tint")

            sc.compositor.tint = broken
            lamps[0].transform.x += 1
            lamps[0].light.color = "blue"
            with self.assertRaises(KeyError):
                sc.render()
            del sc.compositor.tint
            found.append((first, sc.render(full=True)))
        self.assertEqual(found[0], found[1])


if __name__ == "__main__":
    unittest.main()

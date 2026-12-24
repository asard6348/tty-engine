import gc
import importlib
import os
import random
import unittest
import weakref

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

compositor_mod = importlib.import_module("ttyengine.compositor")

SOLID = ["#", "##\n##", "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "██\n░▒", "▀▄", "ab c", "\x1b[38;2;9;8;7mq\x1b[0m"]
SHEER = ["#", "###\n# #\n###", " x ", "@@@@@@\n@@@@@@\n@@@@@@", "\x1b[31m##\x1b[0m #", "\x1b[44m   \x1b[0m#", "█▓▒░",
         "\x1b[32;45m@ @\x1b[0m"]
LEVELS = [0, 0.2, 0.5, 0.8, 1, None]
BACKS = [None, None, (40, 80, 160), (200, 30, 30), "green"]


def sheer(sc, rng, x, y):
    kwargs = {}
    for name, values in (("alpha", LEVELS), ("bgalpha", LEVELS), ("bg", BACKS), ("fg", BACKS)):
        value = rng.choice(values)
        if value is not None:
            kwargs[name] = value
    if "alpha" not in kwargs and "bgalpha" not in kwargs:
        kwargs["alpha"] = rng.choice([0.2, 0.5, 0.8])
    return sc.obj().create(rng.choice(SHEER), x, y, dynamic=False, solid=False, **kwargs)


def build(seed, native):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    sc.camera.transform.x, sc.camera.transform.y = -50, 20
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    if rng.random() < 0.5:
        sc.bgcolor = rng.choice([(16, 32, 48), (255, 255, 255), (90, 0, 0)])
    span = rng.choice([(8, 5), (20, 9), (45, 18)])
    objs = []
    for _ in range(rng.choice([8, 20, 60, 90])):
        x, y = rng.randint(-span[0], span[0]), rng.randint(-span[1], span[1])
        if rng.random() < 0.3:
            objs.append(sheer(sc, rng, x, y))
        else:
            objs.append(sc.obj().create(rng.choice(SOLID), x, y, dynamic=False, solid=False))
        if rng.random() < 0.3:
            objs[-1].transform.z = rng.randint(-2, 3)
    return sc, objs, rng


def mutate(sc, objs, rng, frame):
    if frame and frame % 3 == 0:
        for o in rng.sample(objs, min(len(objs), rng.choice([1, 2, 5]))):
            what = rng.random()
            t = o.transform
            if what < 0.45:
                t.x += rng.randint(-3, 3)
            elif what < 0.6:
                t.y += rng.randint(-2, 2)
            elif what < 0.72:
                t.alpha = rng.choice(LEVELS)
            elif what < 0.8:
                t.z = rng.randint(-2, 3)
            elif what < 0.88:
                t.fg = rng.choice(BACKS)
            else:
                t.show = not t.show
    roll = rng.random()
    if roll < 0.08:
        sc.camera.transform.x += rng.choice([-1, 1])
    elif roll < 0.11:
        sc.bgcolor = rng.choice([(0, 0, 0), (16, 32, 48), (250, 250, 250), (90, 0, 0)])
    elif roll < 0.14:
        sc.fgcolor = rng.choice([(255, 255, 255), (200, 10, 10), (10, 200, 90)])


@unittest.skipIf(compositor_mod._nat is None, "native extension not built")
class NativeGlassTests(unittest.TestCase):
    def pair(self, seed, frames):
        sides = [build(seed, native) for native in (True, False)]
        used = mirrored = 0
        for frame in range(frames):
            outputs = []
            for sc, objs, rng in sides:
                mutate(sc, objs, rng, frame)
                outputs.append(sc.render(autobg=seed % 7 != 0))
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], (seed, frame))
            comp = sides[0][0].compositor
            used += comp._front_native
            mirrored += bool(comp._mirrors)
        self.assertEqual(sides[0][0].compositor.front, sides[1][0].compositor.front, seed)
        return used, mirrored

    def test_random_translucent_scenes(self):
        used = mirrored = total = 0
        for seed in range(60):
            one, two = self.pair(seed, 45)
            used += one
            mirrored += two
            total += 45
        self.assertEqual(used, total)
        self.assertGreater(mirrored, 200)

    def both(self, script):
        found = []
        for native in (True, False):
            sc = scene_mod.Scene()
            sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
            sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity = -50, 20, (0, 0)
            sc.compositor.native = native
            found.append(script(sc))
            if native:
                self.assertTrue(sc.compositor._front_native)
        self.assertEqual(found[0], found[1])

    def test_same_glass_over_changing_backdrop(self):
        def script(sc):
            under = sc.obj().create("▓", 0, 0, dynamic=False, solid=False)
            plain = sc.obj().create("▓", 3, 0, dynamic=False, solid=False, bg=(60, 60, 60))
            for x in (0, 3):
                sc.obj().create("x", x, 0, dynamic=False, solid=False, alpha=0.5, bgalpha=0.5,
                                bg=(10, 200, 10)).transform.z = 1
            out = []
            for step in range(16):
                under.transform.fg = ["red", "green", (1, 2, 3), None][step % 4]
                sc.bgcolor = [(0, 0, 0), (200, 200, 200)][step // 8]
                sc.fgcolor = [(255, 255, 255), (9, 9, 90)][step // 4 % 2]
                out.append(sc.render(full=step % 4 == 3))
                sc.tick(True)
            sc.obj().create("x", 8, 0, dynamic=False, solid=False, alpha=0.3, bgalpha=0.3, bg=(10, 201, 13))
            for color in ((0, 0, 0), (200, 200, 200), (0, 0, 0)):
                sc.bgcolor = color
                out.append(sc.render(full=True, autobg=False, outer=(90, 90, 90)))
                sc.tick(True)
            return out, plain.transform.x

        self.both(script)

    def test_glass_clipped_at_every_edge(self):
        for view in ((100, 40, 0, 0), (60, 20, 7, -3)):
            def script(sc):
                sc.view.width, sc.view.height, sc.view.x = view[:3]
                sc.view.y = -view[3]
                sheet = "\n".join(["#@#@#@#@#@"] * 6)
                glass = [sc.obj().create(sheet, 0, 0, dynamic=False, solid=False, alpha=0.5, bg=(40, 80, 160))
                         for _ in range(4)]
                out = []
                for step in range(14):
                    for o, (dx, dy) in zip(glass, ((-1, 0), (1, 0), (0, 1), (0, -1))):
                        o.transform.x = -50 + view[0] // 2 + dx * (view[0] // 2 - 8 + step)
                        o.transform.y = 20 - view[1] // 2 + dy * (view[1] // 2 - 5 + step // 2)
                    out.append(sc.render())
                    sc.tick(True)
                return out

            self.both(script)

    def test_error_in_blend_leaves_frame_intact(self):
        def script(sc):
            sc.obj().create("##\n##", 0, 0, dynamic=False, solid=False)
            first = sc.render()
            before = sc.compositor.front
            sc.obj().create("@@", 0, 0, dynamic=False, solid=False, alpha=0.5, bg=(1, 90, 1))

            def broken(*args):
                raise KeyError("blend")

            sc.compositor.see = broken
            with self.assertRaises(KeyError):
                sc.render()
            self.assertEqual(sc.compositor.front, before)
            del sc.compositor.see
            return first, sc.render(full=True)

        self.both(script)

    def test_blend_cache_is_keyed_by_scene_colours(self):
        comp = compositor_mod.Compositor()
        sc = scene_mod.Scene()
        seen = []
        for bg, fg in (((0, 0, 0), (9, 9, 9)), ((1, 0, 0), (9, 9, 9)), ((1, 0, 0), (9, 9, 8)), ((0, 0, 0), (9, 9, 9))):
            sc.bgcolor, sc.fgcolor = bg, fg
            seen.append(comp._ground(sc))
        self.assertEqual(len(set(seen[:3])), 3)
        self.assertEqual(seen[3], seen[0])

    def test_compositor_is_collectable(self):
        comp = compositor_mod.Compositor()
        comp._ensure_canvas()
        ref = weakref.ref(comp)
        del comp
        gc.collect()
        self.assertIsNone(ref())


if __name__ == "__main__":
    unittest.main()

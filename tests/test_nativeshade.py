import importlib
import math
import os
import random
import unittest

from ttyengine import scene as scene_mod

light_mod = importlib.import_module("ttyengine.components.light")

GLYPHS = [
    "#", "##\n##", "@ @", " # ", "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "\x1b[44m  \x1b[0m#",
    "\x1b[41m @\x1b[0m", "\x1b[38;5;200mxy\x1b[0m", "\x1b[38;2;10;200;30mZZ\x1b[0m", "\x1b[1;4;33mq q\x1b[0m",
    "\x1b[31m \x1b[0m#", "\x1b[32;44m @\x1b[0m", "\x1b[35;46m  \x1b[0m#", "\x1b[38;2;1;2;3m\x1b[48;2;90;90;90m \x1b[0m#","███\n █ \n███",
]


def settings(rng):
    found = {"radius": rng.choice([2, 3.5, 7, 12, 24, 60]), "color": rng.choice(["red", "green", "white", (51, 102, 153)])}
    options = [
        ("falloff", 0.5, [0.5, 1, 2, 3.7]),
        ("alpha", 0.4, [0, 0.25, 1, 1.7, 3]),
        ("shadows", 0.3, [False]),
        ("shadowalpha", 0.4, [0, 0.3, 0.8, 1]),
        ("selfshadow", 0.3, [True]),
        ("cone", 0.35, [10, 45, 90, 200, 359]),
        ("direction", 0.5, [0, 33, 90, -170, 400]),
        ("offset", 0.3, [(-2.5, -1), (0, 2.25), (3, 0)]),
        ("mix", 0.3, [0, 0.35, 1]),
        ("length", 0.3, [1, 4, 11.5]),
        ("focus", 0.3, [0.2, 0.9, 1]),
        ("translucent", 0.4, [True]),
    ]
    for name, chance, values in options:
        if rng.random() < chance:
            found[name] = rng.choice(values)
    return found


def random_scene(seed):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity = -50, 20, (0, 0)
    sc.ambient = rng.choice([0, 0.15, 0.3, 0.7, 1])
    if rng.random() < 0.3:
        sc.fgcolor = rng.choice([(200, 10, 10), (128, 128, 128)])
    if rng.random() < 0.3:
        sc.bgcolor = rng.choice([(16, 32, 48), (255, 255, 255)])
    base = rng.choice([0, 0, 0, 1000, -100000])
    width, height = rng.choice([(6, 4), (20, 10), (45, 18)])
    objs = []
    for _ in range(rng.randint(5, 35)):
        o = sc.obj().create(
            rng.choice(GLYPHS), base + rng.randint(-width, width), rng.randint(-height, height),
            dynamic=False, solid=rng.random() < 0.6,
        )
        if rng.random() < 0.15:
            o.transform.x += rng.choice([0.5, 0.25, -0.3])
        if rng.random() < 0.1:
            o.transform.aspect = rng.choice([0.45, 1.0])
        if rng.random() < 0.06:
            o.transform.alpha = rng.choice([0.2, 0.5, 0.9])
        objs.append(o)
    for _ in range(rng.randint(1, 4)):
        o = sc.obj().create(
            "*", base + rng.randint(-width, width), rng.randint(-height, height),
            dynamic=False, solid=rng.random() < 0.3, light=settings(rng),
        )
        if rng.random() < 0.3:
            o.transform.rotation = rng.choice([15, 90, 217.5])
        if rng.random() < 0.2:
            o.transform.aspect = rng.choice([0.45, 1.0])
        objs.append(o)
    return rng, sc, objs


class Spy:
    def __init__(self, real, counts):
        self.real = real
        self.counts = counts

    def shade(self, *args):
        found = self.real.shade(*args)
        self.counts["fallback" if found is None else "unchanged" if found is False else "changed"] += 1
        return found


@unittest.skipIf(light_mod._nat is None, "native core not available")
class ShadeParityTests(unittest.TestCase):
    def setUp(self):
        self.counts = {"fallback": 0, "unchanged": 0, "changed": 0}
        real = light_mod._shader()
        light_mod._SHADER[0] = Spy(real, self.counts)
        self.addCleanup(light_mod._SHADER.__setitem__, 0, real)

    def both(self, sc, obj, label):
        text = obj.transform.vtext
        results = []
        for native in (True, False):
            sc.compositor.native = native
            results.append(light_mod.light.shade(sc, obj, text))
        self.assertEqual(results[0], results[1], label)

    def test_random_lit_scenes_match_python(self):
        for seed in range(500):
            rng, sc, objs = random_scene(seed)
            for step in range(2):
                sc.tick(True)
                for i, obj in enumerate(objs):
                    self.both(sc, obj, "seed %d step %d object %d" % (seed, step, i))
                for obj in rng.sample(objs, min(4, len(objs))):
                    obj.transform.x += rng.choice([-2, -1, 1, 2, 0.5])
        self.assertGreater(self.counts["changed"], 10000)
        self.assertGreater(self.counts["unchanged"], 1000)
        self.assertEqual(self.counts["fallback"], 0)


    def test_alpha_styles_match_python(self):
        rng = random.Random(11)
        marks = ["", "\x1b[1100m", "\x1b[1255m", "\x1b[1000m", "\x1b[1400m", "\x1b[1300m", "\x1b[1700m", "\x1b[1600m", "\x1b[1900m"]
        colors = ["", "\x1b[38;2;200;40;90m", "\x1b[48;2;20;120;220m", "\x1b[38;2;250;250;10m\x1b[48;2;5;5;5m"]
        seen = 0
        for seed in range(300):
            rng = random.Random(seed)
            sc = scene_mod.Scene()
            sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
            sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity, sc.ambient = -50, 20, (0, 0), rng.choice([0, 0.3, 0.8])
            if rng.random() < 0.4:
                sc.bgcolor = rng.choice([(16, 32, 48), (255, 255, 255)])
            targets = []
            for i in range(6):
                text = "".join(rng.choice(colors) + rng.choice(marks) + rng.choice(["#", " ", "@"]) + "\x1b[0m" for _ in range(rng.randint(2, 6)))
                targets.append(sc.obj().create(text, rng.randint(-8, 8), i, dynamic=False, solid=False))
            for _ in range(rng.randint(1, 3)):
                sc.obj().create("*", rng.randint(-10, 10), rng.randint(-3, 8), dynamic=False, solid=False, light=settings(rng))
            sc.tick(True)
            for i, obj in enumerate(targets):
                self.both(sc, obj, "seed %d object %d" % (seed, i))
        self.assertGreater(self.counts["changed"], 300)
        self.assertEqual(self.counts["fallback"], 0)

    def test_changing_text_is_not_served_from_a_stale_parse(self):
        rng, sc, objs = random_scene(3)
        lamp = sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 12})
        target = sc.obj().create("##\n##", -1, 1, dynamic=False, solid=False)
        sc.ambient = 0.3
        texts = ["##\n##", "\x1b[31m@@\x1b[0m#\n #", "\x1b[1100m\x1b[38;2;9;9;9m%%\x1b[0m", "x", "\x1b[44m  \x1b[0m\nab\ncd", "##\n##"]
        for step in range(30):
            target.transform.text = texts[step % len(texts)] if step % 7 else texts[(step * 3) % len(texts)]
            lamp.transform.x += 1
            sc.tick(True)
            self.both(sc, target, "step %d" % step)
        self.assertGreater(self.counts["changed"], 10)

    def test_changed_light_settings_are_picked_up(self):
        rng, sc, objs = random_scene(7)
        lamp = sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 15})
        targets = [sc.obj().create("##", x, 1, dynamic=False, solid=False) for x in (-6, -2, 3, 9)]
        sc.ambient = 0.2
        changes = [
            ("radius", 6), ("color", "red"), ("alpha", 0.4), ("falloff", 2), ("mix", 0.9), ("cone", 80),
            ("direction", 90), ("length", 5), ("focus", 0.7), ("offset", (3, 1)), ("shadows", False),
            ("shadowalpha", 0.2), ("radius", 20),
        ]
        for name, value in changes:
            setattr(lamp.light, name, value)
            sc.tick(True)
            for i, obj in enumerate(targets):
                self.both(sc, obj, "%s object %d" % (name, i))
        for step in range(6):
            lamp.transform.x += 2
            lamp.transform.rotation += 25
            lamp.transform.vx = step % 3
            sc.tick(True)
            for i, obj in enumerate(targets):
                self.both(sc, obj, "move %d object %d" % (step, i))
        self.assertGreater(self.counts["changed"], 30)

    def test_overlapping_translucent_casters(self):
        for seed in range(60):
            rng = random.Random(seed)
            sc = scene_mod.Scene()
            sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
            sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity, sc.ambient = -50, 20, (0, 0), 0.1
            for _ in range(14):
                o = sc.obj().create(rng.choice(["####", "##", "##\n##"]), rng.randint(-4, 4), rng.randint(-3, 3), dynamic=False, solid=True)
                o.transform.alpha = rng.choice([0.2, 0.4, 0.6])
            targets = [
                sc.obj().create("####", rng.randint(-20, 20), rng.randint(-8, 8), dynamic=False, solid=False)
                for _ in range(8)
            ]
            sc.obj().create("*", rng.choice([-14, 14]), rng.randint(-6, 6), dynamic=False, solid=False, light={"radius": 30, "translucent": True})
            sc.tick(True)
            for i, obj in enumerate(targets):
                self.both(sc, obj, "seed %d object %d" % (seed, i))
        self.assertGreater(self.counts["changed"], 300)

    def test_distances_are_exactly_python_hypot(self):
        shader = light_mod._shader().real
        rng = random.Random(3)
        for _ in range(100000):
            dx = rng.uniform(-60, 60) * rng.choice([0.45, 0.5, 1.0])
            dy = rng.uniform(-30, 30)
            self.assertEqual(shader.distance(dx, dy), math.hypot(dx, dy))
            self.assertEqual(shader.distance(dx, dy), math.hypot(dx, dy))

    def test_unusable_colors_behave_like_python(self):
        sc = scene_mod.Scene()
        sc.ambient = 0.2
        sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 10})
        painted = sc.obj().create("\x1b[38;2;200;30;30m##\x1b[0m", 3, 0, dynamic=False, solid=False)
        plain = sc.obj().create("##", -3, 0, dynamic=False, solid=False)
        sc.fgcolor = "red"
        sc.tick(True)
        self.both(sc, painted, "explicit colour")
        for native in (True, False):
            sc.compositor.native = native
            with self.assertRaises(TypeError):
                light_mod.light.shade(sc, plain, plain.transform.vtext)


if __name__ == "__main__":
    unittest.main()

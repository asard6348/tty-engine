import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

compositor_mod = importlib.import_module("ttyengine.compositor")

TEXTS = [
    "#", "##", "##\n##", "@@@", "o", "###\n# #\n###",
    "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "\x1b[1;33mxyz\x1b[0m", "\u2588\u2588", "\u00e9a",
]


def build(native):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    sc.camera.transform.x, sc.camera.transform.y = -50, 20
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    return sc


def populate(sc, rng, count):
    return [
        sc.obj().create(rng.choice(TEXTS), rng.randint(-45, 45), rng.randint(-18, 18), dynamic=False, solid=False)
        for _ in range(count)
    ]


@unittest.skipIf(compositor_mod._nat is None, "native extension not built")
class CanvasParityTests(unittest.TestCase):
    def run_pair(self, seed, frames, glass_every=0, region_every=0, flip_every=0):
        rng_a, rng_b = random.Random(seed), random.Random(seed)
        pair = []
        for native, rng in ((True, rng_a), (False, rng_b)):
            sc = build(native)
            objs = populate(sc, rng, 70)
            ghost = sc.obj().create("@@@", 0, 0, dynamic=False, solid=False)
            pair.append((sc, objs, ghost, rng))
        used = 0
        for frame in range(frames):
            outputs = []
            if flip_every:
                pair[0][0].compositor.native = (frame // flip_every) % 2 == 0
            for sc, objs, ghost, rng in pair:
                sc.camera.transform.x += rng.choice([-2, -1, 0, 1, 2])
                for o in rng.sample(objs, 6):
                    o.transform.x += rng.choice([-3, -1, 1, 3])
                    o.transform.y += rng.choice([-1, 0, 1])
                if frame % 5 == 0:
                    rng.choice(objs).transform.text = rng.choice(TEXTS)
                if frame % 11 == 3:
                    objs.append(sc.obj().create(rng.choice(TEXTS), rng.randint(-40, 40), rng.randint(-15, 15), dynamic=False, solid=False))
                if frame % 13 == 7 and len(objs) > 10:
                    objs.pop(rng.randrange(len(objs))).discard()
                if glass_every:
                    ghost.transform.alpha = 0.5 if (frame // glass_every) % 2 else None
                region = None
                if region_every and frame % region_every == region_every - 1:
                    region = (rng.randint(0, 3), rng.randint(0, 3), rng.randint(60, 100), rng.randint(25, 40))
                outputs.append(sc.render(region=region, full=(frame % 17 == 16)))
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], "seed %d diverged at frame %d" % (seed, frame))
            if frame % 9 == 0:
                self.assertEqual(pair[0][0].compositor.front, pair[1][0].compositor.front, "front differs at frame %d" % frame)
            used += 1 if outputs[0] else 0
        return used

    def test_output_strings_match_pure_python(self):
        for seed in range(8):
            self.assertGreater(self.run_pair(seed, 40), 20)

    def test_switching_between_native_and_python_frames(self):
        for seed in range(6):
            self.run_pair(100 + seed, 40, glass_every=3)

    def test_region_changes_and_forced_redraws(self):
        for seed in range(5):
            self.run_pair(200 + seed, 40, region_every=6)

    def test_turning_native_off_and_on_mid_run(self):
        for seed in range(5):
            self.run_pair(400 + seed, 48, flip_every=4)

    def test_grid_cache_eviction_keeps_output_exact(self):
        saved = compositor_mod.Compositor.GRID_LIMIT
        compositor_mod.Compositor.GRID_LIMIT = 16
        try:
            self.run_pair(300, 40)
        finally:
            compositor_mod.Compositor.GRID_LIMIT = saved

    def test_store_is_engaged_and_matches_for_every_property(self):
        props = [
            ("text", lambda r: r.choice(TEXTS)),
            ("z", lambda r: r.randint(-3, 3)),
            ("show", lambda r: r.random() < 0.7),
            ("rotation", lambda r: r.choice([0, 15, 45, 90])),
            ("renderspaces", lambda r: r.random() < 0.5),
            ("fg", lambda r: r.choice(["red", "green", None])),
            ("bg", lambda r: r.choice(["blue", None])),
            ("aspect", lambda r: r.choice([0.5, 1.0])),
            ("x", lambda r: r.randint(-45, 45)),
            ("y", lambda r: r.randint(-18, 18)),
        ]
        engaged = 0
        for seed in range(6):
            rng_a, rng_b = random.Random(500 + seed), random.Random(500 + seed)
            pair = []
            for native, rng in ((True, rng_a), (False, rng_b)):
                sc = build(native)
                objs = populate(sc, rng, 80)
                pair.append((sc, objs, rng))
            for frame in range(45):
                outputs = []
                for sc, objs, rng in pair:
                    sc.camera.transform.x += rng.choice([-1, 0, 1])
                    sc.camera.transform.y += rng.choice([0, 0, 1])
                    for o in rng.sample(objs, 4):
                        name, make = rng.choice(props)
                        setattr(o.transform, name, make(rng))
                    if frame % 10 == 4 and len(objs) > 40:
                        objs.pop(rng.randrange(len(objs))).discard()
                    outputs.append(sc.render())
                    sc.tick(True)
                self.assertEqual(outputs[0], outputs[1], "seed %d frame %d" % (seed, frame))
                if pair[0][0].compositor._mirrors:
                    engaged += 1
        self.assertGreater(engaged, 40)

    def test_store_survives_lights_and_ambient_changes(self):
        for seed in range(4):
            rng_a, rng_b = random.Random(600 + seed), random.Random(600 + seed)
            pair = []
            for native, rng in ((True, rng_a), (False, rng_b)):
                sc = build(native)
                objs = populate(sc, rng, 70)
                lamp = sc.obj().create("*", 5, 5, dynamic=False, solid=False, light={"radius": 12})
                pair.append((sc, objs, lamp, rng))
            for frame in range(40):
                outputs = []
                for sc, objs, lamp, rng in pair:
                    sc.camera.transform.x += rng.choice([-1, 1])
                    if frame % 9 == 3:
                        lamp.light.on = not lamp.light.on
                    if frame % 13 == 6:
                        sc.ambient = rng.choice([1, 0.6])
                    for o in rng.sample(objs, 3):
                        o.transform.x += rng.choice([-2, 2])
                    outputs.append(sc.render())
                    sc.tick(True)
                self.assertEqual(outputs[0], outputs[1], "seed %d frame %d" % (seed, frame))

    def pair_with_store(self, seed, count=60):
        pair = []
        for native in (True, False):
            rng = random.Random(seed)
            sc = build(native)
            objs = populate(sc, rng, count)
            pair.append((sc, objs, rng))
        for _ in range(6):
            for sc, objs, rng in pair:
                sc.camera.transform.x += 1
                objs[0].transform.x += 1
                sc.render()
                sc.tick(True)
        return pair

    def compare_frames(self, pair, frames, mutate=None):
        for frame in range(frames):
            outputs = []
            for sc, objs, rng in pair:
                sc.camera.transform.x += 1
                if mutate is not None:
                    mutate(sc, objs, frame)
                outputs.append(sc.render())
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], "frame %d" % frame)

    def test_object_turning_transparent_while_the_store_is_active(self):
        pair = self.pair_with_store(700)
        self.assertTrue(pair[0][0].compositor._mirrors)

        def mutate(sc, objs, frame):
            objs[3].transform.alpha = 0.5 if frame in (1, 2, 3) else None

        self.compare_frames(pair, 8, mutate)

    def test_switched_off_light_does_not_change_output(self):
        pair = []
        for native in (True, False):
            rng = random.Random(710)
            sc = build(native)
            objs = populate(sc, rng, 60)
            lamp = sc.obj().create("*", 3, 3, dynamic=False, solid=False, light={"radius": 12})
            lamp.light.on = False
            pair.append((sc, objs, lamp))
        for frame in range(24):
            outputs = []
            for sc, objs, lamp in pair:
                sc.camera.transform.x += 1
                objs[2].transform.x += 1
                if frame in (8, 9):
                    lamp.light.on = True
                if frame == 10:
                    lamp.light.on = False
                outputs.append(sc.render())
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], "frame %d" % frame)

    def test_store_gives_way_when_most_objects_change(self):
        pair = self.pair_with_store(720)

        def mutate(sc, objs, frame):
            if frame % 3 == 0:
                for o in objs:
                    o.transform.x += 1

        self.compare_frames(pair, 12, mutate)

    def test_store_handles_objects_added_and_removed(self):
        pair = self.pair_with_store(730)

        def mutate(sc, objs, frame):
            if frame % 3 == 1:
                objs.append(sc.obj().create("##", frame, 0, dynamic=False, solid=False))
            if frame % 4 == 2 and len(objs) > 40:
                objs.pop(5).discard()

        self.compare_frames(pair, 14, mutate)

    def test_native_frames_are_really_used(self):
        sc = build(True)
        populate(sc, random.Random(1), 30)
        sc.tick(True)
        sc.render()
        comp = sc.compositor
        self.assertIsNotNone(comp._canvas)
        self.assertTrue(comp._front_native)
        comp.native = False
        sc.camera.transform.x += 1
        sc.tick(True)
        sc.render()
        self.assertFalse(comp._front_native)

    def lit_pair(self, seed, frames, count=110, affect=False):
        pair = []
        for native in (True, False):
            rng = random.Random(seed)
            sc = build(native)
            sc.ambient = 0.3
            objs = [
                sc.obj().create(rng.choice(TEXTS), rng.randint(-45, 45), rng.randint(-18, 18), dynamic=False, solid=rng.random() < 0.2)
                for _ in range(count)
            ]
            lamps = [
                sc.obj().create("*", x, 0, dynamic=False, solid=False, light={"radius": 7, "color": color})
                for x, color in ((-25, "red"), (20, "green"))
            ]
            if affect:
                flag = {"on": True}
                lamps[0].light.affect = lambda o, flag=flag: flag["on"]
                lamps[1].light.affect = objs[0]
            else:
                flag = None
            pair.append((sc, objs, lamps, rng, flag))
        engaged = moved = 0
        for frame in range(frames):
            outputs = []
            for sc, objs, lamps, rng, flag in pair:
                kind = rng.randrange(12)
                lamp = rng.choice(lamps)
                if kind < 4:
                    lamp.transform.x += rng.choice([-7, -2, -1, 1, 2, 7])
                    lamp.transform.y += rng.choice([-2, 0, 0, 2])
                elif kind == 4:
                    lamp.light.radius = rng.choice([3, 7, 12])
                elif kind == 5:
                    lamp.light.on = not lamp.light.on
                elif kind == 6:
                    for o in rng.sample([o for o in objs if o.physics is not None and o.physics.solid], 4):
                        o.transform.x += rng.choice([-2, 2])
                elif kind == 7:
                    for o in rng.sample(objs, 3):
                        o.transform.show = not o.transform.show
                elif kind == 8:
                    for o in rng.sample(objs, 3):
                        o.transform.text = rng.choice(TEXTS)
                elif kind == 9 and frame % 3 == 0:
                    lamp.transform.vx = rng.choice([-9, 0, 9])
                elif kind == 10 and frame % 4 == 0:
                    if len(lamps) > 2:
                        lamps.pop().discard()
                    else:
                        lamps.append(sc.obj().create("*", rng.randint(-30, 30), 5, dynamic=False, solid=False, light={"radius": 8}))
                if flag is not None and frame % 25 == 20:
                    flag["on"] = not flag["on"]
                if rng.random() < 0.7:
                    sc.camera.transform.x += rng.choice([-1, 1])
                outputs.append(sc.render())
                sc.tick(True)
            self.assertEqual(outputs[0], outputs[1], "seed %d frame %d" % (seed, frame))
            if pair[0][0].compositor._mirrors:
                engaged += 1
                moved += kind < 4
        return engaged, moved

    def test_store_stays_active_and_exact_while_lights_change(self):
        engaged = moved = 0
        for seed in range(10):
            a, b = self.lit_pair(800 + seed, 120)
            engaged += a
            moved += b
        self.assertGreater(engaged, 700)
        self.assertGreater(moved, 200)

    def test_changing_affect_rules_stay_exact(self):
        for seed in range(4):
            self.lit_pair(900 + seed, 90, affect=True)

    def test_lights_restored_to_an_unlit_store(self):
        pair = []
        for native in (True, False):
            rng = random.Random(950)
            sc = build(native)
            objs = populate(sc, rng, 60)
            sc.obj().create("*", 0, 0, dynamic=False, solid=False, light={"radius": 10, "color": "red"})
            sc.saved, sc.lights = sc.lights, []
            pair.append((sc, objs, rng))

        def move(sc, objs, frame):
            objs[0].transform.x += 1

        self.compare_frames(pair, 12, move)
        self.assertTrue(pair[0][0].compositor._mirrors)
        for sc, objs, rng in pair:
            sc.lights = sc.saved
        self.compare_frames(pair, 12, move)


if __name__ == "__main__":
    unittest.main()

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
    sc.termx, sc.termy, sc.dimx, sc.dimy = 100, 40, 100, 40
    sc.camx, sc.camy = -50, 20
    sc.gravity = (0, 0)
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
                sc.camx += rng.choice([-2, -1, 0, 1, 2])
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

    def test_native_frames_are_really_used(self):
        sc = build(True)
        populate(sc, random.Random(1), 30)
        sc.tick(True)
        sc.render()
        comp = sc.compositor
        self.assertIsNotNone(comp._canvas)
        self.assertTrue(comp._front_native)
        comp.native = False
        sc.camx += 1
        sc.tick(True)
        sc.render()
        self.assertFalse(comp._front_native)


if __name__ == "__main__":
    unittest.main()

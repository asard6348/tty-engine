import os
import random
import unittest

os.environ.setdefault("COLUMNS", "80")
os.environ.setdefault("LINES", "24")

from ttyengine import scene as scene_mod
from ttyengine.compositor import Compositor

TEXTS = ["#", "@@@", "###\n# #\n###", "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "x" * 30]


def frames(native, seed):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 80, 24, 80, 24
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    rng = random.Random(seed)

    def spawn():
        o = sc.obj().create(rng.choice(TEXTS), rng.randint(-90, 120), rng.randint(-35, 15), dynamic=False, solid=False)
        o.transform.z = rng.randint(-3, 3)
        return o

    objs = [spawn() for _ in range(300)]
    out = []
    for frame in range(160):
        if frame % 7 == 3:
            sc.camera.transform.x += rng.randint(-12, 12)
            sc.camera.transform.y += rng.randint(-4, 4)
        for _ in range(rng.randint(0, 3)):
            objs.pop(rng.randrange(len(objs))).discard()
        for _ in range(rng.randint(0, 3)):
            objs.append(spawn())
        for o in rng.sample(objs, 10):
            o.transform.x += rng.randint(-9, 9)
            o.transform.y += rng.randint(-3, 3)
        sc.tick()
        out.append(str(sc.render()))
    return out


class StoreRemapTests(unittest.TestCase):
    def test_store_matches_python_frames_while_objects_come_and_go(self):
        calls = []
        original = Compositor._remap_store

        def counted(self, *args):
            calls.append(original(self, *args))
            return calls[-1]

        Compositor._remap_store = counted
        try:
            for seed in (1, 2, 3):
                for frame, (a, b) in enumerate(zip(frames(True, seed), frames(False, seed))):
                    self.assertEqual(a, b, "seed %d frame %d" % (seed, frame))
        finally:
            Compositor._remap_store = original
        if calls:
            self.assertTrue(all(calls))


if __name__ == "__main__":
    unittest.main()

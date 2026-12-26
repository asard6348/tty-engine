import os
import random
import unittest

os.environ.setdefault("COLUMNS", "80")
os.environ.setdefault("LINES", "24")

from ttyengine import scene as scene_mod
from ttyengine.compositor import Compositor

TEXTS = ["#", "@@@", "###\n# #\n###", "\x1b[31m##\x1b[0m", "\x1b[32;44m@@\x1b[0m#", "x" * 30]


def build(native):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 80, 24, 80, 24
    sc.physics.gravity = (0, 0)
    sc.compositor.native = native
    sc.ambient = 0.5
    rng = random.Random(7)
    objs = [sc.obj().create(rng.choice(TEXTS), rng.randint(-300, 300), rng.randint(-80, 80), dynamic=False, solid=False)
            for _ in range(400)]
    lamp = sc.obj().create("*", 10, -5, dynamic=False, solid=False,
                           light={"radius": 30, "shadows": False, "color": "red", "affect": lambda o: True})
    return sc, objs, lamp


def frames(native, cull):
    sc, objs, lamp = build(native)
    if not cull:
        sc.compositor._outside = lambda *args: None
    rng = random.Random(11)
    out = []
    for frame in range(90):
        if frame % 3:
            sc.camera.transform.x += rng.randint(-25, 25)
            sc.camera.transform.y += rng.randint(-8, 8)
        for o in rng.sample(objs, 15):
            o.transform.x += rng.randint(-40, 40)
            o.transform.y += rng.randint(-10, 10)
        if frame == 30:
            lamp.light.affect = None
        if frame == 60:
            lamp.light.affect = lambda o: True
        if frame == 45:
            sc.view.width = sc.canvas.width = 60
        if frame == 75:
            sc.view.width = sc.canvas.width = 80
        sc.tick()
        out.append(str(sc.render()))
    return out


class CullingTests(unittest.TestCase):
    def check(self, native):
        for frame, (a, b) in enumerate(zip(frames(native, True), frames(native, False))):
            self.assertEqual(a, b, "frame %d" % frame)

    def test_python_frames_match_without_culling(self):
        self.check(False)

    def test_native_frames_match_without_culling(self):
        self.check(True)


if __name__ == "__main__":
    unittest.main()

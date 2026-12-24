import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "140")
os.environ.setdefault("LINES", "45")

from ttyengine import scene as scene_mod

physics_mod = importlib.import_module("ttyengine.components.physics")

SHAPES = ["O", "#", "##\n##", "###\n# #\n###", "@@@@@@", "  #\n ###\n#####"]
TEXTS = ["O", "#", "##\n##", "###\n# #\n###", "@@@@@@"]


def build(seed, native):
    saved = physics_mod._nat_mod
    if not native:
        physics_mod._nat_mod = None
    try:
        rng = random.Random(seed)
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 140, 45, 140, 45
        sc.camera.transform.x, sc.camera.transform.y = -70, 22
        sc.physics.gravity = (0, rng.choice([-1, -0.5, -2]))
        sc.obj().create("#" * 130, -65, -20, dynamic=False, solid=True)
        sc.obj().create("#\n" * 40, -66, -20, dynamic=False, solid=True)
        sc.obj().create("#\n" * 40, 65, -20, dynamic=False, solid=True)
        made = []
        for _ in range(rng.randint(10, 45)):
            kw = {}
            if rng.random() < 0.4:
                kw["bounciness"] = rng.choice([0.2, 0.5, 0.9])
            if rng.random() < 0.3:
                kw["mass"] = rng.choice([1, 3, 0.5, 10])
            if rng.random() < 0.1:
                kw["hitbox"] = True
            made.append(sc.obj().create(rng.choice(SHAPES), rng.randint(-60, 55), rng.randint(-12, 25),
                                        dynamic=rng.random() < 0.92, **kw))
            if rng.random() < 0.4:
                made[-1].physics.xvel = rng.choice([-3, -1.5, 2, 4])
        return sc
    finally:
        physics_mod._nat_mod = saved


def snap(sc):
    out = []
    for o in sc.objs:
        p = getattr(o, "physics", None)
        if p is None:
            continue
        t = o.transform
        out.append((t.x, t.y, t.rotation, p._xvel, p._yvel, p._avel, p.touch, p.sides, p._depenskip, p._good,
                    getattr(o, "_hits", 0), getattr(o, "_seen", 0), getattr(o, "_pseen", 0)))
    return out


def edit(sc, rng):
    live = [o for o in sc.objs if getattr(o, "physics", None) is not None][:90]
    o = rng.choice(live)
    p = o.physics
    t = o.transform
    k = rng.randrange(34)
    if k == 0:
        p.xvel = rng.choice([-3, 0, 2, 5])
    elif k == 1:
        p.yvel = rng.choice([-4, 0, 3, 7])
    elif k == 2:
        p.avel = rng.choice([0, 1.5, -2])
    elif k == 3:
        t.x = t.x + rng.randint(-5, 5)
    elif k == 4:
        t.y = t.y + rng.randint(-4, 4)
    elif k == 5:
        t.text = rng.choice(TEXTS)
    elif k == 6:
        t.rotation = rng.choice([0, 15, 45, 90])
    elif k == 7:
        p.solid = not p.solid
    elif k == 8:
        p.phantom = not p.phantom
    elif k == 9:
        p.dynamic = not p.dynamic
    elif k == 10:
        p.hitbox = not p.hitbox
    elif k == 11:
        p.slope = not p.slope
    elif k == 12:
        p.bounciness = rng.choice([0, 0.3, 0.9])
    elif k == 13:
        p.friction = rng.choice([0, 0.4, 1])
    elif k == 14:
        p.mass = rng.choice([1, 2, 5, 0.5])
    elif k == 15:
        p.drag = rng.choice([None, 0.9, 0.99])
    elif k == 16:
        p.adrag = rng.choice([None, 0.9, 1])
    elif k == 17:
        p.precision = rng.choice([None, 0.25, 1])
    elif k == 18:
        p.bouncethreshold = rng.choice([None, 0.1, 3])
    elif k == 19:
        p.gravity = rng.choice([None, (0, -1), (0, -3), (1, -1)])
    elif k == 20:
        sc.physics.gravity = (0, rng.choice([-1, -2, 0, -0.5]))
    elif k == 21:
        sc.physics.bouncethreshold = rng.choice([0.1, 1, 3])
    elif k == 22:
        other = rng.choice(live)
        if other is not o:
            p.ghost(other)
    elif k == 23:
        other = rng.choice(live)
        if other is not o:
            p.unghost(other)
    elif k == 24:
        p.ontouch(lambda other, cells, o=o: setattr(o, "_hits", getattr(o, "_hits", 0) + 1))
    elif k == 25:
        t.onchange(lambda *a, o=o: setattr(o, "_seen", getattr(o, "_seen", 0) + 1))
    elif k == 26:
        o.discard()
    elif k == 27:
        other = rng.choice(live)
        if other is not o:
            p.ghost(other)
            other.physics.ghost(o)
    elif k == 28:
        tag = lambda other, cells, o=o: setattr(o, "_hits", getattr(o, "_hits", 0) + 1)
        o.__dict__.setdefault("_tags", []).append(tag)
        p.ontouch(tag)
    elif k == 29:
        for tag in o.__dict__.pop("_tags", []):
            p.offtouch(tag)
    elif k == 30:
        p.onchange(lambda *a, o=o: setattr(o, "_pseen", getattr(o, "_pseen", 0) + 1))
    elif k == 31:
        t.onchange(lambda *a, o=o: setattr(o, "_seen", getattr(o, "_seen", 0) + 1), once=True)
    elif k == 32:
        sc.axes = rng.choice([3, 4])
    else:
        sc.obj().create(rng.choice(SHAPES), rng.randint(-60, 55), rng.randint(-12, 25), dynamic=True)
    return k


@unittest.skipIf(physics_mod._nat_mod is None, "native extension not built")
class NativePhysicsSyncTests(unittest.TestCase):
    def test_edits_between_ticks_match_pure_python(self):
        for seed in range(40):
            a, b = build(seed, True), build(seed, False)
            ra, rb = random.Random(seed + 99), random.Random(seed + 99)
            for frame in range(45):
                if frame % 2 == 0:
                    count = ra.randint(1, 3)
                    rb.randint(1, 3)
                    for _ in range(count):
                        ka = edit(a, ra)
                        saved = physics_mod._nat_mod
                        physics_mod._nat_mod = None
                        try:
                            kb = edit(b, rb)
                        finally:
                            physics_mod._nat_mod = saved
                        self.assertEqual(ka, kb)
                a.tick(True)
                b.tick(True)
                self.assertEqual(snap(a), snap(b), (seed, frame))

    def test_unghost_between_ticks(self):
        for mutual in (False, True):
            runs = []
            for native in (True, False):
                saved = physics_mod._nat_mod
                if not native:
                    physics_mod._nat_mod = None
                try:
                    sc = scene_mod.Scene()
                    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 60, 30, 60, 30
                    sc.camera.transform.x, sc.camera.transform.y, sc.physics.gravity = -30, 15, (0, -1)
                    sc.obj().create("#" * 50, -25, -10, dynamic=False, solid=True)
                    top = sc.obj().create("###\n###", 0, 8, dynamic=True)
                    low = sc.obj().create("###\n###", 0, -6, dynamic=True)
                    top.physics.ghost(low)
                    if mutual:
                        low.physics.ghost(top)
                    trail = []
                    for frame in range(60):
                        if frame == 8:
                            top.physics.unghost(low)
                        sc.tick(True)
                        trail.append(snap(sc))
                finally:
                    physics_mod._nat_mod = saved
                runs.append(trail)
            self.assertEqual(runs[0], runs[1])
            self.assertNotEqual(runs[0][5], runs[0][59])

    def test_quiet_scene_does_not_resync_every_body(self):
        sc = build(1, True)
        for _ in range(5):
            sc.tick(True)
        calls = []
        sent = physics_mod.physics._nsync

        def spy(self, w):
            calls.append(self)
            return sent(self, w)

        physics_mod.physics._nsync = spy
        try:
            for _ in range(10):
                sc.tick(True)
        finally:
            physics_mod.physics._nsync = sent
        bodies = len([o for o in sc.objs if getattr(o, "physics", None) is not None])
        self.assertLess(len(calls), bodies * 10 * 0.5)


if __name__ == "__main__":
    unittest.main()

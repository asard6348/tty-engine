import os
import random
import unittest

os.environ.setdefault("COLUMNS", "160")
os.environ.setdefault("LINES", "50")

from ttyengine import scene as scene_mod


def make_scene(seed):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 160, 50, 160, 50
    objs = []
    for _ in range(rng.randint(5, 90)):
        kw = {"dynamic": False, "solid": rng.random() < 0.9}
        if rng.random() < 0.1:
            kw["phantom"] = True
        objs.append(sc.obj().create(rng.choice(["#", "##", "##\n##", "@@@"]), rng.randint(-70, 70), rng.randint(-22, 22), **kw))
    return sc, objs, rng


class CasterTests(unittest.TestCase):
    def test_fast_casters_match_the_scan(self):
        for seed in range(25):
            sc, objs, rng = make_scene(seed)
            if seed % 5 == 0:
                objs[0].transform.shadow = ["physics", "visual", "hitbox"][seed % 3]
            lights = [
                sc.obj().create("*", rng.randint(-60, 60), rng.randint(-20, 20), dynamic=False,
                                light={"radius": rng.choice([3, 8, 14, 24]), "shadows": True})
                for _ in range(3)
            ]
            for step in range(5):
                for o in rng.sample(objs, min(8, len(objs))):
                    o.transform.x = rng.randint(-70, 70)
                    o.transform.y = rng.randint(-22, 22)
                if step == 3:
                    sc.obj().create("#", 0, 0, dynamic=False, solid=True)
                for lo in lights:
                    lt = lo.light
                    lt._origin = lt.origin()
                    fast = [(id(o), id(t)) for o, t in lt._casters()]
                    scan = [(id(o), id(t)) for o, t in lt._casters_scan()]
                    self.assertEqual(fast, scan)


class LightKeyTests(unittest.TestCase):
    def test_cached_key_matches_the_direct_computation(self):
        for seed in range(15):
            sc, objs, rng = make_scene(seed)
            lights = []
            for _ in range(4):
                cfg = {"radius": rng.choice([4, 9, 14]), "shadows": rng.random() < 0.5}
                if rng.random() < 0.4:
                    cfg["affect"] = "solid"
                lights.append(sc.obj().create("*", rng.randint(-50, 50), rng.randint(-15, 15), dynamic=False, light=cfg))
            for step in range(12):
                action = rng.randint(0, 4)
                lt = rng.choice(lights).light
                if lt is None:
                    continue
                if action == 0:
                    lt.on = not lt.on
                elif action == 1:
                    lt.affect = rng.choice([None, "solid"])
                elif action == 2:
                    lights.append(sc.obj().create("*", rng.randint(-50, 50), 0, dynamic=False, light={"radius": 6}))
                elif action == 3 and len(lights) > 1:
                    victim = lights.pop(rng.randrange(len(lights)))
                    victim.discard()
                else:
                    lt.radius = rng.choice([4, 9, 14])
                for o in rng.sample(objs, min(10, len(objs))):
                    expected = tuple((id(l), l._version) for l in sc.lights if l.on and l._affects(o))
                    self.assertEqual(o.transform._lights_key(), expected)


class NearLightTests(unittest.TestCase):
    TEXTS = ["#", "##\n##", "@@@@@", "\u3042\u3044", "\x1b[31m##\x1b[0m", "  #  \n #### \n#######", "\uff21\uff22"]

    def test_cached_lit_text_always_equals_a_fresh_computation(self):
        from ttyengine.components.light import light as light_cls
        checked = 0
        for seed in range(14):
            rng = random.Random(900 + seed)
            sc = scene_mod.Scene()
            sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 120, 40, 120, 40
            sc.ambient = rng.choice([1, 0.6, 0.3])
            objs = [sc.obj().create(rng.choice(self.TEXTS), rng.randint(-50, 50), rng.randint(-18, 18), dynamic=False, solid=rng.random() < 0.8)
                    for _ in range(40)]
            lights = [sc.obj().create("*", rng.randint(-45, 45), rng.randint(-15, 15), dynamic=False,
                                      light={"radius": rng.choice([1, 3, 8, 20]), "shadows": rng.random() < 0.6})
                      for _ in range(rng.randint(1, 4))]
            for step in range(8):
                for l in lights:
                    if rng.random() < 0.6:
                        l.transform.x += rng.choice([-6, -1, 2, 14])
                        l.transform.y += rng.choice([-3, 0, 4])
                    if rng.random() < 0.08:
                        l.light.on = not l.light.on
                for o in rng.sample(objs, 6):
                    o.transform.x += rng.choice([-2, 3])
                sc.tick(True)
                for o in objs:
                    t = o.transform
                    got = t._shown()
                    text = t.vtext
                    expected = light_cls.shade(sc, o, text) if text and (sc.lights or sc.ambient < 1) else text
                    self.assertEqual(got, expected, "seed %d step %d" % (seed, step))
                    checked += 1
        self.assertGreater(checked, 3000)

    def test_far_light_changes_do_not_invalidate_a_cached_object(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 120, 40, 120, 40
        sc.ambient = 0.5
        o = sc.obj().create("##", -50, 10, dynamic=False, solid=True)
        lamp = sc.obj().create("*", 50, -10, dynamic=False, light={"radius": 5})
        sc.tick(True)
        t = o.transform
        first = t._shown()
        key = t._litkey
        lamp.transform.x += 3
        sc.tick(True)
        self.assertEqual(t._shown(), first)
        self.assertEqual(t._litkey, key)

    def test_projected_matches_the_original_expression(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 120, 40, 120, 40
        def original():
            return bool(sc.camera.lens.perspective or sc.camera.transform._turns or sc.camera.lens.far or sc.fog.distance or any([t._turns for t in sc._spun]))
        self.assertEqual(sc.projected(), original())
        o = sc.obj().create("##", 0, 0, dynamic=False, solid=False)
        self.assertEqual(sc.projected(), original())
        o.transform.xrotation = 30
        self.assertEqual(sc.projected(), original())
        o.transform.xrotation = 0
        self.assertEqual(sc.projected(), original())
        sc.fog.distance = 0.3
        self.assertEqual(sc.projected(), original())


if __name__ == "__main__":
    unittest.main()

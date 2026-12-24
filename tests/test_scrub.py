import importlib
import random
import unittest

from ttyengine import scene as scene_mod

inherit = importlib.import_module("ttyengine.components.inherit")


def build(seed):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    objs = [sc.obj().create("#", i, 0, dynamic=False, solid=False) for i in range(rng.randint(3, 9))]
    kept = []
    for i, o in enumerate(objs):
        for _ in range(rng.randint(0, 4)):
            other = rng.choice(objs)
            kind = rng.choice(["closure", "plain", "late"])
            if kind == "closure":
                target = other

                def make(t):
                    def f():
                        return t
                    return f
                fn = make(target)
            elif kind == "plain":
                def fn():
                    return 1
            else:
                def make_late():
                    later = None

                    def f():
                        return later

                    def bind(v):
                        nonlocal later
                        later = v
                    return f, bind
                fn, bind = make_late()
                if rng.random() < 0.5:
                    bind(other)
            o.transform.onchange(fn)
            kept.append((i, fn, other))
    return sc, objs, kept


@unittest.skipIf(inherit._nat is None, "native module not built")
class ScrubTests(unittest.TestCase):
    def run_discards(self, seed, native):
        saved = inherit._nat
        if not native:
            inherit._nat = None
        try:
            sc, objs, kept = build(seed)
            rng = random.Random(seed + 1000)
            result = []
            for victim in rng.sample(objs, rng.randint(1, len(objs) - 1)):
                victim.discard() if hasattr(victim, "discard") else sc.discard(victim)
                result.append([sorted(cb.__name__ + str(par) for cb, par in o.transform._onchangecb.items()) for o in objs if o in sc.objs])
            counts = [len(o.transform._onchangecb) for o in objs if o in sc.objs]
            return result, counts
        finally:
            inherit._nat = saved

    def test_native_scrub_matches_python(self):
        total = 0
        for seed in range(300):
            fast = self.run_discards(seed, True)
            slow = self.run_discards(seed, False)
            self.assertEqual(fast, slow, seed)
            total += sum(fast[1])
        self.assertGreater(total, 100)

    def test_a_discarded_object_drops_only_callbacks_closing_over_it(self):
        sc = scene_mod.Scene()
        a = sc.obj().create("#", 0, 0, dynamic=False, solid=False)
        b = sc.obj().create("#", 1, 0, dynamic=False, solid=False)
        c = sc.obj().create("#", 2, 0, dynamic=False, solid=False)

        def over(target):
            def f():
                return target
            return f

        keep = over(c)
        drop = over(b)
        free = lambda: None
        for fn in (keep, drop, free):
            a.transform.onchange(fn)
        b.discard() if hasattr(b, "discard") else sc.discard(b)
        held = a.transform._onchangecb
        self.assertIn(keep, held)
        self.assertIn(free, held)
        self.assertNotIn(drop, held)

    def test_bound_method_raises_like_python(self):
        for native in (True, False):
            saved = inherit._nat
            if not native:
                inherit._nat = None
            try:
                sc = scene_mod.Scene()
                a = sc.obj().create("#", 0, 0, dynamic=False, solid=False)
                b = sc.obj().create("#", 1, 0, dynamic=False, solid=False)
                a.transform._onchangecb[len] = 0
                inherit._watching(a.transform)
                with self.assertRaises(AttributeError):
                    b.discard() if hasattr(b, "discard") else sc.discard(b)
            finally:
                inherit._nat = saved

    def test_engine_callbacks_are_not_scanned_on_discard(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 40, 20, 40, 20
        bodies = [sc.obj().create("O", i * 3, 0, dynamic=True) for i in range(4)]
        for o in bodies:
            self.assertTrue(o.transform._onchangecb)
            self.assertTrue(all(getattr(cb, "_noref", False) for cb in o.transform._onchangecb))
            self.assertNotIn(o.transform, inherit._WATCH.get("transform", ()))
        user = lambda: None
        bodies[0].transform.onchange(user)
        self.assertIn(bodies[0].transform, inherit._WATCH["transform"])
        bodies[0].transform.offchange(user)
        self.assertNotIn(bodies[0].transform, inherit._WATCH["transform"])

    def test_once_callbacks_leave_the_watch_list_when_they_fire(self):
        sc = scene_mod.Scene()
        a = sc.obj().create("#", 0, 0, dynamic=False, solid=False)
        a.transform.onchange(lambda: None, once=True)
        self.assertIn(a.transform, inherit._WATCH["transform"])
        a.transform.x = 5
        self.assertNotIn(a.transform, inherit._WATCH["transform"])

    def test_late_bound_closures_are_still_found(self):
        sc = scene_mod.Scene()
        a = sc.obj().create("#", 0, 0, dynamic=False, solid=False)
        b = sc.obj().create("#", 1, 0, dynamic=False, solid=False)
        later = None

        def f():
            return later

        a.transform.onchange(f)
        later = b
        b.discard() if hasattr(b, "discard") else sc.discard(b)
        self.assertNotIn(f, a.transform._onchangecb)
        self.assertNotIn(a.transform, inherit._WATCH["transform"])


if __name__ == "__main__":
    unittest.main()

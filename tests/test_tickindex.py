import os
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "30")

from ttyengine import scene as scene_mod


def world(count=40):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 30, 100, 30
    sc.framerate = 10
    objs = [sc.obj().create("#", i, 0, dynamic=False, solid=False) for i in range(count)]
    return sc, objs


class TickIndexTests(unittest.TestCase):
    def test_fade_started_late_is_ticked(self):
        sc, objs = world()
        for _ in range(3):
            sc.tick(False)
        objs[30].transform.fade(alpha=0, time=5)
        for _ in range(4):
            sc.tick(False)
        self.assertAlmostEqual(objs[30].transform._fade["elapsed"], 0.4)

    def test_animation_started_late_is_ticked(self):
        sc, objs = world()
        sc.tick(False)
        objs[7].transform.animate(["a", "b", "c"], delay=0.2)
        seen = []
        for _ in range(8):
            sc.tick(False)
            seen.append(objs[7].transform.rtext)
        self.assertGreater(len(set(seen)), 1)

    def test_fade_started_during_the_tick_reaches_later_objects(self):
        sc, objs = world()
        later = objs[35]
        objs[5].transform.fade(alpha=0.5, time=0.1, callback=lambda *a: later.transform.fade(alpha=0, time=5))
        for _ in range(3):
            sc.tick(False)
        self.assertIsNotNone(later.transform._fade)
        self.assertAlmostEqual(later.transform._fade["elapsed"], 0.3)

    def test_split_pieces_fade(self):
        sc, objs = world(3)
        o = sc.obj().create("#   #\n#   #", 5, 5, dynamic=False, solid=False)
        pieces = []
        o.transform.fade(alpha=0, time=5)
        o.transform.split(callback=lambda parts, *a: pieces.extend(parts))
        sc.tick(False)
        for _ in range(3):
            sc.tick(False)
        fading = [p for p in sc.objs if p.transform._fade is not None and p is not o]
        self.assertTrue(fading)
        for p in fading:
            self.assertGreater(p.transform._fade["elapsed"], 0)

    def test_movers_follow_dynamic_toggles(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 30, 100, 30
        sc.physics.gravity = (0, -1)
        rows = [sc.obj().create("O", i, 10, dynamic=False) for i in range(5)]
        sc.tick(True)
        self.assertTrue(all(o.transform.y == 10 for o in rows))
        rows[3].physics.dynamic = True
        sc.tick(True)
        self.assertLess(rows[3].transform.y, 10)
        self.assertTrue(all(o.transform.y == 10 for i, o in enumerate(rows) if i != 3))
        rows[3].physics.dynamic = False
        y = rows[3].transform.y
        sc.tick(True)
        self.assertEqual(rows[3].transform.y, y)

    def test_movers_follow_new_and_removed_objects(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 30, 100, 30
        sc.physics.gravity = (0, -1)
        first = sc.obj().create("O", 0, 10, dynamic=True)
        sc.tick(True)
        added = sc.obj().create("O", 20, 10, dynamic=True)
        sc.tick(True)
        self.assertLess(added.transform.y, 10)
        added.discard()
        y = first.transform.y
        sc.tick(True)
        self.assertLess(first.transform.y, y)

    def test_dynamic_enabled_by_an_earlier_callback_moves_in_the_same_tick(self):
        sc = scene_mod.Scene()
        sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 30, 100, 30
        sc.physics.gravity = (0, -1)
        first = sc.obj().create("O", 0, 10, dynamic=True)
        second = sc.obj().create("O", 20, 10, dynamic=False)
        first.physics.ontouch(lambda *a: None)
        real = first.physics.physics

        def wake(*args, **kw):
            second.physics.dynamic = True
            first.physics.physics = real
            return real(*args, **kw)

        first.physics.physics = wake
        sc.tick(True)
        self.assertLess(second.transform.y, 10)


if __name__ == "__main__":
    unittest.main()

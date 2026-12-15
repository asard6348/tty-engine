import random
import unittest

from ttyengine import scene as scene_mod


def reference(t, local):
    rows = t._text.splitlines()
    cols = [i for row in rows for i, char in enumerate(row) if char != ' ']
    p = t._p
    px, py = (0, 0) if local else (p[0] + t.vx, p[1] + t.vy)
    if not cols:
        return px, py, 0, 0
    lo, hi = min(cols), max(cols) + 1
    return (px + (lo + hi) / 2, py - len(rows) / 2, (hi - lo) / 2, len(rows) / 2)


class ExtentCacheTests(unittest.TestCase):
    def test_matches_uncached_computation(self):
        rng = random.Random(7)
        sc = scene_mod.Scene()
        t = sc.obj().create("#", 0, 0, dynamic=False, solid=False).transform
        for _ in range(500):
            rows = ["".join(rng.choice("# .\t@") for _ in range(rng.randint(0, 7))) for _ in range(rng.randint(0, 5))]
            t.text = "\n".join(rows)
            t.x = rng.uniform(-9, 9)
            t.y = rng.uniform(-9, 9)
            for local in (False, True, False):
                self.assertEqual(t.extent(local), reference(t, local))

    def test_same_text_is_scanned_once(self):
        sc = scene_mod.Scene()
        t = sc.obj().create("##\n #", 0, 0, dynamic=False, solid=False).transform
        first = t.extent()
        cached = t.__dict__["_extcache"]
        t.x = 3
        self.assertEqual(t.extent()[0], first[0] + 3)
        self.assertIs(t.__dict__["_extcache"], cached)
        t.text = "#"
        self.assertEqual(t.extent(), reference(t, False))
        self.assertIsNot(t.__dict__["_extcache"], cached)

    def test_cache_does_not_touch_revision(self):
        sc = scene_mod.Scene()
        t = sc.obj().create("##", 0, 0, dynamic=False, solid=False).transform
        before = t._rev
        t.extent()
        self.assertEqual(t._rev, before)


if __name__ == "__main__":
    unittest.main()

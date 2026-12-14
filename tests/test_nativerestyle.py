import importlib
import random
import unittest

from ttyengine import scene as scene_mod

tr_mod = importlib.import_module("ttyengine.components.transform")

PIECES = ["a", "b", " ", "  ", "#", "é", "日", "\x1b[0m", "\x1b[m", "\x1b[31m", "\x1b[1;4m", "\x1b[38;2;10;20;30m",
          "\x1b[48;2;200;10;5m", "\x1b[1100m", "\x1b[1255m", "\x1b[2J", "\x1b]0;t\x07", "\x1b(B", "\x1b", "\x1b[3", "\n", "\n", "\r\n", "\x0b",
          " "]


def sample(rng):
    return "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 30)))


@unittest.skipIf(tr_mod._nat is None, "native module not built")
class RestyleParityTests(unittest.TestCase):
    def test_native_matches_python(self):
        rng = random.Random(3)
        used = 0
        for i in range(3000):
            sc = scene_mod.Scene()
            o = sc.obj().create("x", 0, 0, dynamic=False, solid=False)
            t = o.transform
            kind = rng.randrange(4)
            if kind == 0:
                t.fg = rng.choice([(255, 0, 0), (10, 200, 30)])
            elif kind == 1:
                t.bg = rng.choice([(0, 0, 255), (90, 90, 90)])
            elif kind == 2:
                t.alpha = rng.choice([0.3, 0.7])
            else:
                t.fg = (1, 2, 3)
                t.bg = (4, 5, 6)
                t.bgalpha = 0.5
            text = sample(rng)
            fast = t._restyle(text)
            saved = tr_mod._nat
            tr_mod._nat = None
            try:
                slow = t._restyle(text)
            finally:
                tr_mod._nat = saved
            self.assertEqual(fast, slow, repr(text))
            used += fast != text
        self.assertGreater(used, 500)


if __name__ == "__main__":
    unittest.main()

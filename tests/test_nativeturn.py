import unittest
from unittest import mock

from ttyengine import scene as scene_mod
from ttyengine.components.physics import physics


def run():
    sc = scene_mod.Scene()
    sc.physics.gravity = (0, -0.05)
    sc.obj().create("#" * 200, -100, -20, dynamic=False)
    bars = [sc.obj().create("#########", x, -4 + x % 5, dynamic=True) for x in (0, 7, 14, 40)]
    for i, bar in enumerate(bars):
        bar.physics.avel = (3 + i) * bar.physics.mass
    trace = []
    for _ in range(150):
        sc.tick()
        trace.append([(o.transform.x, o.transform.y, o.transform.rotation) for o in bars])
    return trace


class NativeTurnTests(unittest.TestCase):
    def test_native_turn_check_matches_python(self):
        native = run()
        with mock.patch.object(physics, "_nat_clear", lambda self: False):
            python = run()
        for tick, (a, b) in enumerate(zip(native, python)):
            self.assertEqual(a, b, "tick %d" % tick)


if __name__ == "__main__":
    unittest.main()

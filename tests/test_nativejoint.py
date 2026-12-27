import importlib
import unittest
from unittest import mock

from ttyengine import scene as scene_mod
from ttyengine.components.physics import physics

from tests.test_engine import PARTS

P = importlib.import_module("ttyengine.components.physics")


def python_rule(self, transform):
    return getattr(self.obj, "joint", None) is None and len(transform._onchangecb) == 1


def run(rule=None):
    patch = mock.patch.object(physics, "_nat_watched", rule or physics._nat_watched)
    with patch:
        sc = scene_mod.Scene()
        sc.physics.gravity = (0, -0.05)
        sc.obj().create("#" * 600, -200, -30, dynamic=False)
        bodies = [sc.obj().create(None, x, -8 - x % 3, humanoid=dict(parts=PARTS)) for x in (0, 4, 8, 30)]
        boxes = [sc.obj().create("##\n##", x, 4, dynamic=True) for x in (1, 7, 29)]
        trace = []
        for tick in range(240):
            if tick == 40:
                bodies[0].humanoid.ragdoll()
                bodies[1].humanoid.ragdoll()
            if tick == 90:
                boxes[0].physics.xvel = 1.5
                bodies[3].physics.xvel = -2.0
            if tick == 140:
                bodies[2].humanoid.ragdoll()
                bodies[3].humanoid.ragdoll()
            sc.tick()
            trace.append([(o.transform.x, o.transform.y, o.transform.rotation)
                          for o in sc.objs if getattr(o, "physics", None) is not None])
        jointed = [o for o in sc.objs if getattr(o, "joint", None) is not None and o.physics._nok]
    return trace, len(jointed)


@unittest.skipIf(P._nat_mod is None, "native extension not built")
class NativeJointTests(unittest.TestCase):
    def test_jointed_bodies_match_python_physics(self):
        native, handled = run()
        python, skipped = run(python_rule)
        self.assertGreater(handled, 0)
        self.assertEqual(skipped, 0)
        for tick, (a, b) in enumerate(zip(native, python)):
            self.assertEqual(a, b, "tick %d" % tick)


if __name__ == "__main__":
    unittest.main()

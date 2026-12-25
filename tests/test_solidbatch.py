import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod
from ttyengine.components.physics import physics


def build(seed):
    rng = random.Random(seed)
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    objs = [sc.obj().create("#", i * 2, 0, dynamic=rng.random() < 0.5, solid=rng.random() < 0.7) for i in range(rng.randint(4, 14))]
    return rng, sc, objs


def state(sc, objs):
    index = {id(o): i for i, o in enumerate(objs)}
    return ([index[id(o)] for o in sc.physics.solids], [bool(o.physics._solid) for o in objs],
            [o.physics in sc._nat_dirty if hasattr(sc, '_nat_dirty') else None for o in objs])


class SolidBatch(unittest.TestCase):
    def test_batch_equals_sequential_setters(self):
        for seed in range(300):
            rng, sa, oa = build(seed)
            _, sb, ob = build(seed)
            picks = [(rng.randrange(len(oa)), rng.random() < 0.5) for _ in range(rng.randint(1, 20))]
            before_a = sa.physics.solids
            before_b = sb.physics.solids
            for i, value in picks:
                oa[i].physics.solid = value
            physics._solid_batch([(ob[i].physics, value) for i, value in picks])
            self.assertEqual(state(sa, oa), state(sb, ob), seed)
            any_false = any(not value for _, value in picks)
            self.assertEqual(sa.physics.solids is before_a, sb.physics.solids is before_b, seed)
            self.assertEqual(sb.physics.solids is before_b, not any_false, seed)

    def test_empty_and_mixed_scene_batches(self):
        physics._solid_batch([])
        _, sa, oa = build(1)
        _, sb, ob = build(1)
        sc2 = scene_mod.Scene()
        other = sc2.obj().create("#", 0, 0, dynamic=True)
        oa[0].physics.solid = False
        other.physics.solid = False
        physics._solid_batch([(ob[0].physics, False), (other.physics, False)])
        self.assertEqual(state(sa, oa)[:2], state(sb, ob)[:2])


if __name__ == "__main__":
    unittest.main()

import importlib
import random
import unittest

from ttyengine import scene as scene_mod
from test_nativeraster import FIELDS, Spy, angle, shape

transform_mod = importlib.import_module("ttyengine.components.transform")

COLOURS = ["red", (1, 2, 3), "blue", (250, 250, 0), None]


def snapshot(t, before):
    state = {name: t.__dict__.get(name) for name in FIELDS}
    state.update(vx=t.vx, vy=t.vy, revs=t._rev - before, sources=dict(t._rotsrc), cells=dict(t._rotcells))
    return state


@unittest.skipIf(transform_mod._nat is None, "native core not available")
class EffectRotationTests(unittest.TestCase):
    def setUp(self):
        self.real = transform_mod._nat
        self.counts = {"native": 0, "fallback": 0}
        self.spy = Spy(self.real, self.counts)
        self.addCleanup(setattr, transform_mod, "_nat", self.real)
        self.addCleanup(transform_mod._SOURCES.clear)
        transform_mod._SOURCES.clear()

    def run_script(self, seed, native):
        transform_mod._nat = self.spy if native else None
        transform_mod._ROTATIONS.clear()
        transform_mod._rotation_cost[0] = 0
        rng = random.Random(seed)
        scene = scene_mod.Scene()
        t = scene.obj().create(shape(rng), 0, 0, dynamic=False, solid=False).transform
        out = []
        for _ in range(12):
            kind = rng.choice(["rot", "rot", "fg", "bg", "alpha", "bgalpha", "fade"])
            before = t._rev
            try:
                if kind == "rot":
                    t.rotation = angle(rng)
                elif kind == "fade":
                    t.fade(rng.choice([0, 0.3, 0.8, 1]), time=0)
                elif kind in ("alpha", "bgalpha"):
                    setattr(t, kind, rng.choice([None, 0.2, 0.5, 1]))
                else:
                    setattr(t, kind, rng.choice(COLOURS))
            except (ValueError, ZeroDivisionError, OverflowError) as error:
                out.append(type(error))
                continue
            out.append(snapshot(t, before))
        t.obj.discard()
        return out

    def test_effects_match_python(self):
        for seed in range(600):
            a = self.run_script(seed, True)
            b = self.run_script(seed, False)
            self.assertEqual(a, b, "seed %d" % seed)
        self.assertGreater(self.counts["native"], 400)

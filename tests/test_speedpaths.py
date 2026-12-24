import importlib
import os
import random
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod

transform_mod = importlib.import_module("ttyengine.components.transform")

FIELDS = ("text", "vtext", "rtext", "vx", "vy", "rotation")
PRIVATE = ("_text", "_ptext", "_pvx", "_pvy", "_rotorigin", "_rotsize", "_rotangle", "_vrtext", "_rotmaps_ok")


def make_scene():
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 100, 40, 100, 40
    return sc


def observe(t):
    seen = [getattr(t, name) for name in FIELDS]
    seen.extend(t.__dict__.get(name) for name in PRIVATE)
    return seen


class RotationMemoTests(unittest.TestCase):
    def test_memo_hit_matches_a_fresh_rotation(self):
        rng = random.Random(3)
        shapes = ["###\n# #\n###", "@@@@", "##\n##", "#", "o", "#####\n  #  \n  #  "]
        for shape in shapes:
            for angle in [rng.choice([3, 7, 11, 45, 90, 137, 200, 271, 333]) for _ in range(6)]:
                sc = make_scene()
                fresh = sc.obj().create(shape, 5, 5, dynamic=False, solid=False)
                fresh.transform.rotation = angle
                expected = observe(fresh.transform)
                before = len(transform_mod._ROTATIONS)
                again = sc.obj().create(shape, 5, 5, dynamic=False, solid=False)
                again.transform.rotation = angle
                self.assertGreaterEqual(len(transform_mod._ROTATIONS), before)
                self.assertEqual(observe(again.transform), expected)
                again.transform.rotation = 0
                again.transform.rotation = angle
                self.assertEqual(observe(again.transform), expected)

    def test_revision_advances_on_every_memo_hit(self):
        sc = make_scene()
        o = sc.obj().create("###\n# #\n###", 0, 0, dynamic=False, solid=False)
        t = o.transform
        for angle in (30, 60, 30, 60, 30):
            before = t._rev
            t.rotation = angle
            self.assertGreater(t._rev, before)


class AutoMassTests(unittest.TestCase):
    def test_automass_follows_text_changes(self):
        sc = make_scene()
        o = sc.obj().create("###", 0, 0, dynamic=False, solid=True)
        self.assertEqual(o.physics.mass, 3)
        o.transform.text = "## \n#"
        self.assertEqual(o.physics.mass, 3)
        o.transform.text = "#"
        self.assertEqual(o.physics.mass, 1)

    def test_explicit_mass_is_not_overwritten(self):
        sc = make_scene()
        o = sc.obj().create("###", 0, 0, dynamic=False, solid=True, mass=7)
        o.transform.text = "#"
        self.assertEqual(o.physics.mass, 7)

    def test_position_writes_still_invalidate_physics_caches(self):
        sc = make_scene()
        o = sc.obj().create("##", 0, 0, dynamic=False, solid=True)
        first = o.physics.bounds()
        o.transform.x = 10
        moved = o.physics.bounds()
        self.assertEqual(moved[0] - first[0], 10)


class RotationQuantumTests(unittest.TestCase):
    def spin(self, quantum, frames):
        sc = make_scene()
        sc.physics.gravity = (0, 0)
        sc.physics.rotationstep = quantum
        o = sc.obj().create("###", 0, 0, dynamic=True, solid=False)
        o.physics.avel = 30
        seen = []
        for _ in range(frames):
            sc.tick(True)
            seen.append(o.transform.rotation)
        return o, seen

    def test_default_rotates_exactly(self):
        o, seen = self.spin(0, 20)
        self.assertAlmostEqual(seen[-1], 200.0, places=6)
        self.assertEqual(o.scene.physics.rotationstep, 0.0)

    def test_quantum_tracks_the_exact_rotation_without_drift(self):
        for quantum in (1, 4, 7.5, 25):
            o, seen = self.spin(quantum, 40)
            for frame, angle in enumerate(seen, start=1):
                self.assertLess(abs(angle - 10.0 * frame), quantum + 1e-9)
            self.assertAlmostEqual(o.physics._racc, 10.0 * 40 - seen[-1], places=6)

    def test_quantum_commits_fewer_rotations(self):
        _, exact = self.spin(0, 40)
        _, coarse = self.spin(25, 40)
        self.assertLess(len(set(coarse)), len(set(exact)))

    def test_quantum_rejects_bad_values(self):
        sc = make_scene()
        for bad in (-1, "5", None, float("nan"), True):
            with self.assertRaises(ValueError):
                sc.physics.rotationstep = bad


if __name__ == "__main__":
    unittest.main()

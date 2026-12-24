import math
import os
import random
import re
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import orient
from ttyengine import projection
from ttyengine import scene as scene_mod


def make_scene(axes=3):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 60, 20, 60, 20
    sc.axes = axes
    return sc


def shown(sc):
    sc.tick(True)
    found = {}
    for m in re.finditer(r'\x1b\[(\d+);(\d+)H((?:[^\x1b]|\x1b\[[0-9;]*m)*)', sc.render(full=True)):
        row, col = int(m.group(1)), int(m.group(2))
        for i, ch in enumerate(re.sub(r'\x1b\[[0-9;]*m', '', m.group(3))):
            if ch != ' ':
                found[(row, col + i)] = ch
    return found


def gap(a, b):
    return max(abs(x - y) for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def step(i, j, angle, n):
    return orient.build([orient.plane(i, j, angle)], n)


class OrientTests(unittest.TestCase):
    def test_decompose_rebuilds_any_rotation(self):
        rng = random.Random(7)
        for n in (3, 4, 5, 6):
            for _ in range(60):
                planes = []
                for _ in range(3 * n * n):
                    i, j = rng.sample(range(n), 2)
                    planes.append(orient.plane(i, j, rng.uniform(-180, 180)))
                m = orient.build(planes, n)
                z, found = orient.decompose(m)
                self.assertEqual(set(found), set(orient.keys(n)))
                again = [orient.plane(0, 1, z)] + [orient.plane(k[0], k[1], found[k]) for k in sorted(found)]
                self.assertLess(gap(orient.build(again, n), m), 1e-9)

    def test_decompose_survives_the_pole(self):
        for ax in (90, -90):
            for ay in (0, 33, 90):
                for az in (0, 21, -70):
                    m = orient.build([orient.plane(0, 1, az), orient.plane(1, 2, ax), orient.plane(2, 0, ay)], 3)
                    z, found = orient.decompose(m)
                    again = [orient.plane(0, 1, z)] + [orient.plane(k[0], k[1], found[k]) for k in sorted(found)]
                    self.assertLess(gap(orient.build(again, 3), m), 1e-9)

    def test_identity_has_no_angles(self):
        z, found = orient.decompose(orient.identity(4))
        self.assertEqual(z, 0.0)
        self.assertEqual([v for v in found.values() if v], [])


class ObjectTests(unittest.TestCase):
    def setUp(self):
        self.sc = make_scene()
        self.t = self.sc.obj().create('ab\ncd', 1, 2, z=3).transform

    def held(self, t=None):
        t = t or self.t
        return orient.build(t.spun(), len(t._p))

    def test_first_turn_is_the_same_in_both_frames(self):
        other = self.sc.obj().create('ab\ncd', 1, 2, z=3).transform
        self.t.rotateby(x=25, local=True)
        other.rotateby(x=25, local=False)
        self.assertEqual(self.t.turns, other.turns)
        self.assertAlmostEqual(self.t.xrotation, 25.0)

    def test_matches_the_plain_property(self):
        other = self.sc.obj().create('ab\ncd', 1, 2, z=3).transform
        other.xrotation = 40
        self.t.turnby('y', 'z', 40)
        self.assertLess(gap(self.held(), self.held(other)), 1e-12)

    def test_local_axes_follow_the_object(self):
        self.t.rotateby(y=90)
        self.t.rotateby(x=30)
        want = orient.multiply(step(2, 0, 90, 3), step(1, 2, 30, 3))
        self.assertLess(gap(self.held(), want), 1e-9)

    def test_world_axes_stay_fixed(self):
        self.t.rotateby(y=90)
        self.t.rotateby(x=30, local=False)
        want = orient.multiply(step(1, 2, 30, 3), step(2, 0, 90, 3))
        self.assertLess(gap(self.held(), want), 1e-9)

    def test_frames_differ_once_turned(self):
        other = self.sc.obj().create('ab\ncd', 1, 2, z=3).transform
        self.t.rotateby(y=60)
        other.rotateby(y=60)
        self.t.rotateby(x=30, local=True)
        other.rotateby(x=30, local=False)
        self.assertGreater(gap(self.held(), self.held(other)), 0.1)

    def test_long_random_walk_matches_the_product(self):
        rng = random.Random(3)
        want = orient.identity(3)
        for _ in range(300):
            x, y, z = [rng.uniform(-5, 5) for _ in range(3)]
            self.t.rotateby(x=x, y=y, z=z)
            delta = orient.build([orient.plane(0, 1, -z), orient.plane(1, 2, x), orient.plane(2, 0, y)], 3)
            want = orient.multiply(want, delta)
        self.assertLess(gap(self.held(), want), 1e-9)

    def test_zrotation_keeps_its_sense(self):
        self.t.rotateby(z=15)
        self.assertAlmostEqual(self.t.rotation, 15.0)
        self.t.turnby('x', 'y', 5)
        self.assertAlmostEqual(self.t.rotation, 20.0)
        self.assertEqual(self.t.turns, {})

    def test_flat_roll_never_creates_turns(self):
        for _ in range(10):
            self.t.rotateby(z=7.3)
        self.assertEqual(self.t._turns, {})

    def test_a_turn_and_its_inverse_cancel(self):
        self.t.rotateby(x=20, y=35, z=10)
        before = self.held()
        self.t.rotateby(y=12)
        self.t.rotateby(y=-12)
        self.assertLess(gap(self.held(), before), 1e-9)

    def test_scene_marks_the_object_as_spun(self):
        self.t.rotateby(y=10)
        self.assertIn(self.t, list(self.sc._spun))

    def test_bad_planes_are_refused(self):
        with self.assertRaises(ValueError):
            self.t.turnby('x', 'x', 5)
        with self.assertRaises(ValueError):
            self.t.turnby('x', 'w', 5)

    def test_four_axes(self):
        sc = make_scene(4)
        t = sc.obj().create('ab', 1, 2).transform
        t.turnby('x', 'w', 40)
        t.rotateby(y=10, z=5)
        t.turnby('z', 'w', 15)
        want = orient.identity(4)
        for i, j, a in ((0, 3, 40), (2, 0, 10), (0, 1, -5), (2, 3, 15)):
            want = orient.multiply(want, step(i, j, a, 4))
        self.assertLess(gap(orient.build(t.spun(), 4), want), 1e-9)

    def test_foreign_planes_are_folded_in(self):
        sc = make_scene(4)
        t = sc.obj().create('ab', 1, 2).transform
        t.turn('x', 'w', 50)
        t.turn('w', 'y', 20)
        before = orient.build(t.spun(), 4)
        t.rotateby(x=9)
        t.rotateby(x=-9)
        self.assertLess(gap(orient.build(t.spun(), 4), before), 1e-9)
        self.assertEqual(set(t._turns) - set(orient.keys(4)), set())

    def test_change_events_fire(self):
        seen = []
        self.t.onchange(lambda att, old=None: seen.append(att))
        self.t.rotateby(x=10, z=4)
        self.assertIn('xrotation', seen)
        self.assertIn('rotation', seen)


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.sc = make_scene()
        self.sc.camera.lens.perspective = 40

    def held(self, sc=None):
        sc = sc or self.sc
        return orient.build(sc.camera.transform.spun(), sc._axes.n)

    def seen(self, point):
        return projection.Projector(self.sc, (0, 0, 60, 20)).base(point)

    def test_local_turn_rotates_camera_space(self):
        self.sc.camera.transform.rotateby(y=40, x=15)
        before = self.seen([3.0, 2.0, 5.0])
        self.sc.camera.transform.rotateby(x=12)
        after = self.seen([3.0, 2.0, 5.0])
        want = orient.spin([[c] for c in before], [orient.plane(1, 2, 12)])
        for a, b in zip(after, want):
            self.assertAlmostEqual(a, b[0], places=9)

    def test_world_turn_rotates_the_scene_frame(self):
        self.sc.camera.transform.rotateby(y=40, x=15)
        before = self.held()
        self.sc.camera.transform.rotateby(x=12, local=False)
        self.assertLess(gap(self.held(), orient.multiply(before, step(1, 2, 12, 3))), 1e-9)

    def test_yaw_matches_the_old_outermost_angle(self):
        other = make_scene()
        other.camera.transform.yrotation = 25
        self.sc.camera.transform.rotateby(y=25)
        self.assertLess(gap(self.held(), self.held(other)), 1e-12)

    def test_pitch_after_yaw_is_local(self):
        old = make_scene()
        old.camera.transform.yrotation = 90
        old.camera.transform.xrotation += 30
        self.sc.camera.transform.rotateby(y=90)
        self.sc.camera.transform.rotateby(x=30)
        self.assertGreater(gap(self.held(), self.held(old)), 0.1)
        want = orient.multiply(step(1, 2, 30, 3), step(2, 0, 90, 3))
        self.assertLess(gap(self.held(), want), 1e-9)

    def test_mouse_look_walk_matches_the_product(self):
        rng = random.Random(11)
        want = orient.identity(3)
        for _ in range(400):
            dx, dy = rng.uniform(-3, 3), rng.uniform(-3, 3)
            self.sc.camera.transform.rotateby(y=dx, x=dy)
            delta = orient.multiply(step(2, 0, dx, 3), step(1, 2, dy, 3))
            want = orient.multiply(delta, want)
        self.assertLess(gap(self.held(), want), 1e-9)

    def test_roll_alone_keeps_the_view_unprojected(self):
        flat = make_scene()
        flat.camera.transform.rotateby(z=15)
        self.assertEqual(flat.camera.transform._turns, {})
        self.assertAlmostEqual(flat.camera.transform.rotation, 15.0)
        self.assertFalse(flat.projected())

    def test_properties_follow_the_result(self):
        self.sc.camera.transform.rotateby(y=30)
        self.assertAlmostEqual(self.sc.camera.transform.yrotation, 30.0)
        self.sc.camera.transform.rotateby(x=20)
        self.assertGreater(self.sc.camera.transform.xrotation, 0)

    def test_camturnby_takes_any_plane(self):
        sc = make_scene(4)
        sc.camera.transform.turnby('x', 'w', 30)
        sc.camera.transform.turnby('x', 'w', 15)
        self.assertLess(gap(orient.build(sc.camera.transform.spun(), 4), step(0, 3, 45, 4)), 1e-9)
        self.assertEqual(set(sc.camera.transform._turns), {(3, 0)})

    def test_four_axes_local(self):
        sc = make_scene(4)
        sc.camera.transform.turnby('x', 'w', 30)
        sc.camera.transform.rotateby(x=10)
        want = orient.multiply(step(1, 2, 10, 4), step(0, 3, 30, 4))
        self.assertLess(gap(orient.build(sc.camera.transform.spun(), 4), want), 1e-9)

    def test_bad_planes_are_refused(self):
        with self.assertRaises(ValueError):
            self.sc.camera.transform.turnby('x', 'x', 5)
        with self.assertRaises(ValueError):
            self.sc.camera.transform.turnby('x', 'w', 5)

    def test_camera_events_fire(self):
        seen = []
        self.sc.camera.transform.onchange(lambda att, old=None: seen.append(att))
        self.sc.camera.transform.rotateby(x=10, y=5, z=3)
        self.assertTrue({'xrotation', 'yrotation', 'rotation'} <= set(seen))

    def test_still_renders(self):
        sc = make_scene()
        sc.camera.transform.x, sc.camera.transform.y = -30, 10
        sc.camera.lens.perspective = 40
        sc.obj().create('XXXX\nXXXX', 28, 8, z=2)
        flat = shown(sc)
        sc.camera.transform.rotateby(y=20, x=10)
        sc.camera.transform.rotateby(z=15)
        turned = shown(sc)
        self.assertTrue(flat)
        self.assertTrue(turned)
        self.assertNotEqual(flat, turned)


if __name__ == '__main__':
    unittest.main()

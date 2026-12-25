import os
import random
import sys
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from test_projection import make_scene, shown
from ttyengine import compositor
from ttyengine.ascii_styler import Shapes, Styler

_native = compositor._nat


def cube_scene():
    sc = make_scene()
    cube = sc.obj().create(None, 0, 0, sprite=Shapes.block((6, 6, 6), char='#', filled=True))
    return sc, cube


def close(test, a, b, places=6):
    test.assertEqual(len(a), len(b))
    for x, y in zip(a, b):
        test.assertAlmostEqual(x, y, places)


class OrbitTests(unittest.TestCase):
    def test_orbit_keeps_the_target_in_the_middle(self):
        sc, cube = cube_scene()
        target = cube.transform.volume.center()
        sc.camera.lens.perspective = 30
        for yaw, pitch in ((0, 0), (30, 20), (90, -45), (200, 70)):
            sc.camera.orbit(cube, yaw=yaw, pitch=pitch)
            column, row, _ = sc.camera.screen(target)
            self.assertIn(column, (29, 30))
            self.assertIn(row, (9, 10))
            close(self, sc.camera.focal, target)

    def test_orbit_can_leave_the_target_where_it_is(self):
        sc, cube = cube_scene()
        point = (7, 3, 2)
        before = sc.camera.screen(point)
        sc.camera.orbit(point, yaw=40, pitch=25, recenter=False)
        self.assertEqual(sc.camera.screen(point)[:2], before[:2])

    def test_orbit_distance_sets_the_eye(self):
        sc, _ = cube_scene()
        sc.camera.orbit((0, 0, 0), distance=25)
        eye = sc.camera.eye
        close(self, eye, (0, 0, 25))

    def test_lookfrom_places_the_eye(self):
        sc, _ = cube_scene()
        for eye in ((20, 10, 30), (-15, -4, 8), (0, 0, -20), (12, 0, 0)):
            sc.camera.lookfrom(eye, (1, 2, 3))
            close(self, sc.camera.eye, eye)
            close(self, sc.camera.focal, (1, 2, 3))
            right, up, _ = sc.camera.basis()
            self.assertAlmostEqual(right[1], 0)
            self.assertGreaterEqual(up[1], -1e-9)

    def test_move_follows_the_view_axes(self):
        sc, _ = cube_scene()
        start = sc.camera.transform.pos
        sc.camera.move(forward=5)
        close(self, sc.camera.transform.pos, (start[0], start[1], start[2] - 5))
        sc.camera.transform.yrotation = 90
        _, _, forward = sc.camera.basis()
        before = sc.camera.transform.pos
        sc.camera.move(forward=2)
        after = sc.camera.transform.pos
        close(self, [(b - a) for a, b in zip(before, after)], [2 * forward[0] * sc.aspect, 2 * forward[1], 2 * forward[2]])

    def test_fov_and_zoom(self):
        sc, cube = cube_scene()
        sc.camera.lens.fov = 60
        self.assertAlmostEqual(sc.camera.lens.fov, 60)
        small = len(shown(sc))
        sc.camera.lens.zoom = 2
        self.assertGreater(len(shown(sc)), small * 1.5)
        with self.assertRaises(ValueError):
            sc.camera.lens.zoom = 0


class RayTests(unittest.TestCase):
    def test_raycast_reports_the_face_hit(self):
        sc, cube = cube_scene()
        centre = cube.transform.volume.center()
        hit = sc.raycast((centre[0], centre[1], 50), (0, 0, -1))
        self.assertIs(hit.obj, cube)
        self.assertEqual(hit.normal, (0.0, 0.0, 1.0))
        self.assertAlmostEqual(hit.point[2], centre[2] + 3)
        self.assertEqual(hit.cell[2], 5)
        self.assertIsNone(sc.raycast((100, 100, 50), (0, 0, -1)))

    def test_raycast_limits_and_filters(self):
        sc, cube = cube_scene()
        other = sc.obj().create('#', 3, -3, z=-10)
        hits = sc.raycast((3.5, -3.5, 50), to=(3.5, -3.5, -20), every=True)
        self.assertEqual([h.obj for h in hits], [cube, other])
        self.assertIs(sc.raycast((3.5, -3.5, 50), (0, 0, -1), ignore=[cube]).obj, other)
        self.assertIsNone(sc.raycast((3.5, -3.5, 50), (0, 0, -1), distance=10))
        with self.assertRaises(TypeError):
            sc.raycast((0, 0, 0))

    def test_pick_agrees_with_the_picture(self):
        sc, cube = cube_scene()
        sc.camera.lens.perspective = 30
        sc.camera.orbit(cube, yaw=35, pitch=25)
        drawn = shown(sc)
        hits = [sc.pick(c - 1, r - 1) for r, c in drawn]
        self.assertGreater(sum(h is not None for h in hits), len(drawn) * 0.97)

    def test_pick_in_a_flat_scene(self):
        sc = make_scene()
        obj = sc.obj().create('AB', 0, 0)
        (row, column), = [k for k, v in shown(sc).items() if v == 'B']
        hit = sc.pick(column - 1, row - 1)
        self.assertIs(hit.obj, obj)
        self.assertEqual(hit.coord, (1, 0))
        self.assertEqual(hit.cell[:2], (1, 0))

    def test_world_and_screen_are_inverse(self):
        sc, _ = cube_scene()
        sc.camera.lens.perspective = 40
        sc.camera.transform.yrotation = 25
        sc.camera.transform.xrotation = 10
        for column, row in ((5, 3), (30, 10), (50, 17)):
            point = sc.camera.world(column, row, depth=2)
            self.assertAlmostEqual(point[2], 2)
            self.assertEqual(sc.camera.screen(point)[:2], (column, row))

    def test_overlap_sorts_by_distance(self):
        sc = make_scene()
        near = sc.obj().create('#', 2, 0)
        far = sc.obj().create('#', 8, 0)
        sc.obj().create('#', 40, 0)
        self.assertEqual(sc.overlap((0.5, -0.5, 0), 5), [near, far])

    def test_raycast_through_extra_axes(self):
        sc = make_scene()
        sc.axes = 4
        obj = sc.obj().create('#', 0, 0, w=7)
        self.assertIsNone(sc.raycast((0.5, -0.5, 0, 0), (0, 0, 0, -1)))
        self.assertIs(sc.raycast((0.5, -0.5, 0, 0), (0, 0, 0, 1)).obj, obj)


class BillboardTests(unittest.TestCase):
    def test_billboard_faces_the_camera(self):
        sc = make_scene()
        sc.obj().create('ABC', -1, 0, billboard=True)
        sc.camera.orbit((0.5, -0.5, 0), yaw=90)
        found = shown(sc)
        self.assertEqual(''.join(found[k] for k in sorted(found)), 'ABC')


class PenTests(unittest.TestCase):
    def test_pen_draws_in_depth(self):
        sc = make_scene()
        pen = sc.obj().create('.', 20, 5).add('pen', penchar='#')
        drawn = pen.down((0, 0, 0))
        pen.move((4, -2, 6))
        pen.up()
        cells = drawn.transform.volume.cells()
        self.assertIn((0, 0, 0), cells)
        self.assertIn((4, -2, 6), cells)
        self.assertEqual(len(cells), 7)

    def test_pen_cuts_in_depth(self):
        sc, cube = cube_scene()
        pen = sc.obj().create('.', 30, 5).add('pen')
        before = len(cube.transform.volume.cells())
        self.assertTrue(pen.cut((2, -2, 0), r=1))
        self.assertTrue(pen.cut((2, -2, 5), r=1))
        pen.cancel()
        self.assertLess(len(cube.transform.volume.cells()), before)


@unittest.skipIf(_native is None or not hasattr(_native, 'raster_voxels'), 'native core not active')
class ParityTests(unittest.TestCase):
    def test_native_and_python_rasters_agree(self):
        rnd = random.Random(7)
        shapes = (Shapes.block((6, 6, 6), char='#', filled=True), Shapes.ellipse((5, 5, 5), char='o'),
                  Styler.sprite(['ab\ncd', 'ef\ngh'], step=3), Styler.sprite(['abcdef']))
        module = sys.modules[type(make_scene().compositor).__module__]
        core = module._nat
        if core is None:
            self.skipTest('native core switched off')
        spatial_used = module._spatial
        native = core.raster_voxels
        compared = []

        def both(*args):
            a = sorted(native(*args))
            b = sorted(spatial_used.raster(*args))
            compared.append(len(a))
            self.assertEqual([x[:2] + x[3:4] for x in a], [x[:2] + x[3:4] for x in b])
            for x, y in zip(a, b):
                self.assertAlmostEqual(x[2], y[2], 9)
                self.assertAlmostEqual(x[4], y[4], 9)
            return a

        core.raster_voxels = both
        try:
            for trial in range(60):
                sc = make_scene()
                sc.compositor.native = True
                sc.obj().create(None, 0, 0, sprite=shapes[trial % len(shapes)])
                t = sc.camera.transform
                t.xrotation, t.yrotation, t.rotation = [rnd.choice((0, 90, rnd.uniform(0, 360))) for _ in range(3)]
                sc.camera.lens.perspective = rnd.choice((0, 8, 40))
                sc.camera.lens.zoom = rnd.choice((0.3, 1.0, 2.5))
                sc.camera.lens.far = rnd.choice((0, 40))
                sc.camera.transform.z = rnd.uniform(-3, 3)
                shown(sc)
        finally:
            core.raster_voxels = native
        self.assertGreater(sum(compared), 500)


if __name__ == '__main__':
    unittest.main()

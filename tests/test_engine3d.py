import os
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from test_holefill import depths
from test_projection import make_scene, shown
from ttyengine import pose
from ttyengine.ascii_styler import Shapes, Styler

CUBE = '''
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 0 0 1
v 1 0 1
v 1 1 1
v 0 1 1
f 1 2 3 4
f 5 6 7 8
f 1 2 6 5
f 4 3 7 8
f 1 4 8 5
f 2 3 7 6
'''


def block(sc, size, x, y, z=0):
    return sc.obj().create(None, x, y, z=z, sprite=Shapes.block(size, char='#', filled=True))


class RigidTests(unittest.TestCase):
    def test_a_box_comes_to_rest_on_the_floor(self):
        sc = make_scene()
        floor = block(sc, (30, 2, 10), -15, -10)
        box = block(sc, (4, 4, 4), -2, 0)
        sc.space.add(floor, static=True)
        sc.space.add(box)
        for _ in range(240):
            sc.tick(True)
        centre = pose.read(box.transform)[0]
        self.assertAlmostEqual(centre[1], -10 + 2, delta=0.3)
        self.assertLess(sum(v * v for v in sc.space.bodies[box].v), 0.001)

    def test_an_off_centre_push_spins(self):
        sc = make_scene()
        box = block(sc, (4, 4, 4), 0, 0)
        body = sc.space.add(box)
        sc.space.gravity = (0, 0, 0)
        body.push((0, 0, -5), at=(8, -2, 2))
        sc.tick(True)
        self.assertNotEqual(body.spin[1], 0)
        self.assertTrue(box.transform.turns)


class HierarchyTests(unittest.TestCase):
    def test_a_child_orbits_with_its_parent(self):
        sc = make_scene()
        parent = block(sc, (2, 2, 2), 0, 0)
        child = block(sc, (2, 2, 2), 8, 0)
        sc.attach(child, parent)
        start = pose.read(parent.transform)[0]
        parent.transform.yrotation = 90
        sc.tick(True)
        now = pose.read(child.transform)[0]
        self.assertAlmostEqual(now[0], start[0], 6)
        self.assertAlmostEqual(abs(now[2] - start[2]), 4, 6)
        with self.assertRaises(ValueError):
            sc.attach(parent, child)


class LightingTests(unittest.TestCase):
    def test_shadow_darkens_the_floor(self):
        def brightness(shadows):
            sc = make_scene()
            block(sc, (20, 1, 12), -10, -6)
            block(sc, (4, 1, 4), -2, 2, 4)
            sc.camera.transform.xrotation = 50
            sc.lighting.sun((0, -1, 0), shadows=shadows)
            cells = depths(sc).values()
            return sum(int(cell[1].split('38;2;')[1].split(';')[0]) for _, cell, _ in cells)
        self.assertLess(brightness(True), brightness(False))


class ModelAndPathTests(unittest.TestCase):
    def test_obj_model_becomes_a_shell_or_solid(self):
        shell = Styler.model(CUBE, size=8)
        full = Styler.model(CUBE, size=8, filled=True)
        self.assertEqual(shell.size[2], 8)
        self.assertGreater(len(full), len(shell))

    def test_path_goes_around_a_wall(self):
        sc = make_scene()
        block(sc, (1, 5, 1), 5, 2)
        route = sc.pathfind((0, 0, 0), (10, 0, 0))
        self.assertEqual((route[0], route[-1]), ((0, 0, 0), (10, 0, 0)))
        self.assertNotIn((5, 0, 0), route)

    def test_camera_pulls_in_front_of_a_wall(self):
        sc = make_scene()
        hero = sc.obj().create('@', 0, 0)
        self.assertEqual(sc.camera.avoid(hero, 30), 30)
        block(sc, (10, 10, 1), -5, 5, 12)
        self.assertLess(sc.camera.avoid(hero, 30), 13)
        self.assertGreater(len(shown(sc)), 0)


class ViewTests(unittest.TestCase):
    def test_colors_apply_to_sprites_and_turned_text(self):
        for kwargs in ({'sprite': Shapes.block((4, 4, 4), filled=True)}, {'text': 'AB', 'yrotation': 20}):
            sc = make_scene()
            sc.camera.lens.perspective = 30
            sc.obj().create(x=0, y=0, fg='red', **kwargs)
            sc.tick(True)
            styles = {cell[1] for _, cell, _ in depths(sc).values()}
            self.assertTrue(styles and all('38;2;205;49;49' in style for style in styles))

    def test_first_person_puts_the_eye_and_turns_right(self):
        sc = make_scene()
        for yaw, ahead in ((0, (0, 0, -1)), (90, (2, 0, 0))):
            sc.camera.first_person((3, 4, 5), yaw, 0, 20)
            for found, wanted in zip(sc.camera.eye + sc.camera.basis()[2], (3, 4, 5) + ahead):
                self.assertAlmostEqual(found, wanted)

    def test_partial_path_stops_as_close_as_it_can(self):
        sc = make_scene()
        block(sc, (1, 2, 1), 10, 1)
        self.assertIsNone(sc.pathfind((0, 0, 0), (10, 0, 0)))
        route = sc.pathfind((0, 0, 0), (10, 0, 0), partial=True)
        self.assertLessEqual(abs(route[-1][0] - 10) + abs(route[-1][2]), 2)


class ControlTests(unittest.TestCase):
    def test_slide_follows_a_wall_and_backs_out_of_it(self):
        sc = make_scene()
        block(sc, (1, 4, 20), 10, 2, -10)
        x, y, z = sc.slide((6, 0, 0), (6, 0, 3), 0.5)
        self.assertLess(x, 10)
        self.assertAlmostEqual(z, 3)
        self.assertLess(sc.slide((9.4, 0, 0), (-2, 0, 0), 0.5)[0], 8)

    def test_flat_path_stays_on_its_level(self):
        sc = make_scene()
        block(sc, (1, 5, 1), 5, 2)
        route = sc.pathfind((0, 0, 0), (10, 3, 0), flat=True)
        self.assertEqual({c[1] for c in route}, {0})
        self.assertEqual(route, sc.pathfind((0, 0, 0), (10, 0, 0), flat=True))

    def test_fixed_objects_ignore_the_camera(self):
        sc = make_scene()
        sc.obj().create('HUD', 1, -1, fixed=True)
        before = shown(sc)
        self.assertEqual(sorted(before.values()), ['D', 'H', 'U'])
        sc.camera.transform.x += 7
        sc.camera.transform.yrotation = 30
        sc.tick(True)
        out = sc.render(full=True)
        self.assertIn('HUD', out)
        self.assertEqual(set(shown(sc)), set(before))


if __name__ == '__main__':
    unittest.main()

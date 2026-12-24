import math
import os
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import scene as scene_mod
from ttyengine import sprite as sprite_mod


def make_scene(axes=3):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 60, 20, 60, 20
    sc.axes = axes
    return sc


def block(width=2, height=2, depth=3):
    row = '\n'.join(['#' * width] * height)
    return sprite_mod.sprite([row] * depth, axes=('z',))


class CellsTests(unittest.TestCase):
    def test_flat_object_adds_its_layer(self):
        t = make_scene().obj().create('ab\ncd', 1, 2, z=3).transform
        self.assertEqual(t.volume.cells(), {c + (3,) for c in t.cells()})

    def test_sprite_layers_are_separate_cells(self):
        t = make_scene().obj().create(sprite=block(), x=2, y=3, z=5).transform
        self.assertEqual(len(t.volume.cells()), 12)
        self.assertEqual({c[2] for c in t.volume.cells()}, {5, 6, 7})
        self.assertEqual({c[:2] for c in t.volume.cells()}, {(2, 3), (3, 3), (2, 2), (3, 2)})

    def test_extra_axes_follow_position(self):
        sc = make_scene(4)
        t = sc.obj().create(sprite=block(), x=0, y=0, z=1, w=9).transform
        self.assertEqual({c[3] for c in t.volume.cells()}, {9})

    def test_collides_only_in_shared_layers(self):
        sc = make_scene()
        a = sc.obj().create(sprite=block(), x=0, y=0, z=0).transform
        far = sc.obj().create(sprite=block(), x=0, y=0, z=5)
        near = sc.obj().create(sprite=block(), x=0, y=0, z=2)
        self.assertEqual(a.volume.collides(far), {})
        found = a.volume.collides(near)
        self.assertEqual(list(found), [near])
        self.assertEqual({c[2] for c in found[near]}, {2})

    def test_rotated_cells_stay_inside_the_turned_footprint(self):
        t = make_scene().obj().create(sprite=block(3, 3, 2), x=0, y=0, z=0, rotation=90).transform
        self.assertEqual({c[2] for c in t.volume.cells()}, {0, 1})
        self.assertEqual({c[:2] for c in t.volume.cells() if c[2] == 0}, t.worldcells())

    def test_turned_block_keeps_its_cell_count_at_right_angles(self):
        t = make_scene().obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0).transform
        t.turn('y', 'z', 90)
        self.assertEqual(len(t.volume.cells()), 27)

    def test_hitbox_mode_fills_rows(self):
        sc = make_scene()
        t = sc.obj().create(sprite=sprite_mod.sprite(['# #'], axes=('z',)), x=0, y=0, z=0).transform
        self.assertEqual(len(t.volume.cells('visual')), 2)
        self.assertEqual(len(t.volume.cells('hitbox')), 3)


class PointTests(unittest.TestCase):
    def test_local_and_world_are_inverse(self):
        t = make_scene(4).obj().create(sprite=block(), x=2, y=3, z=5, w=1).transform
        points = {(2, 3, 5, 1), (3, 2, 6, 1), (4, 7, 0, 2)}
        self.assertEqual(t.volume.toworld(t.volume.tolocal(points)), points)

    def test_short_points_use_own_layer(self):
        t = make_scene().obj().create(sprite=block(), x=2, y=3, z=5).transform
        self.assertEqual(t.volume.tolocal([(3, 2)]), {(1, 1, 0)})

    def test_point_length_is_checked(self):
        t = make_scene().obj().create(sprite=block(), x=0, y=0, z=0).transform
        with self.assertRaises(ValueError):
            t.volume.tolocal([(1,)])
        with self.assertRaises(ValueError):
            t.volume.tolocal([(1, 2, 3, 4)])

    def test_world_lookup_round_trip(self):
        t = make_scene().obj().create(sprite=block(), x=4, y=1, z=2).transform
        for coord in t._sprite.cells:
            world = t.volume.rtext_to_world(coord)
            self.assertIn(coord, t.volume.world_to_rtext(world))
        self.assertEqual(t.volume.worldcells(), t.volume.cells('visual'))

    def test_extent_and_lengths(self):
        t = make_scene().obj().create(sprite=block(), x=2, y=3, z=5).transform
        self.assertEqual(t.volume.extent(), ((3.0, 2.0, 6.0), (1.0, 1.0, 1.5)))
        self.assertEqual(t.volume.extent(local=True), ((1.0, -1.0, 1.0), (1.0, 1.0, 1.5)))
        self.assertEqual(t.volume.size(), (2, 2, 3))

    def test_flat_extent_matches_the_plane_version(self):
        t = make_scene().obj().create('ab\ncd', 1, 2).transform
        centre, half = t.volume.extent()
        self.assertEqual(centre[:2] + half[:2], t.extent())
        self.assertEqual(t.volume.size()[:2], (t.xlen(), t.ylen()))

    def test_pivot_extends_the_plane_pivot(self):
        t = make_scene().obj().create(sprite=block(), x=2, y=3, z=5).transform
        self.assertEqual(t.volume.pivot()[:2], t.pivot())
        self.assertEqual(t.volume.pivot()[2], t.volume.center()[2])


class HeadingTests(unittest.TestCase):
    def test_forward_matches_the_plane_version(self):
        t = make_scene().obj().create('a', 0, 0, rotation=30).transform
        found = t.volume.forward(2)
        self.assertAlmostEqual(found[0], t.forward(2)[0])
        self.assertAlmostEqual(found[1], t.forward(2)[1])
        self.assertEqual(found[2], 0)

    def test_heading_is_a_unit_vector(self):
        t = make_scene(4).obj().create('a', 0, 0, rotation=30).transform
        t.turn('y', 'z', 25)
        t.turn('x', 'w', 70)
        self.assertAlmostEqual(math.sqrt(sum([v * v for v in t.volume.heading()])), 1.0)

    def test_turns_aim_the_heading_along_another_axis(self):
        t = make_scene().obj().create(sprite=block(), x=0, y=0, z=0).transform
        t.turn('y', 'z', 90)
        found = t.volume.heading()
        self.assertAlmostEqual(found[1], 0, places=9)
        self.assertAlmostEqual(abs(found[2]), 1.0)
        self.assertEqual(t.volume.heading(turns={}), (0.0, 1.0, 0.0))

    def test_point_matches_the_plane_version(self):
        t = make_scene().obj().create('a', 0, 0).transform
        for target in ((5, 2), (-3, 4), (0, -6), (7, 0)):
            vec = t.volume.point(*target, origin=(0, 0, 0))
            self.assertAlmostEqual(math.degrees(math.atan2(vec[0], vec[1])) % 360, t.point(*target, origin=(0, 0)) % 360)

    def test_point_reaches_the_extra_axes(self):
        t = make_scene().obj().create('a', 0, 0).transform
        vec = t.volume.point(0, 0, 8, origin=(0, 0, 0))
        self.assertEqual(vec, (0.0, 0.0, 1.0))
        self.assertEqual(t.volume.point(0, 0, origin=(0, 0, 0)), (0.0, 0.0, 0.0))

    def test_aim_points_at_the_other_object(self):
        sc = make_scene()
        a = sc.obj().create('a', 0, 0, z=0).transform
        b = sc.obj().create('b', 0, 0, z=6)
        self.assertEqual(a.volume.aim(b), (0.0, 0.0, 1.0))

    def test_bounce_matches_the_plane_version(self):
        t = make_scene().obj().create('a', 0, 0).transform
        for normal, angle in ((20, 200), (90, 250), (0, 135)):
            nvec = (math.sin(math.radians(normal)), math.cos(math.radians(normal)), 0.0)
            hvec = (math.sin(math.radians(angle)), math.cos(math.radians(angle)), 0.0)
            out = t.volume.bounce(nvec, hvec)
            want = math.radians(t.bounce(normal, angle=angle))
            self.assertAlmostEqual(out[0], math.sin(want))
            self.assertAlmostEqual(out[1], math.cos(want))
            self.assertAlmostEqual(out[2], 0.0)

    def test_approaching_and_incoming_only(self):
        t = make_scene().obj().create('a', 0, 0).transform
        self.assertTrue(t.volume.approaching((0, 0, 1), (0, 0, -1)))
        self.assertFalse(t.volume.approaching((0, 0, 1), (0, 0, 1)))
        self.assertEqual(t.volume.bounce((0, 0, 1), (0, 0, 1), incoming_only=True), (0, 0, 1))
        self.assertEqual(t.volume.bounce((0, 0, 1), (0, 0, -1)), (0, 0, 1))


class NormalTests(unittest.TestCase):
    def setUp(self):
        self.sc = make_scene()
        self.floor = self.sc.obj().create(sprite=sprite_mod.sprite(['#################'] * 3, axes=('z',)), x=0, y=0, z=0)
        self.ball = self.sc.obj().create(sprite=block(), x=8, y=1, z=0)

    def test_normal_points_out_of_the_other_body(self):
        self.assertEqual(self.ball.transform.volume.normal(self.floor), (0.0, 1.0, 0.0))
        self.assertEqual(self.floor.transform.volume.normal(self.ball), (0.0, -1.0, 0.0))

    def test_touching_bodies_have_a_normal(self):
        self.ball.transform.y = 2
        self.assertEqual(self.ball.transform.volume.normal(self.floor), (0.0, 1.0, 0.0))

    def test_normal_along_an_extra_axis(self):
        tall = sprite_mod.sprite(['##\n##'] * 3, axes=('z',))
        wall = self.sc.obj().create(sprite=tall, x=40, y=0, z=5)
        other = self.sc.obj().create(sprite=tall, x=40, y=0, z=8)
        self.assertEqual(other.transform.volume.normal(wall), (0.0, 0.0, 1.0))
        self.assertEqual(wall.transform.volume.normal(other), (0.0, 0.0, -1.0))

    def test_overlap_is_pushed_out_along_the_shallowest_axis(self):
        wide = sprite_mod.sprite(['######\n######\n######\n######\n######\n######'] * 3, axes=('z',))
        wall = self.sc.obj().create(sprite=wide, x=40, y=0, z=5)
        other = self.sc.obj().create(sprite=wide, x=40, y=0, z=7)
        self.assertEqual(other.transform.volume.normal(wall), (0.0, 0.0, 1.0))
        self.assertEqual(wall.transform.volume.normal(other), (0.0, 0.0, -1.0))

    def test_slope_smooths_the_normal_and_can_be_switched_off(self):
        steps = sprite_mod.sprite(['\n'.join(['#' * (2 * (i + 1)) for i in range(6)])] * 2, axes=('z',))
        found = {}
        for slope in (True, False):
            sc = make_scene()
            hill = sc.obj().create(sprite=steps, x=40, y=0, z=0, slope=slope, dynamic=False)
            ball = sc.obj().create(sprite=block(1, 1, 2), x=46, y=-2, z=0, slope=slope)
            found[slope] = ball.transform.volume.normal(hill)
        self.assertEqual(found[False], (1.0, 0.0, 0.0))
        self.assertAlmostEqual(math.sqrt(sum([v * v for v in found[True]])), 1.0)
        self.assertGreater(found[True][0], 0)
        self.assertGreater(found[True][1], 0)
        self.assertEqual(found[True][2], 0)

    def test_separated_bodies_have_no_normal(self):
        self.ball.transform.y = 9
        self.assertIsNone(self.ball.transform.volume.normal(self.floor))


class CutTests(unittest.TestCase):
    def test_cut_removes_a_sphere_and_keeps_the_rest_in_place(self):
        t = make_scene().obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0).transform
        before = t.volume.cells()
        self.assertTrue(t.volume.cut((0, 0, 0), 2))
        after = t.volume.cells()
        self.assertLess(len(after), len(before))
        self.assertTrue(after < before)
        self.assertNotIn((0, 0, 0), after)

    def test_cut_outside_does_nothing(self):
        t = make_scene().obj().create(sprite=block(), x=0, y=0, z=0).transform
        self.assertFalse(t.volume.cut((40, 40, 40), 2))

    def test_cut_shapes(self):
        sizes = {}
        for shape in ('sphere', 'cube', 'diamond'):
            t = make_scene().obj().create(sprite=block(9, 9, 9), x=0, y=0, z=0).transform
            before = len(t.volume.cells())
            t.volume.cut((4, -4, 4), 3, shape)
            sizes[shape] = before - len(t.volume.cells())
        self.assertGreater(sizes['cube'], sizes['sphere'])
        self.assertGreater(sizes['sphere'], sizes['diamond'])
        with self.assertRaises(ValueError):
            make_scene().obj().create(sprite=block(), x=0, y=0, z=0).transform.volume.cut((0, 0, 0), 1, 'torus')

    def test_cut_keeps_rotated_cells_in_place(self):
        t = make_scene().obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0, rotation=45).transform
        before = t.volume.cells()
        target = sorted(before)[len(before) // 2]
        self.assertTrue(t.volume.cut(target, 1))
        after = t.volume.cells()
        self.assertIn(len(before) - len(after), (1, 2))
        self.assertLessEqual(len(after - before), 1)

    def test_cut_keeps_turned_cells_in_place(self):
        t = make_scene().obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0).transform
        t.turn('y', 'z', 40)
        before = t.volume.cells()
        self.assertTrue(t.volume.cut(sorted(before)[3], 1))
        self.assertLessEqual(len(t.volume.cells() - before), 1)

    def test_cut_everything_leaves_an_empty_object(self):
        t = make_scene().obj().create(sprite=block(), x=0, y=0, z=0).transform
        self.assertTrue(t.volume.cut((1, 0, 1), 12, 'cube'))
        self.assertEqual(t.volume.cells(), set())

    def test_flat_objects_cut_like_the_plane_version(self):
        t = make_scene().obj().create('ab\ncd', 1, 2, z=3).transform
        self.assertTrue(t.volume.cut((1, 2, 3)))
        self.assertEqual(t.text, ' b\ncd')

    def test_cutpoints_takes_several_points(self):
        t = make_scene().obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0).transform
        self.assertTrue(t.volume.cutpoints([(0, 0, 0), (2, -2, 2)], 1))
        self.assertEqual(len(t.volume.cells()), 25)


class SplitTests(unittest.TestCase):
    def test_split_separates_disconnected_layers(self):
        sc = make_scene()
        parent = sc.obj().create(sprite=sprite_mod.sprite(['##\n##', '', '##\n##'], axes=('z',)), x=4, y=2, z=0)
        before = parent.transform.volume.cells()
        got = []
        parent.transform.volume.split(lambda parts: got.extend(parts))
        self.assertEqual(len(got), 2)
        self.assertEqual(set().union(*[p.transform.volume.cells() for p in got]), before)
        self.assertEqual(sorted(p.transform.z for p in got), [0, 2])

    def test_connected_objects_stay_whole(self):
        sc = make_scene()
        parent = sc.obj().create(sprite=block(), x=0, y=0, z=0)
        called = []
        parent.transform.volume.split(lambda parts: called.append(parts))
        self.assertEqual(called, [[parent]])

    def test_diagonal_flag(self):
        sc = make_scene()
        layers = ['#.\n..', '..\n.#']
        spr = sprite_mod.sprite([row.replace('.', ' ') for row in layers], axes=('z',))
        parts = []
        sc.obj().create(sprite=spr, x=0, y=0, z=0).transform.volume.split(lambda p: parts.extend(p), diagonal=True)
        self.assertEqual(len(parts), 1)
        parts = []
        sc.obj().create(sprite=spr, x=0, y=0, z=0).transform.volume.split(lambda p: parts.extend(p), diagonal=False)
        self.assertEqual(len(parts), 2)

    def test_split_at_cuts_along_walls(self):
        sc = make_scene()
        parent = sc.obj().create(sprite=block(3, 3, 3), x=0, y=0, z=0)
        before = parent.transform.volume.cells()
        walls = {c for c in parent.transform._sprite.cells if c[0] == 1}
        got = []
        parent.transform.volume.split_at(walls, lambda parts: got.extend(parts))
        self.assertEqual(len(got), 2)
        self.assertEqual(sorted([len(p.transform.volume.cells()) for p in got]), [9, 18])
        self.assertEqual(set().union(*[p.transform.volume.cells() for p in got]), before)

    def test_split_at_without_walls_does_nothing(self):
        sc = make_scene()
        parent = sc.obj().create(sprite=block(), x=0, y=0, z=0)
        called = []
        parent.transform.volume.split_at([(40, 40, 40)], lambda parts: called.append(parts))
        self.assertEqual(called, [[parent]])

    def test_split_rotated_pieces_land_in_place(self):
        sc = make_scene()
        spr = sprite_mod.sprite(['###\n###\n###', '', '###\n###\n###'], axes=('z',))
        parent = sc.obj().create(sprite=spr, x=0, y=0, z=0, rotation=30)
        before = parent.transform.volume.cells()
        got = []
        parent.transform.volume.split(lambda parts: got.extend(parts))
        after = set().union(*[p.transform.volume.cells() for p in got])
        self.assertEqual(len(got), 2)
        self.assertLessEqual(len(after ^ before), 4)

    def test_split_hands_velocity_to_the_pieces(self):
        sc = make_scene()
        parent = sc.obj().create(sprite=sprite_mod.sprite(['##\n##', '', '##\n##'], axes=('z',)), x=20, y=5, z=0, dynamic=True)
        parent.physics.vel = (3, 1, 2)
        got = []
        parent.transform.volume.split(lambda parts: got.extend(parts))
        self.assertEqual(len(got), 2)
        for part in got:
            self.assertEqual(part.physics.vel, (3.0, 1.0, 2.0))

    def test_flat_objects_split_like_the_plane_version(self):
        sc = make_scene()
        parent = sc.obj().create('a b', 10, 2)
        got = []
        parent.transform.volume.split(lambda parts: got.extend(parts))
        self.assertEqual(sorted(p.transform.text for p in got), ['a', 'b'])


if __name__ == '__main__':
    unittest.main()

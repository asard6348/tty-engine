import unittest

from ttyengine.ascii_styler import Styler
from ttyengine.scene import Scene


class UniversalTest(unittest.TestCase):
    def test_a_new_scene_starts_clean(self):
        sc = Scene()
        self.assertEqual((tuple(sc.physics.gravity), sc.physics.drag, sc.physics.solidaxes), ((0, 0), 1, ()))
        body = sc.obj().create('#', 0, 0, dynamic=True)
        self.assertEqual((body.physics.friction, body.physics.bounciness), (0, 0))

    def test_camera_move_covers_the_same_distance_at_every_heading(self):
        sc = Scene()
        for yaw in (0, 37, 90, 180):
            for axis in ('right', 'forward'):
                sc.camera.aim(yaw)
                sc.camera.transform.pos = (0, 0, 0)
                sc.camera.move(**{axis: 4})
                x, _, z = sc.camera.transform.pos
                self.assertAlmostEqual((x * sc.aspect) ** 2 + z ** 2, 16)

    def test_queries_share_selection_rules(self):
        sc = Scene()
        near = sc.obj().create('#', 2, 0, z=0)
        far = sc.obj().create('#', 6, 0, z=0)
        for rule in (far, [far], lambda o: o is far):
            self.assertIs(sc.raycast((0, -0.5, 0), (1, 0, 0), where=rule).obj, far)
            self.assertEqual(sc.overlap((4, -0.5, 0), 5, where=rule), [far])
        self.assertEqual(sc.overlap((4, -0.5, 0), 5, ignore=near), [far])
        self.assertEqual(sc.overlap((4, -0.5, 0), 5, where=[]), [])
        self.assertIsNotNone(sc.pathfind((0, 0, 0), (6, 0, 0), where=near))

    def test_a_body_keeps_its_speed_along_a_wall_on_a_solid_axis(self):
        sc = Scene()
        sc.physics.solidaxes = ('z',)
        for x in range(-2, 16):
            sc.obj().create('#', x, 0, z=4, dynamic=False)
        body = sc.obj().create('#', 0, 0, z=0, dynamic=True)
        for _ in range(12):
            body.physics.xvel = 0.5
            body.physics.zvel = 0.5
            sc.tick()
        self.assertEqual(body.transform.z, 3)
        self.assertAlmostEqual(body.transform.x, 6)

    def test_a_body_slides_down_a_ramp_on_a_solid_axis(self):
        sc = Scene()
        sc.physics.solidaxes = ('z',)
        sc.physics.gravity = (0, 0, -0.02)
        layers = [''.join('#' if x // 2 >= h else ' ' for x in range(40)) for h in range(20)]
        sc.obj().create(None, 0, 0, z=0, sprite=Styler.sprite(layers), dynamic=False)
        body = sc.obj().create('#', 20, 0, z=16, dynamic=True)
        for _ in range(80):
            sc.tick()
        self.assertLess(body.transform.x, 18)

    def test_a_joint_holds_its_offset_on_solid_axes(self):
        sc = Scene()
        sc.axes = 4
        sc.physics.solidaxes = ('z', 'w')
        first = sc.obj().create('#', 0, 0, z=0, w=0, dynamic=True)
        second = sc.obj().create('#', 3, 0, z=2, w=1, dynamic=True)
        first.set('joint')
        first.joint.attach(second, 'rod')
        first.physics.wvel = 0.6
        for _ in range(10):
            sc.tick()
        self.assertGreater(first.transform.w, 1)
        self.assertAlmostEqual(second.transform.w - first.transform.w, 1)

    def test_pathfinding_covers_every_axis(self):
        sc = Scene()
        sc.axes = 5
        path = sc.pathfind((0, 0, 0), (4, 0, 0, 1, 1), diagonal=False)
        self.assertEqual((path[0], path[-1]), ((0, 0, 0, 0, 0), (4, 0, 0, 1, 1)))

    def test_large_movers_do_not_cut_corners(self):
        sc = Scene()
        sc.obj().create('#', 2, 1, z=0)
        path = sc.pathfind((0, 0, 0), (3, 3, 0), size=(2, 2, 1), margin=2)
        for a, b in zip(path, path[1:]):
            for k in range(3):
                x, y, z = [a[i] + (b[i] - a[i] if i == k else 0) for i in range(3)]
                self.assertFalse(x <= 2 < x + 2 and y <= 1 < y + 2 and z == 0)

    def test_centred_pathfinding(self):
        path = Scene().pathfind((5, 1, 0), (9, 1, 0), size=(3, 1, 1), flat=True, center=True)
        self.assertEqual((path[0], path[-1]), ((5, 1, 0), (9, 1, 0)))

    def test_place_aligns_text_and_billboards(self):
        sc = Scene()
        for billboard in (False, True):
            o = sc.obj().create(' o \n/|\\', 0, 0, billboard=billboard)
            o.transform.volume.place((10, 3, 2))
            self.assertEqual(o.transform.volume.extent()[0], (10, 3, 2))
            o.transform.volume.place((10, 3, 2), align=(0, -1))
            centre, half = o.transform.volume.extent()
            self.assertEqual(centre[1] - half[1], 3)

    def test_a_z_rotation_kept_in_turns_can_be_reset(self):
        sc = Scene()
        t = sc.obj().create('##', 0, 0, z=0).transform
        t._turn((0, 1), 40, 'xyrotation')
        saved = t.turns
        t.turns = saved
        self.assertEqual(t.turns, saved)
        t.turns = {}
        self.assertEqual(t.spun(), [])


if __name__ == '__main__':
    unittest.main()

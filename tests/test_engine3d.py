import os
import json
import struct
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from test_holefill import depths
from test_projection import make_scene, shown
from ttyengine import mesh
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


class ModelAndPathTests(unittest.TestCase):
    def test_obj_model_becomes_a_shell_or_solid(self):
        shell = Styler.model(CUBE, size=8, progressive=False)
        full = Styler.model(CUBE, size=8, filled=True, progressive=False)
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


class SolidAxisTests(unittest.TestCase):
    def test_pressing_into_a_wall_along_z_does_not_shift_sideways(self):
        sc = make_scene()
        sc.physics.solidaxes = ('z',)
        sc.physics.gravity = (0, 0, 0)
        wall = sc.obj().create(None, -6, 7, z=-2, sprite=Styler.sprite(['\n'.join(['#' * 12] * 7)] * 3))
        wall.add('physics', dynamic=False)
        body = sc.obj().create(None, 4, 2, z=-6, sprite=Styler.sprite(['###']))
        mover = body.add('physics', mass=1, bounciness=0, friction=0, slope=False)
        for _ in range(60):
            mover.xvel, mover.yvel, mover.zvel = 0, 0, 0.07
            sc.tick()
            self.assertEqual(body.transform.x, 4)
            self.assertLessEqual(body.transform.z, -3)
        self.assertGreater(body.transform.z, -3.1)


def triangle_glb(material, extensions=()):
    points = struct.pack('<9f', 0, 0, 0, 4, 0, 0, 0, 4, 0)
    doc = {'asset': {'version': '2.0'}, 'extensionsRequired': list(extensions),
           'buffers': [{'byteLength': len(points)}],
           'bufferViews': [{'buffer': 0, 'byteLength': len(points)}],
           'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3'}],
           'materials': [material],
           'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'material': 0}]}],
           'nodes': [{'mesh': 0, 'scale': [1, 2, 1]}], 'scenes': [{'nodes': [0]}]}
    text = json.dumps(doc).encode()
    text += b' ' * (-len(text) % 4)
    body = struct.pack('<II', len(text), 0x4E4F534A) + text + struct.pack('<II', len(points), 0x004E4942) + points
    return struct.pack('<4sII', b'glTF', 2, 12 + len(body)) + body


class ModelFormatTests(unittest.TestCase):
    RED = {'pbrMetallicRoughness': {'baseColorFactor': [1, 0, 0, 1]}}

    def test_glb_applies_node_transforms_and_colors(self):
        points, faces = mesh.parse(triangle_glb(self.RED))
        self.assertEqual(points[2], (0, 8, 0))
        self.assertEqual(faces[0][3], (255, 0, 0))

    def test_compressed_glb_is_refused(self):
        with self.assertRaises(ValueError):
            mesh.parse(triangle_glb(self.RED, ['KHR_draco_mesh_compression']))

    def test_stl_ply_and_off_read_the_same_triangle(self):
        stl = bytes(80) + struct.pack('<I12fH', 1, 0, 0, 1, 0, 0, 0, 4, 0, 0, 0, 4, 0, 0)
        head = ('ply\nformat binary_little_endian 1.0\nelement vertex 3\nproperty float x\nproperty float y\n'
                'property float z\nelement face 1\nproperty list uchar int vertex_indices\nend_header\n')
        ply = head.encode() + struct.pack('<9fB3i', 0, 0, 0, 4, 0, 0, 0, 4, 0, 3, 0, 1, 2)
        off = 'OFF\n3 1 0\n0 0 0\n4 0 0\n0 4 0\n3 0 1 2\n'
        for source in (stl, ply, off):
            points, faces = mesh.parse(source)
            self.assertEqual(points, [(0, 0, 0), (4, 0, 0), (0, 4, 0)])
            self.assertEqual(faces[0][:3], (0, 1, 2))
            self.assertGreater(len(Styler.model(source, size=8, up='z', progressive=False)), 0)


if __name__ == '__main__':
    unittest.main()

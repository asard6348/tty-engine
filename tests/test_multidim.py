import os
import struct
import tempfile
import unittest
import zlib

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from ttyengine import ascii_styler
from ttyengine import scene as scene_mod
from ttyengine import sprite as sprite_mod

Shapes = ascii_styler.Shapes
Styler = ascii_styler.Styler


def png_file(directory, width, height, pixel):
    raw = b''.join(b'\x00' + b''.join(bytes(pixel(x, y)) for x in range(width)) for y in range(height))

    def chunk(kind, data):
        body = kind + data
        return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xffffffff)

    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    path = os.path.join(directory, 'texture.png')
    with open(path, 'wb') as handle:
        handle.write(data)
    return path


def make_object(text='a', **kwargs):
    sc = scene_mod.Scene()
    sc.canvas.width, sc.canvas.height, sc.view.width, sc.view.height = 60, 20, 60, 20
    return sc.obj().create(text, 0, 0, **kwargs).transform


def layer_cells(sp, z):
    return {(c, r) for (c, r, k), cell in sp.cells.items() if k == z}


class MergeTests(unittest.TestCase):
    def test_stedges_still_merge_to_a_string(self):
        t = make_object()
        found = t.merge('ab\ncd', ('X', 1, 0))
        self.assertIsInstance(found, str)
        self.assertEqual(found, t.merge('ab\ncd', ('X', 1, 0, 0)))

    def test_textured_sprites_merge_into_one_sprite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = png_file(directory, 8, 4, lambda x, y: (200, 40 * y, 255 - 30 * x))
            texture = Styler.image(path, width=8, shades='#', color=True, progressive=False)
        flat = Styler.rotate(texture, xrotation=0)
        wall = Styler.rotate(texture, yrotation=90)
        slant = Styler.rotate(texture, yrotation=45)
        self.assertIsInstance(wall, sprite_mod.sprite)
        t = make_object()
        merged = t.merge(flat, wall, slant)
        self.assertIsInstance(merged, sprite_mod.sprite)
        self.assertEqual(merged.axes, wall.axes)
        self.assertGreaterEqual(len(merged), len(wall))
        self.assertGreaterEqual(merged.size[2], wall.size[2])
        self.assertTrue(all(cell[1] for cell in merged.cells.values()))

    def test_sprites_are_centred_on_every_axis(self):
        a = sprite_mod.sprite(('###', '###', '###'))
        b = sprite_mod.sprite(('#', '#', '#', '#', '#'))
        merged = make_object().merge(a, b)
        self.assertEqual(merged.size[2], 5)
        z = {k for (c, r, k) in merged.cells}
        self.assertEqual(z, {0, 1, 2, 3, 4})
        self.assertEqual({k for (c, r, k) in merged.cells if (c, r) == (1, 0)}, {0, 1, 2, 3, 4})
        self.assertEqual({k for (c, r, k) in merged.cells if (c, r) == (0, 0)}, {1, 2, 3})

    def test_center_false_keeps_origins(self):
        a = sprite_mod.sprite(('#', '#', '#'))
        b = sprite_mod.sprite(('@@', '@@'))
        merged = make_object().merge(a, b, center=False)
        self.assertEqual(merged.cells[(0, 0, 0)][0], '@')
        self.assertEqual(merged.cells[(0, 0, 2)][0], '#')
        self.assertEqual(merged.cells[(1, 0, 1)][0], '@')
        self.assertNotIn((1, 0, 2), merged.cells)

    def test_flat_layer_joins_a_sprite_mid_depth(self):
        deep = sprite_mod.sprite(('##', '##', '##', '##', '##'))
        merged = make_object().merge(deep, 'X')
        self.assertEqual(merged.cells[(1, 0, 2)][0], 'X')
        self.assertEqual(merged.cells[(1, 0, 1)][0], '#')

    def test_depth_offsets_on_tuples_and_keywords(self):
        t = make_object()
        by_tuple = t.merge('ab', ('X', 0, 0, 3))
        self.assertEqual(by_tuple.size[2], 4)
        self.assertEqual(by_tuple.cells[(1, 0, 3)][0], 'X')
        by_keyword = t.merge('ab', 'X', dz=3)
        self.assertEqual(by_keyword.cells, by_tuple.cells)

    def test_higher_axes_merge_to_nested_sprites(self):
        a = sprite_mod.sprite((('a', 'b'), ('c', 'd')), axes=('z', 'w'))
        b = sprite_mod.sprite(('x', 'y', 'z'), axes='w')
        merged = make_object().merge(a, b, center=False)
        self.assertEqual(merged.axes, (2, 3))
        self.assertEqual(merged.size, (1, 1, 2, 3))
        self.assertEqual(merged.cells[(0, 0, 0, 0)][0], 'x')
        self.assertEqual(merged.cells[(0, 0, 1, 1)][0], 'd')

    def test_steps_of_the_first_sprite_are_kept(self):
        a = sprite_mod.sprite(('#', '#'), step=2)
        b = sprite_mod.sprite(('@', '@', '@'))
        merged = make_object().merge(a, b, center=False)
        self.assertEqual(merged.steps, (2,))

    def test_single_sprite_merges_into_the_objects_own_sprite(self):
        own = sprite_mod.sprite(('##', '##'))
        t = make_object(sprite=own)
        merged = t.merge(('@', 0, 0, 5), center=False)
        self.assertIsInstance(merged, sprite_mod.sprite)
        self.assertEqual(merged.cells[(0, 0, 5)][0], '@')
        self.assertEqual(merged.cells[(0, 0, 0)][0], '#')

    def test_unknown_keywords_are_rejected(self):
        t = make_object()
        for bad in ({'dq': 1}, {'dx2': 1}, {'z': 1}):
            with self.assertRaises(TypeError):
                t.merge('a', 'b', **bad)

    def test_empty_layers_give_empty_text(self):
        t = make_object()
        self.assertEqual(t.merge(sprite_mod.sprite(''), sprite_mod.sprite('')), '')

    def test_flat_result_collapses_to_text(self):
        a = sprite_mod.sprite(('ab',))
        merged = make_object().merge(a, ('c', 0, 1))
        self.assertIsInstance(merged, str)

    def test_merged_sprite_can_be_assigned(self):
        a = sprite_mod.sprite(('#', '#', '#'))
        t = make_object()
        t.sprite = t.merge(a, sprite_mod.sprite(('@@', '@@')))
        self.assertEqual(t.sprite.rank, 3)


class ShapeTests(unittest.TestCase):
    def test_two_dimensional_shapes_are_unchanged(self):
        self.assertEqual(Shapes.block(4, 3, char='#'), '####\n#  #\n####')
        self.assertEqual(Shapes.block(4, 3, char='#', filled=True), '####\n####\n####')
        self.assertEqual(Shapes.circle(1, 'o', True), ' ooo \nooooo\n ooo ')
        self.assertEqual(Shapes.line(3, '-'), '---')
        self.assertIsInstance(Shapes.ellipse(3, 2), str)
        self.assertEqual(Shapes.ellipse((3, 2)), Shapes.ellipse(3, 2))
        self.assertEqual(Shapes.block((4, 3), char='#'), Shapes.block(4, 3, char='#'))

    def test_block_filled_and_surface(self):
        solid = Shapes.block((3, 4, 4), char='#', filled=True)
        shell = Shapes.block((3, 4, 4), char='#', filled=True, surface=True)
        edges = Shapes.block((3, 4, 4), char='#')
        self.assertEqual((solid.rank, solid.size), (3, (6, 4, 4)))
        self.assertEqual((len(solid), len(shell), len(edges)), (96, 80, 40))
        self.assertLess(set(edges.cells), set(shell.cells))
        self.assertLess(set(shell.cells), set(solid.cells))
        self.assertEqual(layer_cells(shell, 0), layer_cells(solid, 0))
        self.assertEqual(len(layer_cells(shell, 1)), 16)
        self.assertEqual(len(layer_cells(edges, 0)), 16)
        self.assertEqual(len(layer_cells(edges, 1)), 4)

    def test_block_sizes_are_world_units(self):
        cube = Shapes.block((10, 10, 10), char='#')
        self.assertEqual(cube.size, (20, 10, 10))
        self.assertEqual(cube.steps, (1,))
        self.assertEqual(Shapes.block((10, 10, 10), char='#', aspect=1.0).size, (10, 10, 10))
        self.assertEqual(Shapes.block((10, 10, 10), char='#', step=2).size, (20, 10, 5))

    def test_cube_wireframe_has_only_edges(self):
        cube = Shapes.block((5, 5, 5), char='#', aspect=1.0)
        self.assertEqual(len(cube), 12 * 3 + 8)
        for c, r, z in cube.cells:
            self.assertGreaterEqual(sum([v in (0, 4) for v in (c, r, z)]), 2)
        self.assertNotIn((2, 2, 0), cube.cells)
        self.assertNotIn((2, 0, 2), cube.cells)
        self.assertIn((2, 0, 0), cube.cells)
        thick = Shapes.block((9, 9, 9), char='#', aspect=1.0, thickness=2)
        self.assertNotIn((4, 4, 0), thick.cells)
        self.assertIn((1, 1, 4), thick.cells)

    def test_hypercube_wireframe_keeps_one_dimensional_edges(self):
        cube = Shapes.block((4, 4, 4, 4), char='#', aspect=1.0)
        self.assertEqual(len(cube), 32 * 2 + 16)

    def test_surface_without_filled_changes_nothing(self):
        self.assertEqual(Shapes.block((5, 4, 3), char='#', surface=True).cells,
                         Shapes.block((5, 4, 3), char='#').cells)

    def test_sphere_nesting_and_symmetry(self):
        solid = Shapes.circle(3, 'o', True, dims=3)
        shell = Shapes.circle(3, 'o', True, surface=True, dims=3)
        edges = Shapes.circle(3, 'o', False, dims=3)
        self.assertEqual(solid.size, (13, 7, 7))
        self.assertLess(set(shell.cells), set(solid.cells))
        self.assertEqual(set(edges.cells), set(shell.cells))
        self.assertNotIn((6, 3, 3), shell.cells)
        self.assertIn((6, 3, 3), solid.cells)
        for c, r, z in solid.cells:
            self.assertIn((12 - c, 6 - r, 6 - z), solid.cells)
        flat = sprite_mod.sprite(Shapes.circle(3, 'o', True))
        self.assertEqual(layer_cells(solid, 3), {(c, r) for c, r in flat.cells})

    def test_sphere_shell_is_watertight(self):
        solid = Shapes.circle(4, 'o', True, dims=3)
        shell = Shapes.circle(4, 'o', True, surface=True, dims=3)
        inside = set(solid.cells) - set(shell.cells)
        for c, r, z in inside:
            for axis in range(3):
                for gap in (-1, 1):
                    near = [c, r, z]
                    near[axis] += gap
                    self.assertIn(tuple(near), solid.cells)

    def test_thickness_grows_the_shell(self):
        thin = Shapes.block((9, 9, 9), char='#', filled=True, surface=True, thickness=1, aspect=1.0)
        thick = Shapes.block((9, 9, 9), char='#', filled=True, surface=True, thickness=2, aspect=1.0)
        self.assertEqual((len(thin), len(thick)), (729 - 343, 729 - 125))
        full = Shapes.block((4, 4, 4), char='#', filled=True, surface=True, thickness=2, aspect=1.0)
        self.assertEqual(len(full), 64)

    def test_ellipsoid_is_a_real_surface(self):
        sphere = Shapes.ellipse((6, 6, 6), char='o', aspect=1.0)
        shell = Shapes.ellipse((6, 6, 6), char='o', filled=True, surface=True, aspect=1.0)
        solid = Shapes.ellipse((6, 6, 6), char='o', filled=True, aspect=1.0)
        self.assertEqual(sphere.cells, shell.cells)
        self.assertLess(set(sphere.cells), set(solid.cells))
        self.assertNotIn((6, 6, 6), sphere.cells)
        self.assertIn((12, 6, 6), sphere.cells)
        for axis in range(3):
            lines = {tuple(v for k, v in enumerate(cell) if k != axis) for cell in sphere.cells}
            self.assertGreater(len(lines), 100)
        off_planes = [cell for cell in sphere.cells if 6 not in cell]
        self.assertGreater(len(off_planes), len(sphere) // 2)
        thick = Shapes.ellipse((6, 6, 6), char='o', thickness=2, aspect=1.0)
        self.assertGreater(len(thick), len(sphere))

    def test_diamond_wireframe_is_made_of_edges(self):
        octa = Shapes.diamond(3, dims=3, aspect=1.0)
        self.assertTrue(all(3 in cell for cell in octa.cells))
        self.assertIn((6, 3, 3), octa.cells)

    def test_flat_shapes_keep_their_outline(self):
        disc = Shapes.ellipse((5, 4, 0), char='o', aspect=1.0)
        flat = Shapes.ellipse(5, 4, 'o')
        self.assertEqual({(c, r) for c, r, z in disc.cells}, {(c, r) for c, r in sprite_mod.sprite(flat).cells})

    def test_ellipse_with_per_axis_radii(self):
        sp = Shapes.ellipse((6, 5, 4), char='o', filled=True, aspect=1.0)
        self.assertEqual(sp.size, (13, 11, 9))
        flat = Shapes.ellipse((4, 3, 0), char='o', filled=True, aspect=1.0)
        self.assertEqual(flat.size, (9, 7, 1))
        self.assertEqual(len(flat), len(sprite_mod.sprite(Shapes.ellipse(4, 3, 'o', True)).cells))

    def test_diamond_is_an_octahedron(self):
        sp = Shapes.diamond(2, filled=True, dims=3)
        self.assertEqual(sp.size, (9, 5, 5))
        self.assertIn((4, 2, 2), sp.cells)
        self.assertIn((0, 2, 2), sp.cells)
        self.assertIn((4, 0, 2), sp.cells)
        self.assertIn((4, 2, 0), sp.cells)
        self.assertNotIn((0, 0, 0), sp.cells)

    def test_pyramid(self):
        sp = Shapes.triangle(4, (7, 5), filled=True, aspect=1.0)
        self.assertEqual(sp.size, (7, 4, 5))
        self.assertEqual(len([k for k in sp.cells if k[:2] == (3, 0)]), 1)
        self.assertEqual(len(layer_cells(sp, 2)), 1 + 3 + 5 + 7)
        down = Shapes.triangle(4, (7, 5), filled=True, direction='down', aspect=1.0)
        self.assertEqual({(c, 3 - r, z) for c, r, z in down.cells}, set(sp.cells))
        self.assertEqual(Shapes.triangle(4, dims=3, filled=True).rank, 3)
        self.assertEqual(Shapes.triangle(4, (7, 5)).size, (13, 4, 5))

    def test_pyramid_wireframe(self):
        sp = Shapes.triangle(5, (9, 9), aspect=1.0)
        self.assertEqual(sp.size, (9, 5, 9))
        self.assertIn((4, 0, 4), sp.cells)
        self.assertIn((0, 4, 0), sp.cells)
        self.assertIn((8, 4, 8), sp.cells)
        self.assertIn((4, 4, 0), sp.cells)
        self.assertNotIn((4, 4, 4), sp.cells)
        self.assertNotIn((4, 2, 0), sp.cells)
        self.assertEqual(len(layer_cells(sp, 0)), 9)
        solid = Shapes.triangle(5, (9, 9), aspect=1.0, filled=True)
        shell = Shapes.triangle(5, (9, 9), aspect=1.0, filled=True, surface=True)
        self.assertLess(set(sp.cells), set(shell.cells))
        self.assertLess(set(shell.cells), set(solid.cells))

    def test_every_shape_uses_world_units(self):
        shapes = {
            'block': Shapes.block((10, 10, 10), char='#', filled=True),
            'ellipse': Shapes.ellipse((5, 5, 5), char='o', filled=True),
            'circle': Shapes.circle(5, 'o', True, dims=3),
            'diamond': Shapes.diamond(5, dims=3, filled=True),
            'pyramid': Shapes.triangle(10, (10, 10), filled=True),
            'line': Shapes.line(10, '#', 10, axis='z'),
        }
        for name, sp in shapes.items():
            width, height, depth = sp.size
            self.assertAlmostEqual(width / height, 2, delta=0.25, msg=name)
            self.assertAlmostEqual(depth / height, 1, delta=0.25, msg=name)
        self.assertEqual(Shapes.ellipse((5, 5, 5), char='o', filled=True).cells,
                         Shapes.circle(5, 'o', True, dims=3).cells)
        self.assertEqual(Shapes.ellipse((5, 5, 5), char='o', filled=True, step=2).size, (21, 11, 5))

    def test_four_dimensions(self):
        sp = Shapes.circle(2, 'o', True, surface=True, dims=4)
        self.assertEqual((sp.rank, sp.axes), (4, (2, 3)))
        solid = Shapes.circle(2, 'o', True, dims=4)
        self.assertLess(len(sp), len(solid))
        named = Shapes.block((3, 3, 2, 2), char='#', filled=True, axes=('z', 'a4'))
        self.assertEqual(named.axes, (2, 4))

    def test_steps_scale_default_extents(self):
        a = Shapes.circle(4, 'o', True, dims=3, step=1)
        b = Shapes.circle(4, 'o', True, dims=3, step=2)
        self.assertEqual((a.size[2], b.size[2]), (9, 5))
        self.assertEqual(b.steps, (2,))

    def test_line_along_extra_axes(self):
        sp = Shapes.line(4, '#', 2, axis='z')
        self.assertEqual((sp.size, len(sp)), ((4, 2, 4), 32))
        self.assertEqual(Shapes.line(4, '#', 2, axis='z', aspect=1.0).size, (2, 2, 4))
        self.assertEqual(Shapes.line(6, '#', axis='z', step=2).size, (2, 1, 3))
        self.assertEqual(Shapes.line(3, '-', axis='x'), Shapes.line(3, '-'))
        self.assertEqual(Shapes.line(3, '-', axis='y'), Shapes.line(3, '-', vertical=True))
        self.assertEqual(Shapes.line(2, axis='w').axes, (3,))

    def test_every_shape_defaults_to_the_full_block(self):
        flat = (Shapes.ellipse(3, 2), Shapes.circle(2), Shapes.block(4, 3), Shapes.triangle(3), Shapes.diamond(2),
                Shapes.line(3), Shapes.line(3, vertical=True))
        for text in flat:
            self.assertEqual(set(text) - {' ', '\n'}, {'█'})
        deep = (Shapes.ellipse((3, 3, 3)), Shapes.circle(2, dims=3), Shapes.block((3, 3, 3)),
                Shapes.triangle(3, (3, 3)), Shapes.diamond(2, dims=3), Shapes.line(3, axis='z'))
        for sp in deep:
            self.assertEqual({cell[0] for cell in sp.cells.values()}, {'█'})

    def test_invalid_arguments(self):
        for bad in (lambda: Shapes.ellipse(3), lambda: Shapes.ellipse((3, 4), 4), lambda: Shapes.ellipse((3,)),
                    lambda: Shapes.block((3, 3, 3), 3), lambda: Shapes.block(()), lambda: Shapes.circle(3, dims=1),
                    lambda: Shapes.circle(3, dims=3, step=0), lambda: Shapes.circle(3, dims=4, step=(1, 1, 1)),
                    lambda: Shapes.circle(400, dims=4)):
            with self.assertRaises(ValueError):
                bad()

    def test_shapes_work_through_the_session_styler(self):
        styler = Styler()
        sp = styler.shapes.block((3, 3, 3), char='#', filled=True, aspect=1.0)
        make_object(sprite=sp)
        self.assertEqual(len(sp), 27)

    def test_shape_merges_with_a_rotated_texture(self):
        box = Shapes.block((5, 3, 3), char='#', filled=True)
        wall = Styler.rotate('@@@@\n@@@@', yrotation=90)
        merged = make_object().merge(box, wall)
        self.assertIsInstance(merged, sprite_mod.sprite)
        self.assertGreaterEqual(len(merged), len(box))


class UniformTests(unittest.TestCase):
    def test_default_keeps_thin_sides(self):
        self.assertEqual(Shapes.block(8, 4, char='#'), '########\n#      #\n#      #\n########')
        self.assertEqual(Shapes.block(8, 4, char='#', uniform=False), Shapes.block(8, 4, char='#'))

    def test_block_sides_follow_the_aspect(self):
        self.assertEqual(Shapes.block(8, 4, char='#', uniform=True), '########\n##    ##\n##    ##\n########')
        thick = Shapes.block(12, 6, char='#', thickness=2, uniform=True).splitlines()
        self.assertEqual(thick[2], '####    ####')
        self.assertEqual(thick[1], '############')
        square = Shapes.block(8, 4, char='#', aspect=1.0, uniform=True)
        self.assertEqual(square, Shapes.block(8, 4, char='#', aspect=1.0))

    def test_round_shapes_get_wider_sides(self):
        rows = Shapes.ellipse(9, 4, 'o', uniform=True).splitlines()
        self.assertEqual(rows[4], 'oo               oo')
        self.assertEqual(Shapes.ellipse(9, 4, 'o').splitlines()[4], 'o                 o')
        self.assertEqual(Shapes.circle(5, 'o', uniform=True).splitlines()[5], 'oo                 oo')
        self.assertEqual(Shapes.circle(5, 'o', uniform=True), Shapes.ellipse(10, 5, 'o', uniform=True))
        self.assertEqual(Shapes.circle(5, 'o', filled=True, uniform=True), Shapes.circle(5, 'o', filled=True))

    def test_triangle_and_diamond_sides(self):
        rows = Shapes.triangle(7, None, '^', uniform=True).splitlines()
        self.assertEqual(rows[3], '   ^^   ^^')
        self.assertEqual(rows[-1], '^' * 13)
        mid = Shapes.diamond(5, '<', uniform=True).splitlines()[5]
        self.assertEqual(mid, '<<                 <<')
        self.assertEqual(Shapes.diamond(5, '<').splitlines()[5], '<                   <')

    def test_vertical_lines_get_wider(self):
        self.assertEqual(Shapes.line(3, '#', 2, vertical=True, uniform=True), '####\n####\n####')
        self.assertEqual(Shapes.line(3, '#', 2, uniform=True), Shapes.line(3, '#', 2))
        self.assertEqual(Shapes.line(3, '#', 1, axis='y', uniform=True), '##\n##\n##')

    def test_multi_dimensional_edges_get_wider_sides(self):
        plain = Shapes.block((6, 6, 6), char='#')
        even = Shapes.block((6, 6, 6), char='#', uniform=True)
        self.assertEqual(plain.size, even.size)
        row = lambda sp, y: ''.join('#' if (x, y, 0) in sp.cells else '.' for x in range(sp.size[0]))
        self.assertEqual(row(plain, 1), '#..........#')
        self.assertEqual(row(even, 1), '##........##')
        self.assertEqual(row(even, 0), '#' * 12)
        self.assertLess(set(plain.cells), set(even.cells))

    def test_multi_dimensional_shells_get_thicker_sides(self):
        for build in (lambda **k: Shapes.circle(4, 'o', True, surface=True, dims=3, **k),
                      lambda **k: Shapes.diamond(4, 'o', True, surface=True, dims=3, **k),
                      lambda **k: Shapes.triangle(6, (6, 6), 'o', True, surface=True, **k),
                      lambda **k: Shapes.ellipse((4, 4, 4), char='o', filled=True, surface=True, **k)):
            self.assertGreaterEqual(len(build(uniform=True)), len(build()))
            self.assertLess(len(build(uniform=True)), len(build(thickness=3)))
        self.assertGreater(len(Shapes.circle(4, 'o', True, surface=True, dims=3, uniform=True)),
                           len(Shapes.circle(4, 'o', True, surface=True, dims=3)))

    def test_pyramid_wireframe_edges_get_wider(self):
        plain = Shapes.triangle(6, (6, 6))
        even = Shapes.triangle(6, (6, 6), uniform=True)
        self.assertLess(set(plain.cells), set(even.cells))

    def test_default_is_unchanged_for_every_shape(self):
        for build in (lambda **k: Shapes.block((4, 4, 4), char='#', **k), lambda **k: Shapes.ellipse((4, 4, 4), char='o', **k),
                      lambda **k: Shapes.triangle(5, (5, 5), **k), lambda **k: Shapes.diamond(3, dims=3, **k)):
            self.assertEqual(build(uniform=False).cells, build().cells)


class ScaleTests(unittest.TestCase):
    def test_two_dimensional_sprites_scale_like_text(self):
        text = '\x1b[31mab#\x1b[0m\n c  d\n#e#\x1b[32mf\x1b[0m'
        for x in (0.3, 0.5, 0.75, 1, 1.5, 2, 3):
            for y in (0.4, 1, 2.5):
                self.assertEqual(Styler.scale(sprite_mod.sprite(text), x, y).cells,
                                 sprite_mod.sprite(Styler.scale(text, x, y)).cells)

    def test_every_axis_follows_the_first_factor_by_default(self):
        sp = sprite_mod.sprite(('ab\ncd', 'ef\ngh'))
        big = Styler.scale(sp, 2)
        self.assertIsInstance(big, sprite_mod.sprite)
        self.assertEqual((big.size, len(big), big.axes, big.steps), ((4, 4, 4), 64, sp.axes, sp.steps))
        self.assertEqual(big.cells[(0, 0, 0)][0], 'a')
        self.assertEqual(big.cells[(3, 3, 3)][0], 'h')

    def test_depth_factors_by_position_and_name(self):
        sp = sprite_mod.sprite(('ab\ncd', 'ef\ngh'))
        self.assertEqual(Styler.scale(sp, 1, 1, 3).size, (2, 2, 6))
        self.assertEqual(Styler.scale(sp, 1, 1, z=3).cells, Styler.scale(sp, 1, 1, 3).cells)
        self.assertEqual(Styler.scale(sp, 2, 2, z=0.5).size, (4, 4, 1))

    def test_shrinking_keeps_visible_cells_and_styles(self):
        text = '\x1b[31m#\x1b[0m'
        sp = Styler.scale(sprite_mod.sprite((text,) * 4), 1, 1, 0.5)
        self.assertEqual(sp.size[2], 2)
        self.assertTrue(all(cell == ('#', '\x1b[31m') for cell in sp.cells.values()))

    def test_higher_axes(self):
        sp = sprite_mod.sprite((('a', 'b'), ('c', 'd')), axes=('z', 'w'))
        big = Styler.scale(sp, 1, 1, 2, 3)
        self.assertEqual((big.size, big.axes), ((1, 1, 4, 6), (2, 3)))
        self.assertEqual(Styler.scale(sp, 1, 1, w=2).size, (1, 1, 2, 4))

    def test_scaled_sprite_roundtrips(self):
        sp = Shapes.block((4, 3, 2), char='#', filled=True)
        back = Styler.scale(Styler.scale(sp, 2), 0.5)
        self.assertEqual(back.cells, sp.cells)

    def test_invalid_factors(self):
        sp = sprite_mod.sprite(('a', 'b'))
        for bad in (lambda: Styler.scale(sp, 1, 1, 0), lambda: Styler.scale(sp, 1, 1, 2, 2),
                    lambda: Styler.scale(sp, 1, 1, w=2), lambda: Styler.scale(sp, 1, 1, q=2),
                    lambda: Styler.scale(sp, 1, 1, float('inf')), lambda: Styler.scale('a', 1, 1, 2),
                    lambda: Styler.scale(sp, 1000, 1000, 1000)):
            with self.assertRaises(ValueError):
                bad()


if __name__ == '__main__':
    unittest.main()

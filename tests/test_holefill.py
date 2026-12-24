import os
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

from test_projection import make_scene, shown
from types import SimpleNamespace

from ttyengine import projection
from ttyengine.ascii_styler import Shapes, Styler


VIEW = (0, 0, 20, 20)


def gaps(found):
    out = set()
    for r, c in found:
        if (r, c + 2) in found and (r, c + 1) not in found:
            out.add((r, c + 1))
        if (r + 2, c) in found and (r + 1, c) not in found:
            out.add((r + 1, c))
    return out


def enclosed(found):
    return {(r, c) for r, c in gaps(found)
            if all(n in found for n in ((r, c - 1), (r, c + 1), (r - 1, c), (r + 1, c)))}


def sealed(found):
    rows = [r for r, _ in found]
    cols = [c for _, c in found]
    top, bottom, left, right = min(rows) - 1, max(rows) + 1, min(cols) - 1, max(cols) + 1
    seen = set()
    stack = [(top, left)]
    while stack:
        r, c = stack.pop()
        if (r, c) in seen or (r, c) in found or not (top <= r <= bottom and left <= c <= right):
            continue
        seen.add((r, c))
        stack.extend(((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)))
    return {(r, c) for r in range(top, bottom + 1) for c in range(left, right + 1)
            if (r, c) not in found and (r, c) not in seen}


def pieces(found):
    left = set(found)
    count = 0
    while left:
        count += 1
        stack = [left.pop()]
        while stack:
            r, c = stack.pop()
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    near = (r + dr, c + dc)
                    if near in left:
                        left.remove(near)
                        stack.append(near)
    return count


def veils(cells):
    count = 0
    for (r, c), held in cells.items():
        for a, b in (((r, c - 1), (r, c + 1)), ((r - 1, c), (r + 1, c)), ((r - 1, c - 1), (r + 1, c + 1)), ((r - 1, c + 1), (r + 1, c - 1))):
            if a in cells and b in cells and abs(cells[a][0] - cells[b][0]) < 3 and held[0] < min(cells[a][0], cells[b][0]) - 3:
                count += 1
                break
    return count


def depths(sc):
    taken = {}
    original = projection.depthbuffer.text

    def text(self, fade=None):
        taken['cells'] = dict(self.cells)
        return original(self, fade)

    projection.depthbuffer.text = text
    try:
        shown(sc)
    finally:
        projection.depthbuffer.text = original
    return taken.get('cells', {})


def build(sprite):
    sc = make_scene()
    sc.camera.lens.perspective = 50
    obj = sc.obj().create(None, 0, 0, sprite=sprite)
    return sc, obj


class RenderedHoleTests(unittest.TestCase):
    def test_unit_layers_swung_into_the_width_leave_no_gap(self):
        sc, _ = build(Styler.sprite(['a', 'b', 'c'], step=1))
        sc.camera.lens.perspective = 0
        sc.camera.transform.yrotation = 90
        found = shown(sc)
        self.assertEqual(found, {(11, 31): 'a', (11, 32): 'b', (11, 33): 'b', (11, 34): 'c', (11, 35): 'c'})

    def test_spaced_layers_stay_separate(self):
        sc, _ = build(Styler.sprite(['a', 'b', 'c'], step=2))
        sc.camera.lens.perspective = 0
        sc.camera.transform.yrotation = 90
        self.assertEqual(shown(sc), {(11, 31): 'a', (11, 35): 'b', (11, 39): 'c'})

    def test_unit_layers_swung_into_the_height_stay_as_they_were(self):
        sc, _ = build(Styler.sprite(['a', 'b', 'c'], step=1))
        sc.camera.lens.perspective = 0
        sc.camera.transform.xrotation = 90
        self.assertEqual(shown(sc), {(11, 31): 'a', (12, 31): 'b', (13, 31): 'c'})

    def test_flat_plane_has_no_holes_under_the_camera(self):
        plane = Shapes.block((12, 0.9, 8), char='#', filled=True)
        for turns in ((0, 70, 50), (0, 70, 0), (20, 55, 30), (40, 0, 50), (10, 85, 10)):
            sc, obj = build(plane)
            sc.camera.transform.xrotation, sc.camera.transform.yrotation, sc.camera.transform.zrotation = turns
            sc.camera.follow(obj)
            found = shown(sc)
            self.assertTrue(found)
            self.assertEqual(enclosed(found), set(), turns)
            self.assertLessEqual(len(gaps(found)), 2, turns)

    def test_turned_object_has_no_holes(self):
        plane = Shapes.block((12, 0.9, 8), char='#', filled=True)
        for turns in ((0, 70, 50), (40, 0, 50), (20, 55, 30)):
            sc, obj = build(plane)
            t = obj.transform
            t.xrotation, t.yrotation, t.zrotation = turns
            sc.camera.follow(obj)
            found = shown(sc)
            self.assertTrue(found)
            self.assertEqual(enclosed(found), set(), turns)
            self.assertLessEqual(len(gaps(found)), 4, turns)

    def test_solid_shapes_have_no_enclosed_holes(self):
        shapes = (Shapes.block((8, 8, 8), char='#', filled=True),
                  Shapes.circle(5, 'o', True, dims=3),
                  Shapes.triangle(8, (8, 8), filled=True))
        for shape in shapes:
            for turns in ((0, 70, 25), (20, 15, 50), (40, 45, 0), (10, 80, 80)):
                sc, obj = build(shape)
                sc.camera.transform.xrotation, sc.camera.transform.yrotation, sc.camera.transform.zrotation = turns
                sc.camera.follow(obj)
                found = shown(sc)
                self.assertEqual(enclosed(found), set(), turns)

    def test_hollow_shells_have_no_enclosed_holes(self):
        shells = (Shapes.ellipse((6, 6, 6)), Shapes.circle(9, dims=3), Shapes.block((10, 10, 10), filled=True, surface=True),
                  Shapes.triangle(10, (10, 10), filled=True, surface=True))
        for shell in shells:
            for turns in ((0, 0, 0), (20, 35, 0), (35, 60, 15), (10, 80, 40), (50, 20, 70), (25, 45, 45)):
                sc, obj = build(shell)
                sc.camera.transform.xrotation, sc.camera.transform.yrotation, sc.camera.transform.zrotation = turns
                sc.camera.follow(obj)
                self.assertEqual(enclosed(shown(sc)), set(), turns)

    def test_turned_shells_have_no_enclosed_holes(self):
        for turns in ((20, 35, 0), (10, 80, 40), (50, 20, 70)):
            sc, obj = build(Shapes.ellipse((6, 6, 6)))
            t = obj.transform
            t.xrotation, t.yrotation, t.zrotation = turns
            sc.camera.follow(obj)
            self.assertEqual(enclosed(shown(sc)), set(), turns)

    def test_spun_sphere_shell_has_no_sealed_holes(self):
        shell = Shapes.ellipse((20, 20, 20), filled=True, surface=True, uniform=True)
        for turns in ((40, 40, 40), (50, 50, 50), (60, 60, 60), (130, 130, 130)):
            sc, obj = build(shell)
            sc.camera.lens.perspective = 40
            t = obj.transform
            t.xrotation, t.yrotation, t.zrotation = turns
            sc.camera.follow(obj)
            self.assertEqual(sealed(shown(sc)), set(), turns)

    def test_sphere_shell_cell_count_stays_steady_while_spinning(self):
        shell = Shapes.ellipse((20, 20, 20), filled=True, surface=True, uniform=True)
        sc, obj = build(shell)
        sc.camera.lens.perspective = 40
        sc.camera.follow(obj)
        t = obj.transform
        counts = []
        for _ in range(36):
            t.xrotation += 10
            t.yrotation += 10
            t.zrotation += 10
            found = shown(sc)
            self.assertEqual(sealed(found), set())
            counts.append(len(found))
        self.assertLess(max(counts) - min(counts), 60)

    def test_text_objects_are_filled_too(self):
        sc = make_scene()
        sc.camera.lens.perspective = 50
        sc.obj().create('\n'.join(['#' * 30] * 6), 0, 0)
        sc.camera.transform.yrotation = 70
        sc.camera.transform.zrotation = 40
        found = shown(sc)
        self.assertEqual(enclosed(found), set())

    def test_spun_wireframe_cube_stays_in_one_piece(self):
        wire = Shapes.block((14, 14, 14), filled=False, surface=True, uniform=True)
        sc, obj = build(wire)
        sc.camera.lens.perspective = 40
        sc.camera.follow(obj)
        t = obj.transform
        for turn in (31, 32, 34, 38, 45, 60, 100):
            t.xrotation = t.yrotation = t.zrotation = turn
            self.assertEqual(pieces(shown(sc)), 1, turn)

    def test_spun_triangle_stays_in_one_piece(self):
        sc, obj = build(Shapes.triangle(14, (14, 14), uniform=True))
        sc.camera.lens.perspective = 40
        sc.camera.follow(obj)
        t = obj.transform
        for turn in (16, 17, 19, 20, 22, 23, 50):
            t.xrotation = t.yrotation = t.zrotation = turn
            self.assertEqual(pieces(shown(sc)), 1, turn)

    def test_turned_text_row_stays_in_one_piece(self):
        sc = make_scene()
        sc.camera.lens.perspective = 40
        obj = sc.obj().create('#' * 40, 0, 0)
        sc.camera.follow(obj)
        t = obj.transform
        for turn in (1, 2, 3, 4, 5, 9, 10, 11):
            t.xrotation = t.yrotation = t.zrotation = turn
            self.assertEqual(pieces(shown(sc)), 1, turn)

    def test_camera_turns_keep_a_text_row_in_one_piece(self):
        sc = make_scene()
        sc.camera.lens.perspective = 40
        sc.obj().create('#' * 40, 0, 0)
        for x, y, z in ((10, 60, 20), (35, 70, 5), (60, 20, 45), (80, 15, 30)):
            sc.camera.transform.xrotation, sc.camera.transform.yrotation, sc.camera.transform.zrotation = x, y, z
            self.assertEqual(pieces(shown(sc)), 1, (x, y, z))

    def test_far_faces_do_not_show_through_a_turned_cube(self):
        shell = Shapes.block((12, 12, 12), filled=True, surface=True, uniform=True)
        for turns, cam in (((232, 214, 201), (37, 56)), ((59, 310, 347), (54, 34)),
                           ((113, 133, 214), (18, 23)), ((220, 56, 15), (52, 19)),
                           ((139, 126, 211), (35, 54)), ((69, 290, 302), (11, 17))):
            sc, obj = build(shell)
            sc.camera.lens.perspective = 40
            t = obj.transform
            t.xrotation, t.yrotation, t.zrotation = turns
            sc.camera.transform.xrotation, sc.camera.transform.yrotation = cam
            sc.camera.follow(obj)
            self.assertEqual(veils(depths(sc)), 0, (turns, cam))

    def test_a_cube_around_the_eye_stays_closed_with_nearclip(self):
        shell = Shapes.block((8, 8, 8), filled=True, surface=True, uniform=True)
        for eye in (2, 3, 5):
            for turn in (0, 20, 45, 70):
                sc, obj = build(shell)
                sc.camera.lens.perspective = eye
                sc.camera.lens.near = 3
                t = obj.transform
                t.xrotation = t.yrotation = t.zrotation = turn
                sc.camera.follow(obj, offset=(0, 0, 0))
                found = shown(sc)
                self.assertEqual(sealed(found) if found else set(), set(), (eye, turn))

    def test_walls_that_run_towards_the_eye_stay_closed(self):
        shell = Shapes.block((8, 8, 8), filled=True, surface=True, uniform=True)
        for eye in (4, 6):
            for turn in (0, 20, 45, 70):
                sc, obj = build(shell)
                sc.camera.lens.perspective = eye
                t = obj.transform
                t.xrotation = t.yrotation = t.zrotation = turn
                sc.camera.follow(obj, offset=(0, 0, 0))
                found = shown(sc)
                self.assertEqual(sealed(found) if found else set(), set(), (eye, turn))

    def test_stretched_wireframe_near_a_low_eye_stays_in_one_piece(self):
        sc, obj = build(Shapes.block((8, 8, 8), filled=False, surface=True, uniform=True))
        sc.camera.lens.perspective = 3
        sc.camera.transform.yrotation = 25
        sc.camera.follow(obj, offset=(-12, 0, -6))
        self.assertEqual(pieces(shown(sc)), 1)

    def test_wireframe_edges_stay_sparse(self):
        sc, obj = build(Shapes.block((10, 10, 10), char='#'))
        sc.camera.transform.yrotation, sc.camera.transform.xrotation = 33, 21
        sc.camera.follow(obj)
        found = shown(sc)
        solid_sc, solid = build(Shapes.block((10, 10, 10), char='#', filled=True))
        solid_sc.camera.transform.yrotation, solid_sc.camera.transform.xrotation = 33, 21
        solid_sc.camera.follow(solid)
        self.assertLess(len(found), len(shown(solid_sc)) // 2)


class BufferTests(unittest.TestCase):
    def test_bridges_fill_one_cell_gaps_between_neighbouring_layers(self):
        near = ((1, 1.0),)
        lat = {(0,): {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, (1,): {(0, 0): (3.5, 5.5, 2.0, 'b', 0.0)}}
        cells = {}
        projection._bridges(lat, cells, 2, near, VIEW)
        self.assertEqual(cells, {(3, 4): (2.0, 'b', 0.0)})
        cells = {(3, 4): (1.0, 'x', 0.0)}
        projection._bridges(lat, cells, 2, near, VIEW)
        self.assertEqual(cells, {(3, 4): (2.0, 'b', 0.0)})
        cells = {(3, 4): (5.0, 'x', 0.0)}
        projection._bridges(lat, cells, 2, near, VIEW)
        self.assertEqual(cells, {(3, 4): (5.0, 'x', 0.0)})

    def test_bridges_ignore_gaps_that_are_not_single_cells(self):
        near = ((1, 1.0),)
        cases = (
            ({(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, {(0, 0): (3.5, 8.5, 2.0, 'b', 0.0)}),
            ({(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, {(0, 0): (3.5, 4.5, 2.0, 'b', 0.0)}),
            ({(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, {(2, 0): (3.5, 5.5, 2.0, 'b', 0.0)}),
            ({(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, {(0, 0): (3.5, 9.5, 2.0, 'b', 0.0)}),
        )
        for first, second in cases:
            cells = {}
            projection._bridges({(0,): first, (1,): second}, cells, 2, near, VIEW)
            self.assertEqual(cells, {})
        cells = {}
        projection._bridges({(): {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}}, cells, 2, (), VIEW)
        self.assertEqual(cells, {})

    def test_sweep_covers_the_whole_footprint_between_two_cells(self):
        geo = (1.0, 0.0, 0.0, 1.0, 1.0, 1.0, False, 0.0)
        a = (3.5, 3.5, 1.0, 'a', 0.0)
        b = (3.5, 7.5, 2.0, 'b', 0.0)
        cells = {}
        projection._sweep(a, b, cells, 5, VIEW, set(), geo)
        rows = {r for r, _ in cells}
        cols = {c for _, c in cells}
        self.assertEqual(rows, {2, 3, 4})
        self.assertEqual(cols, set(range(2, 9)))

    def test_sweep_keeps_nearer_cells(self):
        geo = (1.0, 0.0, 0.0, 1.0, 0.5, 0.5, False, 0.0)
        a = (3.5, 3.5, 1.0, 'a', 0.0)
        b = (3.5, 6.5, 1.0, 'b', 0.0)
        cells = {(3, 4): (9.0, 'n', 0.0), (3, 5): (0.5, 'f', 0.0)}
        projection._sweep(a, b, cells, 5, VIEW, set(), geo)
        self.assertEqual(cells[(3, 4)], (9.0, 'n', 0.0))
        self.assertEqual(cells[(3, 5)][1], 'b')

    def test_sweep_ignores_cells_that_already_touch(self):
        geo = (1.0, 0.0, 0.0, 1.0, 0.5, 0.5, False, 0.0)
        cells = {}
        projection._sweep((3.5, 3.5, 1.0, 'a', 0.0), (3.5, 4.5, 1.0, 'b', 0.0), cells, 5, VIEW, set(), geo)
        self.assertEqual(cells, {})

    def test_sweep_follows_a_tilted_cell(self):
        geo = (1.0, 0.5, 0.0, 1.0, 1.0, 1.0, True, 0.0)
        a = (5.5, 3.5, 1.0, 'a', 0.0)
        b = (5.5, 7.5, 1.0, 'b', 0.0)
        cells = {}
        projection._sweep(a, b, cells, 5, VIEW, set(), geo)
        self.assertTrue({(5, 4), (5, 5), (5, 6)} <= set(cells))
        self.assertTrue(all(2 <= r <= 8 for r, _ in cells))

    def test_links_join_neighbours_in_one_plane(self):
        rec = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0), (1, 0): (3.5, 5.5, 1.0, 'b', 0.0)}
        cells = {}
        projection._links(rec, cells, 2, VIEW)
        self.assertEqual(cells, {(3, 4): (1.0, 'b', 0.0)})

    def test_links_follow_diagonals(self):
        for far in ((1, 1), (1, -1)):
            rec = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0), far: (3.5 + 2 * far[1], 5.5, 1.0, 'b', 0.0)}
            cells = {}
            projection._links(rec, cells, 2, VIEW)
            self.assertEqual(len(cells), 1, far)

    def test_links_skip_cells_that_are_not_neighbours(self):
        rec = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0), (2, 0): (3.5, 5.5, 1.0, 'b', 0.0)}
        cells = {}
        projection._links(rec, cells, 2, VIEW)
        self.assertEqual(cells, {})

    def test_links_cross_gaps_wider_than_the_view_is_clipped_to_it(self):
        rec = {(0, 0): (3.5, -40.5, 1.0, 'a', 0.0), (1, 0): (3.5, 60.5, 2.0, 'b', 0.0)}
        cells = {}
        projection._links(rec, cells, 400, VIEW)
        self.assertEqual({c for _, c in cells}, set(range(0, 20)))
        self.assertEqual({r for r, _ in cells}, {3})

    def test_links_ignore_segments_that_miss_the_view(self):
        rec = {(0, 0): (30.5, -40.5, 1.0, 'a', 0.0), (1, 0): (30.5, 60.5, 2.0, 'b', 0.0)}
        cells = {}
        projection._links(rec, cells, 400, VIEW)
        self.assertEqual(cells, {})

    def test_links_leave_far_apart_neighbours_alone(self):
        rec = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0), (1, 0): (3.5, 12.5, 1.0, 'b', 0.0)}
        cells = {}
        projection._links(rec, cells, 3, VIEW)
        self.assertEqual(cells, {})

    def test_a_single_layer_is_linked_but_never_hole_filled(self):
        ring = {(0, 1): (1, 'u', 0), (2, 1): (1, 'd', 0), (1, 0): (1, 'l', 0), (1, 2): (1, 'r', 0)}
        rec = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0), (1, 0): (3.5, 5.5, 1.0, 'b', 0.0)}
        buf = projection.depthbuffer(SimpleNamespace(view=(0, 0, 20, 20)))
        buf.cells.update(ring)
        buf.open()
        buf.lat.update({(): rec})
        buf.own.update(ring)
        buf.close()
        self.assertIn((3, 4), buf.cells)
        self.assertNotIn((1, 1), buf.cells)

    def test_bridges_join_cells_that_only_touch_diagonally(self):
        near = ((1, 1.0),)
        first = {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}
        for key in ((1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            cells = {}
            projection._bridges({(0,): first, (1,): {key: (3.5, 5.5, 2.0, 'b', 0.0)}}, cells, 2, near, VIEW)
            self.assertEqual(cells, {(3, 4): (2.0, 'b', 0.0)}, key)

    def test_bridges_prefer_the_cell_with_the_same_key(self):
        near = ((1, 1.0),)
        lat = {(0,): {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)},
               (1,): {(0, 0): (3.5, 5.5, 2.0, 'b', 0.0), (1, 0): (9.5, 9.5, 2.0, 'c', 0.0)}}
        cells = {}
        projection._bridges(lat, cells, 2, near, VIEW)
        self.assertEqual(cells, {(3, 4): (2.0, 'b', 0.0)})

    def test_bridges_follow_layers_only_when_they_are_close(self):
        lat = {(0,): {(0, 0): (3.5, 3.5, 1.0, 'a', 0.0)}, (1,): {(0, 0): (3.5, 5.5, 2.0, 'b', 0.0)}}
        cells = {}
        projection._bridges(lat, cells, 2, ((2, 1.0),), VIEW)
        self.assertEqual(len(cells), 1)
        cells = {}
        projection._bridges(lat, cells, 2, ((2, 2.0),), VIEW)
        self.assertEqual(cells, {})

    def test_bridges_stay_inside_the_view(self):
        lat = {(0,): {(0, 0): (3.5, -0.5, 1.0, 'a', 0.0)}, (1,): {(0, 0): (3.5, 1.5, 2.0, 'b', 0.0)}}
        cells = {}
        projection._bridges(lat, cells, 2, ((1, 1.0),), VIEW)
        self.assertEqual(cells, {(3, 0): (2.0, 'b', 0.0)})
        cells = {}
        projection._bridges(lat, cells, 2, ((1, 1.0),), (1, 0, 20, 20))
        self.assertEqual(cells, {})
        lat = {(0,): {(0, 0): (19.5, 3.5, 1.0, 'a', 0.0)}, (1,): {(0, 0): (21.5, 3.5, 2.0, 'b', 0.0)}}
        cells = {}
        projection._bridges(lat, cells, 2, ((1, 1.0),), VIEW)
        self.assertEqual(cells, {})

    def test_holes_need_all_four_neighbours(self):
        cells = {(0, 1): (1, 'u', 0), (2, 1): (3, 'd', 0), (1, 0): (2, 'l', 0), (1, 2): (1, 'r', 0)}
        self.assertEqual(projection._holes(set(cells), cells), [((1, 1), (3, 'd', 0))])
        cells.pop((1, 2))
        self.assertEqual(projection._holes(set(cells), cells), [])
        self.assertEqual(projection._holes({(0, 0)}, {(0, 0): (1, 'a', 0)}), [])

    def test_holes_fill_slits_two_cells_long(self):
        flat = {(0, 1): (1, 'u', 0), (0, 2): (2, 'v', 0), (2, 1): (1, 'd', 0), (2, 2): (1, 'e', 0),
                (1, 0): (1, 'l', 0), (1, 3): (1, 'r', 0)}
        spots = sorted(spot for spot, _ in projection._holes(set(flat), flat))
        self.assertEqual(spots, [(1, 1), (1, 2)])
        tall = {(0, 1): (1, 'u', 0), (3, 1): (1, 'd', 0), (1, 0): (1, 'l', 0), (2, 0): (1, 'm', 0),
                (1, 2): (1, 'r', 0), (2, 2): (1, 's', 0)}
        spots = sorted(spot for spot, _ in projection._holes(set(tall), tall))
        self.assertEqual(spots, [(1, 1), (2, 1)])

    def test_slits_open_on_one_side_stay_open(self):
        tall = {(0, 1): (1, 'u', 0), (1, 0): (1, 'l', 0), (2, 0): (1, 'm', 0), (1, 2): (1, 'r', 0), (2, 2): (1, 's', 0)}
        self.assertEqual(projection._holes(set(tall), tall), [])

    def test_closing_fills_holes_only_between_layers(self):
        ring = {(0, 1): (1, 'u', 0), (2, 1): (1, 'd', 0), (1, 0): (1, 'l', 0), (1, 2): (1, 'r', 0)}
        for layers, filled in (({(0,): {}, (1,): {}}, True), ({(0,): {}}, False)):
            buf = projection.depthbuffer(SimpleNamespace(view=(0, 0, 10, 10)))
            buf.cells.update(ring)
            buf.open({2: 1.0})
            buf.lat.update(layers)
            buf.own.update(ring)
            buf.close()
            self.assertEqual((1, 1) in buf.cells, filled)

    def test_filling_never_covers_a_nearer_cell(self):
        ring = {(0, 1): (1, 'u', 0), (2, 1): (1, 'd', 0), (1, 0): (1, 'l', 0), (1, 2): (1, 'r', 0)}
        buf = projection.depthbuffer(SimpleNamespace(view=(0, 0, 10, 10)))
        buf.cells.update(ring)
        buf.cells[(1, 1)] = (9.0, 'near', 0.0)
        buf.open({2: 1.0})
        buf.lat.update({(0,): {}, (1,): {}})
        buf.own.update(ring)
        buf.close()
        self.assertEqual(buf.cells[(1, 1)], (9.0, 'near', 0.0))

    def test_other_objects_do_not_count_as_neighbours(self):
        ring = {(0, 1): (1, 'u', 0), (2, 1): (1, 'd', 0), (1, 0): (1, 'l', 0), (1, 2): (1, 'r', 0)}
        buf = projection.depthbuffer(SimpleNamespace(view=(0, 0, 10, 10)))
        buf.cells.update(ring)
        buf.open({2: 1.0})
        buf.lat.update({(0,): {}, (1,): {}})
        buf.own.update([(0, 1), (2, 1), (1, 0)])
        buf.close()
        self.assertNotIn((1, 1), buf.cells)

    def test_blank_cells_of_a_sprite_are_never_filled(self):
        rows = ['# # # #', ' # # # ', '# # # #', ' # # # ']
        sc = make_scene()
        sc.camera.lens.perspective = 50
        sc.obj().create('\n'.join(rows), 0, 0)
        sc.camera.transform.yrotation = 20
        found = shown(sc)
        self.assertTrue(any((r, c + 1) not in found for r, c in found if (r, c + 2) in found))


class OffScreenTests(unittest.TestCase):
    def test_no_own_cells_means_no_holes(self):
        self.assertEqual(projection._holes(set(), {}), [])

    def test_layers_entirely_off_screen_render_nothing(self):
        for x in (10000, -10000):
            sc = make_scene()
            sc.camera.lens.perspective = 40
            sc.obj().create(sprite=Styler.sprite(['ab\ncd'] * 3), x=x, y=10, z=2)
            self.assertEqual(shown(sc), {})

    def test_closing_a_buffer_with_only_clipped_layers(self):
        sc = make_scene()
        sc.camera.lens.perspective = 40
        cam = projection.Projector(sc, (0, 0, 20, 20))
        buf = projection.depthbuffer(cam)
        buf.open({0: 1})
        for z in (0, 1, 2):
            buf.plane([10000, 5, z], {(0, 0): ('x', '')}, (z,))
        buf.close()
        self.assertEqual(buf.cells, {})

    def test_a_visible_neighbour_still_draws(self):
        sc = make_scene()
        sc.camera.lens.perspective = 40
        sc.obj().create(sprite=Styler.sprite(['ab\ncd'] * 3), x=10000, y=10, z=2)
        sc.obj().create('XY', 10, 10, z=1)
        self.assertIn('X', shown(sc).values())


if __name__ == '__main__':
    unittest.main()

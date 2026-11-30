import unittest

from ttyengine import surface
from ttyengine.ascii_styler import Shapes


class SurfaceNormalTests(unittest.TestCase):
    def test_cube_faces_point_away_from_the_centre(self):
        cube = Shapes.block((10, 10, 10), filled=True, surface=True, uniform=True)
        found = surface.normals(cube, 0.5)
        xs = [k[0] for k in cube.cells]
        zs = [k[2] for k in cube.cells]
        top = [found[k] for k in cube.cells if k[2] == max(zs) and min(xs) + 3 < k[0] < max(xs) - 3 and 3 < k[1] < 6]
        left = [found[k] for k in cube.cells if k[0] == min(xs) and 3 < k[1] < 6 and 3 < k[2] < 6]
        self.assertTrue(top and left)
        for v in top:
            self.assertGreater(v[2], 0.99)
        for v in left:
            self.assertLess(v[0], -0.99)

    def test_results_are_cached_per_sprite(self):
        cube = Shapes.block((6, 6, 6), filled=True, surface=True, uniform=True)
        self.assertIs(surface.normals(cube, 0.5), surface.normals(cube, 0.5))


if __name__ == '__main__':
    unittest.main()

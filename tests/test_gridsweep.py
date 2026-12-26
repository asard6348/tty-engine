import unittest

from ttyengine.compositor import Compositor


class Canvas:
    def __init__(self):
        self.dropped = []

    def drop_grid(self, handle):
        self.dropped.append(handle)


class GridSweepTest(unittest.TestCase):
    def test_only_grids_in_use_survive(self):
        compositor = Compositor()
        canvas = compositor._canvas = Canvas()
        kept, drawn, stale = [], [], []
        compositor._grids = {id(g): (g, n) for n, g in enumerate((kept, drawn, stale))}
        compositor.known = {None: [None, None, kept]}
        compositor._sweep_grids([(None, None, None, [(0, 0, drawn)], None, None)])
        self.assertEqual(set(compositor._grids), {id(kept), id(drawn)})
        self.assertEqual(canvas.dropped, [2])


if __name__ == '__main__':
    unittest.main()

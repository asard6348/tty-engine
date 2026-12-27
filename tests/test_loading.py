import os
import tempfile
import unittest

from ttyengine import scene as scene_mod
from ttyengine.ascii_styler import Styler

CUBE = '\n'.join(['v %d %d %d' % (x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
                 + ['f 1 2 4 3', 'f 5 7 8 6', 'f 1 5 6 2', 'f 3 4 8 7', 'f 1 3 7 5', 'f 2 6 8 4']) + '\n'


class LoadingTests(unittest.TestCase):
    def test_model_has_its_size_at_once_and_ends_like_the_blocking_one(self):
        for filled in (False, True):
            plain = Styler.model(CUBE, size=12, filled=filled, progressive=False)
            load = Styler.model(CUBE, size=12, filled=filled, progressive=True)
            self.assertEqual(load.size, plain.size)
            sc = scene_mod.Scene()
            obj = sc.obj().create(load, 0, 0)
            load.wait()
            self.assertTrue(load.done)
            made = obj.transform.sprite
            self.assertEqual(list(made.cells.items()), list(plain.cells.items()))
            self.assertEqual(made.footprint(), plain.footprint())
            self.assertEqual(made.spec, plain.spec)

    def test_ticks_finish_an_image(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'a.ppm')
            with open(path, 'wb') as f:
                f.write(b'P6 16 16 255\n' + bytes([200, 100, 50]) * 256)
            plain = Styler.image(path, width=8, progressive=False)
            load = Styler.image(path, width=8, progressive=True)
        self.assertEqual(load.size, (8, 4))
        sc = scene_mod.Scene()
        sc.obj().create(load, 0, 0)
        if load._thread is not None:
            load._thread.join()
        for _ in range(1000):
            sc.tick()
            if not sc._loads:
                break
        self.assertEqual(sc._loads, [])
        self.assertEqual(load.value, plain)


class LoadingConsumerTests(unittest.TestCase):
    def test_progressive_is_the_default(self):
        load = Styler.model(CUBE, size=12)
        self.assertEqual(load.wait().spec, Styler.model(CUBE, size=12, progressive=False).spec)

    def test_scale_rotate_and_assignment_take_a_loader(self):
        plain = Styler.model(CUBE, size=12, progressive=False)
        scene = scene_mod.Scene()
        obj = scene.obj().create('#', 0, 0)
        load = Styler.rotate(Styler.scale(Styler.model(CUBE, size=12), 2), yrotation=30)
        obj.transform.sprite = load
        wanted = Styler.rotate(Styler.scale(plain, 2), yrotation=30)
        self.assertEqual(load.wait().spec, wanted.spec)
        self.assertEqual(obj.transform.sprite.spec, wanted.spec)


if __name__ == '__main__':
    unittest.main()

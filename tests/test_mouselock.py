import os
import struct
import unittest
from unittest import mock

from ttyengine import mouselock
from ttyengine.input_handler import inp


class MouseLockTest(unittest.TestCase):
    def setUp(self):
        self.inp = inp(term=None, backend='terminal')
        self.inp._kitty_state = 'off'
        self.inp._read_raw = lambda: ''

    def tearDown(self):
        self.inp.cleanup()

    def feed(self, data=''):
        self.inp._buf += data
        self.inp.update()

    def test_terminal_lock_accumulates_motion_until_read(self):
        self.assertEqual(self.inp.lockmouse('terminal'), 'terminal')
        self.feed()
        self.feed('\x1b[<35;10;10M')
        self.feed('\x1b[<35;20;14M')
        self.assertEqual(self.inp.mousedelta(), (10.0, 4.0))
        self.assertEqual(self.inp.mousedelta(), (0.0, 0.0))
        self.inp.unlockmouse()
        self.assertIsNone(self.inp.mouselocked)

    def test_setmouse_moves_relative_to_the_reported_cell(self):
        moved = []
        fake = type('Fake', (), {'get': lambda s: (500, 300), 'set': lambda s, x, y: moved.append((x, y)),
                                 'close': lambda s: None})
        self.assertFalse(self.inp.setmouse(3, 3))
        self.feed('\x1b[<35;11;6M')
        with mock.patch.object(mouselock, 'warper', fake), mock.patch.object(mouselock, 'cellsize', lambda: (10, 20)):
            self.assertTrue(self.inp.setmouse(13, 4))
        self.assertEqual(moved, [(530, 280)])
        self.assertEqual(self.inp.mouse, (13, 4))

    def test_setmouse_needs_a_pointer_it_can_move(self):
        self.feed('\x1b[<35;11;6M')
        self.inp.lockmouse('terminal')
        with mock.patch.object(mouselock, 'seeker', lambda: None):
            self.assertFalse(self.inp.setmouse(1, 1))

    def test_seek_finds_a_cell_by_watching_the_reports(self):
        state = {'cell': None, 'reports': 0}

        def move(x, y):
            cell = ((x - 9000) // 410, (y - 6000) // 1500)
            if 0 <= cell[0] < 100 and 0 <= cell[1] < 30 and cell != state['cell']:
                state['cell'], state['reports'] = cell, state['reports'] + 1

        seek = mouselock.Seek(type('Device', (), {'move': staticmethod(move)}))
        for target in ((3, 2), (90, 27), (50, 15)):
            seek.start(target)
            found = None
            for tick in range(1, 100):
                found = seek.step(state['cell'], state['reports'], seek.ready + tick * 0.1)
                if found is not None:
                    break
            self.assertTrue(found)
            self.assertEqual(state['cell'], target)

    def test_seek_finds_the_window_again_after_it_moved(self):
        state = {'cell': None, 'reports': 0, 'window': (20000, 20000), 'pointer': None}

        def move(x, y):
            state['pointer'] = x, y
            left, top = state['window']
            cell = ((x - left) // 200, (y - top) // 600)
            if 0 <= cell[0] < 100 and 0 <= cell[1] < 30 and cell != state['cell']:
                state['cell'], state['reports'] = cell, state['reports'] + 1

        seek = mouselock.Seek(type('Device', (), {'move': staticmethod(move)}))
        for window in ((20000, 20000), (20000, 20000), (43000, 2000), (1000, 45000), (21000, 21000)):
            state['window'] = window
            seek.start((50, 15))
            found = None
            for tick in range(1, 200):
                found = seek.step(state['cell'], state['reports'], seek.ready + tick * 0.5)
                if found is not None:
                    break
            self.assertTrue(found)
            x, y = state['pointer']
            self.assertEqual(((x - window[0]) // 200, (y - window[1]) // 600), (50, 15))

    def test_unknown_backend(self):
        with self.assertRaises(ValueError):
            self.inp.lockmouse('nothing')

    @unittest.skipIf(os.name == 'nt', 'needs a pipe that can be read without blocking')
    def test_evdev_events(self):
        driver = object.__new__(mouselock._Evdev)
        read, write = os.pipe()
        os.set_blocking(read, False)
        driver.fds, driver.events = [read], []
        for kind, code, value in ((2, 0, 30), (2, 1, -20), (2, 8, -1), (1, 0x110, 1)):
            os.write(write, struct.pack(mouselock._EVENT, 0, 0, kind, code, value))
        self.assertEqual(driver.poll(), (30, -20))
        self.assertEqual(driver.events, [('wheel', -1), ('click', 0)])
        driver.stop()
        os.close(write)


if __name__ == '__main__':
    unittest.main()

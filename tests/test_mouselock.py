import os
import struct
import unittest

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

import os
import socket
import struct
import sys
import unittest
from unittest import mock

from ttyengine import gamepad
from ttyengine.input_handler import inp


@unittest.skipUnless(sys.platform.startswith('linux'), 'evdev needs Linux')
class GamepadTest(unittest.TestCase):
    def setUp(self):
        self.vendor = 0x045e
        self.played = []
        device, self.kernel = socket.socketpair()
        self.read, self.write = device.detach(), self.kernel.fileno()
        os.set_blocking(self.read, False)
        patcher = mock.patch.object(gamepad.fcntl, 'ioctl', self.ioctl)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.kernel.close)

    def ioctl(self, fd, request, arg=0, mutate=False):
        number, size = request & 0xff, (request >> 16) & 0x3fff
        codes = {0x21: (0x130, 0x131, 0x133, 0x134), 0x23: (0, 1, 2, 3, 4, 5, 16, 17), 0x35: (0x50,)}
        if number in codes:
            for code in codes[number]:
                arg[code >> 3] |= 1 << (code & 7)
        elif number == 0x06:
            arg[:4] = b'Pad\0'
        elif number == 0x02:
            arg[:] = struct.pack('HHHH', 3, self.vendor, 1, 1)
        elif 0x40 <= number < 0x80:
            axis = number - 0x40
            low, high = (0, 255) if axis in (2, 5) else (-32768, 32767)
            arg[:] = struct.pack('6i', 0, low, high, 0, 0, 0)
        elif number == 0x80:
            self.played.append((arg.u.rumble.strong, arg.u.rumble.weak, arg.replay.length))
            arg.id = 0
        elif number != 0x18 and number != 0x81:
            raise OSError(number)
        return 0

    def pads(self):
        driver = gamepad._Evdev(self.read, 'fake', True)
        source = type('Source', (), {'scan': lambda s, taken: [] if taken else [driver]})()
        pads = gamepad.Gamepads(source)
        self.addCleanup(pads.close)
        pads.update(0.0)
        return pads

    def send(self, *events):
        os.write(self.write, b''.join(struct.pack(gamepad._EVENT, 0, 0, *e) for e in events))

    def test_buttons_fire_callbacks_in_order(self):
        pads = self.pads()
        pad, seen = pads.get(0), []
        pad.onpress(None, lambda b: seen.append(('down', b)))
        pad.onrelease('a', lambda: seen.append(('up', 'a')))
        self.send((1, 0x130, 1), (1, 0x130, 0), (3, 16, -1))
        pads.update(0.1)
        self.assertEqual(seen, [('down', 'a'), ('up', 'a'), ('down', 'left')])
        self.assertEqual(pad.held(), {'left'})
        with self.assertRaises(ValueError):
            pad.held('z')

    def test_sticks_and_triggers(self):
        pads = self.pads()
        pad = pads.get(0)
        self.send((3, 0, 32767), (3, 3, 1000), (3, 5, 255))
        pads.update(0.1)
        self.assertAlmostEqual(pad.left[0], 1.0, places=3)
        self.assertEqual(pad.right, (0.0, 0.0))
        self.assertEqual(pad.rt, 1.0)
        self.assertTrue(pad.held('rt'))
        self.send((3, 0, 0), (3, 1, -32768), (3, 5, 0))
        pads.update(0.2)
        self.assertAlmostEqual(pad.left[1], 1.0, places=3)
        self.assertFalse(pad.held('rt'))

    def test_playstation_face_buttons_follow_position(self):
        self.vendor = 0x054c
        pads = self.pads()
        self.send((1, 0x133, 1))
        pads.update(0.1)
        self.assertEqual(pads.get(0).held(), {'y'})

    def test_rumble_and_focus_loss(self):
        pads = self.pads()
        pad = pads.get(0)
        self.assertTrue(pad.rumble(1.0, 0.5, 0.25))
        self.assertEqual(self.played, [(65535, 32767, 250)])
        self.assertEqual(struct.unpack(gamepad._EVENT, os.read(self.write, 64))[2:], (0x15, 0, 1))
        self.send((1, 0x130, 1))
        pads.update(0.1)
        pads.update(0.2, active=False)
        self.assertEqual(pad.held(), set())

    def test_unplugged_controller(self):
        pads = self.pads()
        pad = pads.get(0)
        self.send((1, 0x130, 1))
        pads.update(0.1)
        with mock.patch.object(gamepad.os, 'read', side_effect=OSError(19, 'gone')):
            pads.update(0.2)
        self.assertFalse(pad.connected)
        self.assertEqual(pad.held(), set())
        self.assertFalse(pad.rumble())


class GamepadInputTest(unittest.TestCase):
    def test_input_handler_exposes_gamepads(self):
        handler = inp(term=None, backend='terminal')
        handler._kitty_state = 'off'
        handler._read_raw = lambda: ''
        self.addCleanup(handler.cleanup)
        with mock.patch.object(gamepad, '_source', lambda: None):
            pad = handler.gamepad()
            handler.update()
        self.assertFalse(pad.connected)
        self.assertEqual(handler.gamepads, [])


if __name__ == '__main__':
    unittest.main()

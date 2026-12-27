import os
import socket
import tempfile
import unittest

from ttyengine import ansi, cursor, scene
from ttyengine.compositor import Compositor
from ttyengine.input_handler import inp
from ttyengine.sprite import sprite


def make(**options):
    handler = inp(term=None, backend='terminal')
    handler.term = None
    options.setdefault('source', 'keys')
    options.setdefault('effects', ())
    return handler, handler.enablecursor(**options)


class CursorTests(unittest.TestCase):
    def test_keys_move_and_click(self):
        handler, cur = make(position=(5, 5))
        seen = []
        handler.onmouse('any', lambda x, y, data, event: seen.append((event, x, y)))
        cur._key('right', True)
        cur._key('space', True)
        cur._key('space', False)
        self.assertEqual(seen, [('move', 6, 5), ('click', 6, 5), ('release', 6, 5)])
        self.assertEqual(handler.mouse, (6, 5))
        handler.cleanup()

    def test_stays_on_screen_and_scales_reports(self):
        handler, cur = make(source='terminal', sensitivity=2)
        cur.position = (999, -5)
        self.assertEqual(cur.position, (79, 0))
        handler._handle_sgr(35, 10, 10, 'M')
        handler._handle_sgr(35, 11, 10, 'M')
        self.assertEqual(handler.mouse, (12, 10))
        handler.cleanup()

    def test_click_stays_until_the_pointer_moves(self):
        handler, cur = make(source='terminal', position=(5, 5))
        seen = []
        handler.onmouse('click', lambda x, y: seen.append((x, y)))
        handler._handle_sgr(0, 30, 10, 'M')
        self.assertEqual(seen[-1], (5, 5))
        handler._handle_sgr(35, 31, 10, 'M')
        self.assertEqual(cur.position, (31, 10))
        cur._key('right', True)
        cur._key('right', False)
        handler._handle_sgr(0, 31, 10, 'M')
        handler._handle_sgr(0, 31, 10, 'm')
        handler._handle_x10(0, 31, 10)
        self.assertEqual(seen[-2:], [(32, 10), (32, 10)])
        handler._handle_sgr(0, 40, 12, 'M')
        self.assertEqual(seen[-1], (40, 12))
        handler.cleanup()

    def test_drawn_on_top_and_restores_cells(self):
        sc = scene.Scene()
        sc.canvas.width, sc.canvas.height = 20, 5
        sc.view.width, sc.view.height = 20, 5
        sc.obj().create('abcdefgh', 0, 0)
        sc.tick()
        comp = Compositor()
        sc._compositor = comp
        frame = comp.compose([sc], [sc], (0, 0, 20, 5), (20, 5), None, True)
        handler, cur = make(position=(2, 0))
        self.assertTrue(cur._paint(comp, frame).rstrip('\x1b[0m').endswith('█'))
        cur.position = (10, 3)
        self.assertIn('c', cur._paint(comp, ''))
        self.assertEqual(cur._paint(comp, ''), '')
        handler.cleanup()

    def test_lockmouse_holds_the_cursor(self):
        handler, cur = make(source='terminal', position=(5, 5))
        seen = []
        handler.onmouse('click', lambda x, y: seen.append((x, y)))
        handler.lockmouse('terminal')
        handler._handle_sgr(35, 20, 10, 'M')
        handler.update()
        handler.mousedelta()
        handler._handle_sgr(35, 23, 11, 'M')
        handler._handle_sgr(0, 23, 11, 'M')
        cur._key('right', True)
        handler.update()
        self.assertEqual(handler.mousedelta(), (3, 1))
        self.assertEqual((cur.position, handler.mouse, seen[-1]), ((5, 5), (5, 5), (5, 5)))
        handler.unlockmouse()
        self.assertEqual(handler.mouse, (5, 5))
        handler.cleanup()

    def test_sprite_and_coloured_shapes(self):
        handler, cur = make(position=(5, 5))
        cur.shape = sprite(['ab\n c', 'x'])
        self.assertEqual({p: c for p, (_, c) in cur._cells(0.0).items()}, {(5, 5): 'x', (6, 5): 'b', (6, 6): 'c'})
        own = ansi.fg(1, 2, 3)
        cur.shape = own + 'z' + ansi.RESET + 'w'
        found = cur._cells(0.0)
        self.assertEqual(found[(5, 5)], (own, 'z'))
        self.assertEqual(found[(6, 5)], (ansi.fg(255, 255, 0), 'w'))
        handler.cleanup()

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX') and os.name == 'posix', 'needs unix sockets')
    def test_gpm_protocol(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'gpm')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)
            client = cursor._Gpm(path, console=1)
            peer = server.accept()[0]
            self.assertEqual(len(peer.recv(64)), 16)
            peer.sendall(cursor._GPM_EVENT.pack(4, 0, 1, 1, 0, 8, 3, 4, 1, 0, 0, 0))
            self.assertEqual(client.poll(), [('click', 0)])
            client.close()
            peer.close()
            server.close()


if __name__ == "__main__":
    unittest.main()

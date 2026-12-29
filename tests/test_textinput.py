import unittest

from ttyengine.input_handler import inp
from ttyengine.scene import Scene


class TextInputTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.inp = inp(term=None, backend='terminal')
        self.inp._kitty_state = 'off'
        self.inp._read_raw = lambda: ''
        self.sent = []
        self.obj = self.scene.obj().create(x=0, y=0, fixed=True, textinput={
            'prompt': '> ', 'inp': self.inp, 'submit': self.sent.append, 'completer': lambda v, c: ['help', 'hello']})
        self.text = self.obj.textinput

    def tearDown(self):
        self.inp.cleanup()

    def feed(self, data):
        self.inp._buf += data
        self.inp.update()

    def test_line_editing_keys(self):
        self.feed('Héllo Wörld')
        self.feed('\x1b[1;5D\x17')
        self.assertEqual((self.text.value, self.text.cursor), ('Wörld', 0))
        self.feed('\x19')
        self.assertEqual(self.text.value, 'Héllo Wörld')
        self.feed('\x01\x0b')
        self.assertEqual(self.text.value, '')
        self.feed('\x19\x1f')
        self.assertEqual(self.text.value, '')

    def test_submit_history_search_and_completion(self):
        self.feed('first\rsecond\r\x1b[A\x1b[A')
        self.assertEqual((self.sent, self.text.value), (['first', 'second'], 'first'))
        self.text.clear()
        self.feed('\x12sec\r')
        self.assertEqual(self.sent[-1], 'second')
        self.feed('he\t\t')
        self.assertEqual((self.text.value, self.text.choices), ('hel', ['hello', 'help']))

    def test_bracketed_paste_split_across_reads(self):
        self.feed('\x1b[200~one\r\ntwo\x1b[20')
        self.feed('1~')
        self.assertEqual((self.text.value, self.sent), ('one two', []))

    def test_keys_reported_by_the_kitty_protocol(self):
        self.inp._kitty_state = 'on'
        self.feed('\x1b[97;2;65u\x1b[32;1;32u\x1b[233;1;233u\x1b[127;5u\x1b[98u')
        self.assertEqual(self.text.value, 'A b')

    def test_typing_does_not_trigger_key_bindings(self):
        fired = []
        self.inp.onpress('q', lambda: fired.append('q'))
        self.inp.onpress('w', lambda: fired.append('w'))
        self.feed('q')
        self.assertEqual((fired, self.inp.held('q')), ([], False))
        self.text.active = False
        self.feed('w')
        self.assertEqual((fired, self.text.value), (['w'], 'q'))

    def test_the_cursor_is_drawn_and_placed_by_clicks(self):
        self.text.value = 'ab cd'
        self.assertIn('220;220;220', self.scene.render(full=True))
        self.inp._handle_sgr(0, 3, 0, 'M')
        self.assertEqual(self.text.cursor, 1)

    def test_multiline_edits_like_a_text_editor(self):
        self.text.multiline = True
        self.feed('    a\rb')
        self.assertEqual(self.text.value, '    a\n    b')
        self.feed('\x1b[A\x1b[B\x1b[1;2H')
        self.assertEqual(self.text.selection, 'b')
        self.feed('\x1b[1;2A\t')
        self.assertEqual(self.text.value, '        a\n        b')
        self.feed('\x1b[Z')
        self.assertEqual(self.text.value, '    a\n    b')
        self.feed('\x01\x18')
        self.assertEqual((self.text.value, self.text.killed), ('', '    a\n    b'))
        self.feed('\x1a\x19\x16\x1b\r')
        self.assertEqual(self.sent, ['    a\n    b'])
        self.assertEqual(self.text.value, '    a\n    b')

    def test_multiline_view_follows_the_cursor(self):
        self.text.multiline = True
        self.text.height = 3
        self.text.value = '1\n2\n3\n4\n5'
        self.assertEqual(self.text.top, 2)
        self.feed('\x1b[1;5H')
        self.assertEqual((self.text.top, self.text.cursor), (0, 0))

    def test_custom_cursor_symbol(self):
        self.text.cursorchar = '|'
        self.text.cursorcolor = (255, 0, 0)
        out = self.scene.render(full=True)
        self.assertIn('|', out)
        self.assertIn('38;2;255;0;0', out)

    def test_discard_releases_the_input(self):
        self.obj.discard()
        self.assertEqual((self.inp._text_cbs, self.inp._mouse_cbs), ([], []))


if __name__ == '__main__':
    unittest.main()

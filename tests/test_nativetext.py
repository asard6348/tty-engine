import importlib
import random
import unittest

from ttyengine import ansi
from ttyengine import scene as scene_mod

comp_mod = importlib.import_module("ttyengine.compositor")
tr_mod = importlib.import_module("ttyengine.components.transform")

PIECES = [
    "a", "b", " ", "  ", "#", "é", "█", "日", "😀", "\x1b[0m", "\x1b[m", "\x1b[31m", "\x1b[1;4m", "\x1b[38;2;10;20;30m",
    "\x1b[48;2;200;10;5m", "\x1b[1100m", "\x1b[1255m", "\x1b[1400m", "\x1b[1700m", "\x1b[1000m", "\x1b[1300m", "\x1b[1600m",
    "\x1b[2J", "\x1b[H", "\x1b]0;title\x07", "\x1b]8;;x\x1b\\", "\x1b(B", "\x1b)0", "\x1b7", "\x1bc", "\x1b", "\x1b[", "\x1b[3",
    "\x1b[;m", "\x1b(", "\x1b]", "\x1b]abc", "\x07", "\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85",
    " ", " ", "\t", "\x1b\x1b[31m", "\x1b[31\x1b[0m", "\x1b[0;m", "\x1b[00m",
]


def sample(rng):
    return "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 24)))


class Switch:
    def __init__(self, *mods):
        self.mods = mods
        self.saved = [m._nat for m in mods]

    def __enter__(self):
        for m in self.mods:
            m._nat = None

    def __exit__(self, *exc):
        for m, v in zip(self.mods, self.saved):
            m._nat = v


@unittest.skipIf(tr_mod._nat is None, "native module not built")
class TextParityTests(unittest.TestCase):
    def setUp(self):
        self.scene = scene_mod.Scene()
        self.obj = self.scene.obj().create("x", 0, 0, dynamic=False, solid=False)
        self.t = self.obj.transform

    def pure(self, fn):
        with Switch(tr_mod, comp_mod):
            return fn()

    def test_parse_pixels(self):
        rng = random.Random(5)
        seen = 0
        for _ in range(4000):
            text = sample(rng)
            self.t.__dict__["_parse_pixels_key"] = None
            fast = self.t._parse_pixels(text)
            self.t.__dict__["_parse_pixels_key"] = None
            slow = self.pure(lambda: self.t._parse_pixels(text))
            self.assertEqual(fast, slow, repr(text))
            self.assertEqual(list(fast), list(slow), repr(text))
            seen += len(fast)
        self.assertGreater(seen, 10000)

    def test_compositor_parse(self):
        rng = random.Random(7)
        for i in range(4000):
            text = sample(rng)
            self.scene.bgcolor = rng.choice([(0, 0, 0), (16, 32, 48), (255, 255, 255)])
            spaces = rng.random() < 0.5
            fast = comp_mod.Compositor.parse(self.scene, text, spaces)
            slow = self.pure(lambda: comp_mod.Compositor.parse(self.scene, text, spaces))
            self.assertEqual(fast, slow, repr(text))
            for a, b in zip(fast, slow):
                self.assertEqual(type(a[0]), int)
                self.assertEqual([type(x) for x in a], [type(x) for x in b])

    def test_wrapped_and_custom_regex_use_python(self):
        text = "\x1b[31mab\x1b[0m cd"
        calls = []
        original = comp_mod._parser

        def spy():
            calls.append(1)
            return original()

        comp_mod._parser = spy
        try:
            comp_mod.Compositor.parse(self.scene, text, True)
            self.assertEqual(len(calls), 1)
            self.scene.recomp = ansi.Pattern("(" + ansi.CSI_RE + r"[0-9;]*[A-Za-z])")
            custom = self.pure(lambda: comp_mod.Compositor.parse(self.scene, text, True))
            self.assertEqual(comp_mod.Compositor.parse(self.scene, text, True), custom)
            self.assertEqual(len(calls), 1)
        finally:
            comp_mod._parser = original

    def test_wrapper_uses_python(self):
        calls = []
        original = comp_mod._parser

        def spy():
            calls.append(1)
            return original()

        comp_mod._parser = spy
        ansi.set_wrapper("<", ">")
        try:
            text = "<\x1b[31m>ab<\x1b[0m>c"
            fast = comp_mod.Compositor.parse(self.scene, text, True)
            self.assertEqual(calls, [])
            self.assertEqual(fast, self.pure(lambda: comp_mod.Compositor.parse(self.scene, text, True)))
        finally:
            comp_mod._parser = original
            ansi.set_wrapper("", "")

    def test_wrapper_uses_python_for_pixels(self):
        ansi.set_wrapper("<", ">")
        try:
            text = "<\x1b[31m>ab<\x1b[0m>c"
            self.t.__dict__["_parse_pixels_key"] = None
            fast = self.t._parse_pixels(text)
            self.t.__dict__["_parse_pixels_key"] = None
            self.assertEqual(fast, self.pure(lambda: self.t._parse_pixels(text)))
        finally:
            ansi.set_wrapper("", "")

    def test_surrogates_fall_back(self):
        text = "a\ud800b\x1b[31mc"
        fast = comp_mod.Compositor.parse(self.scene, text, True)
        slow = self.pure(lambda: comp_mod.Compositor.parse(self.scene, text, True))
        self.assertEqual(fast, slow)
        self.t.__dict__["_parse_pixels_key"] = None
        a = self.t._parse_pixels(text)
        self.t.__dict__["_parse_pixels_key"] = None
        self.assertEqual(a, self.pure(lambda: self.t._parse_pixels(text)))


if __name__ == "__main__":
    unittest.main()

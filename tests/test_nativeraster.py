import importlib
import math
import random
import unittest

from ttyengine import scene as scene_mod

transform_mod = importlib.import_module("ttyengine.components.transform")

FIELDS = (
    "vtext", "_text", "_rotmap", "_rotsize", "_rotorigin", "_ptext", "_pvx", "_pvy", "_pkey", "_rotangle",
    "_plain_layout",
)
STYLES = ["\x1b[31m", "\x1b[38;2;1;2;3m", "\x1b[44m", "\x1b[1;32;45m", "\x1b[48;2;9;9;9m"]


def shape(rng):
    width = rng.choice([1, 2, 3, 5, 8, 14, 30])
    height = rng.choice([1, 1, 2, 3, 5, 9, 16])
    chars, gap = rng.choice([("#", 0.0), ("#@o|-", 0.2), ("#", 0.5), ("#█é<>", 0.15), ("##=", 0.05)])
    styles = [""] + (STYLES if rng.random() < 0.45 else [])
    rows = []
    for _ in range(height):
        row = ""
        for _ in range(width):
            char = " " if rng.random() < gap else rng.choice(chars)
            style = rng.choice(styles) if rng.random() < 0.5 else ""
            row += style + char + "\x1b[0m" if style else char
        if rng.random() < 0.15:
            row = row.rstrip(" ")
        rows.append(row)
    return "\n".join(rows)


def angle(rng):
    return rng.choice([
        rng.uniform(-720, 720), rng.choice([0, 90, 180, 270, 45, 135, 360]),
        rng.randrange(-7200, 7200) / 20, rng.choice([26.55, 63.45, 116.55]),
    ])


class Spy:
    def __init__(self, real, counts):
        self.real = real
        self.counts = counts
        self.RotateSource = real.RotateSource

    def __getattr__(self, name):
        return getattr(self.real, name)

    def rotate_rows(self, *args):
        found = self.real.rotate_rows(*args)
        self.counts["fallback" if found is None else "native"] += 1
        return found


@unittest.skipIf(transform_mod._nat is None, "native core not available")
class RasterParityTests(unittest.TestCase):
    def setUp(self):
        self.real = transform_mod._nat
        self.counts = {"native": 0, "fallback": 0}
        self.spy = Spy(self.real, self.counts)
        self.addCleanup(setattr, transform_mod, "_nat", self.real)
        self.addCleanup(transform_mod._SOURCES.clear)
        transform_mod._SOURCES.clear()
        self.scene = scene_mod.Scene()

    def both(self, t, turn, label):
        found = []
        for native in (self.spy, None):
            transform_mod._nat = native
            before = t._rev
            try:
                t.rotate(turn, init=True)
            except (ValueError, ZeroDivisionError, OverflowError) as error:
                found.append(type(error))
                continue
            state = {name: t.__dict__.get(name) for name in FIELDS}
            state.update(vx=t.vx, vy=t.vy, revs=t._rev - before, sources=dict(t._rotsrc), cells=dict(t._rotcells))
            found.append(state)
        transform_mod._nat = self.real
        self.assertEqual(found[0], found[1], "%s angle %r" % (label, turn))

    def make(self, text):
        return self.scene.obj().create(text, 0, 0, dynamic=False, solid=False).transform

    def test_random_shapes_match_python(self):
        for seed in range(700):
            rng = random.Random(seed)
            t = self.make(shape(rng))
            if rng.random() < 0.15:
                t.aspect = rng.choice([1.0, 0.45, 0.75, 2.0, 0.3])
            if rng.random() < 0.12:
                t._flip = rng.choice([0, 45, 90, 30.5])
            for _ in range(6):
                self.both(t, angle(rng), "seed %d" % seed)
            t.obj.discard()
        self.assertGreater(self.counts["native"], 3500)

    def test_large_sparse_and_blank_shapes(self):
        texts = [
            "\n".join(["#" * 70] * 20), "#" + " " * 40 + "#", "   \n   ", "#\n\n\n#", "\x1b[44m    \x1b[0m\n # ",
            "\x1b[31m#\x1b[0m#", "a\x1b[31ma\x1b[0m\n\x1b[32ma\x1b[0ma", "\ud800#", "#\r\n##",
        ]
        for number, text in enumerate(texts):
            t = self.make(text)
            for turn in (0, 17.35, 45, 90, 133.7, 180, 270, 359.95):
                self.both(t, turn, "text %d" % number)
        self.assertGreater(self.counts["native"], 30)
        self.assertGreater(self.counts["fallback"], 0)

    def test_styled_text_with_other_glyph_positions(self):
        t = self.make("####\n####")
        for styled in ("\x1b[31m#  #\x1b[0m\n ##", "#", "   ", "\x1b[32m######\x1b[0m"):
            t.__dict__["_vrtext"] = styled
            for turn in (0, 33, 90, 217):
                self.both(t, turn, "styled %r" % styled)
        self.assertGreater(self.counts["native"], 10)

    def test_odd_aspects_and_flips_behave_like_python(self):
        t = self.make("###\n#")
        for aspect in (0.005, 250.0, float("inf"), float("nan"), 0.0):
            t.__dict__["_aspect"] = aspect
            self.both(t, 33, "aspect %r" % aspect)
        t.__dict__["_aspect"] = 0.5
        for flip in (float("nan"), float("inf")):
            t._flip = flip
            self.both(t, 33, "flip %r" % flip)

    def test_rounding_is_exactly_python_round(self):
        rng = random.Random(11)
        values = [i / 128 for i in range(-4001, 4001, 2)]
        for _ in range(20000):
            tie = (rng.randrange(-10**7, 10**7) + 0.5) / 1e6
            values += [tie, tie + 1e-12, tie - 1e-12, rng.uniform(-30, 30), rng.uniform(-1e9, 1e9)]
        for value in values:
            found = self.real.round_places(value)
            self.assertEqual(found, round(value, 6), repr(value))
            self.assertEqual(math.copysign(1, found), math.copysign(1, round(value, 6)), repr(value))


if __name__ == "__main__":
    unittest.main()

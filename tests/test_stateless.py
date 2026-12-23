import importlib
import os
import random
import sys
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

sys.path.insert(0, os.path.dirname(__file__))

from test_native import build_world, snapshot
from ttyengine.components.shared import pure, stateless
from ttyengine.nativefn import native

phys_mod = importlib.import_module("ttyengine.components.physics")

try:
    from ttyengine import _native
except ImportError:
    _native = None

SHAPES = ["O", "#", "##", "##\n##", "###\n###"]


def arm(sc, seed, mark):
    rng = random.Random(seed)
    bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]
    for i, o in enumerate(bodies):
        o.team = rng.randint(0, 2)
        o.calls = 0
    calls = [0]
    def make(mine):
        def verdict(partner):
            calls[0] += 1
            return getattr(partner, "team", -1) == mine.team
        if mark == "stateless":
            return stateless(verdict)
        if mark == "native":
            return native(stateless=True)(verdict)
        if mark == "native-pure":
            return native(pure=True)(verdict)
        if mark == "pure":
            return pure(verdict)
        return verdict

    for o in bodies[::2]:
        o.physics.ghost(make(o))
    return calls


def run(seed, native, mark, frames=80):
    sc = build_world(seed, 30, SHAPES, native, False)
    calls = arm(sc, seed, mark)
    saved = phys_mod._nat_mod
    if not native:
        phys_mod._nat_mod = None
    states = []
    tally = {0: 0, 1: 0, 2: 0}
    original = phys_mod.physics._nat_try

    def counting(self):
        r = original(self)
        if self.dynamic and self._ghosts_live():
            tally[r] += 1
        return r

    phys_mod.physics._ghosts_live = lambda self: any(callable(g) for g in getattr(self.obj, "_ghosts", ()))
    phys_mod.physics._nat_try = counting
    try:
        for frame in range(frames):
            sc.tick(True)
            states.append(snapshot(sc))
    finally:
        phys_mod.physics._nat_try = original
        del phys_mod.physics._ghosts_live
        phys_mod._nat_mod = saved
    return states, calls[0], tally


@unittest.skipIf(_native is None or phys_mod._nat_mod is None, "native core is off")
class StatelessGhostTests(unittest.TestCase):
    def test_native_matches_pure_python(self):
        engaged = 0
        for seed in range(8):
            fast, fast_calls, tally = run(seed, True, "stateless")
            slow, _, _ = run(seed, False, "stateless")
            self.assertEqual(fast, slow, "seed %d" % seed)
            engaged += tally[1] + tally[2]
        self.assertGreater(engaged, 200)

    def test_native_decorator_marks_exactly_like_stateless(self):
        for seed in range(4):
            a = run(seed, True, "stateless")
            b = run(seed, True, "native")
            self.assertEqual(a[0], b[0], "seed %d" % seed)
            self.assertEqual(a[2], b[2], "seed %d" % seed)

    def test_native_pure_marks_like_pure(self):
        for seed in range(4):
            a = run(seed, True, "pure")
            b = run(seed, True, "native-pure")
            self.assertEqual(a[0], b[0], "seed %d" % seed)
            self.assertEqual(a[2], b[2], "seed %d" % seed)

    def test_marked_callbacks_stay_native_unmarked_do_not(self):
        marked = [0, 0]
        plain = [0, 0]
        for seed in range(6):
            _, _, a = run(seed, True, "stateless")
            _, _, b = run(seed, True, "plain")
            marked[0] += a[0]
            marked[1] += a[1] + a[2]
            plain[0] += b[0]
            plain[1] += b[1] + b[2]
        self.assertGreater(marked[1], plain[1] * 1.5)
        self.assertLess(marked[0], plain[0])

    def test_the_callback_is_asked_during_native_steps(self):
        total = 0
        for seed in range(4):
            _, calls, _ = run(seed, True, "stateless")
            total += calls
        self.assertGreater(total, 100)

    def test_obstacles_that_cannot_step_natively_are_still_judged_natively(self):
        def build(native):
            sc = build_world(4, 30, SHAPES, native, False)
            calls = arm(sc, 4, "stateless")
            bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]
            for o in bodies[1::3]:
                o.transform.onchange(lambda *args: None)
            return sc

        engaged = 0
        for seed in range(1):
            runs = []
            for native in (True, False):
                sc = build(native)
                saved = phys_mod._nat_mod
                if not native:
                    phys_mod._nat_mod = None
                original = phys_mod.physics._nat_try
                tally = [0]

                def counting(self, original=original, tally=tally):
                    r = original(self)
                    if r:
                        tally[0] += 1
                    return r

                phys_mod.physics._nat_try = counting
                try:
                    states = []
                    for _ in range(80):
                        sc.tick(True)
                        states.append(snapshot(sc))
                finally:
                    phys_mod.physics._nat_try = original
                    phys_mod._nat_mod = saved
                runs.append((states, tally[0]))
            self.assertEqual(runs[0][0], runs[1][0])
            engaged += runs[0][1]
        self.assertGreater(engaged, 100)

    def test_pure_but_not_stateless_still_matches(self):
        for seed in range(4):
            fast, _, _ = run(seed, True, "pure")
            slow, _, _ = run(seed, False, "pure")
            self.assertEqual(fast, slow)

    def test_callbacks_that_want_the_overlap_stay_in_python(self):
        def build(native):
            sc = build_world(5, 30, SHAPES, native, False)
            bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]
            seen = [0]

            def verdict(partner, cells):
                seen[0] += 1
                return len(cells) > 1

            for o in bodies[::2]:
                o.physics.ghost(stateless(verdict))
            return sc, seen

        results = []
        for native in (True, False):
            sc, seen = build(native)
            saved = phys_mod._nat_mod
            if not native:
                phys_mod._nat_mod = None
            try:
                states = []
                for _ in range(80):
                    sc.tick(True)
                    states.append(snapshot(sc))
            finally:
                phys_mod._nat_mod = saved
            results.append((states, seen[0]))
        self.assertEqual(results[0][0], results[1][0])
        self.assertGreater(results[0][1], 0)

    def test_a_callback_that_raises_behaves_like_python(self):
        def build(native):
            sc = build_world(3, 30, SHAPES, native, False)
            bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]

            def boom(partner):
                raise ValueError("x")

            bodies[2].physics.ghost(stateless(boom))
            return sc

        for native in (True, False):
            sc = build(native)
            saved = phys_mod._nat_mod
            if not native:
                phys_mod._nat_mod = None
            try:
                with self.assertRaises(ValueError):
                    for _ in range(200):
                        sc.tick(True)
            finally:
                phys_mod._nat_mod = saved

    def test_native_flags_on_plain_and_compiled_functions(self):
        def plain(other):
            return other is None

        marked = native(stateless=True)(plain)
        self.assertTrue(marked._stateless and marked._pure)
        only = native(pure=True)(lambda other: other is None)
        self.assertTrue(only._pure)
        self.assertFalse(getattr(only, "_stateless", False))

        @native(stateless=True)
        def number(x: float) -> bool:
            return x > 1.0

        self.assertTrue(number._stateless and number._pure)
        self.assertEqual(number(2.0), True)
        def untouched(other):
            return other is None

        self.assertFalse(getattr(native(untouched), "_stateless", False))

    def test_stateless_implies_pure(self):
        def f(other):
            return False
        stateless(f)
        self.assertTrue(f._pure)
        self.assertTrue(f._stateless)
        self.assertTrue(getattr(ttyengine_stateless(), "_noop", True))


def ttyengine_stateless():
    import ttyengine
    return ttyengine.stateless


if __name__ == "__main__":
    unittest.main()

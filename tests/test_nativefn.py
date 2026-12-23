import math
import os
import struct
import sys
import threading
import unittest
import _thread

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from ttyengine import nativefn
from ttyengine.nativefn import native, reason, NativeError

NATIVE = nativefn._native is not None

SCALE = 2.5
LIMIT = 10


@native
def mixed(x: float, y: float) -> float:
    d = x * x + y * y
    if d > 100.0:
        return 0.0
    return math.sqrt(d) * 0.5 + abs(x - y)


@native
def fib(n: int) -> int:
    a = 0
    b = 1
    for _ in range(n):
        a, b = b, a + b
    return a


@native
def floors(a: int, b: int) -> int:
    return a // b * 1000 + a % b


@native
def ffloors(a: float, b: float) -> float:
    return a // b + a % b


@native
def rounding(x: float) -> int:
    return round(x)


@native
def scaled(x: float) -> float:
    return x * SCALE


@native
def pair(x: float, y: float) -> (float, float):
    return x + y, x - y


@native
def loops(n: int) -> int:
    total = 0
    i = 0
    while i < n:
        i += 1
        if i % 2 == 0:
            continue
        if i > 15:
            break
        total += i
    return total


@native
def shifts(a: int, s: int) -> int:
    return (a << s) + (a >> s)


@native
def exact(a: int, b: float) -> bool:
    return a == b or a < b


@native
def root(x: float) -> float:
    return math.sqrt(x) + math.fabs(x)


@native
def ident(x: float) -> float:
    return x


@native
def stepper(a: int, b: int, c: int) -> int:
    total = 0
    last = -1
    for i in range(a, b, c):
        total += i
        last = i
    return total * 1000 + last


@native
def divide(a: float, b: float) -> float:
    return a / b


@native
def idivide(a: int, b: int) -> float:
    return a / b


@native
def chain(a: float, b: float, c: float) -> bool:
    return a < b < c or a == b != c


@native
def intconst(x: float) -> float:
    y = x * 2 - 1
    y += 3
    return y / 4 + max(x, 1.0, y) - min(y, x, 0.5)


@native
def spin(n: int) -> int:
    while n >= 0:
        n += 0
    return n


def bits(value):
    if isinstance(value, tuple):
        return tuple(bits(v) for v in value)
    if isinstance(value, float):
        return b'nan' if value != value else struct.pack('<d', value)
    return value


class Behaviour(unittest.TestCase):
    def check(self, fn, *args):
        ref = getattr(fn, '__wrapped__', fn)
        try:
            want = ('ok', ref(*args))
        except Exception as error:
            want = ('err', type(error))
        try:
            got = ('ok', fn(*args))
        except Exception as error:
            got = ('err', type(error))
        self.assertEqual(want[0], got[0], (fn.__name__, args))
        if want[0] == 'err':
            self.assertIs(want[1], got[1])
        else:
            self.assertIs(type(want[1]), type(got[1]))
            if isinstance(want[1], float) and want[1] != want[1]:
                self.assertNotEqual(got[1], got[1])
            else:
                self.assertEqual(bits(want[1]), bits(got[1]), (fn.__name__, args))

    def test_compiled(self):
        for fn in (mixed, fib, floors, ffloors, rounding, scaled, pair, loops, shifts):
            self.assertTrue(getattr(fn, 'compiled', False) is NATIVE, (fn, reason(fn)))
            self.assertIsNone(reason(fn) if NATIVE else None)

    @unittest.skipUnless(NATIVE, 'native core required')
    def test_native_engages(self):
        before = mixed.calls - mixed.fallbacks
        for n in range(20):
            mixed(n * 0.5, 1.25)
        self.assertEqual(mixed.calls - mixed.fallbacks - before, 20)

    def test_float_semantics(self):
        values = [0.0, -0.0, 1.0, -1.0, 2.5, -2.5, 0.5, 3.5, 7.25, -7.25, 1e300, -1e300, math.inf, -math.inf, math.nan, 1e-300]
        for a in values:
            for b in values:
                self.check(ffloors, a, b)
                self.check(mixed, a, b)
                self.check(pair, a, b)
            self.check(rounding, a)
            self.check(scaled, a)

    def test_rounding_is_half_even(self):
        for x in (0.5, 1.5, 2.5, -0.5, -1.5, -2.5, 0.49999999999999994, 4503599627370497.0, 1e18, 9.3e18, -9.3e18):
            self.check(rounding, x)

    def test_int_semantics(self):
        values = [0, 1, -1, 2, -2, 7, -7, 2 ** 31, 2 ** 53, 2 ** 62, 2 ** 63 - 1, -(2 ** 63), 2 ** 64, -(2 ** 64)]
        for a in values:
            for b in values:
                self.check(floors, a, b)
        for n in (0, 1, 5, 50, 92, 93, 94, 200):
            self.check(fib, n)
        for a in (0, 1, -1, 5, -5, 2 ** 40):
            for s in (0, 1, 3, 31, 62, 63, 64, 100, -1):
                self.check(shifts, a, s)

    def test_int_float_comparison_is_exact(self):
        for a in (2 ** 53, 2 ** 53 + 1, 2 ** 53 - 1, -(2 ** 53) - 1, 2 ** 62, 3, -3):
            for b in (9007199254740992.0, 9007199254740994.0, -9007199254740992.0, 4.611686018427388e18, 3.0, -3.0, math.nan):
                self.check(exact, a, b)

    def test_identity_keeps_the_argument_type(self):
        for value in (3, True, 2.5, 'x'):
            result = ident(value)
            self.assertIs(type(result), type(value))
            self.assertEqual(result, value)

    def test_range_and_division(self):
        for a, b, c in ((0, 5, 1), (5, 0, -1), (0, 5, 0), (3, 3, 1), (-5, 5, 3), (0, 10, -2), (2 ** 62, 2 ** 62 + 5, 2), (-(2 ** 63), -(2 ** 63) + 3, 1), (2 ** 63 - 3, 2 ** 63 - 1, 1)):
            self.check(stepper, a, b, c)
        for a in (1.0, 0.0, -1.0, math.inf, math.nan):
            for b in (0.0, -0.0, 2.0, math.inf):
                self.check(divide, a, b)
        for a in (1, 0, -7, 2 ** 53, 2 ** 53 + 1, 2 ** 62, -(2 ** 63)):
            for b in (0, 1, -3, 2 ** 53, 2 ** 53 + 1, 3):
                self.check(idivide, a, b)

    def test_chains_and_constants(self):
        values = (-1.0, 0.0, 1.0, 2.0, math.nan)
        for a in values:
            for b in values:
                for c in values:
                    self.check(chain, a, b, c)
        for x in (-3.5, 0.0, 0.25, 1.0, 9.0, math.inf, math.nan):
            self.check(intconst, x)

    def test_sqrt(self):
        for x in (0.0, -0.0, 4.0, 2.0, -1.0, -1e-300, math.inf, -math.inf, math.nan):
            self.check(root, x)

    def test_loops(self):
        for n in (-1, 0, 1, 10, 16, 40):
            self.check(loops, n)

    def test_arguments_of_the_wrong_type_fall_back(self):
        self.check(mixed, 3, 4)
        self.check(mixed, 3.0, True)
        self.check(fib, 5.0)
        self.check(fib, True)
        self.check(floors, 2 ** 70, 3)
        self.assertEqual(mixed(3, 4), getattr(mixed, '__wrapped__', mixed)(3, 4))
        self.assertIs(type(fib(True)), int)

    @unittest.skipUnless(NATIVE, 'native core required')
    def test_fallbacks_are_counted(self):
        before = mixed.fallbacks
        mixed(3, 4)
        mixed(3.0, 4.0)
        mixed(x=3.0, y=4.0)
        self.assertEqual(mixed.fallbacks - before, 2)

    def test_errors_are_python_errors(self):
        self.assertRaises(ZeroDivisionError, ffloors, 1.0, 0.0)
        self.assertRaises(ZeroDivisionError, floors, 1, 0)
        self.assertRaises(OverflowError, rounding, math.inf)
        self.assertRaises(ValueError, rounding, math.nan)
        self.assertRaises(TypeError, mixed, 1.0)

    def test_globals_are_followed(self):
        global SCALE
        self.assertEqual(scaled(2.0), 5.0)
        old = SCALE
        SCALE = 4.0
        try:
            self.assertEqual(scaled(2.0), 8.0)
        finally:
            SCALE = old
        self.assertEqual(scaled(2.0), 5.0)

    def test_metadata(self):
        self.assertEqual(fib.__name__, 'fib')
        self.assertEqual(fib.__module__, __name__)
        self.assertTrue(callable(getattr(fib, '__wrapped__', fib)))

    @unittest.skipUnless(NATIVE, 'native core required')
    def test_long_loops_can_be_interrupted(self):
        timer = threading.Timer(0.3, _thread.interrupt_main)
        timer.start()
        try:
            with self.assertRaises(KeyboardInterrupt):
                spin(1)
        finally:
            timer.cancel()


class Rejection(unittest.TestCase):
    def rejected(self, source, fragment):
        namespace = {'math': math}
        import linecache
        name = '<reject%d>' % len(linecache.cache)
        text = source
        linecache.cache[name] = (len(text), None, text.splitlines(True), name)
        exec(compile(text, name, 'exec'), namespace)
        fn = namespace['f']
        out = native(fn)
        if not NATIVE:
            return
        self.assertIs(out, fn)
        self.assertIn(fragment, reason(fn))
        with self.assertRaises(NativeError):
            native(strict=True)(fn)

    def test_unsupported(self):
        self.rejected('def f(x: float) -> float:\n    return x ** 2\n', '**')
        self.rejected('def f(x) -> float:\n    return 1.0\n', 'annotation')
        self.rejected('def f(x: float):\n    return 1.0\n', 'return type')
        self.rejected('def f(x: float) -> float:\n    y = 1\n    y = 2.0\n    return y\n', 'one type')
        self.rejected('def f(x: float) -> float:\n    if x > 1.0:\n        y = 1.0\n    return y\n', 'before')
        self.rejected('def f(x: float) -> float:\n    if x > 1.0:\n        return 1.0\n', 'return')
        self.rejected('def f(x: float) -> float:\n    return print(x)\n', 'can be called')
        self.rejected('def f(x: float) -> float:\n    return x + "a"\n', 'numbers')
        self.rejected('def f(x: float) -> int:\n    return x\n', 'annotated')
        self.rejected('def f(x: float, *a) -> float:\n    return x\n', 'positional')
        self.rejected('def f(x: float = 1.0) -> float:\n    return x\n', 'defaults')
        self.rejected('def f(x: float) -> float:\n    return x if x else 1\n', 'same type')
        self.rejected('def f(x: float) -> float:\n    return x and 1.0\n', 'compare')
        self.rejected('def f(x: float) -> float:\n    for i in [1, 2]:\n        x += 1.0\n    return x\n', 'range')
        self.rejected('def f(x: float) -> float:\n    return min(x, 1)\n', 'one type')
        self.rejected('def f(x: float) -> float:\n    y = [x]\n    return x\n', 'unsupported')

    def test_closures_are_rejected(self):
        k = 3.0

        def f(x: float) -> float:
            return x * k

        out = native(f)
        if NATIVE:
            self.assertIs(out, f)
            self.assertIn('enclosing', reason(f))

    def test_decorator_forms(self):
        @native(strict=False)
        def g(x: float) -> float:
            return x + 1.0

        self.assertEqual(g(1.0), 2.0)
        self.assertEqual(reason(len), 'not decorated with @native')


if __name__ == '__main__':
    unittest.main()

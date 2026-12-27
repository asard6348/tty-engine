import importlib
import math
import random
import unittest
from unittest import mock

from tests.test_nativejoint import run

solver = importlib.import_module("ttyengine.components.joint")


@unittest.skipIf(solver._nat is None, "native core not built")
class NativeSolverTests(unittest.TestCase):
    def test_hypot_matches_math(self):
        rng = random.Random(5)
        for _ in range(200000):
            x = rng.uniform(-1, 1) * 10 ** rng.randint(-12, 9)
            y = rng.uniform(-1, 1) * 10 ** rng.randint(-12, 9)
            self.assertEqual(solver._nat.hypot(x, y), math.hypot(x, y), (x, y))

    def test_native_solver_matches_python_solver(self):
        native = run()[0]
        with mock.patch.object(solver, "_nat", None):
            python = run()[0]
        for tick, (a, b) in enumerate(zip(native, python)):
            self.assertEqual(a, b, "tick %d" % tick)


if __name__ == "__main__":
    unittest.main()

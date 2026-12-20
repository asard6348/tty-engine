import importlib
import os
import sys
import tempfile
import textwrap
import unittest
import warnings

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

sys.path.insert(0, os.path.dirname(__file__))

from ttyengine import purity

phys_mod = importlib.import_module("ttyengine.components.physics")


def scan(code):
    return purity.scan(textwrap.dedent(code))


class ScanTests(unittest.TestCase):
    def test_writes_to_engine_internals_are_found(self):
        cases = {
            "a._nslot = 3": "_nslot",
            "a._nslot += 3": "_nslot",
            "del a._nslot": "_nslot",
            "a._xvel[0] = 1": "_xvel",
            "a._edges.append(b)": "_edges",
            "setattr(a, '_nslot', 1)": "_nslot",
        }
        for code, name in cases.items():
            hits, _ = scan(code)
            self.assertEqual([n for _, n in hits], [name], code)

    def test_reads_self_and_own_names_are_fine(self):
        for code in ("x = a._nslot", "self._nslot = 1", "cls._nslot = 1", "a._my_own_thing = 1",
                     "a.public = 1", "a._ghosts.append(b)", "len(a._edges)"):
            self.assertEqual(scan(code)[0], [], code)

    def test_pragmas(self):
        self.assertEqual(scan("a._nslot = 1  # ttyengine: native-ok")[0], [])
        self.assertTrue(scan("# ttyengine: pure\nx = 1")[1])
        self.assertFalse(scan("x = 1")[1])

    def test_allow_internal(self):
        self.assertEqual(len(scan("a._nslot = 1")[0]), 1)
        purity.allow_internal("_nslot")
        try:
            self.assertEqual(scan("a._nslot = 1")[0], [])
        finally:
            purity._allowed.discard("_nslot")

    def test_internal_name_list_is_current(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = subprocess.call([sys.executable, os.path.join(root, "tools", "gen_internal_names.py"), "--check"])
        self.assertEqual(code, 0, 'run: python tools/gen_internal_names.py')


@unittest.skipIf(phys_mod._nat_mod is None, "native core is off")
class CheckTests(unittest.TestCase):
    def setUp(self):
        self.saved = (purity.forced[0], purity.reason[0], set(purity._done), purity._seen[0],
                      phys_mod._nat_mod, dict(os.environ))
        self.tmp = tempfile.TemporaryDirectory()
        sys.path.insert(0, self.tmp.name)

    def tearDown(self):
        sys.path.remove(self.tmp.name)
        for name in [n for n in sys.modules if n.startswith("purity_demo")]:
            del sys.modules[name]
        self.tmp.cleanup()
        purity.forced[0], purity.reason[0] = self.saved[0], self.saved[1]
        purity._done.clear()
        purity._done.update(self.saved[2])
        purity._seen[0] = self.saved[3]
        phys_mod._nat_mod = self.saved[4]
        os.environ.clear()
        os.environ.update(self.saved[5])

    def demo(self, name, code):
        with open(os.path.join(self.tmp.name, name + ".py"), "w") as f:
            f.write(textwrap.dedent(code))
        return importlib.import_module(name)

    def test_a_demo_that_writes_internals_switches_to_pure(self):
        self.demo("purity_demo_bad", "def f(o):\n    o._nslot = 1\n")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            purity.check()
        self.assertTrue(purity.forced[0])
        self.assertIsNone(phys_mod._nat_mod)
        self.assertIn("purity_demo_bad.py:2", purity.reason[0])
        self.assertTrue(any("pure Python" in str(w.message) for w in caught))

    def test_a_clean_demo_keeps_native(self):
        self.demo("purity_demo_ok", "def f(o):\n    o.x = 1\n    return o._nslot\n")
        purity.check()
        self.assertFalse(purity.forced[0])
        self.assertIsNotNone(phys_mod._nat_mod)

    def test_pragma_forces_pure(self):
        self.demo("purity_demo_pragma", "# ttyengine: pure\nx = 1\n")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            purity.check()
        self.assertTrue(purity.forced[0])

    def test_test_modules_are_not_scanned(self):
        self.demo("purity_demo_suite", "import unittest\n\ndef f(o):\n    o._nslot = 1\n")
        purity.check()
        self.assertFalse(purity.forced[0])

    def test_opt_out_environment(self):
        os.environ["TTYENGINE_AUTOPURE"] = "0"
        self.demo("purity_demo_off", "def f(o):\n    o._nslot = 1\n")
        purity.check()
        self.assertFalse(purity.forced[0])

    def test_scene_tick_runs_the_check_when_modules_change(self):
        from test_native import build_world
        sc = build_world(1, 6, ["#"], True, False)
        sc.tick(True)
        self.demo("purity_demo_late", "def f(o):\n    o._nslot = 1\n")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sc.tick(True)
        self.assertTrue(purity.forced[0])
        sc.tick(True)

    def test_switching_to_pure_mid_run_keeps_results_identical(self):
        from test_native import build_world, snapshot

        def run(switch):
            sc = build_world(3, 20, ["#", "##", "##\n##"], True, False)
            out = []
            lives = []
            calls = [0]
            original = phys_mod._nat_check

            def counted(scene):
                calls[0] += 1
                return original(scene)
            phys_mod._nat_check = counted
            for frame in range(40):
                if frame == 15 and switch:
                    purity.force("test")
                sc.tick(True)
                lives.append(calls[0])
                out.append(snapshot(sc))
            phys_mod._nat_check = original
            return out, lives

        engaged = run(False)
        self.assertEqual(engaged[1][14], 15)
        forced, lives = run(True)
        self.assertEqual(forced, engaged[0])
        self.assertEqual(lives[15], lives[39])
        self.assertGreater(lives[14], 0)


if __name__ == "__main__":
    unittest.main()

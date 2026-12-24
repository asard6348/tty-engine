import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(script):
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("TTYENGINE_PURE", None)
    done = subprocess.run([sys.executable, "-c", script], env=env, cwd=ROOT, capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout.strip().splitlines()[-1])


class ArithmeticTests(unittest.TestCase):
    def test_operators_follow_float_semantics_exactly(self):
        found = run('''
import json
from ttyengine.exact import Dec
a = Dec("-1.5")
print(json.dumps([
    str(a + 0.5), str(0.5 + a), str(a * 2), str(3 - a), str(a // 1), str(a % 1), str(-7.5 % Dec(2)),
    str(divmod(Dec("7.5"), 2)[0]), str(abs(a)), str(-a), round(Dec("2.5")), round(Dec("3.5")), int(Dec("2.9")),
    a < 0, a == -1.5, Dec("0.1") == 0.1, hash(Dec("0.1")) == hash(0.1), hash(Dec(2)) == hash(2),
    str(Dec("0.1") + Dec("0.2")), str(sum([Dec("0.1")] * 10)), type(a / 3).__name__, repr(a),
]))
''')
        self.assertEqual(found, [
            "-1.0", "-1.0", "-3.0", "4.5", "-2", "0.5", "0.5", "3", "1.5", "1.5", 2, 4, 2,
            True, True, True, True, True, "0.3", "1.0", "Dec", "Dec('-1.5')",
        ])

    def test_floor_division_and_modulo_match_float_for_many_values(self):
        found = run('''
import json, random
from ttyengine.exact import Dec
rng = random.Random(3)
bad = 0
for _ in range(3000):
    a = rng.randint(-400, 400) / 8
    b = rng.choice([1, 2, 0.5, 0.25, -1, -2, 3, 0.125, -0.5])
    if Dec(a) // b != a // b or Dec(a) % b != a % b or (a // Dec(b)) != a // b or (a % Dec(b)) != a % b:
        bad += 1
print(json.dumps(bad))
''')
        self.assertEqual(found, 0)


class EngineTests(unittest.TestCase):
    def test_positions_stay_exact_under_motion(self):
        found = run('''
import json
from decimal import Decimal
from ttyengine import scene
out = []
for value in (0.1, Decimal("0.1")):
    s = scene.Scene()
    o = s.obj().create("##", 0, 0, dynamic=True, solid=False)
    o.physics.xvel = value
    for _ in range(10):
        s.render(); s.tick(True)
    out.append([type(o.transform.x).__name__, str(o.transform.x)])
print(json.dumps(out))
''')
        self.assertEqual(found[1][0], "Dec")
        self.assertEqual(found[1][1], "0.50")
        self.assertNotEqual(found[0][1], "0.5")

    def test_frames_match_float_when_values_are_exactly_representable(self):
        found = run('''
import json, random
from decimal import Decimal
from ttyengine import scene
def play(conv, seed):
    rng = random.Random(seed)
    s = scene.Scene()
    items = []
    for _ in range(rng.randint(2, 4)):
        o = s.obj().create("\\n".join("#" * rng.randint(1, 3) for _ in range(rng.randint(1, 2))),
                           conv(rng.randint(-8, 8)), conv(rng.randint(-4, 4)), dynamic=True, solid=True)
        o.physics.xvel = conv(rng.choice([-2, -1, 0, 1, 2]))
        items.append(o)
    frames = []
    for _ in range(3):
        frames.append(s.render()); s.tick(True)
    return frames
bad = [seed for seed in range(40) if play(int, seed) != play(Decimal, seed)]
print(json.dumps(bad))
''')
        self.assertEqual(found, [])

    def test_plain_decimal_is_accepted_at_the_edges(self):
        found = run('''
import json
from decimal import Decimal as D
from ttyengine import scene
s = scene.Scene()
s.camera.transform.x = D("0.5")
o = s.obj().create("##", D("1.5"), D("2.25"), dynamic=True, solid=True, xvel=D("0.1"), vx=D("0.25"))
t = o.transform
t.rotation = D("20"); t.vy = D("0.5"); t.pos = (D(1), D(2)); t.z = D(0)
o.physics.yvel = D("0.5"); o.physics.mass = D(3); o.physics.avel = D(0)
for _ in range(3):
    s.render(); s.tick(True)
print(json.dumps([type(v).__name__ for v in (t.x, t.y, t.vy, s.camera.transform.x, o.physics.xvel, o.physics.yvel, o.physics.mass)]))
''')
        self.assertEqual(set(found), {"Dec"})

    def test_humanoid_and_lights_run_with_decimal_values(self):
        found = run('''
import json
from ttyengine.exact import Dec
from ttyengine import scene
parts = {"torso": "###\\n###\\n###", "head": {"text": "O", "parent": "torso", "at": "top", "joint": "neck"}}
s = scene.Scene()
s.ambient = 0.2
s.physics.gravity = (Dec(0), Dec(-1))
s.obj().create("#" * 60, Dec(-30), Dec(-10), dynamic=False, solid=True)
f = s.obj().create(None, Dec(0), Dec(-2), humanoid={"parts": parts}).humanoid
s.obj().create("*", Dec("5.5"), Dec("3.25"), dynamic=False, solid=False, light={"radius": Dec(12)})
for _ in range(8):
    s.render(); s.tick(True)
print(json.dumps(True))
''')
        self.assertTrue(found)

    def test_decimal_switches_native_off_and_float_scenes_keep_it(self):
        found = run('''
import json
import importlib
from ttyengine import scene
import ttyengine.exact as exact
physics = importlib.import_module("ttyengine.components.physics")
before = physics._nat_mod is not None
s = scene.Scene()
s.obj().create("#", 0, 0)
engaged_before = exact._active[0]
exact.Dec(1)
print(json.dumps([before, engaged_before, exact._active[0], physics._nat_mod is None]))
''')
        native, early, late, off = found
        self.assertFalse(early)
        self.assertTrue(late)
        if native:
            self.assertTrue(off)

    def test_switching_to_decimal_after_a_native_run_keeps_working(self):
        found = run('''
import json
from decimal import Decimal
from ttyengine import scene
s = scene.Scene()
o = s.obj().create("##", 0.0, 0.0, dynamic=True, solid=True)
o.physics.xvel = 1.0
for _ in range(5):
    s.render(); s.tick(True)
o.transform.x = Decimal("2.5")
for _ in range(5):
    s.render(); s.tick(True)
print(json.dumps(type(o.transform.x).__name__))
''')
        self.assertEqual(found, "Dec")


if __name__ == "__main__":
    unittest.main()

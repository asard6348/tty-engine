import linecache
import math
import os
import random
import struct
import sys

os.environ['TTYENGINE_AUTOPURE'] = '0'
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from ttyengine import nativefn

FLOATS = [0.0, -0.0, 1.0, -1.0, 0.5, -0.5, 1.5, 2.5, -2.5, 3.0, 7.25, -7.25, 1e-300, 1e300, -1e300,
          1e16, 9007199254740993.0, 123456.789, math.inf, -math.inf, math.nan, 0.1, 0.3, 2.0 ** 63, -2.0 ** 63]
INTS = [0, 1, -1, 2, -2, 3, 7, -7, 10, 100, -100, 2 ** 31, 2 ** 53, 2 ** 53 + 1, -(2 ** 53) - 1,
        2 ** 62, -(2 ** 62), 2 ** 63 - 1, -(2 ** 63), 5, 64, 63]


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, tuple):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        if a != a:
            return b != b
        return struct.pack('<d', a) == struct.pack('<d', b)
    return a == b


class Gen:
    def __init__(self, rng):
        self.rng = rng
        self.vars = {'f': [], 'i': [], 'b': []}
        self.counter = 0
        self.indent = 1
        self.lines = []
        self.loop = 0

    def fresh(self, kind):
        self.counter += 1
        name = '%s%d' % (kind, self.counter)
        return name

    def num(self, kind):
        r = self.rng
        if kind == 'f':
            return repr(r.choice([0.0, 1.0, 0.5, 2.5, -3.25, 1e-3, 100.0, 7.0, 1e10, -0.0]))
        return str(r.choice([0, 1, 2, 3, 7, -1, -5, 10, 64, 100, 1000, 2 ** 40]))

    def var(self, kind):
        pool = self.vars[kind]
        return self.rng.choice(pool) if pool else None

    def expr(self, kind, depth=0):
        r = self.rng
        leaf = depth >= 3 or r.random() < 0.25
        if kind == 'b':
            if leaf:
                v = self.var('b')
                if v and r.random() < 0.6:
                    return v
                return r.choice(['True', 'False'])
            c = r.random()
            if c < 0.55:
                ka = r.choice('fi')
                kb = r.choice('fi')
                op = r.choice(['<', '<=', '>', '>=', '==', '!='])
                return '(%s %s %s)' % (self.expr(ka, depth + 1), op, self.expr(kb, depth + 1))
            if c < 0.7:
                return '(%s %s %s)' % (self.expr('b', depth + 1), r.choice(['and', 'or']), self.expr('b', depth + 1))
            if c < 0.8:
                return '(not %s)' % self.expr('b', depth + 1)
            if c < 0.9:
                return '(%s < %s < %s)' % (self.expr('f', depth + 1), self.expr('f', depth + 1), self.expr('f', depth + 1))
            return '(%s == %s)' % (self.expr('b', depth + 1), self.expr('b', depth + 1))
        if leaf:
            v = self.var(kind)
            if v and r.random() < 0.7:
                return v
            return self.num(kind)
        c = r.random()
        if kind == 'f':
            if c < 0.45:
                op = r.choice(['+', '-', '*', '/', '//', '%'])
                ka = r.choice('ff i'.replace(' ', ''))
                kb = 'f' if ka == 'i' else r.choice('fi')
                return '(%s %s %s)' % (self.expr(ka, depth + 1), op, self.expr(kb, depth + 1))
            if c < 0.55:
                return '(-%s)' % self.expr('f', depth + 1)
            if c < 0.65:
                return 'abs(%s)' % self.expr('f', depth + 1)
            if c < 0.75:
                return '%s(%s, %s)' % (r.choice(['min', 'max']), self.expr('f', depth + 1), self.expr('f', depth + 1))
            if c < 0.82:
                return 'math.sqrt(%s)' % self.expr(r.choice('fi'), depth + 1)
            if c < 0.88:
                return 'float(%s)' % self.expr('i', depth + 1)
            if c < 0.93:
                return 'math.fabs(%s)' % self.expr(r.choice('fi'), depth + 1)
            return '(%s if %s else %s)' % (self.expr('f', depth + 1), self.expr('b', depth + 1), self.expr('f', depth + 1))
        if c < 0.4:
            op = r.choice(['+', '-', '*', '//', '%', '&', '|', '^'])
            return '(%s %s %s)' % (self.expr('i', depth + 1), op, self.expr('i', depth + 1))
        if c < 0.47:
            op = r.choice(['<<', '>>'])
            return '(%s %s %s)' % (self.expr('i', depth + 1), op, r.choice(['0', '1', '3', '31', '62', '63', '64', '70', self.expr('i', depth + 1)]))
        if c < 0.55:
            return '(-%s)' % self.expr('i', depth + 1)
        if c < 0.6:
            return '(~%s)' % self.expr('i', depth + 1)
        if c < 0.68:
            return 'abs(%s)' % self.expr('i', depth + 1)
        if c < 0.76:
            return '%s(%s, %s)' % (r.choice(['min', 'max']), self.expr('i', depth + 1), self.expr('i', depth + 1))
        if c < 0.83:
            return 'int(%s)' % self.expr('f', depth + 1)
        if c < 0.9:
            return r.choice(['round', 'math.floor', 'math.ceil'])+ '(%s)' % self.expr('f', depth + 1)
        if c < 0.95:
            return '(%s / %s)' % (self.expr('i', depth + 1), self.expr('i', depth + 1)) if False else '(%s if %s else %s)' % (self.expr('i', depth + 1), self.expr('b', depth + 1), self.expr('i', depth + 1))
        return 'int(%s)' % self.expr('f', depth + 1)

    def put(self, text):
        self.lines.append('    ' * self.indent + text)

    def stmt(self, depth):
        r = self.rng
        c = r.random()
        if c < 0.35:
            kind = r.choice('fib' if r.random() < 0.15 else 'fi')
            pool = self.vars[kind]
            if pool and r.random() < 0.5:
                name = r.choice(pool)
            else:
                name = self.fresh(kind)
            if name in self.fixed:
                return
            self.put('%s = %s' % (name, self.expr(kind)))
            if name not in pool:
                pool.append(name)
        elif c < 0.5:
            kind = r.choice('fi')
            pool = [v for v in self.vars[kind] if v not in self.fixed]
            if pool:
                op = r.choice(['+=', '-=', '*='] + (['//=', '%='] if kind == 'i' else ['/=']))
                rhs = self.expr(kind if op != '/=' else r.choice('fi'))
                self.put('%s %s %s' % (r.choice(pool), op, rhs))
        elif c < 0.7 and depth < 3:
            self.put('if %s:' % self.expr('b'))
            self.block(depth + 1, True)
            if r.random() < 0.5:
                self.put('else:')
                self.block(depth + 1, True)
        elif c < 0.82 and depth < 3 and self.loop < 2:
            var = self.fresh('i')
            bound = r.choice(['3', '5', 'min(abs(%s), 6)' % (self.var('i') or '4'), '0', '7'])
            args = [bound]
            if r.random() < 0.3:
                args = [r.choice(['-2', '1', '0']), bound, r.choice(['1', '2', '-1'])]
            self.put('for %s in range(%s):' % (var, ', '.join(args)))
            self.loop += 1
            self.vars['i'].append(var)
            self.fixed.add(var)
            self.block(depth + 1, True)
            self.vars['i'].remove(var)
            self.loop -= 1
        elif c < 0.88 and depth < 3 and self.loop < 2:
            counter = self.fresh('i')
            self.put('%s = 0' % counter)
            self.vars['i'].append(counter)
            self.fixed.add(counter)
            self.put('while %s < 4 and %s:' % (counter, self.expr('b')))
            self.loop += 1
            self.indent += 1
            self.put('%s += 1' % counter)
            self.indent -= 1
            self.block(depth + 1, True)
            self.loop -= 1
        elif self.loop and c < 0.94:
            self.put('if %s:' % self.expr('b'))
            self.put('    %s' % r.choice(['break', 'continue']))

    def block(self, depth, safe):
        self.indent += 1
        saved = {k: list(v) for k, v in self.vars.items()}
        n = self.rng.randint(1, 3)
        for _ in range(n):
            self.stmt(depth)
        if len(self.lines) and self.lines[-1].strip().endswith(':'):
            self.put('pass')
        self.vars = {k: [x for x in saved[k]] for k in saved}
        self.indent -= 1

    def function(self, name):
        r = self.rng
        params = []
        for n in range(r.randint(1, 3)):
            kind = r.choice('fffib')
            params.append((kind, 'p%d' % n))
        self.fixed = set()
        for kind, pname in params:
            self.vars[kind].append(pname)
        ret = r.choice(['f', 'i', 'b', 'ff', 'fi'])
        names = {'f': 'float', 'i': 'int', 'b': 'bool'}
        sig = ', '.join('%s: %s' % (p, names[k]) for k, p in params)
        if len(ret) == 1:
            rt = names[ret]
        else:
            rt = 'Tuple[%s]' % ', '.join(names[k] for k in ret)
        self.lines.append('def %s(%s) -> %s:' % (name, sig, rt))
        for _ in range(r.randint(1, 5)):
            self.stmt(0)
        if len(ret) == 1:
            self.put('return %s' % self.expr(ret))
        else:
            self.put('return %s' % ', '.join(self.expr(k) for k in ret))
        return params, '\n'.join(self.lines) + '\n'


def build(source, name, serial):
    filename = '<fuzz%d>' % serial
    text = 'import math\nfrom typing import Tuple\nfrom ttyengine.nativefn import native\n\n@native\n' + source
    linecache.cache[filename] = (len(text), None, text.splitlines(True), filename)
    namespace = {'__name__': 'fuzzmod'}
    exec(compile(text, filename, 'exec'), namespace)
    return namespace[name]


def run(seed, count, tries):
    rng = random.Random(seed)
    made = rejected = diverged = native_calls = fallback_calls = both_raise = 0
    reasons = {}
    for serial in range(count):
        gen = Gen(rng)
        params, source = gen.function('fn')
        fn = build(source, 'fn', seed * 100000 + serial)
        if not getattr(fn, 'compiled', False):
            rejected += 1
            key = nativefn.reason(fn).split(': ', 1)[-1][:60]
            reasons[key] = reasons.get(key, 0) + 1
            continue
        made += 1
        ref = fn.__wrapped__
        for _ in range(tries):
            args = []
            for kind, _name in params:
                if kind == 'f':
                    args.append(rng.choice(FLOATS) if rng.random() < 0.6 else rng.uniform(-50, 50))
                elif kind == 'i':
                    args.append(rng.choice(INTS) if rng.random() < 0.6 else rng.randint(-20, 20))
                else:
                    args.append(rng.random() < 0.5)
            try:
                want = ('ok', ref(*args))
            except BaseException as error:
                want = ('err', type(error).__name__)
            try:
                got = ('ok', fn(*args))
            except BaseException as error:
                got = ('err', type(error).__name__)
            if want[0] != got[0] or (want[0] == 'ok' and not same(want[1], got[1])) or (want[0] == 'err' and want[1] != got[1]):
                diverged += 1
                if diverged <= 3:
                    print('DIVERGE seed', seed, 'serial', serial, args, want, got)
                    print(source)
            elif want[0] == 'err':
                both_raise += 1
        native_calls += fn.calls - fn.fallbacks
        fallback_calls += fn.fallbacks
    return made, rejected, diverged, native_calls, fallback_calls, both_raise, reasons


if __name__ == '__main__':
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    tries = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    first = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    total = [0] * 6
    reasons = {}
    for seed in range(first, first + seeds):
        made, rejected, diverged, nat, fb, raised, why = run(seed, count, tries)
        for n, v in enumerate((made, rejected, diverged, nat, fb, raised)):
            total[n] += v
        for k, v in why.items():
            reasons[k] = reasons.get(k, 0) + v
    print('compiled %d rejected %d diverged %d native_calls %d fallback_calls %d both_raise %d' % tuple(total))
    for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:8]:
        print('  rejected x%d: %s' % (v, k))
    sys.exit(1 if total[2] else 0)

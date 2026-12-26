import itertools
import math

from . import orient as _orient
from . import pose as _pose

_SLOP = 0.02
_ITERATIONS = 10


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _add(a, b, k=1.0):
    return [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k]


def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _unit(v):
    size = math.sqrt(_dot(v, v))
    return [v[0] / size, v[1] / size, v[2] / size] if size > 1e-9 else None


def _rotation(spin, dt):
    speed = math.sqrt(_dot(spin, spin))
    if speed < 1e-9:
        return None
    x, y, z = [v / speed for v in spin]
    c = math.cos(speed * dt)
    s = math.sin(speed * dt)
    k = 1 - c
    return [[c + x * x * k, x * y * k - z * s, x * z * k + y * s],
            [y * x * k + z * s, c + y * y * k, y * z * k - x * s],
            [z * x * k - y * s, z * y * k + x * s, c + z * z * k]]


def _orthonormal(m):
    a, b, _ = [list(col) for col in zip(*m)]
    a = _unit(a)
    b = _unit(_add(b, a, -_dot(a, b)))
    return [list(row) for row in zip(a, b, _cross(a, b))]


class Box:
    __slots__ = ('c', 'axes', 'half')

    def __init__(self, centre, matrix, half):
        self.c = centre
        self.axes = [list(col) for col in zip(*matrix)]
        self.half = half

    def reach(self, n):
        return sum([abs(_dot(axis, n)) * h for axis, h in zip(self.axes, self.half)])

    def corners(self):
        for signs in itertools.product((-1, 1), repeat=3):
            p = self.c
            for s, axis, h in zip(signs, self.axes, self.half):
                p = _add(p, axis, s * h)
            yield p

    def inside(self, p, pad):
        d = _sub(p, self.c)
        return all([abs(_dot(d, axis)) <= h + pad for axis, h in zip(self.axes, self.half)])

    def support(self, n):
        p = self.c
        for axis, h in zip(self.axes, self.half):
            k = _dot(axis, n)
            if abs(k) > 1e-6:
                p = _add(p, axis, h if k > 0 else -h)
        return p


class Ball:
    __slots__ = ('c', 'r')

    def __init__(self, centre, radius):
        self.c = centre
        self.r = radius


def _boxes(a, b):
    delta = _sub(a.c, b.c)
    best = None
    tests = a.axes + b.axes
    edges = [_unit(_cross(x, y)) for x in a.axes for y in b.axes]
    for number, n in enumerate(tests + edges):
        if n is None:
            continue
        gap = a.reach(n) + b.reach(n) - abs(_dot(delta, n))
        if gap <= 0:
            return None
        score = gap if number < 6 else gap * 1.05 + 1e-3
        if best is None or score < best[0]:
            best = (score, gap, n)
    _, depth, n = best
    if _dot(delta, n) < 0:
        n = [-v for v in n]
    top = _dot(b.c, n) + b.reach(n)
    bottom = _dot(a.c, n) - a.reach(n)
    points = [(p, min(depth, top - _dot(p, n))) for p in a.corners() if b.inside(p, 0.05)]
    points += [(p, min(depth, _dot(p, n) - bottom)) for p in b.corners() if a.inside(p, 0.05)]
    if not points:
        p = a.support([-v for v in n])
        q = b.support(n)
        points = [([(x + y) / 2 for x, y in zip(p, q)], depth)]
    return n, points


def _ball_box(ball, box):
    d = _sub(ball.c, box.c)
    local = [_dot(d, axis) for axis in box.axes]
    near = [max(-h, min(h, v)) for v, h in zip(local, box.half)]
    point = box.c
    for v, axis in zip(near, box.axes):
        point = _add(point, axis, v)
    away = _sub(ball.c, point)
    n = _unit(away)
    if n is not None:
        depth = ball.r - math.sqrt(_dot(away, away))
    else:
        i = min(range(3), key=lambda k: box.half[k] - abs(local[k]))
        n = [v if local[i] >= 0 else -v for v in box.axes[i]]
        depth = ball.r + box.half[i] - abs(local[i])
    if depth <= 0:
        return None
    return n, [(point, depth)]


def _collide(a, b):
    if isinstance(a, Ball) and isinstance(b, Ball):
        d = _sub(a.c, b.c)
        gap = a.r + b.r - math.sqrt(_dot(d, d))
        if gap <= 0:
            return None
        n = _unit(d) or [0.0, 1.0, 0.0]
        return n, [(_add(b.c, n, b.r), gap)]
    if isinstance(a, Ball):
        return _ball_box(a, b)
    if isinstance(b, Ball):
        found = _ball_box(b, a)
        return None if found is None else ([-v for v in found[0]], found[1])
    return _boxes(a, b)


def _merge(cells):
    left = set(cells)
    while left:
        start = min(left, key=lambda v: (v[2], v[1], v[0]))
        low = list(start)
        high = list(start)
        for axis in range(3):
            while True:
                spans = [range(low[i], high[i] + 1) if i != axis else (high[axis] + 1,) for i in range(3)]
                if not all([v in left for v in itertools.product(*spans)]):
                    break
                high[axis] += 1
        left.difference_update(itertools.product(*[range(low[i], high[i] + 1) for i in range(3)]))
        yield low, high


class Body:
    def __init__(self, space, obj, shape, mass, static, bounce, friction):
        if shape not in ('box', 'sphere', 'mesh'):
            raise ValueError('shape must be box, sphere or mesh')
        if shape == 'mesh' and not static:
            raise ValueError('a mesh collider has to be static')
        if not mass > 0:
            raise ValueError('mass must be positive')
        t = obj.transform
        a = self.aspect = obj.scene.aspect or 0.5
        self.obj = obj
        self.shape = shape
        self.static = static
        self.bounce = bounce
        self.friction = friction
        self.mass = mass
        self.ontouch = None
        self.c, self.matrix = _pose.read(t)
        self.v = [0.0, 0.0, 0.0]
        self.w = [0.0, 0.0, 0.0]
        self.force = [0.0, 0.0, 0.0]
        self.parts = []
        held = t._sprite
        solid = []
        if held is not None:
            for off, char, _ in held.points:
                if char != ' ':
                    solid.append((off[0], off[1], off[2] if len(off) > 2 else 0))
        else:
            for (c, r) in (t.parts()[0][0][1] if t.parts()[0] else ()):
                solid.append((c, -r, 0))
        if not solid:
            raise ValueError('the object has no cells to collide with')
        pc, pr, mid = _pose.anchor(t)
        lows = [min([v[i] for v in solid]) for i in range(3)]
        highs = [max([v[i] for v in solid]) for i in range(3)]
        if shape == 'mesh':
            for low, high in _merge([tuple([int(round(x)) for x in v]) for v in solid]):
                centre = [((low[0] + high[0] + 1) / 2 - pc) * a, (low[1] + high[1] - 1) / 2 + pr, (low[2] + high[2]) / 2 - mid]
                half = [(high[0] - low[0] + 1) * a / 2, (high[1] - low[1] + 1) / 2, (high[2] - low[2] + 1) / 2]
                self.parts.append((centre, half))
        else:
            self.parts.append(([0.0, 0.0, 0.0], [(highs[0] - lows[0] + 1) * a / 2, (highs[1] - lows[1] + 1) / 2,
                                                   (highs[2] - lows[2] + 1) / 2]))
        half = self.parts[0][1]
        self.radius = max(half) if shape == 'sphere' else None
        if static:
            self.inverse = 0.0
            self.inertia = [0.0, 0.0, 0.0]
        else:
            self.inverse = 1.0 / mass
            if shape == 'sphere':
                self.inertia = [2.5 / (mass * self.radius * self.radius)] * 3
            else:
                x, y, z = half
                self.inertia = [3.0 / (mass * (y * y + z * z)), 3.0 / (mass * (x * x + z * z)), 3.0 / (mass * (x * x + y * y))]

    @property
    def velocity(self):
        return (self.v[0] / self.aspect, self.v[1], self.v[2])

    @velocity.setter
    def velocity(self, value):
        self.v = [value[0] * self.aspect, value[1], value[2]]

    @property
    def spin(self):
        return tuple([math.degrees(v) for v in self.w])

    @spin.setter
    def spin(self, value):
        self.w = [math.radians(v) for v in value]

    def turn(self, v):
        axes = list(zip(*self.matrix))
        out = [0.0, 0.0, 0.0]
        for axis, k in zip(axes, self.inertia):
            out = _add(out, axis, _dot(axis, v) * k)
        return out

    def impulse(self, push, r):
        self.v = _add(self.v, push, self.inverse)
        self.w = _add(self.w, self.turn(_cross(r, push)))

    def push(self, impulse, at=None):
        if self.static:
            return
        push = [impulse[0] * self.aspect, impulse[1], impulse[2]]
        r = [0.0, 0.0, 0.0] if at is None else _sub([at[0] * self.aspect, at[1], at[2]], self.c)
        self.impulse(push, r)

    def thrust(self, force):
        self.force = _add(self.force, [force[0] * self.aspect, force[1], force[2]])

    def shapes(self):
        if self.shape == 'sphere':
            yield Ball(self.c, self.radius)
            return
        for centre, half in self.parts:
            yield Box(_add(self.c, _pose.apply(self.matrix, centre)), self.matrix, half)

    def bounds(self, shape):
        if isinstance(shape, Ball):
            reach = [shape.r] * 3
        else:
            reach = [shape.reach(n) for n in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
        return shape.c, reach


class Space:
    def __init__(self, scene):
        self.scene = scene
        self.gravity = (0.0, -0.01, 0.0)
        self.substeps = 4
        self.damping = 0.001
        self.bodies = {}

    def add(self, obj, shape='box', mass=1.0, static=False, bounce=0.2, friction=0.5):
        body = Body(self, obj, shape, mass, static, bounce, friction)
        phys = getattr(obj, 'physics', None)
        if phys is not None:
            phys.dynamic = False
            phys.solid = False
        self.bodies[obj] = body
        return body

    def remove(self, obj):
        return self.bodies.pop(obj, None)

    def step(self, dt, physics=True):
        if not physics or not self.bodies:
            return
        for obj, body in list(self.bodies.items()):
            if getattr(obj, 'transform', None) is None:
                del self.bodies[obj]
            elif body.static:
                body.c, body.matrix = _pose.read(obj.transform)
        h = dt / self.substeps
        touched = {}
        for _ in range(self.substeps):
            self._advance(h, touched)
        for body in self.bodies.values():
            body.force = [0.0, 0.0, 0.0]
            if not body.static:
                _pose.write(body.obj.transform, body.c, body.matrix)
        for (a, b), normal in touched.items():
            if a.ontouch:
                a.ontouch(b.obj, (normal[0], normal[1], normal[2]))
            if b.ontouch:
                b.ontouch(a.obj, (-normal[0], -normal[1], -normal[2]))

    def _advance(self, dt, touched):
        bodies = list(self.bodies.values())
        g = [self.gravity[0] * (self.scene.aspect or 0.5), self.gravity[1], self.gravity[2]]
        keep = max(0.0, 1.0 - self.damping * dt)
        for body in bodies:
            if not body.static:
                body.v = _add([v * keep for v in body.v], _add(g, body.force, body.inverse), dt)
                body.w = [w * keep for w in body.w]
        shapes = []
        for body in bodies:
            for shape in body.shapes():
                centre, reach = body.bounds(shape)
                shapes.append((centre[0] - reach[0], centre[0] + reach[0], centre, reach, shape, body))
        shapes.sort(key=lambda item: item[0])
        contacts = []
        fixes = []
        for i, (_, right, c1, r1, s1, a) in enumerate(shapes):
            for left, _, c2, r2, s2, b in shapes[i + 1:]:
                if left > right:
                    break
                if a is b or (a.static and b.static) or any([abs(c1[k] - c2[k]) > r1[k] + r2[k] for k in (1, 2)]):
                    continue
                found = _collide(s1, s2)
                if found is None:
                    continue
                n, points = found
                touched[a, b] = n
                t1 = _unit(_cross(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.6 else (0.0, 1.0, 0.0)))
                t2 = _cross(n, t1)
                for point, depth in points:
                    ra = _sub(point, a.c)
                    rb = _sub(point, b.c)
                    mass = []
                    for d in (n, t1, t2):
                        k = (a.inverse + b.inverse + _dot(_cross(a.turn(_cross(ra, d)), ra), d)
                             + _dot(_cross(b.turn(_cross(rb, d)), rb), d))
                        mass.append(1.0 / k if k > 0 else 0.0)
                    speed = _dot(self._relative(a, b, ra, rb), n)
                    target = -speed * max(a.bounce, b.bounce) if speed < -0.02 else 0.0
                    contacts.append([a, b, ra, rb, (n, t1, t2), mass, target, [0.0, 0.0, 0.0],
                                     math.sqrt(a.friction * b.friction)])
                fixes.append((a, b, n, max([d for _, d in points])))
        for _ in range(_ITERATIONS):
            for a, b, ra, rb, dirs, mass, target, total, mu in contacts:
                for k in (0, 1, 2):
                    d = dirs[k]
                    speed = _dot(self._relative(a, b, ra, rb), d)
                    old = total[k]
                    if k == 0:
                        total[k] = max(0.0, old + (target - speed) * mass[k])
                    else:
                        limit = mu * total[0]
                        total[k] = max(-limit, min(limit, old - speed * mass[k]))
                    step = total[k] - old
                    if step:
                        push = [v * step for v in d]
                        a.impulse(push, ra)
                        b.impulse([-v for v in push], rb)
        for a, b, n, depth in fixes:
            share = a.inverse + b.inverse
            move = max(0.0, depth - _SLOP) * 0.4 / share
            a.c = _add(a.c, n, move * a.inverse)
            b.c = _add(b.c, n, -move * b.inverse)
        for body in bodies:
            if body.static:
                continue
            body.c = _add(body.c, body.v, dt)
            turn = _rotation(body.w, dt)
            if turn is not None:
                body.matrix = _orthonormal(_pose.mul(turn, body.matrix))

    @staticmethod
    def _relative(a, b, ra, rb):
        return _sub(_add(a.v, _cross(a.w, ra)), _add(b.v, _cross(b.w, rb)))

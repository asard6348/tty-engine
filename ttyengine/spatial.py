import itertools
import math
from array import array

from . import cells as _cells
from .projection import EPS, spin

_JX = 1.3e-7
_JY = -1.7e-7
_TIE = 1e-9
_ORTHO = 1e4
_CACHE_LIMIT = 256
_TILE = 4
_MESHES = {}
_PLANES = {}


def textplane(text, spaces):
    key = (text, spaces)
    found = _PLANES.get(key)
    if found is None:
        found = {}
        for r, row in enumerate(_cells.parse(text)):
            for c, cell in enumerate(row):
                if spaces or not _cells.blank(cell):
                    found[c, r] = cell
        if len(_PLANES) >= _CACHE_LIMIT:
            _PLANES.clear()
        _PLANES[key] = found
    return found


class Face:
    __slots__ = ('normal', 'sign', 'at', 'u', 'v', 'lou', 'lov', 'du', 'dv', 'w', 'h', 'tex', 'raw', 'plate')

    def __init__(self, normal, sign, at, u, v, lou, lov, du, dv, w, h, tex, plate):
        self.normal = normal
        self.sign = sign
        self.at = at
        self.u = u
        self.v = v
        self.lou = lou
        self.lov = lov
        self.du = du
        self.dv = dv
        self.w = w
        self.h = h
        self.tex = tex
        self.raw = tex.tobytes()
        self.plate = plate


def _split(group, u, v):
    spans = []
    for axis in (u, v):
        values = [key[axis] for key, _ in group]
        spans.append((max(values) - min(values) + 1, min(values), axis))
    wide, low, axis = max(spans)
    if wide <= _TILE or len(group) * 2 >= spans[0][0] * spans[1][0]:
        return [group]
    middle = low + wide // 2
    return (_split([item for item in group if item[0][axis] < middle], u, v)
            + _split([item for item in group if item[0][axis] >= middle], u, v))


def _face(normal, sign, at, group, u, v, steps, thick, plate):
    us = [key[u] for key, _ in group]
    vs = [key[v] for key, _ in group]
    u0, v0 = min(us), min(vs)
    w = max(us) - u0 + 1
    h = max(vs) - v0 + 1
    tex = array('i', [-1]) * (w * h)
    for key, index in group:
        tex[(key[v] - v0) * w + key[u] - u0] = index

    def low(axis, first):
        if axis < 2:
            return first - 0.5
        return first * steps - thick / 2

    return Face(normal, sign, at, u, v, low(u, u0), low(v, v0),
                1 if u < 2 else steps, 1 if v < 2 else steps, w, h, tex, plate)


class Mesh:
    __slots__ = ('keys', 'faces', 'low', 'high', 'thick')

    def __init__(self, layers, axis, step):
        voxels = {}
        keys = []
        for number, (offset, plane) in enumerate(layers):
            k = 0 if axis is None else int(round((offset[axis] if axis < len(offset) else 0) / step))
            for c, r in plane:
                voxels[c, r, k] = len(keys)
                keys.append((number, (c, r)))
        self.keys = keys
        solid = axis is not None and len(layers) > 1 and step <= 1 + 1e-9
        thick = self.thick = step if solid else 0
        faces = []
        if not solid:
            slices = {}
            for key, index in voxels.items():
                slices.setdefault(key[2], []).append((key, index))
            for k, group in sorted(slices.items()):
                for part in _split(group, 0, 1):
                    faces.append(_face(2, 1, k * step, part, 0, 1, step, 0, True))
        else:
            for normal, u, v in ((2, 0, 1), (0, 1, 2), (1, 0, 2)):
                for sign in (1, -1):
                    slices = {}
                    for key, index in voxels.items():
                        beside = key[:normal] + (key[normal] + sign,) + key[normal + 1:]
                        if beside not in voxels:
                            slices.setdefault(key[normal], []).append((key, index))
                    for value, group in slices.items():
                        at = value * step + sign * thick / 2 if normal == 2 else value + sign * 0.5
                        for part in _split(group, u, v):
                            faces.append(_face(normal, sign, at, part, u, v, step, thick, False))
        self.faces = faces
        if voxels:
            scale = (1, 1, step)
            half = (0.5, 0.5, thick / 2)
            self.low = tuple([min([key[i] for key in voxels]) * scale[i] - half[i] for i in range(3)])
            self.high = tuple([max([key[i] for key in voxels]) * scale[i] + half[i] for i in range(3)])
        else:
            self.low = self.high = (0, 0, 0)


def mesh(layers, axis, step):
    key = (axis, step) + tuple([(offset, id(plane)) for offset, plane in layers])
    found = _MESHES.get(key)
    if found is not None and all(a[1] is b[1] for a, b in zip(found[0], layers)):
        return found[1]
    built = Mesh(layers, axis, step)
    if len(_MESHES) >= _CACHE_LIMIT:
        _MESHES.clear()
    _MESHES[key] = (tuple(layers), built)
    return built


class Frame:
    __slots__ = ('layers', 'axes', 'steps', 'base', 's', 't', 'q', 'rest', 'pivot', 'spun', 'flat3d')

    def point(self, s, t, q=0.0):
        found = [b + s * x + t * y for b, x, y in zip(self.base, self.s, self.t)]
        if self.q:
            found = [v + q * z for v, z in zip(found, self.q[0])]
        return found


def _unit(n, i, value=1.0):
    found = [0.0] * n
    found[i] = value
    return found


def frame(cam, t):
    out = Frame()
    n = cam.n
    a = cam.a
    p = t._p
    held = t._sprite
    board = t.billboard
    spun = t.spun() if t._turns and not board else []
    if held is not None:
        axes = tuple([ax for ax in held.axes if ax < n])
        steps = tuple([step for ax, step in zip(held.axes, held.steps) if ax < n])
    else:
        axes = steps = ()
    pivot = None
    if spun:
        layers, pivot = t.parts()
    elif held is not None:
        layers = t.planes()
    else:
        text = t._shown()
        plane = textplane(text, t.spaces) if text else None
        layers = (((), plane),) if plane else ()
    if board:
        layers = t.planes() if held is not None else layers
        points = [key for _, plane in layers for key in plane]
        if points:
            pc = (min([c for c, _ in points]) + max([c for c, _ in points]) + 1) / 2
            pr = (max([r for _, r in points]) + 1) / 2
        else:
            pc = pr = 0
        mid = held.centre() if held is not None else ()
        centre = [p[0] + t.vx + pc, p[1] + t.vy - pr] + [p[k] + (mid[k] if k < len(mid) else 0) for k in range(2, n)]
        base = spin(cam.iso(centre), cam.planes)
        base[0] += (0.5 - pc) * a
        base[1] += pr - 0.5
        for ax in axes[:1]:
            base[2] -= mid[ax] if ax < len(mid) else 0
        out.base = base
        out.s = _unit(n, 0, a)
        out.t = _unit(n, 1, -1.0)
        out.q = [_unit(n, 2 + i) for i in range(len(axes))]
        out.rest = [_unit(n, k) for k in range(2 + len(axes), n)]
    else:
        if spun:
            pc, pr, mid = pivot
            centre = [p[0] + pc, p[1] - pr] + list(mid)
            local = [(0.5 - pc) * a, pr - 0.5] + [p[k] - mid[k - 2] for k in range(2, n)]
            base = [x + y for x, y in zip(cam.iso(centre), spin(local, spun))]
        else:
            base = cam.iso([p[0] + t.vx + 0.5, p[1] + t.vy - 0.5] + list(p[2:]))
        turn = lambda vec: spin(spin(vec, spun), cam.planes)
        out.base = spin(base, cam.planes)
        out.s = turn(_unit(n, 0, a))
        out.t = turn(_unit(n, 1, -1.0))
        out.q = [turn(_unit(n, ax)) for ax in axes]
        out.rest = [turn(_unit(n, k)) for k in range(2, n) if k not in axes]
    out.layers = layers
    out.axes = axes
    out.steps = steps
    out.pivot = pivot
    out.spun = spun
    out.flat3d = all(i < 3 and j < 3 for i, j, _, _ in (spun if board else spun + cam.planes))
    return out


def visible(cam, fr, found):
    if not found.keys:
        return False
    lo, hi = found.low, found.high
    f = cam.f
    xs = []
    ys = []
    behind = 0
    for s in (lo[0], hi[0]):
        for t in (lo[1], hi[1]):
            for q in (lo[2], hi[2]):
                v = fr.point(s, t, q)
                if f:
                    den = f - v[2]
                    if den <= cam.near:
                        behind += 1
                        continue
                    k = cam.zoom * f / den
                else:
                    k = cam.zoom
                xs.append(cam.cx + v[0] * k / cam.a)
                ys.append(cam.cy - v[1] * k)
    if not xs:
        return False
    if behind:
        return True
    x0, y0, x1, y1 = cam.view
    return max(xs) >= x0 - 1 and min(xs) <= x1 + 1 and max(ys) >= y0 - 1 and min(ys) <= y1 + 1


def quads(cam, fr, found):
    out = []
    f = cam.f
    measured = bool(cam.far or cam.fog)
    a = cam.a
    basis = (fr.s, fr.t, fr.q[0] if fr.q else _unit(cam.n, 2))
    base = fr.base
    for face in found.faces:
        eu = basis[face.u]
        ev = basis[face.v]
        en = basis[face.normal]
        at, lou, lov = face.at, face.lou, face.lov
        o = [b + at * x + lou * y + lov * z for b, x, y, z in zip(base, en, eu, ev)]
        if not face.plate and fr.flat3d:
            scale = face.sign / (a if face.normal == 0 else 1.0)
            facing = en[2] * scale
            if f:
                facing = facing * f - (en[0] * o[0] + en[1] * o[1] + en[2] * o[2]) * scale
            if facing <= 1e-12:
                continue
        es = [x * face.du for x in eu]
        et = [x * face.dv for x in ev]
        if measured:
            gram = (sum([x * x for x in o]), sum([x * y for x, y in zip(o, es)]), sum([x * y for x, y in zip(o, et)]),
                    sum([x * x for x in es]), sum([x * x for x in et]), sum([x * y for x, y in zip(es, et)]))
        else:
            gram = None
        out.append((tuple(o[:3]), tuple(es[:3]), tuple(et[:3]), gram, face.w, face.h, face.tex, face.raw, face.plate))
    return out


def _clip(corners, limit):
    out = []
    for i, a in enumerate(corners):
        b = corners[(i + 1) % len(corners)]
        ina = a[2] < limit
        if ina:
            out.append(a)
        if ina != (b[2] < limit):
            k = (limit - a[2]) / (b[2] - a[2])
            out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, limit))
    return out


def _samples(a, b):
    return max(1, min(4, math.ceil(max(abs(b[0] - a[0]), abs(b[1] - a[1])) - 1e-6)))


def raster(faces, cx, cy, a, zoom, f, near, far, view):
    x0, y0, x1, y1 = view
    floor = math.floor
    sqrt = math.sqrt
    buf = {}
    pending = {}

    def project(p):
        k = zoom * f / (f - p[2]) if f else zoom
        return cx + p[0] * k / a, cy - p[1] * k

    def distance(gram, s, t):
        oo, os_, ot, ss, tt, st = gram
        return sqrt(max(0.0, oo + 2 * s * os_ + 2 * t * ot + s * s * ss + t * t * tt + 2 * s * t * st))

    def stamp(o, es, et, gram, s, t, tex):
        p = (o[0] + s * es[0] + t * et[0], o[1] + s * es[1] + t * et[1], o[2] + s * es[2] + t * et[2])
        if f and f - p[2] <= near:
            return
        px, py = project(p)
        col, row = floor(px), floor(py)
        if not (x0 <= col < x1 and y0 <= row < y1):
            return
        dist = distance(gram, s, t) if gram is not None else 0.0
        if far and dist > far:
            return
        held = pending.get((row, col))
        if held is None or p[2] >= held[0]:
            pending[row, col] = (p[2], tex, dist)

    for o, es, et, gram, w, h, tex, _, plate in faces:
        ox, oy, oz = o
        sx, sy, sz = es
        tx, ty, tz = et
        corners = [o,
                   (ox + w * sx, oy + w * sy, oz + w * sz),
                   (ox + w * sx + h * tx, oy + w * sy + h * ty, oz + w * sz + h * tz),
                   (ox + h * tx, oy + h * ty, oz + h * tz)]
        if f:
            corners = _clip(corners, f - near)
        if not corners:
            continue
        screen = [project(p) for p in corners]
        xs = [p[0] for p in screen]
        ys = [p[1] for p in screen]
        lo_c = max(x0, floor(min(xs) - 0.5))
        hi_c = min(x1, floor(max(xs) - 0.499) + 1)
        lo_r = max(y0, floor(min(ys) - 0.5))
        hi_r = min(y1, floor(max(ys) - 0.499) + 1)
        if lo_c >= hi_c or lo_r >= hi_r:
            continue
        for row in range(lo_r, hi_r):
            uy = (cy - (row + 0.5 + _JY)) / zoom
            for col in range(lo_c, hi_c):
                ux = (col + 0.5 + _JX - cx) * a / zoom
                if f:
                    a11 = f * sx + ux * sz
                    a12 = f * tx + ux * tz
                    a21 = f * sy + uy * sz
                    a22 = f * ty + uy * tz
                    b1 = ux * (f - oz) - f * ox
                    b2 = uy * (f - oz) - f * oy
                else:
                    a11, a12, a21, a22 = sx, tx, sy, ty
                    b1 = ux - ox
                    b2 = uy - oy
                det = a11 * a22 - a12 * a21
                if -1e-12 < det < 1e-12:
                    continue
                s = (b1 * a22 - a12 * b2) / det
                if not 0.0 <= s < w:
                    continue
                t = (a11 * b2 - b1 * a21) / det
                if not 0.0 <= t < h:
                    continue
                index = tex[int(t) * w + int(s)]
                if index < 0:
                    continue
                z = oz + s * sz + t * tz
                if f and f - z <= near:
                    continue
                dist = distance(gram, s, t) if gram is not None else 0.0
                if far and dist > far:
                    continue
                held = buf.get((row, col))
                if held is None or z >= held[0] - _TIE:
                    buf[row, col] = (z, index, dist)
        if plate:
            mid = (ox + (w * sx + h * tx) / 2, oy + (w * sy + h * ty) / 2, oz + (w * sz + h * tz) / 2)
            du = (mid[0] + sx, mid[1] + sy, mid[2] + sz)
            dv = (mid[0] + tx, mid[1] + ty, mid[2] + tz)
            if f and (f - mid[2] <= near or f - du[2] <= near or f - dv[2] <= near):
                continue
            m = project(mid)
            u = project(du)
            v = project(dv)
            if abs((u[0] - m[0]) * (v[1] - m[1]) - (u[1] - m[1]) * (v[0] - m[0])) >= 1.0 - 1e-6:
                continue
            ns = _samples(m, u)
            nt = _samples(m, v)
            for j in range(h * nt):
                for i in range(w * ns):
                    index = tex[j // nt * w + i // ns]
                    if index >= 0:
                        stamp(o, es, et, gram, (i + 0.5) / ns, (j + 0.5) / nt, index)
    if not buf and not pending:
        for o, es, et, gram, w, h, tex, _, _ in faces:
            for j in range(h):
                for i in range(w):
                    index = tex[j * w + i]
                    if index >= 0:
                        stamp(o, es, et, gram, i + 0.5, j + 0.5, index)
    for spot, value in pending.items():
        if spot not in buf:
            buf[spot] = value
    return [(row, col, z, index, dist) for (row, col), (z, index, dist) in buf.items()]


class Hit:
    __slots__ = ('obj', 'point', 'cell', 'coord', 'normal', 'distance')

    def __init__(self, obj, point, cell, coord, normal, distance):
        self.obj = obj
        self.point = point
        self.cell = cell
        self.coord = coord
        self.normal = normal
        self.distance = distance

    def __repr__(self):
        return 'Hit(cell=%r, distance=%.3f, normal=%r)' % (self.cell, self.distance, self.normal)


def _unspin(vec, planes):
    for i, j, c, s in reversed(planes):
        a = vec[i]
        b = vec[j]
        vec[i] = a * c + b * s
        vec[j] = b * c - a * s
    return vec


def towards_world(cam, point):
    u = _unspin(list(point), cam.planes)
    found = [u[0] / cam.a + cam.cam[0] - cam.xoff + cam.cx, u[1] - cam.yoff + cam.cam[1] - cam.cy]
    found.extend([u[k] + cam.cam[k] for k in range(2, cam.n)])
    return tuple(found)


def direction_world(cam, vec):
    u = _unspin(list(vec), cam.planes)
    u[0] /= cam.a
    return tuple(u)


def cellat(point):
    return (math.floor(point[0]), math.ceil(point[1])) + tuple([int(math.floor(v + 0.5)) for v in point[2:]])


def screenray(cam, column, row):
    n = cam.n
    ux = (column + 0.5 - cam.cx) * cam.a / cam.zoom
    uy = (cam.cy - (row + 0.5)) / cam.zoom
    origin = [0.0] * n
    vec = [0.0] * n
    if cam.f:
        origin[2] = cam.f
        vec[0], vec[1], vec[2] = ux, uy, -cam.f
        size = math.sqrt(ux * ux + uy * uy + cam.f * cam.f)
        vec = [v / size for v in vec]
    else:
        origin[0], origin[1], origin[2] = ux, uy, _ORTHO
        vec[2] = -1.0
    return towards_world(cam, origin), direction_world(cam, vec)


def _slab(o, d, low, high, lo, hi):
    normal = None
    for i in range(len(o)):
        if -1e-12 < d[i] < 1e-12:
            if not low[i] <= o[i] < high[i]:
                return None
            continue
        t0 = (low[i] - o[i]) / d[i]
        t1 = (high[i] - o[i]) / d[i]
        sign = -1
        if t0 > t1:
            t0, t1 = t1, t0
            sign = 1
        if t0 > lo:
            lo = t0
            normal = (i, sign)
        if t1 < hi:
            hi = t1
        if lo > hi:
            return None
    return lo, hi, normal


def _voxels(t, fr):
    key = tuple([(offset, id(plane)) for offset, plane in fr.layers]) + (fr.axes, fr.steps)
    found = t.__dict__.get('_voxel_cache')
    if found is None or found[0] != key:
        solid = {}
        for offset, plane in fr.layers:
            path = tuple([int(round((offset[ax] if ax < len(offset) else 0) / step))
                          for ax, step in zip(fr.axes, fr.steps)])
            for (c, r), cell in plane.items():
                if cell[0] != ' ':
                    solid[(c, r) + path] = cell
        if solid:
            dims = len(next(iter(solid)))
            low = tuple([min([v[i] for v in solid]) for i in range(dims)])
            high = tuple([max([v[i] for v in solid]) for i in range(dims)])
        else:
            low = high = ()
        found = t.__dict__['_voxel_cache'] = (key, solid, low, high, fr.layers)
    return found[1], found[2], found[3]


def _cast(t, fr, origin, vec, limit):
    solid, low, high = _voxels(t, fr)
    if not solid:
        return None
    a2 = sum([x * x for x in fr.s])
    rel = [o - b for o, b in zip(origin, fr.base)]
    axes = [(fr.s, a2), (fr.t, 1.0)] + [(q, 1.0) for q in fr.q] + [(e, 1.0) for e in fr.rest]
    o = [sum([x * y for x, y in zip(rel, e)]) / size for e, size in axes]
    d = [sum([x * y for x, y in zip(vec, e)]) / size for e, size in axes]
    dims = len(low)
    scale = (1, 1) + fr.steps
    half = (0.5, 0.5) + tuple([min(step, 1) / 2 for step in fr.steps])
    rest = len(o) - dims
    bottom = [low[i] * scale[i] - scale[i] / 2 for i in range(dims)] + [-0.5] * rest
    top = [high[i] * scale[i] + scale[i] / 2 for i in range(dims)] + [0.5] * rest
    box = _slab(o, d, bottom, top, 0.0, limit)
    if box is None:
        return None
    start, stop = box[0], box[1]
    at = []
    move = []
    edge = []
    delta = []
    for i in range(dims):
        where = o[i] + d[i] * (start + 1e-9)
        cell = min(high[i], max(low[i], int(math.floor(where / scale[i] + 0.5))))
        at.append(cell)
        if d[i] > 1e-12:
            move.append(1)
            edge.append(((cell + 0.5) * scale[i] - o[i]) / d[i])
            delta.append(scale[i] / d[i])
        elif d[i] < -1e-12:
            move.append(-1)
            edge.append(((cell - 0.5) * scale[i] - o[i]) / d[i])
            delta.append(-scale[i] / d[i])
        else:
            move.append(0)
            edge.append(math.inf)
            delta.append(math.inf)
    while True:
        key = tuple(at)
        if key in solid:
            centre = [at[i] * scale[i] for i in range(dims)] + [0.0] * rest
            sizes = half + (0.5,) * rest
            found = _slab(o, d, [c - h for c, h in zip(centre, sizes)], [c + h for c, h in zip(centre, sizes)], 0.0, limit)
            if found is not None:
                normal = None
                if found[2] is not None:
                    i, sign = found[2]
                    e, size = axes[i]
                    length = math.sqrt(size)
                    normal = [sign * x / length for x in e]
                return found[0], key, normal, centre
        i = min(range(dims), key=edge.__getitem__)
        if edge[i] > stop:
            return None
        at[i] += move[i]
        if not low[i] <= at[i] <= high[i]:
            return None
        edge[i] += delta[i]


def raycast(cam, objs, origin, direction=None, to=None, distance=None, ignore=(), where=None, every=False):
    n = cam.n
    a = cam.a
    origin = list(origin)
    origin += list(cam.cam[len(origin):n])
    if (direction is None) == (to is None):
        raise TypeError('give either a direction or a target point')
    if to is not None:
        to = list(to) + origin[len(to):]
        direction = [t - o for t, o in zip(to, origin)]
    vec = list(direction) + [0.0] * (n - len(direction))
    vec[0] *= a
    size = math.sqrt(sum([v * v for v in vec]))
    if not size:
        return [] if every else None
    vec = [v / size for v in vec]
    limit = math.inf if distance is None else distance
    if to is not None and distance is None:
        limit = size
    start = spin(cam.iso(origin), cam.planes)
    vec = spin(vec, cam.planes)
    skip = {id(getattr(o, 'obj', o)) for o in ignore}
    found = []
    best = limit
    for obj in objs:
        t = getattr(obj, 'transform', None)
        if t is None or id(obj) in skip or not t.show or not t.projected or (where is not None and not where(obj)):
            continue
        fr = frame(cam, t)
        got = _cast(t, fr, start, vec, limit if every else best)
        if got is None:
            continue
        dist, coord, normal, centre = got
        point = towards_world(cam, [s + dist * v for s, v in zip(start, vec)])
        middle = list(fr.base)
        for value, e, size2 in zip(centre, [fr.s, fr.t] + fr.q, [a * a, 1.0] + [1.0] * len(fr.q)):
            middle = [m + value * x for m, x in zip(middle, e)]
        middle = towards_world(cam, middle)
        cell = (int(math.floor(middle[0])), int(math.floor(middle[1] + 1))) + tuple([int(math.floor(v + 0.5)) for v in middle[2:]])
        if normal is not None:
            normal = tuple([0.0 if abs(v) < 1e-9 else v for v in _unspin(list(normal), cam.planes)])
        hit = Hit(obj, point, cell, coord, normal, dist)
        if every:
            found.append(hit)
        elif dist <= best:
            best = dist
            found = [hit]
    if every:
        return sorted(found, key=lambda h: h.distance)
    return found[0] if found else None


def overlap(cam, objs, center, radius, ignore=(), where=None, measure=False):
    n = cam.n
    a = cam.a
    center = list(center) + list(cam.cam[len(center):n])
    point = spin(cam.iso(center), cam.planes)
    skip = {id(getattr(o, 'obj', o)) for o in ignore}
    found = []
    for obj in objs:
        t = getattr(obj, 'transform', None)
        if t is None or id(obj) in skip or not t.show or not t.projected or (where is not None and not where(obj)):
            continue
        fr = frame(cam, t)
        solid, low, high = _voxels(t, fr)
        if not solid:
            continue
        rel = [o - b for o, b in zip(point, fr.base)]
        axes = [(fr.s, a * a), (fr.t, 1.0)] + [(q, 1.0) for q in fr.q] + [(e, 1.0) for e in fr.rest]
        local = [sum([x * y for x, y in zip(rel, e)]) / size for e, size in axes]
        unit = [a] + [1.0] * (len(local) - 1)
        scale = (1, 1) + fr.steps
        half = [0.5, 0.5] + [min(step, 1) / 2 for step in fr.steps]
        rest = len(local) - len(low)
        best = None
        near = []
        for i, value in enumerate(local):
            if i < len(low):
                reach = radius / unit[i] + half[i]
                near.append(range(max(low[i], math.ceil((value - reach) / scale[i])),
                                  min(high[i], math.floor((value + reach) / scale[i])) + 1))
        total = 1
        for span in near:
            total *= len(span)
        keys = [key for key in itertools.product(*near) if key in solid] if total < len(solid) else solid
        for key in keys:
            total = 0.0
            for i, value in enumerate(local):
                if i < len(key):
                    gap = abs(value - key[i] * scale[i]) - half[i]
                else:
                    gap = abs(value) - 0.5
                if gap > 0:
                    total += (gap * unit[i]) ** 2
            if total <= radius * radius and (best is None or total < best):
                best = total
        if best is not None:
            found.append((math.sqrt(best), len(found), obj))
    found.sort(key=lambda item: item[:2])
    if measure:
        return [(gap, obj) for gap, _, obj in found]
    return [obj for _, _, obj in found]


def slide(cam, objs, point, delta, radius, ignore=(), where=None):
    point = list(point) + list(cam.cam[len(point):cam.n])
    delta = list(delta) + [0.0] * (len(point) - len(delta))
    size = math.sqrt((delta[0] * cam.a) ** 2 + sum([v * v for v in delta[1:]]))
    if not size:
        return tuple(point)
    steps = min(64, max(1, math.ceil(size / max(radius, 0.25))))

    def gaps(at):
        return {id(o): gap for gap, o in overlap(cam, objs, at, radius, ignore, where, True)}

    held = gaps(point)

    def attempt(move):
        nonlocal held
        at = [p + m for p, m in zip(point, move)]
        near = gaps(at)
        if any([gap < held.get(key, radius) - 1e-9 for key, gap in near.items()]):
            return False
        point[:] = at
        held = near
        return True

    part = [v / steps for v in delta]
    for _ in range(steps):
        if attempt(part):
            continue
        for i, value in enumerate(part):
            if value:
                attempt([value if k == i else 0.0 for k in range(len(part))])
    return tuple(point)

import math

from . import cells as _cells

EPS = 1e-6


def spin(vec, planes):
    for i, j, c, s in planes:
        a = vec[i]
        b = vec[j]
        vec[i] = a * c - b * s
        vec[j] = a * s + b * c
    return vec


class Projector:
    __slots__ = ('n', 'a', 'f', 'planes', 'cam', 'xoff', 'yoff', 'cx', 'cy', 'view', 'dc', 'dr', 'far', 'near', 'fog')

    def __init__(self, sc, view):
        n = self.n = sc._axes.n
        self.a = a = sc.aspect or 0.5
        lens = sc.camera.lens
        fog = sc.fog
        self.f = lens.perspective
        self.planes = planes = sc.camera.transform.spun()
        self.cam = list(sc.camera.transform.pos)
        self.xoff = sc.view.x
        self.yoff = -sc.view.y
        self.view = view
        self.cx = (view[0] + view[2]) / 2
        self.cy = (view[1] + view[3]) / 2
        self.dc = spin([a] + [0.0] * (n - 1), planes)
        self.dr = spin([0.0, -1.0] + [0.0] * (n - 2), planes)
        self.far = lens.far
        self.near = max(lens.near, EPS)
        self.fog = (fog.start, fog.distance) if fog.distance else None

    def iso(self, point):
        cam = self.cam
        u = [0.0] * self.n
        u[0] = (point[0] - cam[0] + self.xoff - self.cx) * self.a
        u[1] = point[1] + self.yoff - cam[1] + self.cy
        for k in range(2, self.n):
            u[k] = (point[k] if k < len(point) else 0) - cam[k]
        return u

    def base(self, origin):
        point = [origin[0] + 0.5, origin[1] - 0.5]
        point.extend(origin[2:])
        return spin(self.iso(point), self.planes)

    def rig(self, origin, turns, pivot):
        n = self.n
        a = self.a
        pc, pr, mid = pivot
        centre = [origin[0] + pc, origin[1] - pr] + [0] * (n - 2)
        local = [(0.5 - pc) * a, pr - 0.5] + [0.0] * (n - 2)
        for k in range(2, n):
            centre[k] = mid[k - 2]
            local[k] = (origin[k] if k < len(origin) else 0) - mid[k - 2]
        shift = self.iso(centre)
        moved = spin(local, turns)
        base = spin([shift[k] + moved[k] for k in range(n)], self.planes)
        dc = spin(spin([a] + [0.0] * (n - 1), turns), self.planes)
        dr = spin(spin([0.0, -1.0] + [0.0] * (n - 2), turns), self.planes)
        return base, dc, dr

    def point(self, origin):
        u = self.base(origin)
        if self.f:
            den = self.f - u[2]
            if den <= EPS:
                return None
            s = self.f / den
        else:
            s = 1.0
        return self.cx + u[0] * s / self.a, self.cy - u[1] * s, s


def _dot(a, b):
    return sum([x * y for x, y in zip(a, b)])


REACH = 4
PASSES = 2


def _bits(mask, left):
    while mask:
        low = mask & -mask
        yield left + low.bit_length() - 1
        mask ^= low


def _holes(own, cells):
    if not own:
        return []
    left = min(key[1] for key in own)
    rows = {}
    for r, c in own:
        rows[r] = rows.get(r, 0) | (1 << (c - left))
    spots = set()
    for r, mask in rows.items():
        up = rows.get(r - 1)
        down = rows.get(r + 1)
        if not up or not down:
            continue
        empty = ~mask
        for c in _bits(empty & (mask << 1) & (mask >> 1) & up & down, left):
            spots.add((r, c))
        flat = empty & (empty >> 1) & (mask << 1) & (mask >> 2) & up & (up >> 1) & down & (down >> 1)
        for c in _bits(flat, left):
            spots.add((r, c))
            spots.add((r, c + 1))
        below = rows.get(r + 2)
        if below:
            tall = empty & ~down & (mask << 1) & (mask >> 1) & (down << 1) & (down >> 1) & up & below
            for c in _bits(tall, left):
                spots.add((r, c))
                spots.add((r + 1, c))
    found = []
    for spot in spots:
        r, c = spot
        around = [cells[key] for key in ((r, c - 1), (r, c + 1), (r - 1, c), (r + 1, c)) if key in cells]
        found.append((spot, max(around, key=lambda v: v[0])))
    return found


_AROUND = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def _sweep(a, b, cells, reach, view, own, geo):
    dr = b[0] - a[0]
    dc = b[1] - a[1]
    if max(abs(dr), abs(dc)) <= (0.5 if geo[6] else 1):
        return
    floor = math.floor
    if max(abs(floor(b[0]) - floor(a[0])), abs(floor(b[1]) - floor(a[1]))) > reach:
        return
    _span(a, b, cells, reach, view, own)
    ax, ay, bx, by, hx, hy, tilted, focal = geo
    if focal:
        far = focal - a[2]
        near = focal - b[2]
        if far <= EPS or near <= EPS:
            return
        s = focal * (1 / far + 1 / near) / 2
    else:
        s = 1.0
    if tilted:
        ax *= s
        ay *= s
        bx *= s
        by *= s
    else:
        ax = 2 * hx * s
        ay = 0.0
        bx = 0.0
        by = 2 * hy * s
    det = ax * by - ay * bx
    if abs(det) < 1e-9:
        return
    x0, y0, x1, y1 = view
    ex = (abs(ax) + abs(bx)) / 2
    ey = (abs(ay) + abs(by)) / 2
    lo_c = max(floor(min(a[1], b[1]) - ex), x0)
    hi_c = min(floor(max(a[1], b[1]) + ex) + 1, x1)
    lo_r = max(floor(min(a[0], b[0]) - ey), y0)
    hi_r = min(floor(max(a[0], b[0]) + ey) + 1, y1)
    if lo_c >= hi_c or lo_r >= hi_r:
        return
    du = (dc * by - dr * bx) / det
    dv = (ax * dr - ay * dc) / det
    if -1.0 <= du <= 1.0 and -1.0 <= dv <= 1.0:
        return
    get_cell = cells.get
    pad = 0.5 + 1e-9
    for rr in range(lo_r, hi_r):
        qy = rr + 0.5 - a[0]
        for cc in range(lo_c, hi_c):
            qx = cc + 0.5 - a[1]
            u = (qx * by - qy * bx) / det
            v = (ax * qy - ay * qx) / det
            lo = 0.0
            hi = 1.0
            if du > 1e-12 or du < -1e-12:
                t0 = (u - pad) / du
                t1 = (u + pad) / du
                if t0 > t1:
                    t0, t1 = t1, t0
                if t0 > lo:
                    lo = t0
                if t1 < hi:
                    hi = t1
            elif u > pad or u < -pad:
                continue
            if lo > hi:
                continue
            if dv > 1e-12 or dv < -1e-12:
                t0 = (v - pad) / dv
                t1 = (v + pad) / dv
                if t0 > t1:
                    t0, t1 = t1, t0
                if t0 > lo:
                    lo = t0
                if t1 < hi:
                    hi = t1
            elif v > pad or v < -pad:
                continue
            if lo > hi:
                continue
            end = a if lo + hi < 1 else b
            held = get_cell((rr, cc))
            if held is None or end[2] >= held[0]:
                cells[rr, cc] = (end[2], end[3], end[4])
            if own is not None:
                own.add((rr, cc))


def _span(a, b, cells, reach, view, own):
    dr = b[0] - a[0]
    dc = b[1] - a[1]
    if -1 <= dr <= 1 and -1 <= dc <= 1:
        return
    floor = math.floor
    ar = floor(a[0])
    ac = floor(a[1])
    gap = max(abs(floor(b[0]) - ar), abs(floor(b[1]) - ac))
    if gap <= 1 or gap > reach:
        return
    x0, y0, x1, y1 = view
    lo = 0.0
    hi = 1.0
    for start, delta, low, high in ((a[0], dr, y0, y1), (a[1], dc, x0, x1)):
        if delta > 1e-12 or delta < -1e-12:
            t0 = (low - start) / delta
            t1 = (high - start) / delta
            if t0 > t1:
                t0, t1 = t1, t0
            if t0 > lo:
                lo = t0
            if t1 < hi:
                hi = t1
        elif start < low or start >= high:
            return
    if lo > hi:
        return
    first = max(1, math.floor(lo * gap))
    last = min(gap - 1, math.ceil(hi * gap))
    get_cell = cells.get
    for n in range(first, last + 1):
        f = n / gap
        spot = (floor(a[0] + dr * f), floor(a[1] + dc * f))
        if spot[0] < y0 or spot[0] >= y1 or spot[1] < x0 or spot[1] >= x1:
            continue
        near = a if f < 0.5 else b
        held = get_cell(spot)
        if held is None or near[2] >= held[0]:
            cells[spot] = (near[2], near[3], near[4])
            if own is not None:
                own.add(spot)


_FORWARD = ((1, 0), (0, 1), (1, 1), (1, -1))


def _links(rec, cells, reach, view, own=None):
    get = rec.get
    for (c, r), a in rec.items():
        for dc, dr in _FORWARD:
            b = get((c + dc, r + dr))
            if b is not None:
                _span(a, b, cells, reach, view, own)


def _bridges(lat, cells, reach, spacing, view, own=None, feet=None):
    if len(lat) < 2:
        return
    for tag, rec in lat.items():
        geo = feet.get(tag) if feet else None
        for k, (_, step) in enumerate(spacing):
            if step > 1 + 1e-9:
                continue
            other = lat.get(tag[:k] + (tag[k] + 1,) + tag[k + 1:])
            if other is None:
                continue
            get = other.get
            for key, a in rec.items():
                b = get(key)
                if b is not None:
                    if geo is None:
                        _span(a, b, cells, reach, view, own)
                    else:
                        _sweep(a, b, cells, reach, view, own, geo)
                    continue
                c, r = key
                for dc, dr in _AROUND:
                    b = get((c + dc, r + dr))
                    if b is None:
                        continue
                    if geo is None:
                        _span(a, b, cells, reach, view, own)
                    else:
                        _sweep(a, b, cells, reach, view, own, geo)


class depthbuffer:
    __slots__ = ('cells', 'cam', 'lat', 'steps', 'own', 'feet')

    def __init__(self, cam):
        self.cells = {}
        self.cam = cam
        self.lat = None
        self.own = None
        self.steps = ()
        self.feet = {}

    def open(self, steps=None):
        self.lat = {}
        self.own = set()
        self.feet = {}
        self.steps = tuple(sorted(steps.items())) if steps else ()

    def lattice(self, offset):
        return tuple([int(round((offset[k] if k < len(offset) else 0) / step)) for k, step in self.steps])

    def close(self):
        lat = self.lat
        own = self.own
        self.lat = None
        self.own = None
        if not lat:
            return
        cells = self.cells
        view = self.cam.view
        reach = REACH * max(view[2] - view[0], view[3] - view[1])
        for rec in lat.values():
            _links(rec, cells, reach, view, own)
        if len(lat) < 2:
            return
        _bridges(lat, cells, reach, self.steps, view, own, self.feet)
        get = cells.get
        for _ in range(PASSES):
            found = _holes(own, cells)
            if not found:
                break
            for key, value in found:
                held = get(key)
                if held is None or value[0] >= held[0]:
                    cells[key] = value
                own.add(key)

    def plane(self, origin, plane, offset=()):
        cam = self.cam
        self.splat(plane, cam.base(origin), cam.dc, cam.dr, offset)

    def splat(self, plane, base, dcv, drv, offset=()):
        cam = self.cam
        f = cam.f
        a = cam.a
        cx = cam.cx
        cy = cam.cy
        x0, y0, x1, y1 = cam.view
        xb, yb, zb = base[:3]
        dcx, dcy, dcz = dcv[:3]
        drx, dry, drz = drv[:3]
        hx0 = 0.5 * (abs(dcx) + abs(drx)) / a
        hy0 = 0.5 * (abs(dcy) + abs(dry))
        tilted = abs(dcy) > 1e-9 or abs(drx) > 1e-9
        far = cam.far
        near = cam.near
        measured = bool(far or cam.fog)
        if measured:
            bb = _dot(base, base)
            bc = 2 * _dot(base, dcv)
            br = 2 * _dot(base, drv)
            cc = _dot(dcv, dcv)
            rr = _dot(drv, drv)
            cr = 2 * _dot(dcv, drv)
        buf = self.cells
        get = buf.get
        lat = self.lat
        rec = lat.setdefault(self.lattice(offset), {}) if lat is not None else None
        if rec is not None:
            self.feet[self.lattice(offset)] = (dcx / a, -dcy, drx / a, -dry, hx0, hy0, tilted, self.cam.f)
        own = self.own
        floor = math.floor
        ceil = math.ceil
        for spot, cell in plane.items():
            c, r = spot
            dist = 0.0
            if measured:
                dist = math.sqrt(max(0.0, bb + c * bc + r * br + c * c * cc + r * r * rr + c * r * cr))
                if far and dist > far:
                    continue
            z = zb + c * dcz + r * drz
            if f:
                den = f - z
                if den <= near:
                    continue
                s = f / den
            else:
                s = 1.0
            pc = cx + (xb + c * dcx + r * drx) * s / a
            pr = cy - (yb + c * dcy + r * dry) * s
            if rec is not None:
                rec[spot] = (pr, pc, z, cell, dist)
            hx = hx0 * s
            hy = hy0 * s
            c0 = ceil(pc - hx - 0.5 - 1e-9)
            c1 = ceil(pc + hx - 0.5 - 1e-9)
            if c1 <= c0:
                c0 = floor(pc)
                c1 = c0 + 1
            r0 = ceil(pr - hy - 0.5 - 1e-9)
            r1 = ceil(pr + hy - 0.5 - 1e-9)
            if r1 <= r0:
                r0 = floor(pr)
                r1 = r0 + 1
            if c0 < x0:
                c0 = x0
            if c1 > x1:
                c1 = x1
            if r0 < y0:
                r0 = y0
            if r1 > y1:
                r1 = y1
            if c0 >= c1 or r0 >= r1:
                continue
            if tilted:
                ax = dcx * s / a
                ay = -dcy * s
                bx = drx * s / a
                by = -dry * s
                det = ax * by - ay * bx
                hits = []
                if abs(det) > 1e-9:
                    for rr_ in range(r0, r1):
                        for cc_ in range(c0, c1):
                            qx = cc_ + 0.5 - pc
                            qy = rr_ + 0.5 - pr
                            u = (qx * by - qy * bx) / det
                            v = (ax * qy - ay * qx) / det
                            if -0.5 - 1e-9 <= u <= 0.5 + 1e-9 and -0.5 - 1e-9 <= v < 0.5 + 1e-9:
                                hits.append((rr_, cc_))
                if not hits:
                    hits.append((min(max(floor(pr), y0), y1 - 1), min(max(floor(pc), x0), x1 - 1)))
                else:
                    heart = (floor(pr), floor(pc))
                    if y0 <= heart[0] < y1 and x0 <= heart[1] < x1 and heart not in hits:
                        hits.append(heart)
                for key in hits:
                    held = get(key)
                    if held is None or z >= held[0]:
                        buf[key] = (z, cell, dist)
                    if own is not None:
                        own.add(key)
                continue
            for rr_ in range(r0, r1):
                for cc_ in range(c0, c1):
                    key = (rr_, cc_)
                    held = get(key)
                    if held is None or z >= held[0]:
                        buf[key] = (z, cell, dist)
                    if own is not None:
                        own.add(key)

    def text(self, fade=None):
        x0, y0, x1, y1 = self.cam.view
        rows = [[None] * (x1 - x0) for _ in range(y1 - y0)]
        fog = self.cam.fog
        for (r, c), (_, cell, dist) in self.cells.items():
            if fog is not None and fade is not None:
                start, end = fog
                amount = (dist - start) / (end - start) if end > start else (1.0 if dist >= end else 0.0)
                if amount > 0:
                    cell = fade(cell, amount)
            rows[r - y0][c - x0] = cell
        return _cells.build(rows)

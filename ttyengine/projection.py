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
    __slots__ = ('n', 'a', 'f', 'planes', 'cam', 'xoff', 'yoff', 'cx', 'cy', 'view', 'dc', 'dr', 'far', 'near', 'fog', 'zoom')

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
        self.zoom = lens.zoom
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

    def point(self, origin):
        u = self.base(origin)
        return self.screen(u)

    def screen(self, u):
        if self.f:
            den = self.f - u[2]
            if den <= EPS:
                return None
            s = self.f / den
        else:
            s = 1.0
        s *= self.zoom
        return self.cx + u[0] * s / self.a, self.cy - u[1] * s, s


class depthbuffer:
    __slots__ = ('cells', 'cam')

    def __init__(self, cam):
        self.cells = {}
        self.cam = cam

    def put(self, hits, cells):
        buf = self.cells
        get = buf.get
        for row, col, z, index, dist in hits:
            key = (row, col)
            held = get(key)
            if held is None or z >= held[0]:
                buf[key] = (z, cells[index], dist)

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

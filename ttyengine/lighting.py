import math

from . import ansi
from . import spatial as _spatial
from .components.light import _style_parts, _STYLES
from .projection import spin

_STEPS = 32


class Sun:
    def __init__(self, direction, color, intensity, shadows):
        self.direction = direction
        self.color = color
        self.intensity = intensity
        self.shadows = shadows

    def state(self):
        return (tuple(self.direction), tuple(self.color), self.intensity, self.shadows)


class Lamp:
    def __init__(self, position, color, intensity, reach, shadows):
        self.position = position
        self.color = color
        self.intensity = intensity
        self.range = reach
        self.shadows = shadows

    def state(self):
        return (tuple(self.position), tuple(self.color), self.intensity, self.range, self.shadows)


class Lighting:
    def __init__(self, scene):
        self.scene = scene
        self.ambient = 0.25
        self.lights = []
        self._cache = {}

    def sun(self, direction=(1, -2, -1), color=(255, 255, 255), intensity=1.0, shadows=True):
        light = Sun(direction, color, intensity, shadows)
        self.lights.append(light)
        return light

    def point(self, position, color=(255, 255, 255), intensity=1.0, range=40, shadows=True):
        light = Lamp(position, color, intensity, range, shadows)
        self.lights.append(light)
        return light

    def remove(self, light):
        self.lights.remove(light)

    def state(self):
        if not self.lights:
            return ()
        return (self.ambient,) + tuple([light.state() for light in self.lights])

    def prepare(self, cam, tfs):
        casters = []
        for t in tfs:
            if t.projected and t.show and not t.billboard:
                fr = _spatial.frame(cam, t)
                if fr.layers:
                    casters.append((t, fr))
        found = []
        for light in self.lights:
            tint = [c / 255.0 * light.intensity for c in light.color]
            if isinstance(light, Sun):
                vec = list(light.direction) + [0.0] * (cam.n - 3)
                vec[0] *= cam.a
                size = math.sqrt(sum([v * v for v in vec])) or 1.0
                found.append((spin([-v / size for v in vec], cam.planes), None, tint, 0, light.shadows))
            else:
                point = list(light.position) + list(cam.cam[len(light.position):])
                found.append((None, spin(cam.iso(point), cam.planes), tint, light.range, light.shadows))
        return casters, found

    def level(self, cam, setup, point, normal, bias, soft=False):
        casters, lights = setup
        total = [self.ambient] * 3
        n = cam.n
        start = [p + v * bias for p, v in zip(point, normal)] + [0.0] * (n - 3)
        for vec, spot, tint, reach, shadows in lights:
            fade = 1.0
            limit = math.inf
            if spot is not None:
                delta = [s - p for s, p in zip(spot, start)]
                limit = math.sqrt(sum([v * v for v in delta]))
                if not limit or limit >= reach:
                    continue
                vec = [v / limit for v in delta]
                fade = 1.0 - limit / reach
            facing = vec[0] * normal[0] + vec[1] * normal[1] + vec[2] * normal[2]
            if soft:
                facing = 0.5 + 0.5 * facing
            if facing <= 0:
                continue
            if shadows and any([_spatial._cast(t, fr, start, vec, limit) is not None for t, fr in casters]):
                continue
            for i in range(3):
                total[i] += tint[i] * facing * fade
        return tuple([min(64, int(v * _STEPS + 0.5)) for v in total])

    def tint(self, cell, level):
        fgdef = tuple(self.scene.fgcolor)
        key = (cell, level, fgdef)
        found = self._cache.get(key)
        if found is None:
            char, style = cell
            parts = _STYLES.get(style)
            if parts is None:
                parts = _style_parts(style)
            fg, bg, rest = parts[3], parts[5], parts[6]

            def scale(color):
                return tuple([max(0, min(255, c * k // _STEPS)) for c, k in zip(color, level)])

            if bg is not None:
                rest += ansi.bg(*scale(bg))
            if char != ' ':
                rest += ansi.fg(*scale(fg if fg is not None else fgdef))
            if len(self._cache) > 16384:
                self._cache.clear()
            found = self._cache[key] = (char, rest)
        return found

    def draw(self, cam, fr, mesh, setup, draw, cells, buf, soft=False):
        groups = {}
        for face in mesh.faces:
            groups.setdefault((face.normal, face.sign), []).append(face)
        basis = (fr.s, fr.t, fr.q[0] if fr.q else None)
        for (axis, sign), faces in groups.items():
            part = _spatial.Mesh.__new__(_spatial.Mesh)
            part.faces = faces
            quads = _spatial.quads(cam, fr, part)
            if not quads:
                continue
            hits = draw(quads, cam.cx, cam.cy, cam.a, cam.zoom, cam.f, cam.near, cam.far, cam.view)
            vec = basis[axis][:3] if basis[axis] is not None else [0.0, 0.0, 1.0]
            size = math.sqrt(sum([v * v for v in vec])) or 1.0
            normal = [sign * v / size for v in vec]
            plate = faces[0].plate
            lit = []
            out = []
            for row, col, z, index, dist in hits:
                k = cam.zoom * cam.f / (cam.f - z) if cam.f else cam.zoom
                point = ((col + 0.5 - cam.cx) * cam.a / k, (cam.cy - row - 0.5) / k, z)
                facing = normal
                if plate:
                    eye = (-point[0], -point[1], cam.f - z) if cam.f else (0.0, 0.0, 1.0)
                    if sum([a * b for a, b in zip(eye, normal)]) < 0:
                        facing = [-v for v in normal]
                level = self.level(cam, setup, point, facing, 0.55 if plate else 0.03, soft)
                out.append((row, col, z, len(lit), dist))
                lit.append(self.tint(cells[index], level))
            buf.put(out, lit)

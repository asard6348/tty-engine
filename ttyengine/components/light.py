import math
import os
from .. import ansi
from .. import axes as _ax
from .shared import _wrap, _ALPHAS, _BGCODE, _FGCODE, _rebake, _unbake
from .inherit import _keyed, _lerpable
from .transform import transform, _SHADOW_VERSION, _LIGHT_REV
from ..rules import _matches

_STYLES = {}

try:
    from .. import _native as _nat
except ImportError:
    _nat = None
if os.environ.get('TTYENGINE_PURE'):
    _nat = None
_SHADER = []

def _style_parts(style):
    fa, back, ba = _ALPHAS(style) if style else (None, False, None)
    fgm = _FGCODE.search(style)
    bgm = _BGCODE.search(style)
    parts = (fa, back, ba,
             tuple(int(g) for g in fgm.groups()) if fgm else None,
             fgm.group(0) if fgm else None,
             tuple(int(g) for g in bgm.groups()) if bgm else None,
             _BGCODE.sub('', _FGCODE.sub('', style)))
    if len(_STYLES) >= 8192:
        _STYLES.clear()
    _STYLES[style] = parts
    return parts

def _shade_parts(style, t):
    parts = _STYLES.get(style)
    if parts is None:
        parts = _style_parts(style)
    fa, back, ba, fgfound, fgtext, bgfound, base = parts
    return (fa, back, ba, fgfound, fgtext, bgfound, base,
            bool(style) and t._has_background(style))

def _shader():
    if not _SHADER:
        _SHADER.append(_nat.Shader(math.hypot, _shade_parts, ansi.CSI))
    return _SHADER[0]

class light(_lerpable, _keyed):
    _angles = frozenset(('direction',))
    _colors = frozenset(('color',))
    _owned = ['light']
    _required = [transform]
    _watch = frozenset(('x', 'y', 'rotation', 'text', 'rtext', 'htext', 'aspect') + _ax.NAMES[2:])
    _settings = ('color', 'alpha', 'radius', 'falloff', 'shadows', 'shadowalpha', 'selfshadow',
                 'cone', 'direction', 'offset', 'mix', 'affect', 'on', 'glow', 'length', 'focus', 'translucent', 'faces')
    _stamps = {}

    def _ondiscard(self):
        self.scene.lights = [l for l in self.scene.lights if l is not self]
        _LIGHT_REV[0] += 1

    def __init__(self, obj, **kwargs):
        self.obj = obj
        self.t = obj.transform
        self.scene = obj.scene
        self._version = 0
        self._sig = None
        self._occ = None
        self._held = None
        self._thin = {}
        self._boxes = []
        self._deep = None
        self._origin = (0.0, 0.0)
        self._heading = None
        self._reachbox = None
        self._normal = (0.0, 1.0)
        self._color = (255, 255, 255)
        self._alpha = 1.0
        self._radius = 15
        self._falloff = 1.0
        self._shadows = True
        self._shadowalpha = 1.0
        self._selfshadow = False
        self._translucent = True
        self._cone = None
        self._direction = 0
        self._offset = (0, 0)
        self._mix = 0.35
        self._affect = None
        self._on = True
        self._glow = False
        self._length = 0.0
        self._focus = 0.0
        self._faces = 0.0
        self._glowkey = None
        self._glowrows = []
        self._halokey = None
        self._halorows = []
        self._cfg = kwargs.get('light', True)
        self.light = self._cfg
        def cb(attr):
            if attr in self._watch:
                self._touch()
        self._cb = cb
        cb._noref = True
        self.t.onchange(cb)
        self.scene.lights.append(self)
        _LIGHT_REV[0] += 1

    def _touch(self):
        self._version += 1
        _LIGHT_REV[0] += 1
        self._occ = None

    @property
    def light(self):
        return self._cfg
    @light.setter
    def light(self, value):
        self._cfg = value
        if isinstance(value, dict):
            for key, val in value.items():
                if key not in self._settings:
                    raise TypeError('unknown light setting: ' + str(key))
                setattr(self, key, val)

    @property
    def color(self):
        return self._color
    @color.setter
    def color(self, value):
        rgb = self.scene.styler.rgb(value)
        if rgb is None:
            raise ValueError('unknown light color: ' + str(value))
        self._color = rgb
        self._touch()

    @property
    def alpha(self):
        return self._alpha
    @alpha.setter
    def alpha(self, value):
        self._alpha = max(0.0, value)
        self._touch()

    @property
    def radius(self):
        return self._radius
    @radius.setter
    def radius(self, value):
        if value <= 0:
            raise ValueError('radius must be positive')
        self._radius = value
        self._touch()

    @property
    def falloff(self):
        return self._falloff
    @falloff.setter
    def falloff(self, value):
        if value <= 0:
            raise ValueError('falloff must be positive')
        self._falloff = value
        self._touch()

    @property
    def shadows(self):
        return self._shadows
    @shadows.setter
    def shadows(self, value):
        self._shadows = bool(value)
        self._touch()

    @property
    def shadowalpha(self):
        return self._shadowalpha
    @shadowalpha.setter
    def shadowalpha(self, value):
        self._shadowalpha = max(0.0, min(1.0, value))
        self._touch()

    @property
    def selfshadow(self):
        return self._selfshadow
    @selfshadow.setter
    def selfshadow(self, value):
        self._selfshadow = bool(value)
        self._touch()

    @property
    def translucent(self):
        return self._translucent
    @translucent.setter
    def translucent(self, value):
        self._translucent = bool(value)
        self._touch()

    @property
    def cone(self):
        return self._cone
    @cone.setter
    def cone(self, value):
        if value is not None and not 0 < value < 360:
            raise ValueError('cone must be between 0 and 360 degrees or None')
        self._cone = value
        self._touch()

    @property
    def direction(self):
        return self._direction
    @direction.setter
    def direction(self, value):
        self._direction = value
        self._touch()

    @property
    def offset(self):
        return self._offset
    @offset.setter
    def offset(self, value):
        x, y = value
        self._offset = (x, y)
        self._touch()

    @property
    def mix(self):
        return self._mix
    @mix.setter
    def mix(self, value):
        self._mix = max(0.0, min(1.0, value))
        self._touch()

    @property
    def affect(self):
        return self._affect
    @affect.setter
    def affect(self, value):
        self._affect = value
        self._touch()

    @property
    def on(self):
        return self._on
    @on.setter
    def on(self, value):
        self._on = bool(value)
        self._touch()

    @property
    def glow(self):
        return self._glow
    @glow.setter
    def glow(self, value):
        self._glow = bool(value)
        self._touch()

    @property
    def length(self):
        return self._length
    @length.setter
    def length(self, value):
        if value < 0:
            raise ValueError('length must not be negative')
        self._length = float(value)
        self._touch()

    @property
    def focus(self):
        return self._focus
    @focus.setter
    def focus(self, value):
        self._focus = max(0.0, min(1.0, value))
        self._touch()

    @property
    def faces(self):
        return self._faces
    @faces.setter
    def faces(self, value):
        self._faces = max(0.0, min(1.0, float(value)))
        self._touch()

    def facing(self, x, y, extra, normal):
        if not self._faces or normal is None:
            return 1.0
        lc = self.centre()
        ox, oy = self._origin
        a = self.t.aspect
        lx = (ox - x) * a
        ly = oy - y
        lz = (lc[0] if lc else 0.0) - (extra[0] if extra else 0.0)
        size = math.sqrt(lx * lx + ly * ly + lz * lz)
        if size < 1e-9:
            return 1.0
        dot = (normal[0] * lx + normal[1] * ly + normal[2] * lz) / size
        if not normal[3]:
            dot = abs(dot)
        return 1.0 - self._faces + self._faces * max(0.0, dot)

    def _affects(self, o):
        return _matches(self._affect, o)

    def origin(self):
        cx, cy = self.t.extent()[:2]
        A = self.t.aspect
        r = math.radians(self.t.rotation)
        u = self._offset[0] * A
        v = self._offset[1]
        return (cx + (u * math.cos(r) + v * math.sin(r)) / A,
                cy + (-u * math.sin(r) + v * math.cos(r)))

    def _plain_shadows(self):
        sc = self.scene
        key = (sc.objs.rev, _SHADOW_VERSION[0])
        cached = sc.__dict__.get('_plain_shadow_cache')
        if cached is None or cached[0] != key:
            plain = all(getattr(getattr(o, 'transform', None), '_shadow', None) is None for o in sc.objs)
            cached = sc._plain_shadow_cache = (key, plain)
        return cached[1]

    def _casters(self):
        if self._plain_shadows():
            ox, oy = self._origin
            span = self._radius + self._length / 2
            reach_x = span / self.t.aspect + 2
            reach_y = span + 2
            found = []
            me = self.obj
            for o in self.scene._broad.near(math.ceil(ox - reach_x), math.floor(ox + reach_x),
                                            math.ceil(oy - reach_y), math.floor(oy + reach_y), me):
                t = getattr(o, 'transform', None)
                if t is None:
                    continue
                p = getattr(o, 'physics', None)
                if p is None or p.phantom or not p.solid:
                    continue
                found.append((o, t))
            return found
        return self._casters_scan()

    def _casters_scan(self):
        ox, oy = self._origin
        span = self._radius + self._length / 2
        reach_x = span / self.t.aspect + 2
        reach_y = span + 2
        found = []
        pool = list(self.scene.physics.solids)
        listed = {id(o) for o in pool}
        pool.extend(o for o in self.scene.objs
                    if id(o) not in listed and getattr(getattr(o, 'transform', None), '_shadow', None) is not None)
        for o in pool:
            if o is self.obj:
                continue
            t = getattr(o, 'transform', None)
            if t is None:
                continue
            p = getattr(o, 'physics', None)
            if t._shadow is None and (p is None or p.phantom or not p.solid):
                continue
            if t._shadow is None or (t._shadow == 'physics' and p is not None):
                b = p.bounds()
            else:
                cells = t.cells()
                b = (min(c[0] for c in cells), max(c[0] for c in cells),
                     min(c[1] for c in cells), max(c[1] for c in cells)) if cells else None
            if b is None or b[1] < ox - reach_x or b[0] > ox + reach_x or b[3] < oy - reach_y or b[2] > oy + reach_y:
                continue
            found.append((o, t))
        return found

    @staticmethod
    def _reach(t):
        low = [v - 0.5 for v in t._p[2:]]
        high = [v + 0.5 for v in t._p[2:]]
        held = t._sprite
        if held is not None:
            for k in range(len(low)):
                values = [off[k + 2] if k + 2 < len(off) else 0 for off, _ in held.planes]
                if values:
                    low[k] += min(values)
                    high[k] += max(values)
        return tuple(low), tuple(high)

    def _prepare(self):
        self._origin = self.origin()
        occ = {}
        thin = {}
        boxes = []
        deep = {} if self.scene.projected() else None
        if self._shadows:
            for o, t in self._casters():
                cells = t.cells()
                if deep is not None:
                    reach = self._reach(t)
                    for pixel in cells:
                        deep[pixel] = reach
                ops = t.opacities() if self._translucent else None
                if ops:
                    ox, oy = t._origin()
                    for pixel in cells:
                        value = ops.get((pixel[0] - ox, oy - pixel[1]))
                        if value is None:
                            occ[pixel] = id(o)
                            thin.pop(pixel, None)
                        elif pixel in occ and pixel not in thin:
                            continue
                        else:
                            old = thin.get(pixel)
                            thin[pixel] = value if old is None else 1 - (1 - old) * (1 - value)
                            occ[pixel] = id(o)
                else:
                    for pixel in cells:
                        occ[pixel] = id(o)
                    if thin:
                        for pixel in cells:
                            thin.pop(pixel, None)
                if cells:
                    xs = [c[0] for c in cells]
                    ys = [c[1] for c in cells]
                    boxes.append((min(xs), max(xs), min(ys), max(ys)))
        self._occ = occ
        self._thin = thin
        self._boxes = boxes
        self._deep = deep

    def step(self):
        if not self._on:
            return
        self._origin = self.origin()
        sig = ()
        if self._shadows:
            sig = tuple((id(o), o.transform._p[0], o.transform._p[1], o.transform.vx, o.transform.vy,
                         o.transform._pvx, o.transform._pvy, hash(o.transform._text),
                         hash(o.transform._ptext), hash(o.transform._htext), hash(o.transform.vtext),
                         o.transform._shadow,
                         getattr(getattr(o, 'physics', None), 'hitbox', None))
                        + (tuple(o.transform._p[2:]) if self.scene.projected() else ())
                        for o, t in self._casters())
        sig = (self.scene.projected(), sig)
        if sig != self._sig:
            self._sig = sig
            self._touch()

    def _shadowed(self, cx, cy, owner, origin=None, boxes=None, tail=None):
        occ = self._occ
        if not occ:
            return 0.0
        ox, oy = origin or self._origin
        dx = cx - ox
        dy = cy - oy
        hit = False
        first = 1.0
        last = 0.0
        if dx < 0:
            sx0, sx1 = cx - 1e-6, ox + 1e-6
        else:
            sx0, sx1 = ox - 1e-6, cx + 1e-6
        if dy < 0:
            sy0, sy1 = cy - 1e-6, oy + 1e-6
        else:
            sy0, sy1 = oy - 1e-6, cy + 1e-6
        for bx0, bx1, by0, by1 in (self._boxes if boxes is None else boxes):
            if bx1 + 1 < sx0 or bx0 > sx1 or by1 < sy0 or by0 - 1 > sy1:
                continue
            lo = 0.0
            hi = 1.0
            if dx:
                a = (bx0 - ox) / dx
                b = (bx1 + 1 - ox) / dx
                if a > b:
                    a, b = b, a
                if a > lo:
                    lo = a
                if b < hi:
                    hi = b
            elif ox < bx0 or ox > bx1 + 1:
                continue
            if dy:
                a = (by0 - 1 - oy) / dy
                b = (by1 - oy) / dy
                if a > b:
                    a, b = b, a
                if a > lo:
                    lo = a
                if b < hi:
                    hi = b
            elif oy < by0 - 1 or oy > by1:
                continue
            if lo <= hi + 1e-9:
                hit = True
                if lo < first:
                    first = lo
                if hi > last:
                    last = hi
        if not hit:
            return 0.0
        n = max(1, int(math.ceil(max(abs(cx - ox), abs(cy - oy)) * 2)))
        me = id(self.obj)
        thin = self._thin
        crossed = None
        floor = math.floor
        ceil = math.ceil
        get = occ.get
        selfshadow = self._selfshadow
        deep = self._deep if tail is not None else None
        if deep is not None:
            head = self.centre()
            half = 0.5 / n
        for i in range(max(1, int(first * n) - 1), min(n, int(last * n) + 3)):
            f = i / n
            key = (floor(ox + dx * f), ceil(oy + dy * f))
            who = get(key)
            if who is not None and who != me and (selfshadow or who != owner):
                if deep is not None:
                    reach = deep.get(key)
                    if reach is not None and any(not (lo <= a + (b - a) * (f + half) and a + (b - a) * (f - half) <= hi
                                                      if b >= a else lo <= a + (b - a) * (f - half) and a + (b - a) * (f + half) <= hi)
                                                 for a, b, lo, hi in zip(head, tail, reach[0], reach[1])):
                        continue
                opacity = thin.get(key)
                if opacity is None:
                    return 1.0
                if crossed is None:
                    crossed = {}
                if opacity > crossed.get(who, 0.0):
                    crossed[who] = opacity
        if crossed is None:
            return 0.0
        clear = 1.0
        for opacity in crossed.values():
            clear *= 1 - opacity
        return 1 - clear

    def _facing(self):
        angle = self.t.rotation + self._direction
        if angle != self._heading:
            self._heading = angle
            radians = math.radians(angle)
            self._normal = (math.sin(radians), math.cos(radians))
        return self._normal

    def _foot(self, dx, dy):
        if not self._length:
            return 0.0, 0.0
        nx, ny = self._facing()
        half = self._length / 2
        s = max(-half, min(half, dx * ny - dy * nx))
        return s * ny, -s * nx

    def _source(self, dx, dy, origin=None):
        if not self._length:
            return origin
        ox, oy = origin or self._origin
        qx, qy = self._foot(dx, dy)
        return (ox + qx / self.t.aspect, oy + qy)

    def _level(self, dx, dy, q=0.0):
        qx, qy = self._foot(dx, dy)
        dx -= qx
        dy -= qy
        dist = math.hypot(dx, dy, q) if q else math.hypot(dx, dy)
        if dist >= self._radius:
            return 0.0
        amount = self._alpha * (1 - dist / self._radius) ** self._falloff
        if dist > 0.5:
            if self._cone is not None:
                diff = abs(_wrap(math.degrees(math.atan2(dx, dy)) - (self.t.rotation + self._direction)))
                half = self._cone / 2
                if diff >= half:
                    return 0.0
                amount *= min(1.0, (half - diff) / (self._cone * 0.1))
            if self._focus:
                nx, ny = self._facing()
                amount *= 1 - self._focus + self._focus * max(0.0, (dx * nx + dy * ny) / dist)
        return max(amount, 0.0)

    def centre(self):
        t = self.t
        found = list(t._p[2:])
        held = t._sprite
        if held is not None:
            for k in range(len(found)):
                values = [off[k + 2] if k + 2 < len(off) else 0 for off, _ in held.planes]
                if values:
                    found[k] += (min(values) + max(values)) / 2
        return found

    def separation(self, at):
        found = self.centre()
        return math.sqrt(sum([(a - b) ** 2 for a, b in zip(at, found)]))

    def contribution(self, cx, cy, owner=None, q=0.0, at=None):
        if self._occ is None:
            self._prepare()
        ox, oy = self._origin
        dx = (cx - ox) * self.t.aspect
        dy = cy - oy
        amount = self._level(dx, dy, q)
        if amount <= 0:
            return 0.0
        if self._shadows and (q < 1 or at is not None):
            blocked = self._shadowed(cx, cy, owner, self._source(dx, dy), None, at)
            if blocked:
                amount *= 1 - self._shadowalpha * blocked
        return amount

    def _packed(self):
        if self._occ is None:
            self._prepare()
        held = self._held
        origin = self._origin
        if held is not None and held[0] is self._occ and held[1] == origin and held[2] == self._version:
            return held[3]
        normal = self._facing() if self._length or self._focus else (0.0, 1.0)
        data = _nat.LightData(self._occ, self._thin, self._boxes,
                              (origin[0], origin[1], self.t.aspect),
                              (self._radius, self._alpha, self._falloff),
                              (self._shadows, self._shadowalpha, self._selfshadow, id(self.obj)),
                              (self._cone, self.t.rotation + self._direction, self._focus, self._length,
                               normal[0], normal[1]),
                              (self._mix, self._color))
        self._held = (self._occ, origin, self._version, data)
        return data

    def glowing(self):
        return self._glow and self._on

    def _stamp(self):
        aspect = self.t.aspect
        angular = self._cone is not None or self._focus or self._length
        key = (self._radius, self._alpha, self._falloff, aspect, self._cone, self._length, self._focus,
               round((self.t.rotation + self._direction) % 360) if angular else 0)
        stamp = light._stamps.get(key)
        if stamp is None:
            if len(light._stamps) > 64:
                light._stamps.clear()
            span = self._radius + self._length / 2
            reach_x = int(span / aspect) + 1
            reach_y = int(span) + 1
            rows = []
            for j in range(-reach_y, reach_y + 1):
                amounts = [self._level(i * aspect, j) for i in range(-reach_x, reach_x + 1)]
                lit = [k for k, a in enumerate(amounts) if a > 0]
                if lit:
                    rows.append((j, lit[0] - reach_x, amounts[lit[0]:lit[-1] + 1]))
            stamp = light._stamps[key] = (key, rows, reach_x, reach_y)
        return stamp

    def _spot(self):
        if self._occ is None:
            self._prepare()
        return int(math.floor(self._origin[0])), int(math.ceil(self._origin[1]))

    def project(self, cam):
        if self._occ is None:
            self._prepare()
        ox, oy = self._origin
        return cam.point([ox - 0.5, oy + 0.5] + self.centre())

    def halo(self, cam, view):
        spot = self.project(cam)
        if spot is None:
            return None, []
        pc, pr, s = spot
        key = (round(pc, 2), round(pr, 2), round(s, 3), self._stamp()[0], self._color, self._mix, view)
        if key == self._halokey:
            return key, self._halorows
        aspect = self.t.aspect
        span = (self._radius + self._length / 2) * s
        reach_x = int(span / aspect) + 1
        reach_y = int(span) + 1
        c0 = int(math.floor(pc))
        r0 = int(math.floor(pr))
        out = []
        for row in range(max(view[1], r0 - reach_y), min(view[3], r0 + reach_y + 1)):
            dy = (pr - (row + 0.5)) / s
            lo = max(view[0], c0 - reach_x)
            hi = min(view[2], c0 + reach_x + 1)
            amounts = [self._level((col + 0.5 - pc) * aspect / s, dy) for col in range(lo, hi)]
            lit = [k for k, a in enumerate(amounts) if a > 0]
            if lit:
                out.append((row, lo + lit[0], amounts[lit[0]:lit[-1] + 1]))
        self._halokey = key
        self._halorows = out
        return key, out

    def glowbox(self, camx, camy, xoff, yoff, view):
        gx, gy = self._spot()
        _, _, reach_x, reach_y = self._stamp()
        return (max(view[0], gx - reach_x - camx + xoff),
                max(view[1], camy - gy - reach_y - yoff),
                min(view[2], gx + reach_x - camx + xoff + 1),
                min(view[3], camy - gy + reach_y - yoff + 1))

    def glowkey(self, camx, camy, xoff, yoff, view):
        gx, gy = self._spot()
        return (gx, gy, self._stamp()[0], self._version if self._occ else 0,
                self._color, self._mix, camx, camy, xoff, yoff, view)

    def glowrows(self, camx, camy, xoff, yoff, view):
        key = self.glowkey(camx, camy, xoff, yoff, view)
        if key == self._glowkey:
            return self._glowrows
        gx, gy = self._spot()
        rows = self._stamp()[1]
        aspect = self.t.aspect
        origin = (gx + 0.5, gy - 0.5)
        out = []
        for j, i0, amounts in rows:
            y = camy - gy - j - yoff
            if y < view[1] or y >= view[3]:
                continue
            x = gx + i0 - camx + xoff
            lo = max(view[0] - x, 0)
            hi = min(view[2] - x, len(amounts))
            if lo >= hi:
                continue
            if lo or hi < len(amounts):
                amounts = amounts[lo:hi]
                x += lo
            if self._occ:
                cy = gy + j - 0.5
                base = gx + i0 + lo
                rowboxes = None
                if not self._length:
                    oy = origin[1]
                    if cy - oy < 0:
                        sy0, sy1 = cy - 1e-6, oy + 1e-6
                    else:
                        sy0, sy1 = oy - 1e-6, cy + 1e-6
                    rowboxes = [b for b in self._boxes if not (b[3] < sy0 or b[2] - 1 > sy1)]
                if rowboxes is not None and not rowboxes:
                    softened = list(amounts)
                else:
                    softened = []
                    for k, a in enumerate(amounts):
                        if a:
                            blocked = self._shadowed(base + k + 0.5, cy, None,
                                                     self._source((base + k + 0.5 - origin[0]) * aspect, j, origin), rowboxes)
                            if blocked:
                                a *= 1 - self._shadowalpha * blocked
                        softened.append(a)
                amounts = softened
            out.append((y, x, amounts))
        self._glowkey = key
        self._glowrows = out
        return out

    @staticmethod
    def shade(scene, obj, text, at=None, place=None):
        lights = [l for l in scene.lights if l.on and l._affects(obj)]
        ambient = max(0.0, min(1.0, scene.ambient))
        if not lights and ambient >= 1:
            return text
        t = obj.transform
        pixels = t._parse_pixels(text)
        ox, oy = t._origin()
        if _nat is not None and place is None and pixels and not scene.projected() and scene.compositor.native:
            found = _shader().shade(pixels, t, ox, oy, id(obj), [l._packed() for l in lights],
                                    ambient, tuple(scene.bgcolor), tuple(scene.fgcolor), ansi.RESET)
            if found is False:
                return text
            if found is not None:
                return found
        if lights and pixels and place is None:
            cols = [k[0] for k in pixels]
            rows = [k[1] for k in pixels]
            left = ox + min(cols)
            right = ox + max(cols) + 1
            top = oy - min(rows)
            bottom = oy - max(rows) - 1
            reaching = []
            for l in lights:
                if l._occ is None:
                    l._prepare()
                lx, ly = l._origin
                span = l._radius + l._length / 2
                reach = span / l.t.aspect + 1
                if right < lx - reach or left > lx + reach or top < ly - span - 1 or bottom > ly + span + 1:
                    continue
                reaching.append(l)
            lights = reaching
        depth = {}
        spots = {}
        if place is not None:
            spots = {id(l): l.centre() for l in lights}
            at = None
        elif lights and scene.projected():
            at = tuple(t._p[2:]) if at is None else at
            depth = {id(l): l.separation(at) for l in lights}
        else:
            at = None
        deep = scene.projected()
        fgdef = tuple(scene.fgcolor)
        bgdef = tuple(scene.bgcolor)
        owner = id(obj)
        shaded = {}
        unlit = {}
        changed = False
        for (ci, ri), (char, style) in pixels.items():
            hasbg = bool(style) and t._has_background(style)
            if char == ' ' and not hasbg:
                shaded[(ci, ri)] = (char, style)
                continue
            total = 0.0
            mixsum = 0.0
            red = green = blue = 0.0
            if place is not None:
                px, py, pz, normal = place(ci, ri)
            for l in lights:
                if place is not None:
                    q = math.sqrt(sum([(u - v) ** 2 for u, v in zip(pz, spots[id(l)])]))
                    c = l.contribution(px, py, owner, q, pz if deep else None)
                    if c > 0 and l._faces:
                        c *= l.facing(px, py, pz, normal)
                else:
                    c = l.contribution(ox + ci + 0.5, oy - ri - 0.5, owner, depth.get(id(l), 0.0), at)
                if c > 0:
                    total += c
                    mixsum += c * l._mix
                    red += c * l._color[0]
                    green += c * l._color[1]
                    blue += c * l._color[2]
            level = min(1.0, ambient + total)
            if level >= 1.0 and total <= 0:
                shaded[(ci, ri)] = (char, style)
                continue
            if total > 0:
                tint = (red / total, green / total, blue / total)
                amount = (mixsum / total) * min(1.0, total)
            else:
                tint = None
                amount = 0.0
                known = unlit.get((style, char == ' '))
                if known is not None:
                    shaded[(ci, ri)] = (char, known)
                    changed = True
                    continue

            def blend(base):
                out = [bgdef[k] + (base[k] - bgdef[k]) * level for k in range(3)]
                if tint is not None:
                    out = [out[k] + (tint[k] - out[k]) * amount for k in range(3)]
                return tuple(max(0, min(255, int(round(v)))) for v in out)

            parts = _STYLES.get(style)
            if parts is None:
                parts = _style_parts(style)
            fa, back, ba, fgfound, fgtext, bgfound, newstyle = parts
            fg = fgfound if fgfound is not None else fgdef
            bgold = bgnew = bgdef
            if bgfound is not None:
                bgold = bgfound
                if ba is not None:
                    bgnew = _rebake(bgdef, blend(_unbake(bgold, bgdef, ba)), ba)
                else:
                    bgnew = blend(bgold)
                newstyle += ansi.bg(*bgnew)
            if char != ' ':
                if fa is not None:
                    refold, refnew = (bgdef, bgdef) if back or bgfound is None else (bgold, bgnew)
                    fgnew = _rebake(refnew, blend(_unbake(fg, refold, fa)), fa)
                else:
                    fgnew = blend(fg)
                newstyle += ansi.fg(*fgnew)
            elif fgtext is not None:
                newstyle += fgtext
            if total <= 0:
                unlit[(style, char == ' ')] = newstyle
            shaded[(ci, ri)] = (char, newstyle)
            changed = True
        if not changed:
            return text
        xs = [p[0] for p in shaded]
        ys = [p[1] for p in shaded]
        return t._build_rows(shaded, min(xs), max(xs), min(ys), max(ys))

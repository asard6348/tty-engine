import functools
import itertools
import math
import os
import threading
from decimal import Decimal as _plain_decimal
from ..exact import Dec as _Dec
from .. import ansi
from .. import axes as _ax
from .. import cells as _cells
from .. import orient as _orient
from .. import sprite as _sprite
from ..ascii_styler import alphamark
from ..observe import once_only as _once_only
from .shared import _ALPHAS, _BGCODE, _NEIGHBOURS4, _NEIGHBOURS8, _NEIGHBOURS_HALF, _SGR, _argslen, _check_shadow, _contact_normal_cells, _contact_point_cells, _easing, _footprint, _mtv_cells, _styleprop
from .inherit import _change_callback, _keyed, _lerpable

try:
    from .. import _native as _nat
except ImportError:
    _nat = None
if os.environ.get('TTYENGINE_PURE'):
    _nat = None

_SHIFT = 1.5
_SOURCES = {}
_SOURCE_LIMIT = 2048
_ROTATIONS = {}
_rotation_lock = threading.Lock()
_MEMO_FIELDS = ('_plain_layout', '_text', '_rotmap', '_rotsize', '_rotorigin', 'vtext', '_ptext', '_pvx', '_pvy', '_pkey')
_ROTATION_BUDGET = 8000000
_rotation_cost = [0]

_arms = [0]


def _rotation_forget(key):
    entry = _ROTATIONS.pop(key, None)
    if entry is not None:
        _rotation_cost[0] -= entry[0]


@functools.lru_cache(maxsize=64)
def _footprint_nd(radius, aspect, dims, shape):
    shape = {'sphere': 'circle', 'cube': 'square', 'box': 'square'}.get(shape, shape)
    if shape not in ('circle', 'square', 'diamond'):
        raise ValueError('shape must be one of: sphere, cube, diamond (or circle, square)')
    reach = max(1, radius) - 0.5
    scale = (aspect,) + (1.0,) * (dims - 1)
    spans = [int(reach / s) + 1 for s in scale]
    found = []
    for offset in itertools.product(*[range(-s, s + 1) for s in spans]):
        parts = [abs(o) * s for o, s in zip(offset, scale)]
        if shape == 'circle':
            total = 0.0
            for v in parts:
                total += v * v
            inside = math.sqrt(total) < reach
        elif shape == 'square':
            inside = max(parts) < reach
        else:
            total = 0.0
            for v in parts:
                total += v
            inside = total < reach
        if inside:
            found.append(offset)
    return tuple(found)


_SHADOW_VERSION = [0]
_LIGHT_REV = [0]

class Volume:
    __slots__ = ('transform',)

    def __init__(self, transform):
        self.transform = transform

    def aim(self, *args, **kwargs):
        return self.transform._vol_aim(*args, **kwargs)

    def approaching(self, *args, **kwargs):
        return self.transform._vol_approaching(*args, **kwargs)

    def bounce(self, *args, **kwargs):
        return self.transform._vol_bounce(*args, **kwargs)

    def cells(self, *args, **kwargs):
        return self.transform._vol_cells(*args, **kwargs)

    def center(self, *args, **kwargs):
        return self.transform._vol_center(*args, **kwargs)

    def collides(self, *args, **kwargs):
        return self.transform._vol_collides(*args, **kwargs)

    def cut(self, *args, **kwargs):
        return self.transform._vol_cut(*args, **kwargs)

    def cutpoints(self, *args, **kwargs):
        return self.transform._vol_cutpoints(*args, **kwargs)

    def extent(self, *args, **kwargs):
        return self.transform._vol_extent(*args, **kwargs)

    def forward(self, *args, **kwargs):
        return self.transform._vol_forward(*args, **kwargs)

    def heading(self, *args, **kwargs):
        return self.transform._vol_heading(*args, **kwargs)

    def normal(self, *args, **kwargs):
        return self.transform._vol_normal(*args, **kwargs)

    def pivot(self, *args, **kwargs):
        return self.transform._vol_pivot(*args, **kwargs)

    def point(self, *args, **kwargs):
        return self.transform._vol_point(*args, **kwargs)

    def rtext_to_world(self, *args, **kwargs):
        return self.transform._vol_rtext_to_world(*args, **kwargs)

    def size(self, *args, **kwargs):
        return self.transform._vol_size(*args, **kwargs)

    def split(self, *args, **kwargs):
        return self.transform._vol_split(*args, **kwargs)

    def split_at(self, *args, **kwargs):
        return self.transform._vol_split_at(*args, **kwargs)

    def tolocal(self, *args, **kwargs):
        return self.transform._vol_tolocal(*args, **kwargs)

    def toworld(self, *args, **kwargs):
        return self.transform._vol_toworld(*args, **kwargs)

    def world_to_rtext(self, *args, **kwargs):
        return self.transform._vol_world_to_rtext(*args, **kwargs)

    def worldcells(self, *args, **kwargs):
        return self.transform._vol_worldcells(*args, **kwargs)

class transform(_change_callback, _lerpable, _keyed):
    _rev = 0
    _zsign = -1
    _viewing = False

    def __setattr__(self, name, value, _set=object.__setattr__):
        _set(self, name, value)
        self.__dict__['_rev'] = self._rev + 1

    _angles = frozenset(('rotation',))
    _colors = frozenset(('fg', 'bg'))
    _owned = [
        'x', 'y',
        'vx', 'vy',
        'text', 'rtext', 'htext',
        'vtext', 'vrtext', 'vhtext',
        'rotation',
        'aspect',
        'fg', 'bg', 'alpha', 'bgalpha',
        'flip',
        'shadow',
        'show', 'renderspaces', 'z',
    ]
    _default = True
    _settings = ('x', 'y', 'text', 'rtext', 'htext', 'rotation', 'aspect', 'fg', 'bg', 'alpha', 'bgalpha',
                 'flip', 'shadow', 'show', 'spaces', 'z')
    _aliases = {'spaces': 'renderspaces'}

    def __init__(self, obj, **kwargs):
        self.obj = obj
        self.scene = obj.scene
        self._litkey = None
        self._litsize = None
        self._lit = ''
        self.show = kwargs.get('show', True)
        self.renderspaces = kwargs.get('renderspaces', False)
        names = obj.scene._axes.names
        p = [kwargs.get(key, 0) for key in names]
        if _plain_decimal in map(type, p):
            p = [_Dec(v) if v.__class__ is _plain_decimal else v for v in p]
        self._p = p
        self._depth(p[2])
        held = kwargs.get('sprite')
        self._sprite = held if isinstance(held, _sprite.sprite) else None
        self.projected = kwargs.get('projected', True) is not False
        self._turns = {}
        raw = kwargs.get('text', '')
        if self._sprite is not None and not raw:
            raw = self._sprite.footprint()
        ctext = obj.scene.recomp.sub('', raw) if raw else ''
        self._vx = kwargs.get('vx', 0)
        self._vy = kwargs.get('vy', 0)
        if self._vx.__class__ is _plain_decimal:
            self._vx = _Dec(self._vx)
        if self._vy.__class__ is _plain_decimal:
            self._vy = _Dec(self._vy)
        self._fg = kwargs.get('fg', None)
        self._bg = kwargs.get('bg', None)
        self._alpha = kwargs.get('alpha', None)
        self._bgalpha = kwargs.get('bgalpha', None)
        self._opacity_cache = None
        self._style_cache = {}
        self._styled_for = None
        self._fade = None
        self._plain_layout = None
        self.vtext = raw
        self._vbase = raw
        self._vrtext = raw
        self.vhtext = raw
        self._text = ctext
        self._rtext = ctext
        self._htext = ctext
        self._rotation = kwargs.get('rotation', 0)
        self._rot_cache_angle = None
        self._aspect = kwargs.get('aspect', None)
        self._flip = kwargs.get('flip', None)
        self._shadow = _check_shadow(kwargs.get('shadow', None))
        _SHADOW_VERSION[0] += 1
        self._cells_cache = None
        self._anim = None
        self._onsplit = {}
        self._xlen_cache = None
        self._ylen_cache = None
        self.__dict__['_parse_pixels_key'] = None
        self.__dict__['_parse_pixels_val'] = None
        self._centroid_cache = {}
        self._bg_cache = {}
        self._rotmap = None
        self._rotcells_v = {}
        self._rotsrc_v = {}
        self._rotmaps_ok = True
        self._rotangle = 0
        self._rotsize = (0, 0)
        self._rotorigin = (0, 0)
        self._ptext = ctext
        self._pvx = 0
        self._pvy = 0
        self._pkey = None
        self._onchangecb = {}
        self._changing = False
        self._vrtext = self._restyle(raw)
        self.rotate(self._rotation, init=True)
        if 'htext' in kwargs:
            self.htext = kwargs['htext']
        elif 'rtext' in kwargs:
            self.rtext = kwargs['rtext']
        for key in ('xrotation', 'yrotation', 'zrotation', 'turns'):
            if key in kwargs:
                setattr(self, key, kwargs[key])

    def _invalidate(self):
        self._xlen_cache = None
        self._ylen_cache = None
        self.__dict__['_parse_pixels_key'] = None
        self.__dict__['_parse_pixels_val'] = None
        self._centroid_cache = {}
        self._rot_cache_angle = None

    @property
    def x(self):
        return self._p[0]
    @x.setter
    def x(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        p = self._p
        old = p[0]
        p[0] = value
        self.__dict__['_rev'] = self._rev + 1
        self._change('x', old)

    @property
    def y(self):
        return self._p[1]
    @y.setter
    def y(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        p = self._p
        old = p[1]
        p[1] = value
        self.__dict__['_rev'] = self._rev + 1
        self._change('y', old)

    @property
    def z(self):
        return self._p[2]
    @z.setter
    def z(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        p = self._p
        old = p[2]
        p[2] = value
        self.__dict__['_rev'] = self._rev + 1
        self._depth(value)
        self._change('z', old)

    def _depth(self, value):
        sc = self.scene
        if value > sc._lastz: sc._lastz = value
        if value < sc._firstz: sc._firstz = value

    @property
    def pos(self):
        return tuple(self._p)
    @pos.setter
    def pos(self, value):
        p = self._p
        value = [_Dec(v) if v.__class__ is _plain_decimal else v for v in value]
        if not 2 <= len(value) <= len(p):
            raise ValueError('pos takes between 2 and %d values, got %d' % (len(p), len(value)))
        olds = p[:len(value)]
        p[:len(value)] = value
        self.__dict__['_rev'] = self._rev + 1
        if len(value) > 2:
            self._depth(value[2])
        for key, old in zip(_ax.NAMES, olds):
            self._change(key, old)

    @property
    def sprite(self):
        return self._sprite
    @sprite.setter
    def sprite(self, value):
        if value is not None and not isinstance(value, _sprite.sprite):
            raise TypeError('sprite must be a sprite or None')
        old = self._sprite
        self._sprite = value
        if value is not None:
            self.text = value.footprint()
        self._change('sprite', old)

    def _turn(self, plane, value, name):
        old = self._turns.get(plane, 0.0)
        value = float(value) % 360.0
        if value:
            self._turns[plane] = value
            self.scene._spun.add(self)
        else:
            self._turns.pop(plane, None)
        if value != old:
            self.__dict__['_rev'] = self._rev + 1
            self._change(name, old)

    @property
    def xrotation(self):
        return self._turns.get((1, 2), 0.0)
    @xrotation.setter
    def xrotation(self, value):
        self._turn((1, 2), value, 'xrotation')

    @property
    def yrotation(self):
        return self._turns.get((2, 0), 0.0)
    @yrotation.setter
    def yrotation(self, value):
        self._turn((2, 0), value, 'yrotation')

    @property
    def zrotation(self):
        return self.rotation
    @zrotation.setter
    def zrotation(self, value):
        self.rotation = value

    @property
    def turns(self):
        return {','.join([_ax.NAMES[i] for i in plane]): angle for plane, angle in self._turns.items()}
    @turns.setter
    def turns(self, value):
        want = {}
        for key, angle in dict(value or {}).items():
            first, second = key.split(',')
            want[(_ax.NAMES.index(first), _ax.NAMES.index(second))] = angle
        for plane in [k for k in self._turns if k not in want]:
            self.turn(plane[0], plane[1], 0)
        for plane, angle in want.items():
            self.turn(plane[0], plane[1], angle)

    def turn(self, a, b, value=None):
        i = _ax.NAMES.index(a) if isinstance(a, str) else a
        j = _ax.NAMES.index(b) if isinstance(b, str) else b
        if i == j or not (0 <= i < len(self._p) and 0 <= j < len(self._p)):
            raise ValueError('a rotation needs two different axes of the scene')
        if (i, j) == (0, 1):
            if value is None:
                return self.rotation
            self.rotation = value
            return None
        if value is None:
            return self._turns.get((i, j), 0.0)
        self._turn((i, j), value, _ax.NAMES[i] + _ax.NAMES[j] + 'rotation')
        return None

    def spun(self):
        found = []
        if self._rotation % 360:
            rad = math.radians(self._zsign * self._rotation)
            found.append((0, 1, math.cos(rad), math.sin(rad)))
        for (i, j), angle in sorted(self._turns.items()):
            rad = math.radians(angle)
            found.append((i, j, math.cos(rad), math.sin(rad)))
        return found

    def _spinby(self, steps, local):
        steps = [step for step in steps if step[2]]
        if not steps:
            return
        n = len(self._p)
        delta = _orient.build([_orient.plane(*step) for step in steps], n)
        held = _orient.build(self.spun(), n)
        pair = (held, delta) if local != self._viewing else (delta, held)
        z, found = _orient.decompose(_orient.multiply(*pair))
        for key in [k for k in self._turns if k not in found]:
            self._turn(key, 0, _orient.label(key))
        for key, angle in found.items():
            self._turn(key, angle, _orient.label(key))
        rot = (self._zsign * z) % 360.0
        if rot != self._rotation % 360.0:
            self.rotation = rot

    def turnby(self, a, b, angle, local=True):
        i = _ax.NAMES.index(a) if isinstance(a, str) else a
        j = _ax.NAMES.index(b) if isinstance(b, str) else b
        if i == j or not (0 <= i < len(self._p) and 0 <= j < len(self._p)):
            raise ValueError('a rotation needs two different axes of the scene')
        self._spinby([(i, j, self._zsign * angle if (i, j) == (0, 1) else angle)], local)

    def rotateby(self, x=0, y=0, z=0, local=True):
        self._spinby([(0, 1, self._zsign * z), (1, 2, x), (2, 0, y)], local)

    def parts(self):
        p = self._p
        held = self._sprite
        if held is not None:
            centre = held.centre()
            mid = [p[k] + (centre[k] if k < len(centre) else 0) for k in range(2, len(p))]
            return held.planes, (centre[0], -centre[1], mid)
        plane = {}
        for r, row in enumerate(_cells.parse(self._rtext)):
            for c, cell in enumerate(row):
                if self.renderspaces or not _cells.blank(cell):
                    plane[c, r] = cell
        if not plane:
            return (), (0.0, 0.0, list(p[2:]))
        cols = [c for c, _ in plane]
        rows = [r for _, r in plane]
        return (((), plane),), ((min(cols) + max(cols) + 1) / 2, (max(rows) + 1) / 2, list(p[2:]))

    def planes(self):
        held = self._sprite
        if held is None:
            return ()
        if not self.rotation % 360 and self._flip is None:
            return held.planes
        key = (self._rotangle, self._flip, held, self._rtext, self.aspect)
        found = self.__dict__.get('_planes_cache')
        if found is None or found[0] != key:
            moved = self._rotsrc
            m = self._rotmap
            planes = []
            for offset, plane in held.planes:
                out = {}
                for cell in sorted(plane, reverse=True):
                    for dest in moved.get(cell, ()):
                        out[dest[0] - m[2], dest[1] - m[3]] = plane[cell]
                planes.append((offset, out))
            found = self.__dict__['_planes_cache'] = (key, tuple(planes))
        return found[1]

    def _fit(self, n):
        p = self._p
        if len(p) < n:
            p.extend([0] * (n - len(p)))
        else:
            del p[n:]
        for plane in [k for k in self._turns if max(k) >= n]:
            del self._turns[plane]
        self.__dict__['_rev'] = self._rev + 1

    @property
    def vx(self):
        return self._vx
    @vx.setter
    def vx(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        old = self._vx
        self._vx = value
        self._change('vx', old)

    @property
    def vy(self):
        return self._vy
    @vy.setter
    def vy(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        old = self._vy
        self._vy = value
        self._change('vy', old)

    @property
    def text(self):
        return self._text
    @text.setter
    def text(self, value):
        old = self._text
        self._anim = None
        ctext = self.scene.recomp.sub('', value)
        self.vrtext = value
        self.vhtext = value
        self._htext = ctext
        self._rtext = ctext
        self._invalidate()
        self.rotate(self._rotation)
        self._change('text', old)

    @property
    def rtext(self):
        return self._rtext
    @rtext.setter
    def rtext(self, value):
        old = self._rtext
        ctext = self.scene.recomp.sub('', value)
        self.vrtext = value
        self._rtext = ctext
        self._invalidate()
        self.rotate(self._rotation)
        self._change('rtext', old)

    @property
    def htext(self):
        return self._htext
    @htext.setter
    def htext(self, value):
        old = self._htext
        self._anim = None
        ctext = self.scene.recomp.sub('', value)
        self.vrtext = value
        self.vhtext = value
        self._htext = ctext
        self._rtext = ctext
        self._invalidate()
        self.rotate(self._rotation)
        self._change('htext', old)

    @property
    def ptext(self):
        return self._ptext

    @property
    def pvx(self):
        return self._pvx

    @property
    def pvy(self):
        return self._pvy

    @property
    def rotation(self):
        return self._rotation
    @rotation.setter
    def rotation(self, value):
        if value.__class__ is _plain_decimal:
            value = _Dec(value)
        old = self._rotation
        oldt = self._text
        self._rotation = value
        self.rotate(value)
        self._change('rotation', old)
        self._change('text', oldt)

    @property
    def aspect(self):
        return self.scene.aspect if self._aspect is None else self._aspect
    @aspect.setter
    def aspect(self, value):
        old = self._aspect
        oldt = self._text
        self._aspect = value
        self._invalidate()
        self.rotate(self._rotation)
        self._change('aspect', old)
        self._change('text', oldt)

    @property
    def flip(self):
        return self._flip
    @flip.setter
    def flip(self, value):
        old = self._flip
        oldt = self._text
        self._flip = value
        self._invalidate()
        self.rotate(self._rotation)
        self._change('flip', old)
        self._change('text', oldt)

    @property
    def shadow(self):
        return self._shadow
    @shadow.setter
    def shadow(self, value):
        old = self._shadow
        self._shadow = _check_shadow(value)
        _SHADOW_VERSION[0] += 1
        self._change('shadow', old)

    @property
    def spaces(self):
        return self.renderspaces
    @spaces.setter
    def spaces(self, value):
        self.renderspaces = value

    @property
    def vrtext(self):
        return self._vrtext
    @vrtext.setter
    def vrtext(self, value):
        self._vbase = value
        self._vrtext = self._restyle(value)

    fg = _styleprop('fg')
    bg = _styleprop('bg')
    alpha = _styleprop('alpha')
    bgalpha = _styleprop('bgalpha')

    def _setstyle(self, key, value):
        self._fade = None
        self._applystyle(**{key: value})

    def _applystyle(self, **changes):
        olds = {key: getattr(self, '_' + key) for key in changes}
        for key, value in changes.items():
            setattr(self, '_' + key, value)
        self._style_cache = {}
        self._vrtext = self._restyle(self._vbase)
        self._vrotate()
        for key, old in olds.items():
            self._change(key, old)

    def _stylecheck(self):
        if self._styled_for is not None and self._styled_for != (self.scene.bgcolor, self.scene.fgcolor):
            self._style_cache = {}
            self._vrtext = self._restyle(self._vbase)
            self._vrotate()

    def _styled(self, style):
        cached = self._style_cache.get(style)
        if cached is None:
            sample = self.scene.styler.style(style + 'x', color=self._fg, alpha=self._alpha,
                                             bgcolor=self._bg, bgalpha=self._bgalpha, onbg=True, clean=True)
            cached = sample[:sample.index('x')]
            self._style_cache[style] = cached
        return cached

    def _restyle(self, base):
        if self._fg is None and self._bg is None and self._alpha is None and self._bgalpha is None:
            self._styled_for = None
            return base
        self._styled_for = (self.scene.bgcolor, self.scene.fgcolor)
        if _nat is not None and type(base) is str and self.scene.recomp is ansi.SEQUENCE and not ansi.wrapped() and self.scene.compositor.native:
            made = _nat.restyle(base, self._styled, ansi.RESET)
            if made is not None:
                return made
        pixels = self.parse_pixels(base)
        last = {}
        widths = {}
        for (ci, ri), (char, _) in pixels.items():
            widths[ri] = max(widths.get(ri, 0), ci + 1)
            if char != ' ':
                last[ri] = max(last.get(ri, -1), ci)
        restyled = {}
        for (ci, ri), (char, style) in pixels.items():
            restyled[(ci, ri)] = (char, self._styled(style) if ci <= last.get(ri, -1) else style)
        return '\n'.join(self.build_rows(restyled, 0, widths.get(ri, 0) - 1, ri, ri)
                         for ri in range(len(base.splitlines())))

    def _has_background(self, style):
        cached = self._bg_cache.get(style)
        if cached is not None:
            return cached
        found = False
        for match in _SGR.finditer(style):
            params = [int(v) if v else 0 for v in match.group(1).split(';')]
            i = 0
            while i < len(params):
                v = params[i]
                if v == 48 or 40 <= v <= 47 or 100 <= v <= 107:
                    found = True
                    break
                if v == 38:
                    i += 2 if i + 1 < len(params) and params[i + 1] == 5 else 4
                i += 1
            if found:
                break
        self._bg_cache[style] = found
        return found

    def _pixel_centroid(self, txt):
        cached = self._centroid_cache.get(id(txt))
        if cached is not None and cached[0] == txt:
            return cached[1]
        clean = self.scene.recomp.sub('', txt)
        xs, ys = [], []
        for ri, row in enumerate(clean.splitlines()):
            for ci, char in enumerate(row):
                if char not in (' ', '\n'):
                    xs.append(ci)
                    ys.append(ri)
        result = (sum(xs) / len(xs), sum(ys) / len(ys)) if xs else (0.0, 0.0)
        self._centroid_cache[id(txt)] = (txt, result)
        return result

    def parse_pixels(self, text):
        if self._parse_pixels_key is not None and self._parse_pixels_key == text:
            return self._parse_pixels_val
        if _nat is not None and type(text) is str and self.scene.recomp is ansi.SEQUENCE and not ansi.wrapped() and self.scene.compositor.native:
            made = _nat.parse_pixels(text, ansi.RESET)
            if made is not None:
                self.__dict__['_parse_pixels_key'] = text
                self.__dict__['_parse_pixels_val'] = made
                return made
        pixels = {}
        current_style = ''
        for ri, line in enumerate(text.splitlines()):
            ci = 0
            for part in self.scene.recomp.split(line):
                if not part:
                    continue
                if self.scene.recomp.match(part):
                    if part == ansi.RESET:
                        current_style = ''
                    else:
                        current_style += part
                else:
                    for char in part:
                        pixels[(ci, ri)] = (char, current_style)
                        ci += 1
        self.__dict__['_parse_pixels_key'] = text
        self.__dict__['_parse_pixels_val'] = pixels
        return pixels

    def build_rows(self, pixels, min_x, max_x, min_y, max_y):
        out_rows = []
        for ri in range(min_y, max_y + 1):
            row = ''
            prev_style = ''
            for ci in range(min_x, max_x + 1):
                if (ci, ri) in pixels:
                    char, style = pixels[(ci, ri)]
                    if style != prev_style:
                        row += (ansi.RESET if prev_style else '') + style
                        prev_style = style
                    row += char
                else:
                    if prev_style:
                        row += ansi.RESET
                        prev_style = ''
                    row += ' '
            if prev_style:
                row += ansi.RESET
            out_rows.append(row)
        return '\n'.join(out_rows)

    def merge(self, *layers, dx=0, dy=0, center=True, **extra):
        shift = {}
        for key, value in extra.items():
            name = key[1:] if key.startswith('d') else None
            if name not in _ax.NAMES[2:]:
                raise TypeError('merge() got an unexpected keyword argument %r' % key)
            shift[_ax.NAMES.index(name)] = value
        items = []
        deep = bool(any(shift.values()))
        for layer in layers:
            if isinstance(layer, (str, _sprite.sprite)):
                items.append((layer, 0, 0, ()))
                deep = deep or isinstance(layer, _sprite.sprite)
            else:
                given = tuple(layer)
                text, ox, oy = (given + (0, 0))[:3]
                more = given[3:]
                items.append((text, ox, oy, more))
                deep = deep or isinstance(text, _sprite.sprite) or any(more)
        if len(items) == 1:
            if self._sprite is not None:
                items.insert(0, (self._sprite, 0, 0, ()))
                deep = True
            else:
                items.insert(0, (self._vrtext, 0, 0, ()))
        if deep:
            parts = []
            for number, (text, ox, oy, more) in enumerate(items):
                held = text if isinstance(text, _sprite.sprite) else _sprite.sprite(text)
                moves = {0: ox + dx, 1: oy + dy}
                for i, amount in enumerate(more):
                    moves[2 + i] = amount
                for axis, amount in shift.items():
                    moves[axis] = moves.get(axis, 0) + amount
                parts.append((held, moves))
            found = _sprite.merge(parts, center, self._has_background)
            return '' if found is None else found
        items = [item[:3] for item in items]
        floor = math.floor

        def middle(pixels):
            cells = [p for p, (char, _) in pixels.items() if char != ' '] or list(pixels)
            if not cells:
                return None
            xs = [p[0] for p in cells]
            ys = [p[1] for p in cells]
            return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2

        merged = dict(self.parse_pixels(items[0][0]))
        anchor = middle(merged)
        for text, ox, oy in items[1:]:
            pixels = self.parse_pixels(text)
            mid = middle(pixels)
            sx = ox + dx
            sy = -(oy + dy)
            if center and anchor is not None and mid is not None:
                sx += floor(anchor[0] - mid[0] + 0.5)
                sy += floor(anchor[1] - mid[1] + 0.5)
            for (ci, ri), (char, style) in pixels.items():
                if char != ' ' or (style and self._has_background(style)):
                    merged[(ci + sx, ri + sy)] = (char, style)
        if not merged:
            return ''
        xs = [p[0] for p in merged]
        ys = [p[1] for p in merged]
        return self.build_rows(merged, min(xs), max(xs), min(ys), max(ys))

    def cells(self, mode=None):
        mode = self._shadow if mode is None else _check_shadow(mode)
        p = getattr(self.obj, 'physics', None)
        if mode in (None, 'physics'):
            if p is not None:
                return p.getpixels()
            text, ox, oy, full = self._ptext, self._pvx, self._pvy, False
        elif mode == 'hitbox':
            text, ox, oy, full = self._htext, 0, 0, True
        else:
            text, ox, oy, full = self._text, self.vx, self.vy, False
        p = self._p
        rx = round(p[0] + ox)
        ry = round(p[1] + oy)
        key = (full, rx, ry, text)
        cached = self._cells_cache
        if cached is not None and cached[0] == key:
            return cached[1]
        found = set()
        for i, row in enumerate(text.splitlines()):
            for j, char in enumerate(row):
                if full or char != ' ':
                    found.add((rx + j, ry - i))
        self._cells_cache = (key, found)
        return found

    def collides(self, objs, mode=None):
        mine = self.cells(mode)
        if not isinstance(objs, (list, tuple, set)):
            objs = [objs]
        found = {}
        if not mine:
            return found
        for other in objs:
            other = getattr(other, 'obj', other)
            ot = getattr(other, 'transform', None)
            if other is self.obj or ot is None:
                continue
            inter = mine & ot.cells(mode)
            if inter:
                found[other] = inter
        return found

    def normal(self, other, local=None):
        me = self.obj if local is None else getattr(local, 'obj', local)
        other = getattr(other, 'obj', other)
        mine = me.transform.cells()
        theirs = other.transform.cells()
        aspect = self.aspect
        slope = all(getattr(getattr(o, 'physics', None), 'slope', True) for o in (me, other))
        inside = bool(mine & theirs)
        if inside:
            best = _mtv_cells(mine, theirs, aspect)
            if best is None:
                return None
            nx, ny = best[1], best[2]
            contact = mine & theirs
        else:
            found = None
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                touching = [q for q in mine if (q[0] + dx, q[1] + dy) in theirs]
                if touching and (found is None or len(touching) > len(found[2])):
                    found = (-dx, -dy, touching)
            if found is None:
                return None
            nx, ny, contact = found
        n = len(mine)
        center = (sum(q[0] for q in mine) / n, sum(q[1] for q in mine) / n)
        point = _contact_point_cells(contact, nx, ny, center)
        gx, gy = _contact_normal_cells(mine, theirs, point, nx, ny, inside, slope, aspect)
        return math.degrees(math.atan2(gx, gy)) % 360

    def tolocal(self, pixels):
        p = self._p
        rx = round(p[0] + self.vx)
        ry = round(p[1] + self.vy)
        local_pixels = set()
        for gx, gy in pixels:
            local_pixels.add((gx - rx, ry - gy))
        return local_pixels

    def toworld(self, pixels):
        p = self._p
        rx = round(p[0] + self.vx)
        ry = round(p[1] + self.vy)
        local_pixels = set()
        for gx, gy in pixels:
            local_pixels.add((gx + rx, ry + gy))
        return local_pixels

    def _matrices(self, angle_degrees):
        angle = math.radians(angle_degrees)
        cos_a = math.cos(angle)
        sin_a = math.sin(angle)
        if self._flip is None:
            return cos_a, -sin_a, sin_a, cos_a, cos_a, sin_a, -sin_a, cos_a
        mirror = math.radians(2 * self._flip)
        fa, fb, fc, fd = -math.cos(mirror), -math.sin(mirror), -math.sin(mirror), math.cos(mirror)
        return (cos_a * fa - sin_a * fc, cos_a * fb - sin_a * fd,
                sin_a * fa + cos_a * fc, sin_a * fb + cos_a * fd,
                fa * cos_a - fb * sin_a, fa * sin_a + fb * cos_a,
                fc * cos_a - fd * sin_a, fc * sin_a + fd * cos_a)

    def _rotator(self, angle_degrees):
        ma, mb, mc, md, ja, jb, jc, jd = self._matrices(angle_degrees)
        ASPECT = self.aspect
        floor = math.floor
        ident = self._flip is None and angle_degrees % 360 == 0

        def layout(source):
            glyphs = [p for p, px in source.items() if px[0] != ' ']
            if not glyphs:
                return None
            count = len(glyphs)
            cx = sum(p[0] for p in glyphs) / count
            cy = sum(p[1] for p in glyphs) / count
            if ident:
                xs = [p[0] for p in source]
                ys = [p[1] for p in glyphs]
                return glyphs, cx, cy, {p: p for p in glyphs}, {}, min(xs), max(xs), min(ys), max(ys)

            spots = []
            for ci, ri in glyphs:
                u = (ci - cx) * ASPECT
                v = ri - cy
                fx = cx + (u * ma + v * mb) / ASPECT
                fy = cy + (u * mc + v * md)
                gx = floor(fx + 0.5 + 1e-7)
                gy = floor(fy + 0.5 + 1e-7)
                spots.append((((fx - gx) * ASPECT) ** 2 + (fy - gy) ** 2, ri, ci, fx, fy, gx, gy))
            spots.sort()

            placed = {}
            loose = []
            for spot in spots:
                cell = (spot[5], spot[6])
                if cell in placed:
                    loose.append(spot)
                else:
                    placed[cell] = (spot[2], spot[1])
            resampled = {}
            for _, ri, ci, fx, fy, gx, gy in loose:
                reach_x = 2
                reach_y = 1
                best = None
                while best is None and reach_y <= 2:
                    for ny in range(gy - reach_y, gy + reach_y + 1):
                        for nx in range(gx - reach_x, gx + reach_x + 1):
                            if (nx, ny) in placed or (nx, ny) in resampled:
                                continue
                            base = ((nx - fx) * ASPECT) ** 2 + (ny - fy) ** 2 - 0.02 * (nx - fx) * ASPECT
                            if best is not None and round(base, 6) > best[0]:
                                continue
                            rx = (nx - cx) * ASPECT
                            ry = ny - cy
                            hit = (floor((rx * ja + ry * jb) / ASPECT + cx + 0.5 + 1e-7),
                                   floor(rx * jc + ry * jd + cy + 0.5 + 1e-7)) in source
                            cost = base + (0 if hit else 1)
                            key = (round(cost, 6), ny, -nx)
                            if best is None or key < best:
                                best = key
                    reach_x *= 2
                    reach_y *= 2
                if best is None:
                    continue
                px = -best[2]
                py = best[1]
                if ((px - fx) * ASPECT) ** 2 + (py - fy) ** 2 > _SHIFT ** 2 + 1e-9:
                    rx = (px - cx) * ASPECT
                    ry = py - cy
                    sx = (rx * ja + ry * jb) / ASPECT + cx
                    sy = rx * jc + ry * jd + cy
                    mx = floor(sx + 0.5 + 1e-7)
                    my = floor(sy + 0.5 + 1e-7)
                    nearest = None
                    for oy in (-1, 0, 1):
                        for ox in (-1, 0, 1):
                            sample = source.get((mx + ox, my + oy))
                            if sample is None or sample[0] == ' ':
                                continue
                            gap = ((mx + ox - sx) * ASPECT) ** 2 + (my + oy - sy) ** 2
                            if gap <= _SHIFT ** 2 + 1e-9 and (nearest is None or (gap, mx + ox, my + oy) < nearest):
                                nearest = (gap, mx + ox, my + oy)
                    if nearest is not None:
                        resampled[(px, py)] = (nearest[1], nearest[2])
                    continue
                placed[(px, py)] = (ci, ri)

            where = {(src[0] << 16) | src[1]: cell for cell, src in placed.items()}
            steps_to = [((dx << 16) + dy, dx, dy) for dx, dy in _NEIGHBOURS_HALF]
            lookup = where.get
            extra = dict(resampled)
            for key, a in where.items():
                for delta, dx, dy in steps_to:
                    b = lookup(key + delta)
                    if b is None:
                        continue
                    ex = b[0] - a[0]
                    ey = b[1] - a[1]
                    if -1 <= ex <= 1 and -1 <= ey <= 1:
                        continue
                    steps = max(abs(ex), abs(ey))
                    ci = key >> 16
                    ri = key & 65535
                    for k in range(1, steps):
                        f = k / steps
                        cell = (floor(a[0] + ex * f + 0.5 + 1e-7), floor(a[1] + ey * f + 0.5 + 1e-7))
                        if cell not in placed and cell not in extra:
                            extra[cell] = (ci, ri) if f < 0.5 else (ci + dx, ri + dy)

            occupied = list(placed)
            occupied.extend(extra)
            left = min(c[0] for c in occupied)
            rows = {}
            for x, y in occupied:
                rows[y] = rows.get(y, 0) | (1 << (x - left))
            holes = []
            for y, mask in rows.items():
                up = rows.get(y + 1)
                down = rows.get(y - 1)
                if not up or not down:
                    continue
                gaps = ~mask & (mask << 1) & (mask >> 1) & up & down
                while gaps:
                    low = gaps & -gaps
                    holes.append((left + low.bit_length() - 1, y))
                    gaps ^= low
            if holes:
                order = {c: i for i, c in enumerate(occupied)}
                ranked = []
                for nx, ny in holes:
                    first = min((order[(nx - dx, ny - dy)], k) for k, (dx, dy) in enumerate(_NEIGHBOURS4))
                    ranked.append((first, nx, ny))
                ranked.sort()
                holes = [(nx, ny) for _, nx, ny in ranked]
            for nx, ny in holes:
                rx = (nx - cx) * ASPECT
                ry = ny - cy
                ci = floor((rx * ja + ry * jb) / ASPECT + cx + 0.5 + 1e-7)
                ri = floor(rx * jc + ry * jd + cy + 0.5 + 1e-7)
                px = source.get((ci, ri))
                if px is not None and px[0] != ' ':
                    extra[(nx, ny)] = (ci, ri)

            min_x = min(c[0] for c in placed)
            max_x = max(c[0] for c in placed)
            min_y = min(c[1] for c in placed)
            max_y = max(c[1] for c in placed)
            for cell in extra:
                if cell[0] < min_x:
                    min_x = cell[0]
                if cell[0] > max_x:
                    max_x = cell[0]
                if cell[1] < min_y:
                    min_y = cell[1]
                if cell[1] > max_y:
                    max_y = cell[1]
            for (ci, ri), px in source.items():
                if px[0] != ' ':
                    continue
                gx = floor(cx + (((ci - cx) * ASPECT) * ma + (ri - cy) * mb) / ASPECT + 0.5 + 1e-7)
                if gx < min_x:
                    min_x = gx
                if gx > max_x:
                    max_x = gx
            return glyphs, cx, cy, placed, extra, min_x, max_x, min_y, max_y

        def render(source, lay, record=False, size=(0, 0), maps=False):
            glyphs, cx, cy, placed, extra, min_x, max_x, min_y, max_y = lay
            new_pixels = {}
            cells = {}
            sources = {}
            resample = not ident and len({px[1] for px in source.values() if px[0] != ' '}) > 1
            for group in (placed, extra):
                for cell, src in group.items():
                    chosen = source[src]
                    if resample:
                        rx = (cell[0] - cx) * ASPECT
                        ry = cell[1] - cy
                        near = source.get((floor((rx * ja + ry * jb) / ASPECT + cx + 0.5 + 1e-7),
                                           floor(rx * jc + ry * jd + cy + 0.5 + 1e-7)))
                        if near is not None and near[0] == chosen[0]:
                            chosen = near
                    new_pixels[cell] = chosen
                    if maps:
                        cells[cell] = [src]
                        sources.setdefault(src, []).append(cell)
            if any(px[0] == ' ' and px[1] and self._has_background(px[1]) for px in source.values()):
                for ny in range(min_y, max_y + 1):
                    ry = ny - cy
                    for nx in range(min_x, max_x + 1):
                        if (nx, ny) in new_pixels:
                            continue
                        rx = (nx - cx) * ASPECT
                        ci = floor((rx * ja + ry * jb) / ASPECT + cx + 0.5 + 1e-7)
                        ri = floor(rx * jc + ry * jd + cy + 0.5 + 1e-7)
                        px = source.get((ci, ri))
                        if px is not None and px[0] == ' ' and px[1] and self._has_background(px[1]):
                            new_pixels[(nx, ny)] = px
            if record:
                state = self.__dict__
                state['_rotmap'] = (cx, cy, min_x, min_y, ASPECT, ja, jb, jc, jd)
                state['_rotsize'] = size
                state['_rotorigin'] = (min_x, min_y)
                if maps:
                    self._rotcells_v = cells
                    self._rotsrc_v = sources
            return self.build_rows(new_pixels, min_x, max_x, min_y, max_y)

        layout.ident = ident
        return layout, render

    def _vrender(self, layout, render, plain_layout):
        d = self.__dict__
        styled_source = self.parse_pixels(self._vrtext)
        if plain_layout is None:
            styled_layout = layout(styled_source) if self._vrtext.splitlines() else None
        elif [p for p, px in styled_source.items() if px[0] != ' '] == plain_layout[0]:
            styled_layout = plain_layout
        else:
            styled_layout = layout(styled_source)
        d['vtext'] = render(styled_source, styled_layout) if styled_layout is not None else ''

    def _keeps_layout(self):
        return (self._fade is not None or self._fg is not None or self._bg is not None
                or self._alpha is not None or self._bgalpha is not None)

    @staticmethod
    def _canonical(angle_degrees):
        return round(angle_degrees * 20) / 20

    def _vrotate(self):
        d = self.__dict__
        layout, render = self._rotator(self._canonical(self._rotation))
        plain = self._plain_layout
        if plain is None and not layout.ident and self._rtext.splitlines():
            plain = layout(self.parse_pixels(self._rtext))
            if self._keeps_layout():
                d['_plain_layout'] = plain
        self._vrender(layout, render, plain)
        self.__dict__['_parse_pixels_key'] = None
        self.__dict__['_parse_pixels_val'] = None
        self._rev += 1
    def _memo_key(self, angle):
        rtext = self._rtext
        solo = len(rtext) == 1 and len(self._htext) == 1
        mark = (angle % 360 == 0 and self._flip is None) if solo else angle
        return (solo, mark, rtext, self._vrtext, self._htext, self._flip, self.aspect, self._keeps_layout())

    def _memo_put(self, key):
        cost = len(self._rtext) + len(self._vrtext) + len(self._text) + len(self.vtext) + len(self._ptext) + 64
        value = (cost, (self._plain_layout, self._text, self._rotmap, self._rotsize, self._rotorigin,
                        self.vtext, self._ptext, self._pvx, self._pvy, self._pkey))
        memo = _ROTATIONS
        spent = _rotation_cost
        with _rotation_lock:
            _rotation_forget(key)
            while memo and spent[0] + cost > _ROTATION_BUDGET:
                _rotation_forget(next(iter(memo)))
            if cost > _ROTATION_BUDGET:
                return
            memo[key] = value
            spent[0] += cost

    def _memo_use(self, key, angle):
        with _rotation_lock:
            entry = _ROTATIONS.pop(key, None)
            if entry is not None:
                _ROTATIONS[key] = entry
        if entry is None:
            return False
        d = self.__dict__
        d.update(zip(_MEMO_FIELDS, entry[1]))
        if key[0] and d['_rotmap'] is not None:
            d['_rotmap'] = d['_rotmap'][:5] + self._matrices(angle)[4:]
        d['_rev'] = self._rev + 1
        d['_rotangle'] = angle
        d['_rotcells_v'] = {}
        d['_rotsrc_v'] = {}
        d['_rotmaps_ok'] = not d['_text']
        d['_xlen_cache'] = None
        d['_ylen_cache'] = None
        d['_parse_pixels_key'] = None
        d['_parse_pixels_val'] = None
        self.vx = self._rotorigin[0]
        self.vy = -self._rotorigin[1]
        return True

    def rotate(self, angle_degrees, init=False):
        d = self.__dict__
        rounded = self._canonical(angle_degrees)
        if not init:
            if self._rot_cache_angle == rounded:
                return
            d['_rot_cache_angle'] = rounded
        angle_degrees = rounded
        key = None
        if not init:
            key = self._memo_key(angle_degrees)
            if self._memo_use(key, angle_degrees):
                return

        if _nat is None or not self._rotate_native(angle_degrees):
            self._rotate_python(angle_degrees)
        self.__dict__['_parse_pixels_key'] = None
        self.__dict__['_parse_pixels_val'] = None

        if key is not None:
            self._memo_put(key)
        self._rev += 1
        self.vx = self._rotorigin[0]
        self.vy = -self._rotorigin[1]

    def _native_source(self, text):
        key = (self.scene.recomp, text)
        found = _SOURCES.get(key, False)
        if found is False:
            styles = {}
            cells = [(ci, ri, char, styles.setdefault(style, len(styles)))
                     for (ci, ri), (char, style) in self.parse_pixels(text).items()]
            try:
                found = _nat.RotateSource(cells, [(style, bool(style) and self._has_background(style)) for style in styles], ansi.RESET)
            except (TypeError, ValueError, OverflowError):
                found = None
            if len(_SOURCES) >= _SOURCE_LIMIT:
                _SOURCES.clear()
            _SOURCES[key] = found
        return found

    def _rotate_native(self, angle_degrees):
        plain = self._rtext
        crows = plain.splitlines()
        if not crows or self._htext != plain:
            return False
        source = self._native_source(plain)
        shown = source if self._vrtext == plain else self._native_source(self._vrtext)
        if source is None or shown is None:
            return False
        matrices = self._matrices(angle_degrees)
        if not (0.01 <= self.aspect <= 100 and all(map(math.isfinite, matrices))):
            return False
        ident = self._flip is None and angle_degrees % 360 == 0
        found = _nat.rotate_rows(source, shown, matrices, self.aspect, ident)
        if found is None:
            return False
        seen, text, cx, cy, min_x, min_y = found
        d = self.__dict__
        d['_plain_layout'] = None
        d['_rotangle'] = angle_degrees
        d['vtext'] = seen
        d['_rotmap'] = (cx, cy, min_x, min_y, self.aspect) + matrices[4:]
        d['_rotsize'] = (max(len(r) for r in crows), len(crows))
        d['_rotorigin'] = (min_x, min_y)
        d['_text'] = text
        d['_rotcells_v'] = {}
        d['_rotsrc_v'] = {}
        d['_rotmaps_ok'] = False
        d['_xlen_cache'] = None
        d['_ylen_cache'] = None
        d['_ptext'] = text
        d['_pvx'] = min_x
        d['_pvy'] = -min_y
        d['_pkey'] = None
        return True

    def _rotate_python(self, angle_degrees):
        d = self.__dict__
        layout, render = self._rotator(angle_degrees)
        plain = self._rtext
        crows = plain.splitlines()
        plain_source = self.parse_pixels(plain)
        plain_layout = layout(plain_source) if crows else None
        d['_plain_layout'] = plain_layout if not layout.ident and self._keeps_layout() else None
        d['_rotangle'] = angle_degrees
        self._vrender(layout, render, plain_layout)
        if plain_layout is not None:
            d['_text'] = render(plain_source, plain_layout, True, (max(len(r) for r in crows), len(crows)))
            d['_rotcells_v'] = {}
            d['_rotsrc_v'] = {}
            d['_rotmaps_ok'] = False
        else:
            d['_text'] = ''
            d['_rotmap'] = None
            d['_rotcells_v'] = {}
            d['_rotsrc_v'] = {}
            d['_rotmaps_ok'] = True
            d['_rotsize'] = (0, 0)
            d['_rotorigin'] = (0, 0)
        d['_xlen_cache'] = None
        d['_ylen_cache'] = None
        self._protate(angle_degrees, layout, render)

    def _protate(self, angle_degrees, layout, render):
        d = self.__dict__
        if self._htext == self._rtext:
            d['_ptext'] = self._text
            d['_pvx'] = self._rotorigin[0]
            d['_pvy'] = -self._rotorigin[1]
            d['_pkey'] = None
            return
        key = (angle_degrees, self._htext, self._flip, self.aspect)
        if self._pkey == key:
            return
        d['_pkey'] = key
        source = self.parse_pixels(self._htext)
        lay = layout(source) if self._htext.splitlines() else None
        if lay is None:
            d['_ptext'] = ''
            d['_pvx'] = 0
            d['_pvy'] = 0
        else:
            d['_ptext'] = render(source, lay)
            d['_pvx'] = lay[5]
            d['_pvy'] = -lay[7]

    def _rotmaps(self):
        if self._rotmaps_ok:
            return
        self._rotmaps_ok = True
        plain = self._rtext
        if not plain.splitlines():
            return
        layout, render = self._rotator(self._rotangle)
        source = self.parse_pixels(plain)
        lay = layout(source)
        if lay is not None:
            render(source, lay, True, self._rotsize, True)

    @property
    def _rotcells(self):
        self._rotmaps()
        return self._rotcells_v

    @property
    def _rotsrc(self):
        self._rotmaps()
        return self._rotsrc_v

    def _origin(self):
        p = self._p
        return round(p[0] + self.vx), round(p[1] + self.vy)

    def _cell_world(self, cell):
        m = self._rotmap
        ox, oy = self._origin()
        return ox + (cell[0] - m[2]), oy - (cell[1] - m[3])

    def rtext_to_world(self, ci, ri):
        if self._rotmap is None:
            return None
        cells = self._rotsrc.get((ci, ri))
        if not cells:
            return None
        return self._cell_world(min(cells))

    def worldcells(self):
        if self._rotmap is None:
            return set()
        return {self._cell_world(c) for c in self._rotcells}

    def world_to_rtext_all(self, wx, wy):
        m = self._rotmap
        if m is None:
            return []
        ox, oy = self._origin()
        return self._rotcells.get((wx - ox + m[2], oy - wy + m[3]), [])

    def world_to_rtext(self, wx, wy):
        found = self.world_to_rtext_all(wx, wy)
        return found[0] if found else None

    def world_to_rtextf(self, wx, wy):
        m = self._rotmap
        if m is None:
            return None
        cx, cy, min_x, min_y, ASPECT, ja, jb, jc, jd = m
        ox, oy = self._origin()
        rx_n = (wx - ox + min_x - cx) * ASPECT
        ry_n = oy - wy + min_y - cy
        rel_x = (rx_n * ja + ry_n * jb) / ASPECT
        rel_y = rx_n * jc + ry_n * jd
        return rel_x + cx, rel_y + cy

    def cutline(self, p0, p1):
        a = self.world_to_rtextf(*p0)
        b = self.world_to_rtextf(*p1)
        if a is None or b is None:
            return set()
        width, height = self._rotsize
        if (max(a[0], b[0]) < -1 or min(a[0], b[0]) > width
                or max(a[1], b[1]) < -1 or min(a[1], b[1]) > height):
            return set()
        steps = max(1, int(math.ceil(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2)))
        pixels = self.parse_pixels(self.vrtext)
        walls = set()
        for i in range(steps + 1):
            u = i / steps
            c = (round(a[0] + (b[0] - a[0]) * u), round(a[1] + (b[1] - a[1]) * u))
            if c in pixels and pixels[c][0] != ' ':
                walls.add(c)
        return walls

    def _clear(self, cells):
        styled = self.parse_pixels(self._vbase)
        hit = [c for c in cells if c in styled and styled[c][0] != ' ']
        if not hit:
            return False
        styled = dict(styled)
        for c in hit:
            styled[c] = (' ', '')
        ref = next((p for p, (char, _) in styled.items() if char != ' ' and self._rotsrc.get(p)), None)
        before = self.rtext_to_world(*ref) if ref is not None else None
        xs = [p[0] for p in styled]
        ys = [p[1] for p in styled]
        phys = getattr(self.obj, 'physics', None)
        old_mass = phys.mass if phys is not None else None
        rows = self.build_rows(styled, min(xs), max(xs), min(ys), max(ys))
        self._htext = self.scene.recomp.sub('', rows)
        self.vhtext = rows
        self.rtext = rows
        if old_mass and phys.mass != old_mass:
            k = phys.mass / old_mass
            phys.xvel *= k
            phys.yvel *= k
            phys.avel *= k
        after = self.rtext_to_world(ref[0] - min(xs), ref[1] - min(ys)) if ref is not None else None
        if before is not None and after is not None:
            if before[0] != after[0]:
                self.x = self._p[0] + before[0] - after[0]
            if before[1] != after[1]:
                self.y = self._p[1] + before[1] - after[1]
        return True

    def cut(self, wx, wy, r=1, shape='circle'):
        return self.cutpoints([(wx, wy)], r, shape)

    def cutpoints(self, points, r=1, shape='circle'):
        offsets = _footprint(r, self.aspect, shape)
        cells = []
        for wx, wy in points:
            for dx, dy in offsets:
                cells.extend(self.world_to_rtext_all(wx + dx, wy + dy))
        return self._clear(cells)

    def _notify_whole(self, callback):
        if callable(callback):
            l = _argslen(callback)
            if l > 1: callback([self.obj], self.obj)
            elif l > 0: callback([self.obj])
            else: callback()

    def _fragments(self, coords, diagonal=True, walls=()):
        walls = set(walls)
        neighbours = _NEIGHBOURS8 if diagonal else _NEIGHBOURS4
        remaining = set(coords)
        components = []
        while remaining:
            group = set()
            stack = [next(iter(remaining))]
            while stack:
                pos = stack.pop()
                if pos not in remaining:
                    continue
                remaining.remove(pos)
                group.add(pos)
                cx, cy = pos
                for dx, dy in neighbours:
                    nxt = (cx + dx, cy + dy)
                    if nxt not in remaining:
                        continue
                    if dx and dy and (cx + dx, cy) in walls and (cx, cy + dy) in walls:
                        continue
                    stack.append(nxt)
            components.append(group)
        return components

    def _spawn_from_components(self, components, pixels, callback=None):
        rotation = self._rotation
        ox, oy = self._p[0], self._p[1]
        parent = getattr(self.obj, 'physics', None)
        motion = None
        if parent is not None:
            A = self.aspect
            pcx, pcy, _ = parent.body()
            motion = (parent.xvel / parent.mass * A, parent.yvel / parent.mass, parent._omega(),
                      parent.avel / parent.mass, pcx, pcy)

        fading = dict(self._fade) if self._fade is not None else None
        spawns = []
        anchors = []
        for group in components:
            xs = [p[0] for p in group]
            ys = [p[1] for p in group]
            min_x, max_x = min(xs), max(xs) + 1
            min_y, max_y = min(ys), max(ys) + 1
            target = {self._cell_world(c) for p in group for c in self._rotsrc.get(p, ())}

            kw = self.obj.kwargs()
            for key in ('mass', 'rtext', 'htext', 'vtext', 'vrtext', 'vhtext', 'vx', 'vy', 'xvel', 'yvel', 'avel', 'joints', 'humanoid'):
                kw.pop(key, None)
            for key in [k for k in kw if k.endswith('vel') and k[:-3] in _ax.FREE]:
                del kw[key]
            if parent is not None:
                kw.update(dynamic=parent.dynamic, bounciness=parent.bounciness, friction=parent.friction)
            if self._aspect is not None:
                kw['aspect'] = self._aspect
            for key in ('fg', 'bg', 'alpha', 'bgalpha'):
                value = getattr(self, key)
                if value is not None:
                    kw[key] = value
            spawns.append({
                **kw,
                'text': self.build_rows({p: pixels[p] for p in group}, min_x, max_x - 1, min_y, max_y - 1),
                'x': ox + min_x,
                'y': oy - min_y,
                'rotation': rotation,
                'flip': self._flip,
            })
            anchors.append(target)

        obj_ref = self.obj
        def do_split(spawns=spawns, anchors=anchors, obj_ref=obj_ref, cb=callback, motion=motion, fading=fading):
            parts = []
            for kw, target in zip(spawns, anchors):
                part = obj_ref.scene.obj().create(**kw)
                ft = part.transform
                if fading is not None:
                    ft._fade = dict(fading)
                placed = ft.worldcells()
                if target and placed:
                    dx = round(sum(w[0] for w in target) / len(target) - sum(w[0] for w in placed) / len(placed))
                    dy = round(sum(w[1] for w in target) / len(target) - sum(w[1] for w in placed) / len(placed))
                    best = min(
                        ((sx, sy) for sx in range(dx - 1, dx + 2) for sy in range(dy - 1, dy + 2)),
                        key=lambda s: len({(wx + s[0], wy + s[1]) for wx, wy in placed} ^ target)
                    )
                    ft.x = ft.x + best[0]
                    ft.y = ft.y + best[1]
                fp = getattr(part, 'physics', None)
                if fp is not None and motion is not None:
                    vx, vy, omega, spin, pcx, pcy = motion
                    fcx, fcy, _ = fp.body()
                    A = ft.aspect
                    rx, ry = (fcx - pcx) * A, fcy - pcy
                    fp.xvel = (vx - omega * ry) / A * fp.mass
                    fp.yvel = (vy + omega * rx) * fp.mass
                    fp.avel = spin * fp.mass
                parts.append(part)
            if getattr(obj_ref, 'joint', None) is not None:
                from .joint import joint
                joint.transfer(obj_ref, parts)
            if callable(cb):
                l = _argslen(cb)
                if l > 1: cb(parts, obj_ref)
                elif l > 0: cb(parts)
                else: cb()
            for calb, cl in list(self._onsplit.items()):
                if cl > 1: calb(parts, obj_ref)
                elif cl > 0: calb(parts)
                else: calb()
            obj_ref.discard()
        do_split()
        return do_split

    def split(self, callback=None, diagonal=True):
        if getattr(self.obj, 'transform', None) is not self:
            return
        pixels = self.parse_pixels(self._vbase)
        coords = {pos for pos, (char, _) in pixels.items() if char != ' '}
        if not coords:
            self._notify_whole(callback)
            self.obj.discard()
            return

        components = self._fragments(coords, diagonal)
        if len(components) < 2:
            self._notify_whole(callback)
            return

        self._split_cb = self._spawn_from_components(components, pixels, callback)
        return self._split_cb

    def split_at(self, wall_pixels, callback=None, diagonal=True):
        if getattr(self.obj, 'transform', None) is not self:
            return
        pixels = self.parse_pixels(self._vbase)
        coords = {pos for pos, (char, _) in pixels.items() if char != ' '}

        valid_walls = set(wall_pixels) & coords
        if not valid_walls:
            self._notify_whole(callback)
            return

        components = self._fragments(coords - valid_walls, diagonal, valid_walls)
        if len(components) < 2:
            self._notify_whole(callback)
            return

        neighbours = _NEIGHBOURS8 if diagonal else _NEIGHBOURS4
        remaining = set(valid_walls)
        grew = True
        while remaining and grew:
            grew = False
            for wp in sorted(remaining):
                cx, cy = wp
                for comp in components:
                    if any((cx + dx, cy + dy) in comp for dx, dy in neighbours):
                        comp.add(wp)
                        remaining.discard(wp)
                        grew = True
                        break
        if remaining:
            components.extend(self._fragments(remaining, diagonal))

        self._split_cb = self._spawn_from_components(components, pixels, callback)
        return self._split_cb

    def onsplit(self, cb, once=False):
        if not once:
            self._onsplit[cb] = _argslen(cb)
            return cb
        wrapped = _once_only(cb, None, lambda held: self._onsplit.pop(held, None))
        self._onsplit[wrapped] = 2
        return wrapped

    def offsplit(self, cb):
        self._onsplit = {f: par for f, par in self._onsplit.items()
                         if f is not cb and getattr(f, '__wrapped__', None) is not cb}

    def xlen(self, text=None):
        if text is None:
            if self._xlen_cache is not None:
                return self._xlen_cache
            text = self._text
            lens = []
            for row in text.splitlines():
                for i, char in enumerate(row):
                    if char != ' ':
                        lens.append(i)
            result = abs(max(lens) - (min(lens) - 1)) if lens else 0
            self._xlen_cache = result
            return result
        lens = []
        for row in text.splitlines():
            for i, char in enumerate(row):
                if char != ' ':
                    lens.append(i)
        return abs(max(lens) - (min(lens) - 1)) if lens else 0

    def ylen(self, text=None):
        if text is None:
            if self._ylen_cache is not None:
                return self._ylen_cache
            text = self._text
            count = 0
            for row in text.splitlines():
                if any(c != ' ' and c != '\n' for c in row):
                    count += 1
            self._ylen_cache = count
            return count
        count = 0
        for row in text.splitlines():
            if any(c != ' ' and c != '\n' for c in row):
                count += 1
        return count

    def xc(self, text=None):
        return self.xlen(text) / 2

    def yc(self, text=None):
        return self.ylen(text) / 2

    def extent(self, local=False):
        text = self._text
        cached = self.__dict__.get('_extcache')
        if cached is None or cached[0] is not text:
            rows = text.splitlines()
            cols = [i for row in rows for i, char in enumerate(row) if char != ' ']
            cached = (text, (min(cols), max(cols) + 1, len(rows)) if cols else None)
            self.__dict__['_extcache'] = cached
        found = cached[1]
        p = self._p
        px, py = (0, 0) if local else (p[0] + self.vx, p[1] + self.vy)
        if found is None:
            return px, py, 0, 0
        lo, hi, count = found
        return (px + (lo + hi) / 2, py - count / 2,
                (hi - lo) / 2, count / 2)

    def center(self, local=False):
        return self.extent(local)[:2]

    def _vol_center(self, local=False):
        found = list(self.center(local))
        held = self._sprite
        mid = held.centre()[2:] if held is not None else ()
        for k, value in enumerate(self._p[2:]):
            found.append((0 if local else value) + (mid[k] if k < len(mid) else 0))
        return tuple(found)

    def forward(self, move=1, offset=0, angle=None):
        angle = math.radians((self._rotation if angle is None else angle) + offset)
        x = math.sin(angle) * move
        y = math.cos(angle) * self.aspect * move
        return (x, y)

    def pivot(self, local=False):
        m = self._rotmap
        if m is None:
            p = self._p
            return (0.0, 0.0) if local else (p[0] + self.vx, p[1] + self.vy)
        if local:
            return m[0], -m[1]
        ox, oy = self._origin()
        return ox + m[0] - m[2], oy - (m[1] - m[3])

    def point(self, tx, ty, offset=0, origin=None):
        ox, oy = self.pivot() if origin is None else origin
        dx = tx - ox
        dy = ty - oy
        ASPECT = self.aspect
        angle = math.degrees(math.atan2(-dy, dx * ASPECT))+90
        return angle + offset

    def aim(self, obj, offset=0):
        return self.point(*obj.transform.pivot(), offset=offset)

    def alerp(self, angle):
        return (angle - self._rotation + 540) % 360 - 180

    @staticmethod
    def _bearing(normal):
        if isinstance(normal, (tuple, list)):
            return math.degrees(math.atan2(normal[0], normal[1]))
        return normal

    def approaching(self, normal, angle=None):
        heading = self._rotation if angle is None else angle
        return math.cos(math.radians(heading - self._bearing(normal))) < 0

    def bounce(self, normal, angle=None, incoming_only=False):
        heading = self._rotation if angle is None else angle
        if incoming_only and not self.approaching(normal, heading):
            return heading
        return (2 * self._bearing(normal) - heading + 180) % 360

    def _nd_base(self):
        p = self._p
        return (round(p[0] + self.vx), round(p[1] + self.vy)) + tuple([round(v) for v in p[2:]])

    def _nd_point(self, point):
        n = len(self._p)
        found = tuple(point)
        if not 2 <= len(found) <= n:
            raise ValueError('a point takes between 2 and %d values, got %d' % (n, len(found)))
        if len(found) < n:
            found = found + self._nd_base()[len(found):]
        return found

    def _nd_held(self):
        held = self._sprite
        if held is not None:
            return held
        found = self.__dict__.get('_nd_flat')
        if found is None or found[0] != self._vbase:
            found = self.__dict__['_nd_flat'] = (self._vbase, _sprite.sprite(self._vbase))
        return found[1]

    def _nd_map(self, shift=True):
        held = self._nd_held()
        p = self._p
        n = len(p)
        out = {}
        if not held.cells:
            return out
        if self._turns:
            centre = held.centre()
            pc, pr = centre[0], -centre[1]
            mids = [0.0, 0.0] + [centre[k] if k < len(centre) else 0.0 for k in range(2, n)]
            spins = self.spun()
            a = self.scene.aspect or 0.5
            rx, ry = round(p[0]), round(p[1])
            for coord, cell in held.cells.items():
                if cell[0] == ' ':
                    continue
                off = held.offset(coord)
                vec = [(coord[0] + 0.5 - pc) * a, pr - coord[1] - 0.5] + [0.0] * (n - 2)
                for k in range(2, n):
                    vec[k] = (off[k] if k < len(off) else 0) - mids[k]
                _sprite._spin(vec, spins)
                x = rx + pc + vec[0] / a
                y = ry - pr + vec[1]
                key = (math.floor(x), math.floor(y) + 1) + tuple([round(p[k] + mids[k] + vec[k]) for k in range(2, n)])
                out.setdefault(key, []).append(coord)
            return out
        m = self._rotmap
        rotated = (self._rotation % 360 or self._flip is not None) and m is not None
        if shift or rotated:
            rx, ry = self._origin()
        else:
            rx, ry = round(p[0]), round(p[1])
        moved = self._rotsrc if rotated else None
        for coord, cell in held.cells.items():
            if cell[0] == ' ':
                continue
            off = held.offset(coord)
            tail = tuple([round(p[k] + (off[k] if k < len(off) else 0)) for k in range(2, n)])
            if rotated:
                for dest in moved.get((coord[0], coord[1]), ()):
                    out.setdefault((rx + dest[0] - m[2], ry - dest[1] + m[3]) + tail, []).append(coord)
            else:
                out.setdefault((rx + off[0], ry + off[1]) + tail, []).append(coord)
        return out

    def _nd_hitbox(self):
        p = self._p
        held = self._sprite
        n = len(p)
        extra = tuple([round(v) for v in p[2:]])
        if held is None:
            return {c + extra for c in self.cells('hitbox')}
        found = set()
        if self._htext != self._rtext:
            shape = self.cells('hitbox')
            for off, _ in held.planes:
                at = tuple([round(p[k] + (off[k] if k < len(off) else 0)) for k in range(2, n)])
                found.update(c + at for c in shape)
            return found
        rx, ry = round(p[0]), round(p[1])
        for off, plane in held.planes:
            at = tuple([round(p[k] + (off[k] if k < len(off) else 0)) for k in range(2, n)])
            rows = {}
            for (c, r), cell in plane.items():
                rows[r] = max(rows.get(r, 0), c + 1)
            found.update((rx + c, ry - r) + at for r, width in rows.items() for c in range(width))
        return found

    def _vol_cells(self, mode=None):
        mode = self._shadow if mode is None else _check_shadow(mode)
        if mode == 'hitbox':
            return self._nd_hitbox()
        if self._sprite is None and not self._turns:
            extra = tuple([round(v) for v in self._p[2:]])
            return {c + extra for c in self.cells(mode)}
        return set(self._nd_map(mode == 'visual'))

    def _vol_collides(self, objs, mode=None):
        mine = self._vol_cells(mode)
        if not isinstance(objs, (list, tuple, set)):
            objs = [objs]
        found = {}
        if not mine:
            return found
        for other in objs:
            other = getattr(other, 'obj', other)
            ot = getattr(other, 'transform', None)
            if other is self.obj or ot is None:
                continue
            inter = mine & ot._vol_cells(mode)
            if inter:
                found[other] = inter
        return found

    def _vol_tolocal(self, points):
        base = self._nd_base()
        found = set()
        for point in points:
            q = self._nd_point(point)
            found.add((q[0] - base[0], base[1] - q[1]) + tuple([a - b for a, b in zip(q[2:], base[2:])]))
        return found

    def _vol_toworld(self, points):
        base = self._nd_base()
        found = set()
        for point in points:
            q = self._nd_point(point)
            found.add((q[0] + base[0], base[1] - q[1]) + tuple([a + b for a, b in zip(q[2:], base[2:])]))
        return found

    def _vol_worldcells(self):
        return set(self._nd_map())

    def _vol_world_to_rtext(self, point):
        return list(self._nd_map().get(self._nd_point(point), ()))

    def _vol_rtext_to_world(self, coord):
        coord = tuple(coord)
        found = [key for key, coords in self._nd_map().items() if coord in coords]
        return min(found) if found else None

    def _vol_extent(self, local=False):
        held = self._nd_held()
        p = self._p
        n = len(p)
        base = [0] * n if local else [p[0] + self.vx, p[1] + self.vy] + list(p[2:])
        solid = [(coord, cell) for coord, cell in held.cells.items() if cell[0] != ' ']
        if not solid:
            return tuple(base), tuple([0] * n)
        cols = [coord[0] for coord, _ in solid]
        rows = max([coord[1] for coord, _ in solid]) + 1
        lo, hi = min(cols), max(cols) + 1
        centre = [base[0] + (lo + hi) / 2, base[1] - rows / 2]
        half = [(hi - lo) / 2, rows / 2]
        steps = dict(zip(held.axes, held.steps))
        offsets = [held.offset(coord) for coord, _ in solid]
        for k in range(2, n):
            values = [off[k] if k < len(off) else 0 for off in offsets]
            low, high = min(values), max(values)
            centre.append(base[k] + (low + high) / 2)
            half.append((high - low + steps.get(k, 1)) / 2)
        return tuple(centre), tuple(half)

    def _vol_size(self):
        held = self._nd_held()
        n = len(self._p)
        solid = [coord for coord, cell in held.cells.items() if cell[0] != ' ']
        if not solid:
            return tuple([0] * n)
        cols = [coord[0] for coord in solid]
        found = [max(cols) - min(cols) + 1, len({coord[1] for coord in solid})]
        steps = dict(zip(held.axes, held.steps))
        offsets = [held.offset(coord) for coord in solid]
        for k in range(2, n):
            values = [off[k] if k < len(off) else 0 for off in offsets]
            found.append(int(round((max(values) - min(values)) / steps.get(k, 1))) + 1)
        return tuple(found)

    def _vol_pivot(self, local=False):
        return tuple(self.pivot(local)) + tuple(self._vol_center(local)[2:])

    @staticmethod
    def _nd_unit(vec):
        total = 0.0
        for v in vec:
            total += v * v
        total = math.sqrt(total)
        if not total:
            return tuple([0.0] * len(vec))
        return tuple([v / total for v in vec])

    @staticmethod
    def _nd_planes(turns):
        found = []
        for key, angle in sorted(turns.items()):
            if isinstance(key, str):
                first, second = key.split(',')
                key = (_ax.NAMES.index(first), _ax.NAMES.index(second))
            rad = math.radians(angle)
            found.append((key[0], key[1], math.cos(rad), math.sin(rad)))
        return found

    def _vol_heading(self, offset=0, angle=None, turns=None):
        n = len(self._p)
        rad = math.radians((self._rotation if angle is None else angle) + offset)
        vec = [math.sin(rad), math.cos(rad)] + [0.0] * (n - 2)
        _sprite._spin(vec, self._nd_planes(self._turns if turns is None else turns))
        return self._nd_unit(vec)

    def _vol_forward(self, move=1, offset=0, angle=None, turns=None):
        aspect = self.aspect
        vec = self._vol_heading(offset, angle, turns)
        return (vec[0] * move,) + tuple([v * aspect * move for v in vec[1:]])

    def _vol_point(self, *target, origin=None):
        n = len(self._p)
        if len(target) == 1 and isinstance(target[0], (tuple, list)):
            target = tuple(target[0])
        if not 2 <= len(target) <= n:
            raise ValueError('a target takes between 2 and %d values, got %d' % (n, len(target)))
        start = self._vol_pivot() if origin is None else tuple(origin)
        aspect = self.aspect
        delta = [t - o for t, o in zip(target, start)]
        delta += [0.0] * (n - len(delta))
        delta[0] *= aspect
        return self._nd_unit(delta)

    def _vol_aim(self, obj):
        return self._vol_point(*obj.transform._vol_pivot())

    @staticmethod
    def _nd_dot(a, b):
        total = 0.0
        for x, y in zip(a, b):
            total += x * y
        return total

    def _vol_approaching(self, normal, heading=None):
        heading = self._vol_heading() if heading is None else heading
        return self._nd_dot(heading, normal) < 0

    def _vol_bounce(self, normal, heading=None, incoming_only=False):
        heading = self._vol_heading() if heading is None else tuple(heading)
        if incoming_only and not self._vol_approaching(normal, heading):
            return heading
        unit = self._nd_unit(normal)
        scale = 2 * self._nd_dot(heading, unit)
        return tuple([h - scale * u for h, u in zip(heading, unit)])

    def _vol_normal(self, other, local=None):
        me = self.obj if local is None else getattr(local, 'obj', local)
        other = getattr(other, 'obj', other)
        mine = me.transform._vol_cells()
        theirs = other.transform._vol_cells()
        if not mine or not theirs:
            return None
        n = len(self._p)
        scale = [self.aspect] + [1.0] * (n - 1)
        slope = all(getattr(getattr(o, 'physics', None), 'slope', True) for o in (me, other))

        def unit(k, sign):
            vec = [0.0] * n
            vec[k] = float(sign)
            return tuple(vec)

        def shifted(cells, k, amount):
            return {c[:k] + (c[k] + amount,) + c[k + 1:] for c in cells}

        inside = mine & theirs
        if inside:
            best = None
            for k in range(n):
                for sign in (1, -1):
                    for depth in range(1, 64):
                        if not shifted(mine, k, sign * depth) & theirs:
                            break
                    else:
                        continue
                    cost = depth * scale[k] - (0.01 if k == 1 and sign == 1 else 0)
                    if best is None or cost < best[0]:
                        best = (cost, k, sign)
            if best is None:
                return None
            axis = unit(best[1], best[2])
            contact = inside
        else:
            found = None
            for k in range(n):
                for sign in (1, -1):
                    touching = [q for q in mine if q[:k] + (q[k] + sign,) + q[k + 1:] in theirs]
                    if touching and (found is None or len(touching) > len(found[1])):
                        found = (unit(k, -sign), touching)
            if found is None:
                return None
            axis, contact = found
        if not slope:
            return axis
        count = len(contact)
        centre = [sum([q[k] for q in contact]) / count for k in range(n)]
        total = [0.0] * n
        for cell in theirs:
            away = [(c - t) * s for c, t, s in zip(centre, cell, scale)]
            dist = 0.0
            for v in away:
                dist += v * v
            if 0 < dist <= 4.0:
                for k in range(n):
                    total[k] += away[k]
        smooth = self._nd_unit(total)
        if self._nd_dot(smooth, axis) <= 0:
            return axis
        return smooth

    def _vol_cutpoints(self, points, r=1, shape='sphere'):
        offsets = _footprint_nd(r, self.aspect, len(self._p), shape)
        mapping = self._nd_map()
        hit = set()
        for point in points:
            q = self._nd_point(point)
            for off in offsets:
                hit.update(mapping.get(tuple([a + b for a, b in zip(q, off)]), ()))
        if not hit:
            return False
        if self._sprite is None:
            return self._clear({coord[:2] for coord in hit})
        return self._nd_clear(hit)

    def _vol_cut(self, point, r=1, shape='sphere'):
        return self._vol_cutpoints([point], r, shape)

    def _nd_rebuild(self, held, cells):
        low = [min([c[i] for c in cells]) for i in range(held.rank)]
        moved = {tuple([c[i] - low[i] for i in range(held.rank)]): v for c, v in cells.items()}
        counts = [max([c[i] for c in moved]) + 1 for i in range(held.rank)]
        built = _sprite._assemble(moved, held.axes, counts[2:], held.steps, counts[0], counts[1], held.spaces)
        return built, low

    def _nd_clear(self, hit):
        held = self._sprite
        keep = {c: v for c, v in held.cells.items() if c not in hit}
        if len(keep) == len(held.cells):
            return False
        n = len(self._p)
        before = {c: w for w, cs in self._nd_map().items() for c in cs}
        ref = next((c for c, v in keep.items() if v[0] != ' ' and c in before), None)
        phys = getattr(self.obj, 'physics', None)
        old_mass = phys.mass if phys is not None else None
        if not keep:
            self.sprite = _sprite.sprite('', None, 1, held.spaces)
            return True
        built, low = self._nd_rebuild(held, keep)
        self.sprite = built
        if ref is not None:
            after = {c: w for w, cs in self._nd_map().items() for c in cs}
            key = tuple([ref[i] - low[i] for i in range(held.rank)])
            if key in after:
                diff = [b_ - a for a, b_ in zip(after[key], before[ref])]
                self.pos = [v + d for v, d in zip(self._p, diff)]
        if old_mass and phys.mass != old_mass:
            k = phys.mass / old_mass
            phys.xvel *= k
            phys.yvel *= k
            phys.avel *= k
            for axis in range(2, n):
                name = _ax.NAMES[axis] + 'vel'
                setattr(phys, name, getattr(phys, name) * k)
        return True

    def _fragments_nd(self, coords, diagonal=True, walls=()):
        walls = set(walls)
        rank = len(next(iter(coords))) if coords else 2
        steps = [s for s in itertools.product((-1, 0, 1), repeat=rank) if any(s)]
        if not diagonal:
            steps = [s for s in steps if sum([abs(v) for v in s]) == 1]
        remaining = set(coords)
        components = []
        while remaining:
            group = set()
            stack = [next(iter(remaining))]
            while stack:
                pos = stack.pop()
                if pos not in remaining:
                    continue
                remaining.remove(pos)
                group.add(pos)
                for step in steps:
                    nxt = tuple([a + b for a, b in zip(pos, step)])
                    if nxt not in remaining:
                        continue
                    axes = [i for i, v in enumerate(step) if v]
                    if len(axes) > 1 and walls:
                        between = []
                        for size in range(1, len(axes)):
                            for subset in itertools.combinations(axes, size):
                                between.append(tuple([pos[i] + (step[i] if i in subset else 0) for i in range(rank)]))
                        if all(q in walls for q in between):
                            continue
                    stack.append(nxt)
            components.append(group)
        return components

    def _spawn_nd(self, components, callback=None):
        held = self._sprite
        n = len(self._p)
        p = self._p
        parent = getattr(self.obj, 'physics', None)
        mapping = self._nd_map()
        world = {c: w for w, cs in mapping.items() for c in cs}
        motion = None
        if parent is not None:
            A = self.aspect
            pcx, pcy, _ = parent.body()
            motion = (parent.xvel / parent.mass * A, parent.yvel / parent.mass, parent._omega(),
                      parent.avel / parent.mass, pcx, pcy,
                      [getattr(parent, _ax.NAMES[k] + 'vel') / parent.mass for k in range(2, n)])
        fading = dict(self._fade) if self._fade is not None else None
        steps = dict(zip(held.axes, held.steps))
        spawns = []
        anchors = []
        for group in components:
            cells = {c: held.cells[c] for c in group}
            built, low = self._nd_rebuild(held, cells)
            kw = self.obj.kwargs()
            for key in ('mass', 'text', 'rtext', 'htext', 'vtext', 'vrtext', 'vhtext', 'vx', 'vy', 'xvel', 'yvel', 'avel', 'joints', 'humanoid'):
                kw.pop(key, None)
            for key in [k for k in kw if k.endswith('vel') and k[:-3] in _ax.FREE]:
                del kw[key]
            if parent is not None:
                kw.update(dynamic=parent.dynamic, bounciness=parent.bounciness, friction=parent.friction)
            if self._aspect is not None:
                kw['aspect'] = self._aspect
            for key in ('fg', 'bg', 'alpha', 'bgalpha'):
                value = getattr(self, key)
                if value is not None:
                    kw[key] = value
            start = [p[0] + low[0], p[1] - low[1]] + list(p[2:])
            for i, axis in enumerate(held.axes):
                start[axis] += low[2 + i] * steps[axis]
            for k in range(n):
                kw[_ax.NAMES[k]] = start[k]
            kw.update(sprite=built, rotation=self._rotation, flip=self._flip)
            spawns.append(kw)
            anchors.append({world[c] for c in group if c in world})
        obj_ref = self.obj

        def do_split(spawns=spawns, anchors=anchors, obj_ref=obj_ref, cb=callback, motion=motion, fading=fading):
            parts = []
            for kw, target in zip(spawns, anchors):
                part = obj_ref.scene.obj().create(**kw)
                ft = part.transform
                if fading is not None:
                    ft._fade = dict(fading)
                placed = set(ft._nd_map())
                if target and placed:
                    count = len(target)
                    offset = [round(sum([w[k] for w in target]) / count - sum([w[k] for w in placed]) / len(placed)) for k in range(n)]
                    cost = len({tuple([a + b for a, b in zip(w, offset)]) for w in placed} ^ target)
                    improved = True
                    while improved and cost:
                        improved = False
                        for k in range(n):
                            for sign in (1, -1):
                                trial = list(offset)
                                trial[k] += sign
                                score = len({tuple([a + b for a, b in zip(w, trial)]) for w in placed} ^ target)
                                if score < cost:
                                    offset, cost, improved = trial, score, True
                    ft.pos = [v + d for v, d in zip(ft._p, offset)]
                fp = getattr(part, 'physics', None)
                if fp is not None and motion is not None:
                    vx, vy, omega, spin, pcx, pcy, extra = motion
                    fcx, fcy, _ = fp.body()
                    A = ft.aspect
                    rx, ry = (fcx - pcx) * A, fcy - pcy
                    fp.xvel = (vx - omega * ry) / A * fp.mass
                    fp.yvel = (vy + omega * rx) * fp.mass
                    fp.avel = spin * fp.mass
                    for k, v in enumerate(extra):
                        setattr(fp, _ax.NAMES[k + 2] + 'vel', v * fp.mass)
                parts.append(part)
            if getattr(obj_ref, 'joint', None) is not None:
                from .joint import joint
                joint.transfer(obj_ref, parts)
            if callable(cb):
                l = _argslen(cb)
                if l > 1: cb(parts, obj_ref)
                elif l > 0: cb(parts)
                else: cb()
            for calb, cl in list(self._onsplit.items()):
                if cl > 1: calb(parts, obj_ref)
                elif cl > 0: calb(parts)
                else: calb()
            obj_ref.discard()
        do_split()
        return do_split

    def _vol_split(self, callback=None, diagonal=True):
        if getattr(self.obj, 'transform', None) is not self:
            return
        if self._sprite is None:
            return self.split(callback, diagonal)
        coords = {c for c, cell in self._sprite.cells.items() if cell[0] != ' '}
        if not coords:
            self._notify_whole(callback)
            self.obj.discard()
            return
        components = self._fragments_nd(coords, diagonal)
        if len(components) < 2:
            self._notify_whole(callback)
            return
        self._split_cb = self._spawn_nd(components, callback)
        return self._split_cb

    def _vol_split_at(self, wall_cells, callback=None, diagonal=True):
        if getattr(self.obj, 'transform', None) is not self:
            return
        if self._sprite is None:
            return self.split_at({tuple(c)[:2] for c in wall_cells}, callback, diagonal)
        coords = {c for c, cell in self._sprite.cells.items() if cell[0] != ' '}
        valid = {tuple(c) for c in wall_cells} & coords
        if not valid:
            self._notify_whole(callback)
            return
        components = self._fragments_nd(coords - valid, diagonal, valid)
        if len(components) < 2:
            self._notify_whole(callback)
            return
        rank = self._sprite.rank
        steps = [s for s in itertools.product((-1, 0, 1), repeat=rank) if any(s)]
        if not diagonal:
            steps = [s for s in steps if sum([abs(v) for v in s]) == 1]
        remaining = set(valid)
        grew = True
        while remaining and grew:
            grew = False
            for wall in sorted(remaining):
                for comp in components:
                    if any(tuple([a + b for a, b in zip(wall, s)]) in comp for s in steps):
                        comp.add(wall)
                        remaining.discard(wall)
                        grew = True
                        break
        if remaining:
            components.extend(self._fragments_nd(remaining, diagonal))
        self._split_cb = self._spawn_nd(components, callback)
        return self._split_cb

    @property
    def volume(self):
        return Volume(self)

    @property
    def animating(self):
        return self._anim is not None

    def _frame(self, frame):
        self.rtext = self.vhtext if frame is None else frame

    def animate(self, frames, delay=1, loop=True, callback=None, restore=False):
        frames = list(frames)
        if not frames:
            return self.unanimate()
        delays = list(delay) if isinstance(delay, (list, tuple)) else [delay] * len(frames)
        if len(delays) != len(frames):
            raise ValueError('delay must be a number or have one entry per frame')
        if any(d <= 0 for d in delays):
            raise ValueError('delay must be positive')
        passes = None if loop is True else max(1, int(loop))
        self._anim = {'frames': frames, 'delays': delays, 'index': 0, 'passes': passes,
                      'cb': callback, 'restore': restore, 'wait': delays[0]}
        _arms[0] += 1
        self._frame(frames[0])
        return self

    def unanimate(self, restore=True):
        was = self._anim is not None
        self._anim = None
        if was and restore:
            self.rtext = self.vhtext
        return self

    def _tick(self):
        if self._fade is not None:
            self._tickfade()
        self._tickanim()

    @property
    def fading(self):
        return self._fade is not None

    def fade(self, alpha=0, time=1, delay=0, bgalpha=None, start=None, callback=None, discard=False, ease='linear'):
        if time < 0 or delay < 0:
            raise ValueError('time and delay must not be negative')
        curve = _easing(ease)
        a0 = 1.0 if self._alpha is None else self._alpha
        b0 = 1.0 if self._bgalpha is None else self._bgalpha
        if start is not None:
            a0, b0 = start if isinstance(start, (tuple, list)) else (start, start)
            self._fade = None
            self._applystyle(alpha=a0, bgalpha=b0)
        self._fade = {'a0': a0, 'b0': b0, 'a1': alpha, 'b1': alpha if bgalpha is None else bgalpha,
                      'time': time, 'delay': delay, 'elapsed': 0.0, 'cb': callback,
                      'discard': discard, 'ease': curve}
        _arms[0] += 1
        if time <= 0 and delay <= 0:
            self._finishfade()
        return self

    def unfade(self, finish=False):
        f = self._fade
        self._fade = None
        if f is not None and finish:
            self._fadeto(f, 1.0)
        return self

    def _fadeto(self, f, progress):
        if progress >= 1:
            a, b = f['a1'], f['b1']
        else:
            p = f['ease'](progress)
            a = f['a0'] + (f['a1'] - f['a0']) * p
            b = f['b0'] + (f['b1'] - f['b0']) * p
        a = max(0.0, min(1.0, a))
        b = max(0.0, min(1.0, b))
        self._applystyle(alpha=None if a >= 1 else a, bgalpha=None if b >= 1 else b)

    def _finishfade(self):
        f = self._fade
        self._fade = None
        self._fadeto(f, 1.0)
        cb = f['cb']
        if callable(cb):
            if _argslen(cb):
                cb(self.obj)
            else:
                cb()
        if f['discard'] and getattr(self.obj, 'transform', None) is self:
            self.obj.discard()

    def _tickfade(self):
        f = self._fade
        dt = 1 / self.scene.framerate
        if f['delay'] > 0:
            f['delay'] -= dt
            if f['delay'] > 0:
                return
            dt = -f['delay']
            f['delay'] = 0
        f['elapsed'] += dt
        if f['elapsed'] >= f['time']:
            self._finishfade()
        else:
            self._fadeto(f, f['elapsed'] / f['time'])

    def _tickanim(self):
        a = self._anim
        if a is None:
            return
        a['wait'] -= 1
        while a['wait'] <= 0 and self._anim is a:
            a['index'] += 1
            if a['index'] >= len(a['frames']):
                if a['passes'] is not None:
                    a['passes'] -= 1
                    if a['passes'] <= 0:
                        self._anim = None
                        if a['restore']:
                            self.rtext = self.vhtext
                        cb = a['cb']
                        if callable(cb):
                            if _argslen(cb):
                                cb(self.obj)
                            else:
                                cb()
                        return
                a['index'] = 0
            self._frame(a['frames'][a['index']])
            a['wait'] += a['delays'][a['index']]

    def _lerpbase(self, key):
        if key in ('alpha', 'bgalpha'):
            return 1.0
        if key == 'fg':
            return tuple(self.scene.fgcolor)
        if key == 'bg':
            return tuple(self.scene.bgcolor)
        return None

    def _lerpkeep(self, key, value):
        if key in ('alpha', 'bgalpha') and value is not None:
            value = max(0.0, value)
            return None if value >= 1 else value
        return value

    def opacities(self):
        text = self.vtext
        cached = self._opacity_cache
        if cached is not None and cached[0] is text:
            return cached[1]
        found = {}
        if text and alphamark.search(text):
            recomp = self.scene.recomp
            for ri, row in enumerate(text.splitlines()):
                ci = 0
                active = ''
                for part in recomp.split(row):
                    if not part:
                        continue
                    if recomp.match(part):
                        active = '' if part in ansi.RESETS else active + part
                        continue
                    fa, _, ba = _ALPHAS(active)
                    if fa is not None or ba is not None:
                        own = _BGCODE.search(active) is not None
                        value = (1.0 if ba is None else ba) if own else (1.0 if fa is None else fa)
                        if value < 1.0:
                            for k, char in enumerate(part):
                                if own or char != ' ':
                                    found[(ci + k, ri)] = value
                    ci += len(part)
        self._opacity_cache = (text, found)
        return found

    def _lights_key(self):
        sc = self.scene
        memo = sc.__dict__.get('_lights_memo')
        if memo is None or memo[0] != _LIGHT_REV[0] or memo[1] is not sc.lights or memo[2] != len(sc.lights):
            active = [l for l in sc.lights if l.on]
            memo = sc._lights_memo = (_LIGHT_REV[0], sc.lights, len(sc.lights), active,
                                      all(l._affect is None for l in active),
                                      tuple((id(l), l._version) for l in active))
        if memo[4]:
            return memo[5]
        return tuple((id(l), l._version) for l in memo[3] if l._affects(self.obj))

    def _active_lights(self):
        sc = self.scene
        memo = sc.__dict__.get('_lights_memo')
        if memo is None or memo[0] != _LIGHT_REV[0] or memo[1] is not sc.lights or memo[2] != len(sc.lights):
            self._lights_key()
            memo = sc._lights_memo
        if memo[4]:
            return memo[3]
        return [l for l in memo[3] if l._affects(self.obj)]

    def _lights_near(self, text):
        active = self._active_lights()
        if not active:
            return ()
        cached = self._litsize
        if cached is None or cached[0] is not text:
            lines = text.split('\n')
            cached = self._litsize = (text, 2 * max(len(line) for line in lines), len(lines))
        ox, oy = self._origin()
        right = ox + cached[1]
        bottom = oy - cached[2]
        near = []
        for l in active:
            if l._occ is None:
                l._prepare()
            lx, ly = l._origin
            span = l._radius + l._length / 2
            reach = span / l.t.aspect + 1
            if right < lx - reach or ox > lx + reach or oy < ly - span - 1 or bottom > ly + span + 1:
                continue
            near.append((id(l), l._version))
        return tuple(near)

    def _shown(self):
        self._stylecheck()
        text = self.vtext
        sc = self.scene
        if not text or (not sc.lights and sc.ambient >= 1):
            return text
        from .light import light
        lights = self._lights_near(text)
        key = (text, self._origin(), sc.ambient, sc.bgcolor, sc.fgcolor, lights, tuple(self._p[2:]) if sc.projected() else ())
        if self._litkey != key:
            self._litkey = key
            self._lit = light.shade(sc, self.obj, text)
        return self._lit

    def state(self, camx, camy, xoff, yoff):
        if not self.show:
            return (0, 0, '', 0, 0)
        p = self._p
        return (
            int((p[0] + self.vx - camx + 0.5) // 1),
            -int((p[1] + self.vy - camy + 0.5) // 1),
            self._shown(),
            xoff,
            yoff,
        )

    def front(self):
        self.z = self.scene._lastz + 1

    def back(self):
        self.z = self.scene._firstz - 1


def _extra_axis(i):
    key = _ax.NAMES[i]
    def fget(self):
        try:
            return self._p[i]
        except IndexError:
            raise AttributeError(key) from None
    def fset(self, value):
        p = self._p
        if i >= len(p):
            raise AttributeError('the scene has no %s axis' % key)
        old = p[i]
        p[i] = value
        self.__dict__['_rev'] = self._rev + 1
        self._change(key, old)
    return property(fget, fset)


for _i in range(3, _ax.LIMIT):
    setattr(transform, _ax.NAMES[_i], _extra_axis(_i))

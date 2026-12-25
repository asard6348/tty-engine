from .. import axes as _ax
from .. import sprite as _sprite
from .shared import _SHAPES, _footprint
from .volume import _footprint as _ball
from .inherit import _lerpable
from .transform import transform

class pen(_lerpable):
    _owned = ['penchar', 'penx', 'peny', 'pradius', 'pshape']
    _required = [transform]
    _settings = ('char', 'x', 'y', 'radius', 'shape')
    _aliases = {'char': 'penchar', 'x': 'penx', 'y': 'peny', 'radius': 'pradius', 'shape': 'pshape'}

    def __init__(self, obj, **kwargs):
        self.obj = obj
        self.scene = obj.scene
        self.x = kwargs.get('penx', 0)
        self.y = kwargs.get('peny', 0)
        self._px = self.x
        self._py = self.y
        self.char = kwargs.get('penchar', '█')
        self.radius = kwargs.get('pradius', 1)
        self.shape = kwargs.get('pshape', 'circle')
        self.active = False
        self.current_obj = None
        self._pixels = {}
        self._path = []
        self._hits = {}
        self._ox = 0
        self._oy = 0
        self._pcut = None
        self._cut_walls = {}
        self._solid = None

    @property
    def radius(self):
        return self._radius
    @radius.setter
    def radius(self, value):
        self._radius = max(1, value)

    @property
    def shape(self):
        return self._shape
    @shape.setter
    def shape(self, value):
        if value not in _SHAPES:
            raise ValueError('shape must be one of: ' + ', '.join(_SHAPES))
        self._shape = value

    def footprint(self, r=None, shape=None):
        return _footprint(self._radius if r is None else r, self.obj.transform.aspect, self._shape if shape is None else shape)

    @property
    def char(self):
        return self._char
    @char.setter
    def char(self, value):
        self._char = value
        self._pchar = value

    def down(self, x=None, y=None, char=None, **kwargs):
        if self.active:
            return self.current_obj
        if isinstance(x, (tuple, list)):
            if len(x) > 2:
                return self._deepdown(tuple(x), y if char is None else char, kwargs)
            x, y = x
        self._solid = None
        self.active = True
        self._pixels = {}
        if x is not None: self.x = x
        if y is not None: self.y = y
        self._ox = round(self.x)
        self._oy = round(self.y)
        self._px = self._ox
        self._py = self._oy
        self._pchar = char or self.char
        self._pixels = {}
        self._brush(0, 0)
        self._path = [(0, 0)]
        self._hits = {(0, 0): 1}
        for key, value in (('text', self._pchar), ('x', self._ox), ('y', self._oy)):
            kwargs.setdefault(key, value)
        self.current_obj = self.scene.obj().create(**kwargs)
        if self._radius > 1:
            self._rebuild()
        return self.current_obj

    def _deepdown(self, point, char, kwargs):
        n = self.scene._axes.n
        if len(point) > n:
            raise ValueError('a point takes at most %d values, got %d' % (n, len(point)))
        self.active = True
        self._solid = tuple([round(v) for v in point])
        self._px = self._solid
        self.x, self.y = point[0], point[1]
        self._pchar = char or self.char
        self._pixels = {}
        self._dab(self._solid)
        for key, value in zip(_ax.NAMES, self._solid):
            kwargs.setdefault(key, value)
        kwargs.setdefault('text', self._pchar)
        self.current_obj = self.scene.obj().create(**kwargs)
        self._rebuild()
        return self.current_obj

    def _dab(self, point):
        rel = [p - o for p, o in zip(point, self._solid)]
        for offset in _ball(self._radius, self.obj.transform.aspect, len(self._solid), self._shape):
            self._pixels[tuple([a + b for a, b in zip(rel, offset)])] = self._pchar

    @staticmethod
    def _segment(a, b):
        steps = max([abs(y - x) for x, y in zip(a, b)])
        if not steps:
            return [b]
        return [tuple([x + (2 * (y - x) * i + steps) // (2 * steps) for x, y in zip(a, b)]) for i in range(steps + 1)]

    def _deepbuild(self):
        dims = len(self._solid)
        keys = [(k[0], -k[1]) + k[2:] for k in self._pixels]
        low = [min([k[i] for k in keys]) for i in range(dims)]
        cells = {}
        for key, char in zip(keys, self._pixels.values()):
            cells[tuple([v - m for v, m in zip(key, low)])] = (char, '')
        counts = [max([k[i] for k in cells]) + 1 for i in range(dims)]
        t = self.current_obj.transform
        t.sprite = _sprite._assemble(cells, tuple(range(2, dims)), counts[2:], [1] * (dims - 2), counts[0], counts[1], False)
        t.pos = [self._solid[0] + low[0], self._solid[1] - low[1]] + [self._solid[k] + low[k] for k in range(2, dims)]

    def trail(self):
        if self._solid is not None:
            return [tuple([a + b for a, b in zip(self._solid, key)]) for key in self._pixels]
        return [(self._ox + x, self._oy + y) for (x, y) in self._pixels]

    def commit(self, **kwargs):
        if self.current_obj is None or self.current_obj not in self.scene.objs:
            return None
        return self.current_obj.create(**kwargs)

    def up(self, **kwargs):
        finished = self.commit(**kwargs)
        self.active = False
        self.current_obj = None
        self._pixels = {}
        return finished

    def drop(self):
        if self.current_obj is not None and self.current_obj in self.scene.objs:
            self.current_obj.discard()
        self.active = False
        self.current_obj = None
        self._pixels = {}

    def move(self, x, y=None, rebuild=True):
        if isinstance(x, (tuple, list)):
            if self._solid is None:
                x, y = x[0], x[1]
            else:
                if isinstance(y, bool):
                    rebuild = y
                point = tuple([round(v) for v in x]) + self._px[len(x):]
                self.x, self.y = x[0], x[1]
                if self.active:
                    for spot in self._segment(self._px, point[:len(self._solid)]):
                        self._dab(spot)
                    self._px = point[:len(self._solid)]
                    if rebuild:
                        self._rebuild()
                return
        elif self._solid is not None:
            return self.move((x, y), rebuild)
        self.x = x
        self.y = y
        if self.active:
            self._plot(rebuild)

    def _plot(self, rebuild=True):
        nx = round(self.x)
        ny = round(self.y)
        for (ix, iy) in self._line(self._px, self._py, nx, ny):
            self._stamp(ix - self._ox, iy - self._oy)
        self._px = nx
        self._py = ny
        if rebuild:
            self._rebuild()

    def _stamp(self, x, y):
        path = self._path
        if path and path[-1] == (x, y):
            return
        path.append((x, y))
        self._brush(x, y)
        self._hits[(x, y)] = self._hits.get((x, y), 0) + 1
        if len(path) < 3 or self._radius > 1:
            return
        ax, ay = path[-3]
        bx, by = path[-2]
        if abs(x - ax) == 1 and abs(y - ay) == 1 and (bx, by) in ((ax, y), (x, ay)) and self._hits[(bx, by)] == 1:
            del self._pixels[(bx, by)]
            del self._hits[(bx, by)]
            del path[-2]

    def _brush(self, x, y):
        for dx, dy in self.footprint():
            self._pixels[(x + dx, y + dy)] = self._pchar

    def _line(self, x0, y0, x1, y1):
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        points = []
        while True:
            points.append((x0, y0))
            if x0 == x1 and y0 == y1:
                return points
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def _rebuild(self):
        if not self._pixels or self.current_obj is None or self.current_obj not in self.scene.objs:
            return
        if self._solid is not None:
            self._deepbuild()
            return

        xs = [p[0] for p in self._pixels]
        ys = [p[1] for p in self._pixels]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        rows = []
        for row_y in range(max_y, min_y - 1, -1):
            row = ''
            for col_x in range(min_x, max_x + 1):
                row += self._pixels.get((col_x, row_y), ' ')
            rows.append(row)

        t = self.current_obj.transform
        t.x = self._ox + min_x
        t.y = self._oy + max_y
        t.text = '\n'.join(rows)

    def cut(self, wx, wy=None, r=0, when=True, shape=None):
        shape = self._shape if shape is None else shape
        if isinstance(wx, (tuple, list)):
            if len(wx) > 2:
                return self._deepcut(tuple(wx), r, when, shape)
            wx, wy = wx
        end = (round(wx), round(wy))
        start = self._pcut if self._pcut is not None else end
        self._pcut = end
        cut = False
        for o in list(self.scene.objs):
            if o is self.obj or not hasattr(o, 'transform') or not (when(o) if callable(when) else when):
                continue
            t = o.transform
            if r == 0:
                walls = t.cutline(start, end)
                if walls:
                    entry = self._cut_walls.setdefault(id(o), (o, set()))
                    if entry[1] is not None:
                        entry[1].update(walls)
                    cut = True
            else:
                for ix, iy in self._line(*start, *end):
                    if t.cut(ix, iy, r=r, shape=shape):
                        self._cut_walls.setdefault(id(o), (o, None))
                        cut = True
        return cut

    def _deepcut(self, point, r, when, shape):
        end = tuple([round(v) for v in point])
        start = self._pcut if self._pcut is not None and len(self._pcut) == len(end) else end
        self._pcut = end
        path = self._segment(start, end)
        cut = False
        for o in list(self.scene.objs):
            if o is self.obj or not hasattr(o, 'transform') or not (when(o) if callable(when) else when):
                continue
            if o.transform.volume.cutpoints(path, r=max(1, r), shape=shape):
                self._cut_walls.setdefault(id(o), (o, None))
                cut = True
        return cut

    def cutcommit(self, r=0, callback=None, diagonal=True, keep=False, **kwargs):
        cut_objs = []
        for o, wall_pixels in list(self._cut_walls.values()):
            if o not in self.scene.objs:
                continue
            o.create(**kwargs)
            if r == 0 and wall_pixels:
                o.transform.splitat(wall_pixels, callback=callback, diagonal=diagonal)
            else:
                t = o.transform
                (t.volume if t.sprite is not None else t).split(callback=callback, diagonal=diagonal)
            cut_objs.append(o)
        self._cut_walls = {}
        if not keep:
            self._pcut = None
        return cut_objs

    def cancel(self):
        self._pcut = None
        self._cut_walls = {}

import functools
import itertools
import math

from .. import axes as _ax
from .. import sprite as _sprite
from .shared import _argslen, _check_shadow


@functools.lru_cache(maxsize=64)
def _footprint(radius, aspect, dims, shape):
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


class Volume:
    __slots__ = ('t',)

    def __init__(self, t):
        self.t = t

    def center(self, local=False):
        found = list(self.t.center(local))
        held = self.t._sprite
        mid = held.centre()[2:] if held is not None else ()
        for k, value in enumerate(self.t._p[2:]):
            found.append((0 if local else value) + (mid[k] if k < len(mid) else 0))
        return tuple(found)

    def _base(self):
        p = self.t._p
        return (round(p[0] + self.t.vx), round(p[1] + self.t.vy)) + tuple([round(v) for v in p[2:]])

    def _point(self, point):
        n = len(self.t._p)
        found = tuple(point)
        if not 2 <= len(found) <= n:
            raise ValueError('a point takes between 2 and %d values, got %d' % (n, len(found)))
        if len(found) < n:
            found = found + self._base()[len(found):]
        return found

    def _held(self):
        held = self.t._sprite
        if held is not None:
            return held
        found = self.t.__dict__.get('_volume_flat')
        if found is None or found[0] != self.t._vbase:
            found = self.t.__dict__['_volume_flat'] = (self.t._vbase, _sprite.sprite(self.t._vbase))
        return found[1]

    def _map(self, shift=True):
        held = self._held()
        p = self.t._p
        n = len(p)
        out = {}
        if not held.cells:
            return out
        if self.t._turns:
            centre = held.centre()
            pc, pr = centre[0], -centre[1]
            mids = [0.0, 0.0] + [centre[k] if k < len(centre) else 0.0 for k in range(2, n)]
            spins = self.t.spun()
            a = self.t.scene.aspect or 0.5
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
        m = self.t._rotmap
        rotated = (self.t._rotation % 360 or self.t._flip is not None) and m is not None
        if shift or rotated:
            rx, ry = self.t._origin()
        else:
            rx, ry = round(p[0]), round(p[1])
        moved = self.t._rotsrc if rotated else None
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

    def _hitbox(self):
        p = self.t._p
        held = self.t._sprite
        n = len(p)
        extra = tuple([round(v) for v in p[2:]])
        if held is None:
            return {c + extra for c in self.t.cells('hitbox')}
        found = set()
        if self.t._htext != self.t._rtext:
            shape = self.t.cells('hitbox')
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

    def cells(self, mode=None):
        mode = self.t._shadow if mode is None else _check_shadow(mode)
        if mode == 'hitbox':
            return self._hitbox()
        if self.t._sprite is None and not self.t._turns:
            extra = tuple([round(v) for v in self.t._p[2:]])
            return {c + extra for c in self.t.cells(mode)}
        return set(self._map(mode == 'visual'))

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
            if other is self.t.obj or ot is None:
                continue
            inter = mine & ot.volume.cells(mode)
            if inter:
                found[other] = inter
        return found

    def tolocal(self, points):
        base = self._base()
        found = set()
        for point in points:
            q = self._point(point)
            found.add((q[0] - base[0], base[1] - q[1]) + tuple([a - b for a, b in zip(q[2:], base[2:])]))
        return found

    def toworld(self, points):
        base = self._base()
        found = set()
        for point in points:
            q = self._point(point)
            found.add((q[0] + base[0], base[1] - q[1]) + tuple([a + b for a, b in zip(q[2:], base[2:])]))
        return found

    def worldcells(self):
        return set(self._map())

    def world_to_rtext(self, point):
        return list(self._map().get(self._point(point), ()))

    def rtext_to_world(self, coord):
        coord = tuple(coord)
        found = [key for key, coords in self._map().items() if coord in coords]
        return min(found) if found else None

    def extent(self, local=False):
        held = self._held()
        p = self.t._p
        n = len(p)
        base = [0] * n if local else [p[0] + self.t.vx, p[1] + self.t.vy] + list(p[2:])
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

    def place(self, point, align=()):
        centre, half = self.extent()
        pos = list(self.t.pos)
        for k, value in enumerate(point):
            pos[k] += value - centre[k] - (align[k] if k < len(align) else 0) * half[k]
        self.t.pos = pos

    def size(self):
        held = self._held()
        n = len(self.t._p)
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

    def pivot(self, local=False):
        return tuple(self.t.pivot(local)) + tuple(self.center(local)[2:])

    @staticmethod
    def _unit(vec):
        total = 0.0
        for v in vec:
            total += v * v
        total = math.sqrt(total)
        if not total:
            return tuple([0.0] * len(vec))
        return tuple([v / total for v in vec])

    @staticmethod
    def _planes(turns):
        found = []
        for key, angle in sorted(turns.items()):
            if isinstance(key, str):
                first, second = key.split(',')
                key = (_ax.NAMES.index(first), _ax.NAMES.index(second))
            rad = math.radians(angle)
            found.append((key[0], key[1], math.cos(rad), math.sin(rad)))
        return found

    def heading(self, offset=0, angle=None, turns=None):
        n = len(self.t._p)
        rad = math.radians((self.t._rotation if angle is None else angle) + offset)
        vec = [math.sin(rad), math.cos(rad)] + [0.0] * (n - 2)
        _sprite._spin(vec, self._planes(self.t._turns if turns is None else turns))
        return self._unit(vec)

    def forward(self, move=1, offset=0, angle=None, turns=None):
        aspect = self.t.aspect
        vec = self.heading(offset, angle, turns)
        return (vec[0] * move,) + tuple([v * aspect * move for v in vec[1:]])

    def point(self, *target, origin=None):
        n = len(self.t._p)
        if len(target) == 1 and isinstance(target[0], (tuple, list)):
            target = tuple(target[0])
        if not 2 <= len(target) <= n:
            raise ValueError('a target takes between 2 and %d values, got %d' % (n, len(target)))
        start = self.pivot() if origin is None else tuple(origin)
        aspect = self.t.aspect
        delta = [t - o for t, o in zip(target, start)]
        delta += [0.0] * (n - len(delta))
        delta[0] *= aspect
        return self._unit(delta)

    def aim(self, obj):
        return self.point(*obj.transform.volume.pivot())

    @staticmethod
    def _dot(a, b):
        total = 0.0
        for x, y in zip(a, b):
            total += x * y
        return total

    def approaching(self, normal, heading=None):
        heading = self.heading() if heading is None else heading
        return self._dot(heading, normal) < 0

    def bounce(self, normal, heading=None, incoming_only=False):
        heading = self.heading() if heading is None else tuple(heading)
        if incoming_only and not self.approaching(normal, heading):
            return heading
        unit = self._unit(normal)
        scale = 2 * self._dot(heading, unit)
        return tuple([h - scale * u for h, u in zip(heading, unit)])

    def normal(self, other, local=None):
        me = self.t.obj if local is None else getattr(local, 'obj', local)
        other = getattr(other, 'obj', other)
        mine = me.transform.volume.cells()
        theirs = other.transform.volume.cells()
        if not mine or not theirs:
            return None
        n = len(self.t._p)
        scale = [self.t.aspect] + [1.0] * (n - 1)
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
        smooth = self._unit(total)
        if self._dot(smooth, axis) <= 0:
            return axis
        return smooth

    def cutpoints(self, points, r=1, shape='sphere'):
        offsets = _footprint(r, self.t.aspect, len(self.t._p), shape)
        mapping = self._map()
        hit = set()
        for point in points:
            q = self._point(point)
            for off in offsets:
                hit.update(mapping.get(tuple([a + b for a, b in zip(q, off)]), ()))
        if not hit:
            return False
        if self.t._sprite is None:
            return self.t._clear({coord[:2] for coord in hit})
        return self._clear(hit)

    def cut(self, point, r=1, shape='sphere'):
        return self.cutpoints([point], r, shape)

    def _rebuild(self, held, cells):
        low = [min([c[i] for c in cells]) for i in range(held.rank)]
        moved = {tuple([c[i] - low[i] for i in range(held.rank)]): v for c, v in cells.items()}
        counts = [max([c[i] for c in moved]) + 1 for i in range(held.rank)]
        built = _sprite._assemble(moved, held.axes, counts[2:], held.steps, counts[0], counts[1], held.spaces)
        return built, low

    def _clear(self, hit):
        held = self.t._sprite
        keep = {c: v for c, v in held.cells.items() if c not in hit}
        if len(keep) == len(held.cells):
            return False
        n = len(self.t._p)
        before = {c: w for w, cs in self._map().items() for c in cs}
        ref = next((c for c, v in keep.items() if v[0] != ' ' and c in before), None)
        phys = getattr(self.t.obj, 'physics', None)
        old_mass = phys.mass if phys is not None else None
        if not keep:
            self.t.sprite = _sprite.sprite('', None, 1, held.spaces)
            return True
        built, low = self._rebuild(held, keep)
        self.t.sprite = built
        if ref is not None:
            after = {c: w for w, cs in self._map().items() for c in cs}
            key = tuple([ref[i] - low[i] for i in range(held.rank)])
            if key in after:
                diff = [b_ - a for a, b_ in zip(after[key], before[ref])]
                self.t.pos = [v + d for v, d in zip(self.t._p, diff)]
        if old_mass and phys.mass != old_mass:
            k = phys.mass / old_mass
            phys.xvel *= k
            phys.yvel *= k
            phys.avel *= k
            for axis in range(2, n):
                name = _ax.NAMES[axis] + 'vel'
                setattr(phys, name, getattr(phys, name) * k)
        return True

    def _fragments(self, coords, diagonal=True, walls=()):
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

    def _spawn(self, components, callback=None):
        held = self.t._sprite
        n = len(self.t._p)
        p = self.t._p
        parent = getattr(self.t.obj, 'physics', None)
        mapping = self._map()
        world = {c: w for w, cs in mapping.items() for c in cs}
        motion = None
        if parent is not None:
            A = self.t.aspect
            pcx, pcy, _ = parent.body()
            motion = (parent.xvel / parent.mass * A, parent.yvel / parent.mass, parent._omega(),
                      parent.avel / parent.mass, pcx, pcy,
                      [getattr(parent, _ax.NAMES[k] + 'vel') / parent.mass for k in range(2, n)])
        fading = dict(self.t._fade) if self.t._fade is not None else None
        steps = dict(zip(held.axes, held.steps))
        spawns = []
        anchors = []
        for group in components:
            cells = {c: held.cells[c] for c in group}
            built, low = self._rebuild(held, cells)
            kw = self.t.obj.kwargs()
            for key in ('mass', 'text', 'rtext', 'htext', 'vtext', 'vrtext', 'vhtext', 'vx', 'vy', 'xvel', 'yvel', 'avel', 'joints', 'humanoid'):
                kw.pop(key, None)
            for key in [k for k in kw if k.endswith('vel') and k[:-3] in _ax.FREE]:
                del kw[key]
            if parent is not None:
                kw.update(dynamic=parent.dynamic, bounciness=parent.bounciness, friction=parent.friction)
            if self.t._aspect is not None:
                kw['aspect'] = self.t._aspect
            for key in ('fg', 'bg', 'alpha', 'bgalpha'):
                value = getattr(self.t, key)
                if value is not None:
                    kw[key] = value
            start = [p[0] + low[0], p[1] - low[1]] + list(p[2:])
            for i, axis in enumerate(held.axes):
                start[axis] += low[2 + i] * steps[axis]
            for k in range(n):
                kw[_ax.NAMES[k]] = start[k]
            kw.update(sprite=built, rotation=self.t._rotation, flip=self.t._flip)
            spawns.append(kw)
            anchors.append({world[c] for c in group if c in world})
        obj_ref = self.t.obj

        def do_split(spawns=spawns, anchors=anchors, obj_ref=obj_ref, cb=callback, motion=motion, fading=fading):
            parts = []
            for kw, target in zip(spawns, anchors):
                part = obj_ref.scene.obj().create(**kw)
                ft = part.transform
                if fading is not None:
                    ft._fade = dict(fading)
                placed = set(ft.volume._map())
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
            for calb, cl in list(self.t._onsplit.items()):
                if cl > 1: calb(parts, obj_ref)
                elif cl > 0: calb(parts)
                else: calb()
            obj_ref.discard()
        do_split()
        return do_split

    def split(self, callback=None, diagonal=True):
        if getattr(self.t.obj, 'transform', None) is not self.t:
            return
        if self.t._sprite is None:
            return self.t.split(callback, diagonal)
        coords = {c for c, cell in self.t._sprite.cells.items() if cell[0] != ' '}
        if not coords:
            self.t._notify_whole(callback)
            self.t.obj.discard()
            return
        components = self._fragments(coords, diagonal)
        if len(components) < 2:
            self.t._notify_whole(callback)
            return
        self.t._split_cb = self._spawn(components, callback)
        return self.t._split_cb

    def splitat(self, wall_cells, callback=None, diagonal=True):
        if getattr(self.t.obj, 'transform', None) is not self.t:
            return
        if self.t._sprite is None:
            return self.t.splitat({tuple(c)[:2] for c in wall_cells}, callback, diagonal)
        coords = {c for c, cell in self.t._sprite.cells.items() if cell[0] != ' '}
        valid = {tuple(c) for c in wall_cells} & coords
        if not valid:
            self.t._notify_whole(callback)
            return
        components = self._fragments(coords - valid, diagonal, valid)
        if len(components) < 2:
            self.t._notify_whole(callback)
            return
        rank = self.t._sprite.rank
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
            components.extend(self._fragments(remaining, diagonal))
        self.t._split_cb = self._spawn(components, callback)
        return self.t._split_cb

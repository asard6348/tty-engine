import weakref
import inspect
from sys import modules as _modules
from . import purity as _purity
from .debug import Debugger
from . import ansi
from . import axes as _ax
from . import sprite as _sprite
from . import spatial as _spatial
from . import hierarchy as _hierarchy
from . import lighting as _lighting
from . import navigation as _navigation
from . import rigid as _rigid
from . import region as _regions
from . import components as _components
from .ascii_styler import Styler
from .compositor import Compositor
from .broadphase import Broadphase
from .observe import arity as _argslen
from .groups import Canvas, Fog, Physics, View
from .components.physics import _nat_begin, _nat_end, _nat_run
from .components.transform import _arms
_comps = []
_attrs = {}
_temps = []
_allcomps = {}
_defls = []
for _, _cls in inspect.getmembers(_components, inspect.isclass):
    if not _cls.__module__.startswith(_components.__name__ + '.'):
        continue
    defls = hasattr(_cls, '_owned')
    reqrs = hasattr(_cls, '_required')
    defl = hasattr(_cls, '_default')
    _allcomps[_cls] = _argslen(_cls)
    if defls or reqrs or defl:
        _comps.append(_cls)
        if defls:
            for _attr in _cls._owned:
                _attrs[_attr] = _cls
        if defl:
            if _cls._default: _defls.append(_cls)
    else:
        _temps.append(_cls)


def _findcomp(name):
    for comp, params in _allcomps.items():
        if comp.__name__ == name:
            return comp, params
    raise KeyError(f'Unknown component: {name!r}')

def _scopes():
    found = {}
    for cls in _comps:
        names = getattr(cls, '_settings', None)
        owned = getattr(cls, '_owned', None)
        if not names or not owned:
            continue
        aliases = getattr(cls, '_aliases', {})
        mapping = {name: aliases.get(name, name) for name in names}
        if all(flat in owned for flat in mapping.values()):
            found[cls.__name__] = (cls, mapping)
    return found
_scoped = _scopes()
_fields = {cls: {flat: name for name, flat in getattr(cls, '_aliases', {}).items()} for cls in _comps}


def _field(cls, key):
    return _fields.get(cls, {}).get(key, key)
_TURNS = frozenset(('xrotation', 'yrotation', 'zrotation', 'turns'))

def _expand(kwargs):
    if not any(name in kwargs for name in _scoped):
        return kwargs, ()
    flat = {}
    scoped = {}
    forced = []
    for key, value in kwargs.items():
        scope = _scoped.get(key)
        if scope is None or not (isinstance(value, dict) or (value is True and key not in scope[0]._owned)):
            flat[key] = value
            continue
        cls, mapping = scope
        forced.append(cls)
        if isinstance(value, dict):
            for name, val in value.items():
                if name not in mapping:
                    raise TypeError(f'unknown {key} setting: {name}')
                scoped[mapping[name]] = val
    flat.update(scoped)
    return flat, forced

def _comname(c):
    if isinstance(c, str):
        return c
    return c.__name__ if isinstance(c, type) else type(c).__name__

_names = frozenset(_cls.__name__ for _cls in _allcomps)


def _note(com, key, value):
    changed = getattr(com, '_changed', None)
    if not changed:
        changed = com._changed = {key: value}
    else:
        changed[key] = value
    return changed

_versions = [0]


class _ObjList(list):
    rev = 0


def _tracked(name):
    base = getattr(list, name)
    def method(self, *args, **kwargs):
        self.rev += 1
        return base(self, *args, **kwargs)
    method.__name__ = name
    return method


for _name in ('append', 'extend', 'insert', 'remove', 'pop', 'clear', 'sort', 'reverse',
              '__setitem__', '__delitem__', '__iadd__', '__imul__'):
    setattr(_ObjList, _name, _tracked(_name))


class _ghostlist(list):
    __slots__ = ('_ref',)

    def __init__(self, owner, items=()):
        list.__init__(self, items)
        self._ref = weakref.ref(owner)

    def _note(self):
        owner = self._ref()
        if owner is not None:
            p = getattr(owner, 'physics', None)
            if p is not None:
                p._nat_note()

    def __reduce_ex__(self, protocol):
        return (list, (list(self),))


def _tracked(name):
    base = getattr(list, name)
    def method(self, *args):
        result = base(self, *args)
        self._note()
        return result
    method.__name__ = name
    return method


for _name in ('append', 'extend', 'insert', 'remove', 'pop', 'clear', 'sort', 'reverse',
              '__setitem__', '__delitem__', '__iadd__', '__imul__'):
    setattr(_ghostlist, _name, _tracked(_name))


class obj:
    __iter__ = None

    def __setattr__(self, name, value):
        if name == '_ghosts' and value.__class__ is not _ghostlist:
            value = _ghostlist(self, value)
            object.__setattr__(self, name, value)
            p = getattr(self, 'physics', None)
            if p is not None:
                p._nat_note()
            return
        object.__setattr__(self, name, value)
        if name in _names:
            _versions[0] += 1

    def __delattr__(self, name):
        object.__delattr__(self, name)
        if name in _names:
            _versions[0] += 1

    def __init__(self, scene):
        self.scene = scene
        self._ondiscardcb = []
        self._ghosts = []
        self._remote = False

    def _owner(self, key):
        if not isinstance(key, str):
            raise TypeError('object settings are looked up by name, not by %s' % type(key).__name__)
        comp = _attrs.get(key)
        if comp is None:
            comp = self._extra(key)
            if comp is None:
                raise KeyError(key)
        found = getattr(self, comp.__name__, None)
        if found is None:
            raise KeyError('%s belongs to the %s component, which this object does not have' % (key, comp.__name__))
        return found

    def __getitem__(self, key):
        owner = self._owner(key)
        return getattr(owner, _field(type(owner), key))

    def __setitem__(self, key, value):
        owner = self._owner(key)
        setattr(owner, _field(type(owner), key), value)

    def __contains__(self, key):
        try:
            self._owner(key)
        except KeyError:
            return False
        return True

    def _extra(self, key, value=None):
        if key in _TURNS:
            if value is None:
                return _attrs['x']
            ok = isinstance(value, dict) if key == 'turns' else isinstance(value, (int, float)) and not isinstance(value, bool)
            return _attrs['x'] if ok else None
        if key == 'sprite':
            return _attrs['x'] if isinstance(value, _sprite.sprite) else None
        if key in ('projected', 'billboard', 'fixed'):
            return _attrs['x'] if isinstance(value, bool) else None
        index = self.scene._axes.index
        if key in index:
            return None if key in _attrs else _attrs['x']
        if key.endswith('vel') and key[:-3] in index:
            return None if key in _attrs else _attrs['xvel']
        return None

    def add(self, com, **kwargs):
        kwargs, _ = _expand(kwargs)
        if isinstance(com, str):
            comp, params = _findcomp(com)
        else:
            comp = com
            params = _argslen(com)
        if params > 1:
            compins = comp(self, **kwargs)
        elif params > 0:
            compins = comp(self)
        else:
            compins = comp()
        ow = getattr(compins, '_owned', None)
        ch = getattr(compins, '_changed', None)

        for k, v in kwargs.items():
            if ow and k in ow:
                val = getattr(compins, _field(comp, k), None)
                if val == v:
                    if not ch:
                        compins._changed = {k: v}
                        ch = compins._changed
                    else:
                        ch.update({k: v})
            elif k not in _attrs:
                own = self._extra(k, v)
                if own is None:
                    setattr(self, k, v)
                elif own is comp:
                    ch = _note(compins, k, v)

        compinsattr = comp.__name__
        setattr(self, compinsattr, compins)
        return compins

    def set(self, comn, **kwargs):
        kwargs, _ = _expand(kwargs)
        com = comn if isinstance(comn, (tuple, list)) else [comn]
        for c in com:
            if isinstance(c, str):
                c, _ = _findcomp(c)
            if isinstance(c, type):
                if not hasattr(self, c.__name__):
                    for rcom in getattr(c, '_required', ()):
                        if not hasattr(self, rcom.__name__):
                            self.add(rcom, **kwargs)
                    self.add(c, **kwargs)
                c = getattr(self, c.__name__)
            ow = getattr(c, '_owned', None)
            ch = getattr(c, '_changed', None)
            for k, v in kwargs.items():
                if (ow and k in ow) or (not ow and hasattr(c, k)):
                    setattr(c, _field(type(c), k), v)
                    if ow and k in ow:
                        if not ch:
                            c._changed = {k: v}
                            ch = c._changed
                        else:
                            ch.update({k: v})
                elif k not in _attrs:
                    own = self._extra(k, v)
                    if own is None:
                        setattr(self, k, v)
                    elif own is type(c):
                        setattr(c, k, v)
                        ch = _note(c, k, v)

    def kwargs(self, coms=None):
        if coms is None:
            names = None
        else:
            if isinstance(coms, str) or isinstance(coms, type):
                coms = [coms]
            names = {_comname(c) for c in coms}
        result = {}
        for at, cl in _attrs.items():
            if names is not None and cl.__name__ not in names:
                continue
            com = getattr(self, cl.__name__, None)
            changed = getattr(com, '_changed', None)
            if at in result or not com or not changed: continue
            result.update({k: getattr(com, _field(cl, k)) for k in changed})
        return result

    def clone(self, coms=None, **overrides):
        kwargs = self.kwargs(coms)
        kwargs.update(overrides)
        return self.scene.obj().create(**kwargs)

    def _ensure(self, comp, kwargs, processed):
        if comp in processed:
            return
        if not hasattr(self, comp.__name__):
            for rcom in getattr(comp, '_required', ()):
                if rcom not in processed:
                    if not hasattr(self, rcom.__name__):
                        self.add(rcom, **kwargs)
                    else:
                        self.set(rcom, **kwargs)
                    processed.add(rcom)
            self.add(comp, **kwargs)
        else:
            self.set(comp, **kwargs)
        processed.add(comp)

    def create(self, text=None, x=None, y=None, **kwargs):
        kwargs.update({k: v for k, v in {'text': text, 'x': x, 'y': y}.items() if v is not None})
        kwargs, forced = _expand(kwargs)
        processed = set()

        for com in _defls:
            self._ensure(com, kwargs, processed)

        for k in list(kwargs.keys()):
            comp = _attrs.get(k)
            if comp:
                self._ensure(comp, kwargs, processed)
            else:
                own = self._extra(k, kwargs[k])
                if own is None:
                    setattr(self, k, kwargs[k])
                else:
                    self._ensure(own, kwargs, processed)

        for comp in forced:
            self._ensure(comp, kwargs, processed)

        if self not in self.scene.objs:
            self.scene.objs.append(self)
        return self

    def ondiscard(self, callback):
        self._ondiscardcb.append(callback)
        return callback

    def offdiscard(self, callback):
        self._ondiscardcb = [cb for cb in self._ondiscardcb if cb is not callback]

    def discard(self, clean=True):
        for dscb in list(self._ondiscardcb):
            dscb()
        self._ondiscardcb = []
        owned = []
        for co in _allcomps:
            own = getattr(self, co.__name__, None)
            if own is None: continue
            owned.append((co.__name__, own))
        for _, com in owned:
            if hasattr(com, '_ondiscard'):
                com._ondiscard()
        if self in self.scene.objs:
            self.scene.objs.remove(self)
        for name, _ in owned:
            delattr(self, name)
        self.scene._last = None


def _label(o):
    tf = getattr(o, 'transform', None)
    if tf is None:
        return type(o).__name__
    return '%s at (%.1f, %.1f)' % (type(o).__name__, tf.x, tf.y)


class Scene:
    @property
    def objs(self):
        return self._objs

    @objs.setter
    def objs(self, value):
        self._objs = value if isinstance(value, _ObjList) else _ObjList(value)
        self._roster_cache = None
        self._movers = None
        self._ticking = None

    def _roster(self):
        key = (self._objs.rev, _versions[0])
        found = self._roster_cache
        if found is None or found[0] != key:
            snap = tuple(self._objs)
            phys = []
            trans = []
            joints = []
            tfs = []
            for i, o in enumerate(snap):
                if getattr(o, 'physics', None) is not None:
                    phys.append(i)
                tf = getattr(o, 'transform', None)
                if tf is not None:
                    trans.append(i)
                    tfs.append(tf)
                if getattr(o, 'joint', None) is not None or getattr(o, 'light', None) is not None:
                    joints.append(i)
            found = self._roster_cache = (key, snap, phys, trans, joints, tfs)
        return found

    def __init__(self):
        self.objs = []
        self._debugger = None
        self.pending = []
        self._maxframerate = 60
        self.framerate = 60
        self._axes = _ax.DEFAULT
        self._spun = weakref.WeakSet()
        self._pinned = weakref.WeakSet()
        self._canvas = Canvas(self, 120, 30)
        self._view = View(self, 120, 30)
        self._last = None
        self._physics = Physics(self)
        self._space = None
        self._hierarchy = None
        self._lighting = None
        self._fog = Fog(self)
        self._broad = Broadphase(self)
        self.aspect = 0.5
        self.lights = []
        self.ambient = 1.0
        self._bgcolor = (0, 0, 0)
        self._fade = None
        self._ticks = 0
        self._compositor = None
        self.fgcolor = (204, 204, 204)
        self.styler = Styler(self)
        self.recomp = ansi.SEQUENCE
        self._lastz = 0
        self._firstz = 0
        self._camera = Camera(self)

    @property
    def framerate(self):
        return self._framerate
    @framerate.setter
    def framerate(self, value):
        if not value > 0:
            raise ValueError('framerate must be positive')
        self._framerate = min(self._maxframerate, value)

    @property
    def maxframerate(self):
        return self._maxframerate
    @maxframerate.setter
    def maxframerate(self, value):
        if not value > 0:
            raise ValueError('maxframerate must be positive')
        self._maxframerate = value
        self._framerate = min(value, self._framerate)

    @property
    def bgcolor(self):
        return self._bgcolor
    @bgcolor.setter
    def bgcolor(self, value):
        self._bgcolor = self._color(value)
        self._last = None

    @property
    def fading(self):
        return self._fade is not None

    def _color(self, value):
        if isinstance(value, (int, float)):
            value = int(value)
            return (value, value, value)
        color = Styler.rgb(tuple(value) if isinstance(value, list) else value)
        if color is None:
            raise ValueError('unknown color: %r' % (value,))
        return color

    def fade(self, color, time=1, delay=0, start=None, callback=None, ease='linear'):
        if time < 0 or delay < 0:
            raise ValueError('time and delay must not be negative')
        curve = _components._easing(ease)
        target = self._color(color)
        origin = self._color(self._bgcolor if start is None else start)
        if start is not None:
            self._fade = None
            self.bgcolor = origin
        self._fade = {'from': origin, 'to': target, 'time': time, 'delay': delay,
                      'elapsed': 0.0, 'cb': callback, 'ease': curve}
        if time <= 0 and delay <= 0:
            self._finishfade()
        return self

    def unfade(self, finish=False):
        f = self._fade
        self._fade = None
        if f is not None and finish:
            self.bgcolor = f['to']
        return self

    def _finishfade(self):
        f = self._fade
        self._fade = None
        self.bgcolor = f['to']
        cb = f['cb']
        if callable(cb):
            if _argslen(cb):
                cb(self)
            else:
                cb()

    def tick(self, physics=True):
        if len(_modules) != _purity._seen[0]:
            _purity.check()
        dbg = self._debugger
        objs = self._objs
        if physics:
            key, snap, phys = self._roster()[:3]
            found = self._movers
            if found is None or found[0] != key:
                order = [i for i in phys if snap[i].physics.dynamic]
                found = self._movers = (key, order, [snap[i] for i in order])
            _nat_begin(self)
            try:
                order = found[1]
                listed = found[2]
                total = len(listed)
                pos = 0
                while pos < total:
                    gated = dbg is not None and dbg.gating
                    if gated:
                        dbg.gate('physics %d/%d %s' % (pos + 1, total, _label(listed[pos])))
                    ran = None if gated else _nat_run(self, listed, pos)
                    o = None
                    if ran is not None:
                        pos, status, payload = ran
                        if pos >= total:
                            break
                        o = listed[pos]
                        if status == 2:
                            o.physics._nat_resume(payload)
                        else:
                            o.physics.physics()
                    else:
                        o = listed[pos]
                        phy = getattr(o, 'physics', None)
                        if phy is not None and phy.dynamic and not o._remote:
                            phy.physics()
                    if (objs.rev, _versions[0]) != key:
                        for o in snap[order[pos] + 1:]:
                            phy = getattr(o, 'physics', None)
                            if phy is not None and phy.dynamic and not o._remote:
                                phy.physics()
                        break
                    pos += 1
            finally:
                _nat_end(self)
        self._ticks += 1
        self._tickfade()
        key, snap, _, trans, _, tfs = self._roster()
        arms = _arms[0]
        found = self._ticking
        if found is None or found[0] != key or found[1] != arms:
            found = self._ticking = (key, arms, [n for n, tf in enumerate(tfs) if tf._fade is not None or tf._anim is not None])
        for n in found[2]:
            i = trans[n]
            tf = tfs[n]
            if tf._fade is None and tf._anim is None:
                continue
            tf = getattr(snap[i], 'transform', None)
            if tf is not None:
                tf._tick()
                if (objs.rev, _versions[0]) != key or _arms[0] != arms:
                    for o in snap[i + 1:]:
                        tf = getattr(o, 'transform', None)
                        if tf is not None:
                            tf._tick()
                    break
        key, snap, _, _, joints, _ = self._roster()
        for i in joints:
            o = snap[i]
            if dbg is not None and dbg.gating:
                dbg.gate('joints/lights %s' % _label(o))
            jnt = getattr(o, 'joint', None)
            if physics and jnt is not None and not o._remote:
                jnt.step()
            lgt = getattr(o, 'light', None)
            if lgt is not None:
                lgt.step()
            if (objs.rev, _versions[0]) != key:
                for o in snap[i + 1:]:
                    jnt = getattr(o, 'joint', None)
                    if physics and jnt is not None and not o._remote:
                        jnt.step()
                    lgt = getattr(o, 'light', None)
                    if lgt is not None:
                        lgt.step()
                break
        if self._space is not None:
            self._space.step(1, physics)
        if self._hierarchy is not None:
            self._hierarchy.step()
        if dbg is not None:
            dbg.endframe()

    @property
    def debugger(self):
        if self._debugger is None:
            self._debugger = Debugger(self)
        return self._debugger

    @property
    def compositor(self):
        if self._compositor is None:
            self._compositor = Compositor()
        return self._compositor

    def render(self, region=None, outer=None, autobg=True, full=False):
        comp = self.compositor
        if full:
            comp.invalidate()
        x, y, w, h = region if region is not None else (0, 0, self.canvas.width, self.canvas.height)
        return comp.compose([self], [self], (x, y, w, h), (x + w, y + h), outer, autobg)

    def _tickfade(self):
        f = self._fade
        if f is None:
            return
        dt = 1 / self.framerate
        if f['delay'] > 0:
            f['delay'] -= dt
            if f['delay'] > 0:
                return
            dt = -f['delay']
            f['delay'] = 0
        f['elapsed'] += dt
        if f['elapsed'] >= f['time']:
            self._finishfade()
            return
        p = f['ease'](f['elapsed'] / f['time'])
        self.bgcolor = tuple(max(0, min(255, int(a + (b - a) * p))) for a, b in zip(f['from'], f['to']))

    @property
    def camera(self):
        return self._camera

    @property
    def fog(self):
        return self._fog

    @property
    def physics(self):
        return self._physics

    @property
    def canvas(self):
        return self._canvas
    @canvas.setter
    def canvas(self, value):
        self._canvas.width, self._canvas.height = value

    @property
    def view(self):
        return self._view
    @view.setter
    def view(self, value):
        view = self._view
        view.x, view.y, view.width, view.height = _regions.resolve(value, *self._canvas)

    @property
    def axes(self):
        return self._axes
    @axes.setter
    def axes(self, value):
        new = _ax.get(value)
        if new is self._axes:
            return
        self._axes = new
        n = new.n
        self.physics._solidaxes = tuple([i for i in self.physics._solidaxes if i < n])
        for o in [self.camera] + list(self.objs):
            for name in ('transform', 'physics'):
                com = getattr(o, name, None)
                if com is not None:
                    com._fit(n)

    @property
    def space(self):
        if self._space is None:
            self._space = _rigid.Space(self)
        return self._space

    @property
    def lighting(self):
        if self._lighting is None:
            self._lighting = _lighting.Lighting(self)
        return self._lighting

    def attach(self, child, parent, rotate=True):
        if self._hierarchy is None:
            self._hierarchy = _hierarchy.Hierarchy(self)
        return self._hierarchy.attach(child, parent, rotate)

    def detach(self, child):
        return None if self._hierarchy is None else self._hierarchy.detach(child)

    def pathfind(self, start, goal, ignore=(), ground=False, diagonal=True, size=(1, 1, 1), margin=4, limit=50000, partial=False, flat=False):
        solid = _navigation.blocked(self.objs, ignore)
        return _navigation.path(solid, start, goal, self.aspect or 0.5, ground, diagonal, size, margin, limit, partial, flat)

    def projected(self):
        camera = self.camera
        if self._lighting is not None and self._lighting.lights:
            return True
        if camera.lens._perspective or camera.lens._far or camera.lens._zoom != 1.0 or camera.transform._turns or self.fog._distance:
            return True
        spun = self._spun
        return bool(spun) and any([t._turns for t in spun])

    def raycast(self, origin, direction=None, to=None, distance=None, ignore=(), where=None, every=False):
        return _spatial.raycast(self.camera.projector(), self.objs, origin, direction, to, distance, ignore, where, every)

    def pick(self, column, row, ignore=(), where=None, every=False):
        cam = self.camera.projector()
        origin, direction = _spatial.screenray(cam, column, row)
        return _spatial.raycast(cam, self.objs, origin, direction, None, None, ignore, where, every)

    def overlap(self, center, radius, ignore=(), where=None):
        return _spatial.overlap(self.camera.projector(), self.objs, center, radius, ignore, where)

    def slide(self, point, delta, radius=0.5, ignore=(), where=None):
        return _spatial.slide(self.camera.projector(), self.objs, point, delta, radius, ignore, where)

    def iround(self, x):
        return int((x + 0.5) // 1)

    def obj(self):
        return obj(self)

    def flush(self):
        for func in self.pending:
            func()
        self.pending = []

    def _size(self):
        canvas, view = self.canvas, self.view
        return (canvas._width, canvas._height, view._x, view._y, view._width, view._height)

    def _resized(self):
        size = self._size()
        changed = size != self._last
        self._last = size
        return changed


from .camera import Camera

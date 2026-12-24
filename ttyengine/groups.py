from . import axes as _ax
from . import region as _regions
from .components.inherit import _change_callback, _keyed, _lerpable


def _iround(value):
    return int((value + 0.5) // 1)


def _distance(name, value):
    value = float(value or 0.0)
    if not value >= 0 or value == float('inf'):
        raise ValueError('%s is a distance and cannot be negative or infinite' % name)
    return value


def _setting(name, convert):
    private = '_' + name

    def get(self):
        return getattr(self, private)

    def set(self, value):
        value = convert(value)
        old = getattr(self, private)
        setattr(self, private, value)
        if value != old:
            self._change(name, old)

    return property(get, set)


class Group(_change_callback, _lerpable):
    def __init__(self, owner):
        self.obj = owner
        self.scene = getattr(owner, 'scene', owner)


class View(Group):
    def __init__(self, scene, width, height):
        super().__init__(scene)
        self._x = 0
        self._y = 0
        self._width = width
        self._height = height

    x = _setting('x', _iround)
    y = _setting('y', _iround)
    width = _setting('width', _iround)
    height = _setting('height', _iround)

    @property
    def region(self):
        return _regions.Region(self._x, self._y, self._width, self._height)

    def __iter__(self):
        return iter(self.region)

    def __getitem__(self, index):
        return self.region[index]


class Canvas(Group):
    def __init__(self, scene, width, height):
        super().__init__(scene)
        self._width = width
        self._height = height

    width = _setting('width', lambda value: max(0, _iround(value)))
    height = _setting('height', lambda value: max(0, _iround(value)))

    def __iter__(self):
        return iter((self._width, self._height))

    def __getitem__(self, index):
        return (self._width, self._height)[index]


def _fogcolor(value):
    value = None if value is None else tuple(value)
    if value is not None and (len(value) != 3 or not all(isinstance(v, (int, float)) and 0 <= v <= 255 for v in value)):
        raise ValueError('fog color is None or three numbers between 0 and 255')
    return value


class Fog(Group, _keyed):
    def __init__(self, scene):
        super().__init__(scene)
        self._distance = 0.0
        self._start = 0.0
        self._color = None

    distance = _setting('distance', lambda value: _distance('fog distance', value))
    start = _setting('start', lambda value: _distance('fog start', value))
    color = _setting('color', _fogcolor)


def _quantum(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value < 0:
        raise ValueError('rotationstep must be a number of degrees, 0 or more')
    return float(value)


class Physics:
    def __init__(self, scene):
        self.scene = scene
        self.gravity = (0, 0)
        self.drag = 1
        self.precision = 0.5
        self.bouncethreshold = 0.25
        self.solids = []
        self._rotationstep = 0.0
        self._solidaxes = ()

    @property
    def rotationstep(self):
        return self._rotationstep
    @rotationstep.setter
    def rotationstep(self, value):
        self._rotationstep = _quantum(value)

    @property
    def solidaxes(self):
        return tuple([_ax.NAMES[i] for i in self._solidaxes])
    @solidaxes.setter
    def solidaxes(self, value):
        if value is None:
            value = ()
        elif isinstance(value, (str, int)):
            value = (value,)
        found = []
        for name in value:
            i = _ax.NAMES.index(name) if isinstance(name, str) and name in _ax.NAMES else name
            if isinstance(i, bool) or not isinstance(i, int) or not 2 <= i < self.scene._axes.n:
                raise ValueError('solid axes must be axes of the scene beyond x and y, got %r' % (name,))
            if i not in found:
                found.append(i)
        self._solidaxes = tuple(sorted(found))

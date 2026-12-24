from .components.transform import transform
from .components.inherit import _keyed
from .groups import Group, _distance, _setting
from .scene import obj


class lens(Group, _keyed):
    _owned = ['perspective', 'near', 'far']
    _settings = ('perspective', 'near', 'far')

    def __init__(self, camera):
        super().__init__(camera)
        self._perspective = 0.0
        self._near = 0.0
        self._far = 0.0

    perspective = _setting('perspective', lambda value: float(value or 0.0))
    near = _setting('near', lambda value: _distance('near', value))
    far = _setting('far', lambda value: _distance('far', value))


class viewpoint(transform):
    _zsign = 1
    _viewing = True

    def _depth(self, value):
        pass


class Camera(obj):
    def __init__(self, scene):
        super().__init__(scene)
        self.transform = viewpoint(self)
        self.lens = lens(self)

    def discard(self):
        raise TypeError('the camera belongs to its scene and cannot be discarded')

    def focus(self, target):
        t = getattr(target, 'transform', target)
        if getattr(t, '_sprite', None) is not None:
            return t.center()
        pivot = getattr(t, 'pivot', None)
        if pivot is None:
            return target[0], target[1]
        return pivot()

    def _depthfocus(self, target):
        found = getattr(getattr(target, 'transform', target), 'volume', None)
        if found is not None:
            return found.center()[2:]
        return tuple(target[2:]) if isinstance(target, (tuple, list)) else ()

    def follow(self, target=None, y=None, smooth=1, offset=(0, 0), depth=None):
        deep = ()
        if target is None or isinstance(target, (int, float)):
            px, py = target, y
        else:
            px, py = self.focus(target)
            if self.scene.projected() if depth is None else depth:
                deep = self._depthfocus(target)
        tf = self.transform
        view = self.scene.view
        dx = dy = 0
        if px is not None:
            dx = px + offset[0] - view.width / 2 - tf.x
            dx = dx / smooth if smooth > 1 and abs(dx) > 0.01 else dx
        if py is not None:
            dy = py + offset[1] + view.height / 2 - tf.y
            dy = dy / smooth if smooth > 1 and abs(dy) > 0.01 else dy
        if dx:
            tf.x += dx
        if dy:
            tf.y += dy
        if deep:
            goal = list(tf.pos)
            for k in range(2, min(len(deep) + 2, len(goal))):
                step = deep[k - 2] + (offset[k] if len(offset) > k else 0) - goal[k]
                goal[k] += step / smooth if smooth > 1 and abs(step) > 0.01 else step
            tf.pos = goal
        return dx, dy

import math

from . import orient as _orient
from . import spatial as _spatial
from .components.transform import transform
from .components.inherit import _keyed
from .groups import Group, _distance, _setting
from .projection import Projector, spin
from .scene import obj


def _zoom(value):
    value = float(value)
    if not value > 0 or value == float('inf'):
        raise ValueError('zoom must be a positive finite number')
    return value


class lens(Group, _keyed):
    _owned = ['perspective', 'near', 'far', 'zoom']
    _settings = ('perspective', 'near', 'far', 'zoom')

    def __init__(self, camera):
        super().__init__(camera)
        self._perspective = 0.0
        self._near = 0.0
        self._far = 0.0
        self._zoom = 1.0

    perspective = _setting('perspective', lambda value: float(value or 0.0))
    near = _setting('near', lambda value: _distance('near', value))
    far = _setting('far', lambda value: _distance('far', value))
    zoom = _setting('zoom', _zoom)

    @property
    def fov(self):
        if not self._perspective:
            return 0.0
        return math.degrees(2 * math.atan(self.scene.view.height / (2 * self._zoom * self._perspective)))

    @fov.setter
    def fov(self, value):
        value = float(value or 0.0)
        if not 0 <= value < 180:
            raise ValueError('fov must be at least 0 and below 180 degrees')
        half = math.tan(math.radians(value) / 2)
        self.perspective = self.scene.view.height / (2 * self._zoom * half) if half else 0.0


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

    def projector(self):
        view = self.scene.view
        canvas = self.scene.canvas
        x0 = max(view.x, 0)
        y0 = max(view.y, 0)
        x1 = min(view.x + view.width, canvas.width)
        y1 = min(view.y + view.height, canvas.height)
        return Projector(self.scene, (x0, y0, max(x0, x1), max(y0, y1)))

    def _spot(self, target):
        t = getattr(target, 'transform', None)
        if t is not None:
            found = getattr(t, 'volume', None)
            return list(found.center()) if found is not None else list(t.center())
        return list(target)

    @property
    def focal(self):
        cam = self.projector()
        return _spatial.towards_world(cam, [0.0] * cam.n)

    @focal.setter
    def focal(self, target):
        self._pin(self._spot(target), [0.0] * self.scene._axes.n)

    def _pin(self, point, held):
        cam = self.projector()
        point = point + list(cam.cam[len(point):])
        u = _spatial._unspin(list(held), cam.planes)
        found = [point[0] + cam.xoff - cam.cx - u[0] / cam.a, point[1] + cam.yoff + cam.cy - u[1]]
        found.extend([point[k] - u[k] for k in range(2, cam.n)])
        self.transform.pos = found

    def orbit(self, target=None, yaw=0, pitch=0, roll=0, distance=None, recenter=True):
        point = self._spot(target) if target is not None else list(self.focal)
        cam = self.projector()
        held = [0.0] * cam.n if recenter else spin(cam.iso(point + list(cam.cam[len(point):])), cam.planes)
        if yaw:
            self.transform.rotateby(y=yaw, local=False)
        if pitch or roll:
            self.transform.rotateby(x=pitch, z=roll)
        if distance is not None:
            self.lens.perspective = distance
        self._pin(point, held)

    def aim(self, yaw=0, pitch=0, roll=0):
        n = self.scene._axes.n
        planes = [_orient.plane(0, 1, roll), _orient.plane(2, 0, yaw), _orient.plane(1, 2, pitch)]
        z, found = _orient.decompose(_orient.build(planes, n))
        turns = {}
        for (i, j), angle in found.items():
            if angle:
                turns[_orient.label((i, j))] = angle
        tf = self.transform
        for plane in list(tf._turns):
            if plane not in found:
                tf.turn(plane[0], plane[1], 0)
        for (i, j), angle in found.items():
            tf.turn(i, j, angle)
        tf.rotation = z % 360.0

    def lookfrom(self, eye, target, roll=0):
        eye = self._spot(eye)
        target = self._spot(target)
        dx = (eye[0] - target[0]) * (self.scene.aspect or 0.5)
        dy = eye[1] - target[1]
        dz = (eye[2] if len(eye) > 2 else 0) - (target[2] if len(target) > 2 else 0)
        flat = math.hypot(dx, dz)
        if not flat and not dy:
            raise ValueError('the eye and the target are the same point')
        self.aim(math.degrees(math.atan2(-dx, dz)) if flat else 0.0, math.degrees(math.atan2(dy, flat)), roll)
        self.lens.perspective = math.hypot(flat, dy)
        self._pin(target, [0.0] * self.scene._axes.n)

    def avoid(self, target, distance, margin=1.0, ignore=(), zoom=1.0):
        point = self._spot(target)
        cam = self.projector()
        point = point + list(cam.cam[len(point):])
        back = self.basis()[2]
        skip = list(ignore) + ([target] if hasattr(target, 'transform') else [])
        hit = _spatial.raycast(cam, self.scene.objs, point, [-v for v in back], None, distance + margin, skip, None, False)
        near = distance if hit is None else max(1.0, min(distance, hit.distance - margin))
        self.lens.perspective = near
        self.lens.zoom = zoom * distance / near
        self._pin(point, [0.0] * cam.n)
        return near

    def first_person(self, eye, yaw=0, pitch=0, distance=None):
        if distance is None:
            distance = self.lens.perspective or self.scene.view.height * 0.75
        self.aim(yaw, -pitch)
        self.lens.perspective = distance
        cam = self.projector()
        eye = list(eye) + list(cam.cam[len(eye):])
        held = [0.0] * cam.n
        held[2] = cam.f
        self._pin(eye, held)

    def basis(self):
        cam = self.projector()
        found = []
        for i, sign in ((0, 1.0), (1, 1.0), (2, -1.0)):
            vec = [0.0] * cam.n
            vec[i] = sign
            found.append(_spatial.direction_world(cam, vec))
        return tuple(found)

    def move(self, right=0, up=0, forward=0):
        x, y, z = self.basis()
        aspect = self.scene.aspect or 0.5
        pos = list(self.transform.pos)
        for k in range(len(pos)):
            step = right * x[k] + up * y[k] + forward * z[k]
            if k == 0:
                step *= aspect
            if step:
                pos[k] += step
        self.transform.pos = pos

    @property
    def eye(self):
        cam = self.projector()
        if not cam.f:
            return None
        vec = [0.0] * cam.n
        vec[2] = cam.f
        return _spatial.towards_world(cam, vec)

    def screen(self, point):
        cam = self.projector()
        point = list(point)
        point += list(cam.cam[len(point):])
        found = cam.screen(spin(cam.iso(point), cam.planes))
        if found is None:
            return None
        return math.floor(found[0]), math.floor(found[1]), found[2]

    def ray(self, column, row):
        return _spatial.screenray(self.projector(), column, row)

    def world(self, column, row, depth=0, axis=2):
        origin, direction = self.ray(column, row)
        if abs(direction[axis]) < 1e-12:
            return None
        k = (depth - origin[axis]) / direction[axis]
        if k < 0:
            return None
        return tuple([o + k * d for o, d in zip(origin, direction)])

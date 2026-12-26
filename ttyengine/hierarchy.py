from . import orient as _orient
from . import pose as _pose


class Link:
    def __init__(self, child, parent, rotate):
        self.child = child
        self.parent = parent
        self.rotating = rotate
        pc, pm = _pose.read(parent.transform)
        cc, cm = _pose.read(child.transform)
        back = _pose.transpose(pm)
        self._offset = _pose.apply(back, [c - p for c, p in zip(cc, pc)])
        self.matrix = _pose.mul(back, cm)

    @property
    def offset(self):
        a = self.child.scene.aspect or 0.5
        return (self._offset[0] / a, self._offset[1], self._offset[2])

    @offset.setter
    def offset(self, value):
        a = self.child.scene.aspect or 0.5
        self._offset = [value[0] * a, value[1], value[2]]

    def rotate(self, x=0, y=0, z=0):
        turn = _orient.build([_orient.plane(0, 1, -z), _orient.plane(1, 2, x), _orient.plane(2, 0, y)], 3)
        self.matrix = _pose.mul(self.matrix, turn)

    def apply(self):
        pc, pm = _pose.read(self.parent.transform)
        centre = [p + o for p, o in zip(pc, _pose.apply(pm, self._offset))]
        matrix = _pose.mul(pm, self.matrix) if self.rotating else _pose.read(self.child.transform)[1]
        _pose.write(self.child.transform, centre, matrix)


class Hierarchy:
    def __init__(self, scene):
        self.scene = scene
        self.links = {}

    def attach(self, child, parent, rotate=True):
        node = parent
        while node is not None:
            if node is child:
                raise ValueError('an object cannot be attached to itself or to its own child')
            link = self.links.get(node)
            node = link.parent if link else None
        link = self.links[child] = Link(child, parent, rotate)
        return link

    def detach(self, child):
        return self.links.pop(child, None)

    def step(self, dt=0, physics=True):
        done = set()

        def visit(child):
            if child in done:
                return
            done.add(child)
            link = self.links.get(child)
            if link is None:
                return
            if getattr(link.child, 'transform', None) is None or getattr(link.parent, 'transform', None) is None:
                del self.links[child]
                return
            visit(link.parent)
            link.apply()

        for child in list(self.links):
            visit(child)

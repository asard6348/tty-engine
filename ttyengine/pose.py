from . import orient as _orient


def mul(a, b):
    return [[a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] for j in range(3)] for i in range(3)]


def apply(m, v):
    return [m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2]]


def transpose(m):
    return [list(row) for row in zip(*m)]


def anchor(t):
    held = t._sprite
    p = t._p
    if held is not None:
        c = held.centre()
        return (c[0], -c[1], c[2] if len(c) > 2 else 0.0)
    pc, pr, _ = t.parts()[1]
    return (pc, pr, 0.0)


def read(t):
    pc, pr, mid = anchor(t)
    p = t._p
    a = t.scene.aspect or 0.5
    centre = [(p[0] + pc) * a, p[1] - pr, p[2] + mid]
    planes = [plane for plane in t.spun() if plane[0] < 3 and plane[1] < 3]
    return centre, _orient.build(planes, 3)


def write(t, centre, matrix):
    pc, pr, mid = anchor(t)
    a = t.scene.aspect or 0.5
    z, found = _orient.decompose(matrix)
    if t._rotation % 360:
        t.rotation = 0
    for plane, angle in (((0, 1), z), ((1, 2), found[1, 2]), ((2, 0), found[2, 0])):
        t._turn(plane, angle, _orient.label(plane))
    pos = [centre[0] / a - pc, centre[1] + pr, centre[2] - mid]
    if any([abs(x - y) > 1e-9 for x, y in zip(pos, t._p)]):
        t.pos = pos

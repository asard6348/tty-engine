import math

from . import axes as _ax

SNAP = 1e-9
GIMBAL = 1e-9


def identity(n):
    return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]


def spin(m, planes):
    n = len(m[0])
    for i, j, c, s in planes:
        ri = m[i]
        rj = m[j]
        for k in range(n):
            a = ri[k]
            b = rj[k]
            ri[k] = a * c - b * s
            rj[k] = a * s + b * c
    return m


def build(planes, n):
    return spin(identity(n), planes)


def plane(i, j, angle):
    rad = math.radians(angle)
    return (i, j, math.cos(rad), math.sin(rad))


def multiply(a, b):
    n = len(a)
    return [[sum([a[i][k] * b[k][j] for k in range(n)]) for j in range(n)] for i in range(n)]


def keys(n):
    found = [(1, 2), (2, 0)]
    for k in range(3, n):
        found.extend([(k, j) for j in range(k)])
    return found


def label(key):
    if key == (1, 2):
        return 'xrotation'
    if key == (2, 0):
        return 'yrotation'
    return _ax.NAMES[key[0]] + _ax.NAMES[key[1]] + 'rotation'


def _clean(rad):
    deg = math.degrees(rad)
    return 0.0 if abs(deg) < SNAP else deg


def decompose(m):
    n = len(m)
    m = [list(row) for row in m]
    found = {}
    for k in range(n - 1, 2, -1):
        for j in range(k - 1, -1, -1):
            th = math.atan2(m[j][k], m[k][k])
            spin(m, [(k, j, math.cos(th), -math.sin(th))])
            found[(k, j)] = _clean(th)
    sx = max(-1.0, min(1.0, -m[1][2]))
    ax = math.asin(sx)
    if math.sqrt(max(0.0, 1.0 - sx * sx)) > GIMBAL:
        ay = math.atan2(m[0][2], m[2][2])
        az = math.atan2(m[1][0], m[1][1])
    else:
        ay = math.atan2(-m[2][0], m[0][0])
        az = 0.0
    found[(1, 2)] = _clean(ax)
    found[(2, 0)] = _clean(ay)
    return _clean(az), found

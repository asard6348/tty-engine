import math

_CACHE = {}
_NEIGHBOURS = [(dc, dr, dk) for dc in (-1, 0, 1) for dr in (-1, 0, 1) for dk in (-1, 0, 1) if (dc or dr or dk) and abs(dc) + abs(dr) + abs(dk) <= 2]
_PUSH = 0.2
_FLAT = 0.1


def _jacobi(m):
    v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    for _ in range(8):
        off = abs(m[0][1]) + abs(m[0][2]) + abs(m[1][2])
        if off < 1e-12:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            if abs(m[p][q]) < 1e-14:
                continue
            theta = (m[q][q] - m[p][p]) / (2 * m[p][q])
            t = (1 if theta >= 0 else -1) / (abs(theta) + math.sqrt(theta * theta + 1))
            c = 1 / math.sqrt(t * t + 1)
            s = t * c
            for k in range(3):
                a = m[k][p]
                b = m[k][q]
                m[k][p] = c * a - s * b
                m[k][q] = s * a + c * b
            for k in range(3):
                a = m[p][k]
                b = m[q][k]
                m[p][k] = c * a - s * b
                m[q][k] = s * a + c * b
            for k in range(3):
                a = v[k][p]
                b = v[k][q]
                v[k][p] = c * a - s * b
                v[k][q] = s * a + c * b
    return [m[0][0], m[1][1], m[2][2]], v


def _unit(vec):
    size = math.sqrt(vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2])
    if size < 1e-12:
        return None
    return (vec[0] / size, vec[1] / size, vec[2] / size)


def normals(held, aspect):
    key = (id(held), aspect)
    found = _CACHE.get(key)
    if found is not None and found[0] is held:
        return found[1]
    step = held.steps[0] if held.steps else 1
    cells = held.cells
    solid = {coord for coord, cell in cells.items() if cell[0] != ' '}
    total = [0.0, 0.0, 0.0]
    for c, r, *path in solid:
        total[0] += c * aspect
        total[1] -= r
        total[2] += (path[0] if path else 0) * step
    count = len(solid) or 1
    centre = [v / count for v in total]
    out = {}
    for coord in solid:
        c, r = coord[0], coord[1]
        path = coord[2:]
        k = path[0]
        rest = path[1:]
        offsets = []
        for dc, dr, dk in _NEIGHBOURS:
            if (c + dc, r + dr, k + dk) + rest in solid:
                offsets.append((dc * aspect, -dr, dk * step))
        if not offsets:
            continue
        push = (-sum(o[0] for o in offsets), -sum(o[1] for o in offsets), -sum(o[2] for o in offsets))
        size = math.sqrt(push[0] ** 2 + push[1] ** 2 + push[2] ** 2)
        if size / len(offsets) > _PUSH:
            out[coord] = (push[0] / size, push[1] / size, push[2] / size, True)
            continue
        m = [[sum(o[i] * o[j] for o in offsets) for j in range(3)] for i in range(3)]
        values, vectors = _jacobi(m)
        order = sorted(range(3), key=lambda i: values[i])
        if values[order[1]] < _FLAT * values[order[2]]:
            continue
        axis = _unit([vectors[i][order[0]] for i in range(3)])
        if axis is None:
            continue
        here = (c * aspect - centre[0], -r - centre[1], k * step - centre[2])
        side = axis[0] * here[0] + axis[1] * here[1] + axis[2] * here[2]
        if side < -1e-6:
            axis = (-axis[0], -axis[1], -axis[2])
            out[coord] = axis + (True,)
        else:
            out[coord] = axis + (side > 1e-6,)
    if len(_CACHE) >= 64:
        _CACHE.clear()
    _CACHE[key] = (held, out)
    return out

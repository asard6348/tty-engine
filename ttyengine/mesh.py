import math
import os

from . import ansi
from . import sprite as _sprite


def _materials(path):
    found = {}
    name = None
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                part = line.split()
                if not part:
                    continue
                if part[0] == 'newmtl':
                    name = ' '.join(part[1:])
                elif part[0] == 'Kd' and name is not None:
                    found[name] = tuple([max(0, min(255, int(float(v) * 255))) for v in part[1:4]])
    except OSError:
        pass
    return found


def parse(source):
    folder = None
    if '\n' not in str(source):
        folder = os.path.dirname(os.path.abspath(source))
        with open(source, encoding='utf-8', errors='replace') as f:
            source = f.read()
    points = []
    faces = []
    colors = {}
    color = None
    for line in source.splitlines():
        part = line.split()
        if not part:
            continue
        if part[0] == 'v':
            points.append(tuple([float(v) for v in part[1:4]]))
        elif part[0] == 'f':
            ids = [int(v.split('/')[0]) for v in part[1:]]
            ids = [i - 1 if i > 0 else len(points) + i for i in ids]
            for i in range(1, len(ids) - 1):
                faces.append((ids[0], ids[i], ids[i + 1], color))
        elif part[0] == 'mtllib' and folder is not None:
            colors.update(_materials(os.path.join(folder, ' '.join(part[1:]))))
        elif part[0] == 'usemtl':
            color = colors.get(' '.join(part[1:]))
    if not faces:
        raise ValueError('the model has no faces')
    return points, faces


def _interior(shell, counts):
    outside = set()
    stack = [(-1, -1, -1)]
    while stack:
        v = stack.pop()
        if v in outside or v in shell or not all([-1 <= v[i] <= counts[i] for i in range(3)]):
            continue
        outside.add(v)
        for i in range(3):
            for s in (-1, 1):
                stack.append(v[:i] + (v[i] + s,) + v[i + 1:])
    return [(x, y, z) for x in range(counts[0]) for y in range(counts[1]) for z in range(counts[2])
            if (x, y, z) not in shell and (x, y, z) not in outside]


def load(source, size=16, char='█', color=None, filled=False, aspect=0.5):
    points, faces = parse(source)
    used = [points[i] for face in faces for i in face[:3]]
    low = [min([p[k] for p in used]) for k in range(3)]
    high = [max([p[k] for p in used]) for k in range(3)]
    span = max([h - l for h, l in zip(high, low)]) or 1.0
    scale = (size - 1) / span

    def voxel(p):
        return ((p[0] - low[0]) * scale / aspect, (high[1] - p[1]) * scale, (p[2] - low[2]) * scale)

    cells = {}
    for i, j, k, own in faces:
        a, b, c = voxel(points[i]), voxel(points[j]), voxel(points[k])
        longest = max([math.dist(a, b), math.dist(b, c), math.dist(c, a)]) if hasattr(math, 'dist') else max(
            [math.sqrt(sum([(x - y) ** 2 for x, y in zip(p, q)])) for p, q in ((a, b), (b, c), (c, a))])
        steps = int(longest * 2) + 1
        rgb = color if color is not None else own
        cell = (char, ansi.fg(*rgb) if rgb is not None else '')
        for u in range(steps + 1):
            for v in range(steps + 1 - u):
                s, t = u / steps, v / steps
                key = tuple([int(math.floor(a[n] + (b[n] - a[n]) * s + (c[n] - a[n]) * t + 0.5)) for n in range(3)])
                cells[key] = cell
    counts = [max([key[n] for key in cells]) + 1 for n in range(3)]
    if filled:
        fill = (char, ansi.fg(*color) if color is not None else next(iter(cells.values()))[1])
        for key in _interior(cells, counts):
            cells[key] = fill
    return _sprite._assemble(cells, (2,), counts[2:], [1], counts[0], counts[1], False)

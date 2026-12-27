import math
import os
import struct
from array import array

from . import ansi
from . import cells as _cells
from . import loading as _loading
from . import model_formats as _formats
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


def _obj(data, folder):
    points = []
    faces = []
    colors = {}
    color = None
    for line in data.decode('utf-8', 'replace').splitlines():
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
    return points, faces


def parse(source):
    folder = None
    kind = None
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source)
    elif isinstance(source, str) and '\n' in source:
        data = source.encode('utf-8')
    else:
        path = os.path.abspath(source)
        folder = os.path.dirname(path)
        kind = os.path.splitext(path)[1][1:].lower()
        with open(path, 'rb') as f:
            data = f.read()
    if kind not in _formats.READERS and kind != 'obj':
        kind = _formats.sniff(data)
    try:
        points, faces = _formats.READERS.get(kind, _obj)(data, folder)
        if faces and not all([0 <= i < len(points) for face in faces for i in face[:3]]):
            raise ValueError('a face refers to a missing point')
    except (IndexError, KeyError, TypeError, StopIteration, ZeroDivisionError, struct.error) as e:
        raise ValueError('corrupt or unsupported model') from e
    if not faces:
        raise ValueError('the model has no faces')
    return points, faces


def _interior(shell, counts):
    outside = set()
    stack = [(-1, -1, -1)]
    visited = 0
    while stack:
        visited += 1
        if not visited % 2000:
            yield
        v = stack.pop()
        if v in outside or v in shell or not all([-1 <= v[i] <= counts[i] for i in range(3)]):
            continue
        outside.add(v)
        for i in range(3):
            for s in (-1, 1):
                stack.append(v[:i] + (v[i] + s,) + v[i + 1:])
    inside = []
    for x in range(counts[0]):
        inside.extend([(x, y, z) for y in range(counts[1]) for z in range(counts[2])
                       if (x, y, z) not in shell and (x, y, z) not in outside])
        yield
    return inside


def _made(cells, box, partial):
    counts = [max([box[n]] + [key[n] + 1 for key in cells]) if partial
              else max([key[n] for key in cells]) + 1 for n in range(3)]
    if not partial:
        cells = {key: cells[key] for key in sorted(cells, key=lambda k: (k[2], k[1], k[0]))}
    front = {}
    for (x, y, z), cell in cells.items():
        held = front.get((x, y))
        if held is None or z > held[0]:
            front[x, y] = z, cell
    rows = [[None] * counts[0] for _ in range(counts[1])]
    for (x, y), (_, cell) in front.items():
        rows[y][x] = cell
    if partial:
        lines = []
        for row in rows:
            end = len(row)
            while end and row[end - 1] is None:
                end -= 1
            lines.append(_cells.build([row]) + ' ' * (len(row) - end))
        flat = '\n'.join(lines)
    else:
        flat = _cells.build(rows)
    return _sprite.direct(dict(cells), tuple(counts), flat, tuple(counts) if partial else None)


def load(source, size=16, char='█', color=None, filled=False, aspect=0.5, up='y', progressive=False):
    if up not in ('y', 'z'):
        raise ValueError("up must be 'y' or 'z'")
    points, faces = parse(source)
    if up == 'z':
        points = [(p[0], p[2], -p[1]) for p in points]
    used = [points[i] for face in faces for i in face[:3]]
    low = [min([p[k] for p in used]) for k in range(3)]
    high = [max([p[k] for p in used]) for k in range(3)]
    span = max([h - l for h, l in zip(high, low)]) or 1.0
    scale = (size - 1) / span

    def voxel(p):
        return ((p[0] - low[0]) * scale / aspect, (high[1] - p[1]) * scale, (p[2] - low[2]) * scale)

    box = tuple([int(math.floor(v + 0.5)) + 1 for v in voxel((high[0], low[1], high[2]))])
    single = len(char) == 1 and not _cells.blank((char, ''))
    steps = _voxels(points, faces, voxel, box, char, color, filled, progressive and single)
    if not progressive:
        return _loading.drain(steps)
    return _loading.Loading('sprite', box, _made({}, box, True), steps)


def _voxels(points, faces, voxel, box, char, color, filled, quick):
    cells = {}
    shades = {}
    corners = array('d')
    counts = []
    styles = []
    queued = 0
    single = len(char) == 1 and not _cells.blank((char, ''))

    def snapshot():
        return _made(cells if single else {}, box, True)

    def shade(rgb):
        if rgb not in shades:
            shades[rgb] = (char, ansi.fg(*rgb) if rgb is not None else '')
        return shades[rgb]

    def flush():
        if counts:
            for key, face in _loading._nat.voxelize(corners.tolist(), counts):
                cells[key] = styles[face]
            del corners[:], counts[:], styles[:]

    for i, j, k, own in faces:
        a, b, c = voxel(points[i]), voxel(points[j]), voxel(points[k])
        longest = max([math.dist(a, b), math.dist(b, c), math.dist(c, a)]) if hasattr(math, 'dist') else max(
            [math.sqrt(sum([(x - y) ** 2 for x, y in zip(p, q)])) for p, q in ((a, b), (b, c), (c, a))])
        steps = int(longest * 2) + 1
        paint = own if color is None and callable(own) else None
        cell = None if paint else shade(color if color is not None else own)
        if not paint and _loading._nat is not None:
            corners.extend(a + b + c)
            counts.append(steps)
            styles.append(cell)
            queued += (steps + 1) * (steps + 2) // 2
            if queued >= 20000:
                flush()
                queued = 0
                yield snapshot
            continue
        flush()
        for u in range(steps + 1):
            for v in range(steps + 1 - u):
                s, t = u / steps, v / steps
                key = tuple([int(math.floor(a[n] + (b[n] - a[n]) * s + (c[n] - a[n]) * t + 0.5)) for n in range(3)])
                if paint:
                    rgb = paint(s, t)
                    if rgb is not None:
                        cells[key] = shade(rgb)
                else:
                    cells[key] = cell
            queued += steps - u + 1
            if queued >= 500:
                queued = 0
                yield snapshot
    flush()
    if not cells:
        raise ValueError('the model is fully transparent')
    ncounts = [max([key[n] for key in cells]) + 1 for n in range(3)]
    if filled:
        fill = (char, ansi.fg(*color) if color is not None else next(iter(cells.values()))[1])
        inside = _interior(cells, ncounts)
        while True:
            try:
                next(inside)
            except StopIteration as stop:
                found = stop.value
                break
            yield snapshot
        for key in found:
            cells[key] = fill
    if quick:
        return _made(cells, box, False)
    return _sprite._assemble(cells, (2,), ncounts[2:], [1], ncounts[0], ncounts[1], False)

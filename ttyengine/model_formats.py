import base64
import json
import math
import os
import struct
from urllib.parse import unquote

from . import image_reader

_COMPONENTS = {5120: ('b', 1, 127), 5121: ('B', 1, 255), 5122: ('h', 2, 32767), 5123: ('H', 2, 65535),
               5125: ('I', 4, 4294967295), 5126: ('f', 4, 1)}
_WIDTHS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT2': 4, 'MAT3': 9, 'MAT4': 16}
_IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
_PLY_TYPES = {'char': 'b', 'int8': 'b', 'uchar': 'B', 'uint8': 'B', 'short': 'h', 'int16': 'h', 'ushort': 'H',
              'uint16': 'H', 'int': 'i', 'int32': 'i', 'uint': 'I', 'uint32': 'I', 'float': 'f', 'float32': 'f',
              'double': 'd', 'float64': 'd'}
_UNSUPPORTED = ('KHR_draco_mesh_compression', 'EXT_meshopt_compression')


def _linear(value):
    value /= 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


_DECODE = [_linear(v) for v in range(256)]


def _srgb(value):
    value = min(1.0, max(0.0, value))
    value = value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
    return int(value * 255 + 0.5)


def _wrap(value, size, mode):
    if mode == 33071:
        value = min(1.0, max(0.0, value))
    elif mode == 33648:
        value = value % 2.0
        value = 2.0 - value if value > 1.0 else value
    else:
        value = value % 1.0
    return min(size - 1, int(value * size))


def _painted(factor, image, uv, vertex, cutoff):
    def paint(s, t):
        w = (1.0 - s - t, s, t)
        r, g, b, a = factor
        if vertex is not None:
            r, g, b, a = [f * sum([w[n] * vertex[n][i] for n in range(3)]) for i, f in enumerate((r, g, b, a))]
        if image is not None:
            (width, height, pixels), wraps = image
            u = w[0] * uv[0][0] + s * uv[1][0] + t * uv[2][0]
            v = w[0] * uv[0][1] + s * uv[1][1] + t * uv[2][1]
            at = 4 * (_wrap(v, height, wraps[1]) * width + _wrap(u, width, wraps[0]))
            r *= _DECODE[pixels[at]]
            g *= _DECODE[pixels[at + 1]]
            b *= _DECODE[pixels[at + 2]]
            a *= pixels[at + 3] / 255.0
        if a < cutoff:
            return None
        return _srgb(r), _srgb(g), _srgb(b)
    return paint


def _uri(uri, folder):
    if uri.startswith('data:'):
        return base64.b64decode(uri.split(',', 1)[1])
    if folder is None:
        raise ValueError('the model refers to other files and has to be loaded from a path')
    path = os.path.normpath(os.path.join(folder, unquote(uri)))
    if os.path.commonpath([folder, path]) != folder:
        raise ValueError('the model refers to a file outside its folder: ' + uri)
    with open(path, 'rb') as f:
        return f.read()


def _multiply(a, b):
    return tuple([sum([a[k * 4 + row] * b[col * 4 + k] for k in range(4)]) for col in range(4) for row in range(4)])


def _apply(m, p):
    return tuple([m[row] * p[0] + m[4 + row] * p[1] + m[8 + row] * p[2] + m[12 + row] for row in range(3)])


def _local(node):
    if 'matrix' in node:
        return tuple(node['matrix'])
    x, y, z, w = node.get('rotation', (0, 0, 0, 1))
    sx, sy, sz = node.get('scale', (1, 1, 1))
    tx, ty, tz = node.get('translation', (0, 0, 0))
    return ((1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
            2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
            2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
            tx, ty, tz, 1)


class _Gltf:
    def __init__(self, data, folder):
        self.folder = folder
        binary = None
        if data[:4] == b'glTF':
            if struct.unpack_from('<I', data, 4)[0] != 2:
                raise ValueError('only glTF 2 is supported')
            at, text = 12, None
            while at + 8 <= len(data):
                size, kind = struct.unpack_from('<II', data, at)
                chunk = data[at + 8:at + 8 + size]
                if kind == 0x4E4F534A:
                    text = chunk
                elif kind == 0x004E4942 and binary is None:
                    binary = chunk
                at += 8 + size
        else:
            text = data
        self.doc = json.loads(text.decode('utf-8-sig'))
        needed = [name for name in self.doc.get('extensionsRequired', ()) if name in _UNSUPPORTED]
        if needed:
            raise ValueError('compressed glTF is not supported (%s); export it without compression' % needed[0])
        self.buffers = [_uri(b['uri'], folder) if 'uri' in b else binary for b in self.doc.get('buffers', ())]
        self.images = {}

    def view(self, index):
        view = self.doc['bufferViews'][index]
        start = view.get('byteOffset', 0)
        return memoryview(self.buffers[view['buffer']])[start:start + view['byteLength']], view.get('byteStride')

    def rows(self, view, offset, kind, width, count):
        code, size, _ = _COMPONENTS[kind]
        data, stride = self.view(view)
        row = struct.Struct('<%d%s' % (width, code))
        stride = stride or width * size
        return [row.unpack_from(data, offset + stride * n) for n in range(count)]

    def accessor(self, index):
        a = self.doc['accessors'][index]
        width, count, kind = _WIDTHS[a['type']], a['count'], a['componentType']
        if 'bufferView' in a:
            out = self.rows(a['bufferView'], a.get('byteOffset', 0), kind, width, count)
        else:
            out = [(0,) * width] * count
        if 'sparse' in a:
            sparse = a['sparse']
            where, values = sparse['indices'], sparse['values']
            ids = self.rows(where['bufferView'], where.get('byteOffset', 0), where['componentType'], 1, sparse['count'])
            new = self.rows(values['bufferView'], values.get('byteOffset', 0), kind, width, sparse['count'])
            for (n,), row in zip(ids, new):
                out[n] = row
        if a.get('normalized') and kind != 5126:
            top = _COMPONENTS[kind][2]
            out = [tuple([max(-1.0, v / top) for v in row]) for row in out]
        return out

    def image(self, index):
        texture = self.doc['textures'][index]
        source = texture.get('source')
        if source is None:
            return None
        if source not in self.images:
            entry = self.doc['images'][source]
            try:
                raw = _uri(entry['uri'], self.folder) if 'uri' in entry else bytes(self.view(entry['bufferView'])[0])
                self.images[source] = image_reader.decode(raw)
            except (image_reader.ImageError, OSError):
                self.images[source] = None
        if self.images[source] is None:
            return None
        sampler = self.doc['samplers'][texture['sampler']] if 'sampler' in texture else {}
        return self.images[source], (sampler.get('wrapS', 10497), sampler.get('wrapT', 10497))

    def material(self, index):
        if index is None:
            return None
        m = self.doc['materials'][index]
        specular = m.get('extensions', {}).get('KHR_materials_pbrSpecularGlossiness')
        if specular is not None:
            factor, texture = specular.get('diffuseFactor'), specular.get('diffuseTexture')
        else:
            pbr = m.get('pbrMetallicRoughness', {})
            factor, texture = pbr.get('baseColorFactor'), pbr.get('baseColorTexture')
        image = self.image(texture['index']) if texture else None
        mode = m.get('alphaMode', 'OPAQUE')
        cutoff = m.get('alphaCutoff', 0.5) if mode == 'MASK' else 0.5 if mode == 'BLEND' else 0.0
        return tuple(factor or (1, 1, 1, 1)), image, (texture or {}).get('texCoord', 0), cutoff

    def worlds(self):
        nodes = self.doc.get('nodes', ())
        if self.doc.get('scenes'):
            roots = self.doc['scenes'][self.doc.get('scene', 0)].get('nodes', ())
        else:
            children = {c for node in nodes for c in node.get('children', ())}
            roots = [n for n in range(len(nodes)) if n not in children]
        out = {}
        stack = [(n, _IDENTITY) for n in roots]
        while stack:
            n, parent = stack.pop()
            if n in out:
                continue
            out[n] = _multiply(parent, _local(nodes[n]))
            stack.extend([(c, out[n]) for c in nodes[n].get('children', ())])
        return out

    def placed(self, points, attributes, world, skin, worlds):
        if skin is None or 'JOINTS_0' not in attributes or 'WEIGHTS_0' not in attributes:
            return [_apply(world, p) for p in points]
        joints = skin['joints']
        if 'inverseBindMatrices' in skin:
            binds = self.accessor(skin['inverseBindMatrices'])
        else:
            binds = [_IDENTITY] * len(joints)
        matrices = [_multiply(worlds.get(j, _IDENTITY), bind) for j, bind in zip(joints, binds)]
        out = []
        for p, ids, weights in zip(points, self.accessor(attributes['JOINTS_0']),
                                   self.accessor(attributes['WEIGHTS_0'])):
            total = sum(weights)
            if not total:
                out.append(_apply(world, p))
                continue
            moved = [(_apply(matrices[j], p), w) for j, w in zip(ids, weights) if w]
            out.append(tuple([sum([q[n] * w for q, w in moved]) / total for n in range(3)]))
        return out

    def mesh(self):
        worlds = self.worlds()
        if self.doc.get('nodes'):
            placed = [(self.doc['nodes'][n], world) for n, world in sorted(worlds.items())]
        else:
            placed = [({'mesh': n}, _IDENTITY) for n in range(len(self.doc.get('meshes', ())))]
        points, faces = [], []
        for node, world in placed:
            if 'mesh' not in node:
                continue
            skin = self.doc['skins'][node['skin']] if 'skin' in node else None
            for primitive in self.doc['meshes'][node['mesh']]['primitives']:
                self.primitive(primitive, world, skin, worlds, points, faces)
        return points, faces

    def primitive(self, primitive, world, skin, worlds, points, faces):
        mode = primitive.get('mode', 4)
        attributes = primitive['attributes']
        if mode not in (4, 5, 6) or 'POSITION' not in attributes:
            return
        own = self.placed(self.accessor(attributes['POSITION']), attributes, world, skin, worlds)
        if 'indices' in primitive:
            ids = [row[0] for row in self.accessor(primitive['indices'])]
        else:
            ids = list(range(len(own)))
        if mode == 4:
            triangles = [ids[n:n + 3] for n in range(0, len(ids) - 2, 3)]
        elif mode == 5:
            triangles = [ids[n:n + 3] for n in range(len(ids) - 2)]
        else:
            triangles = [(ids[0], ids[n], ids[n + 1]) for n in range(1, len(ids) - 1)]
        material = self.material(primitive.get('material'))
        factor, image, channel, cutoff = material or ((1, 1, 1, 1), None, 0, 0.0)
        uv = vertex = None
        name = 'TEXCOORD_%d' % channel
        if image is not None and name in attributes:
            uv = self.accessor(attributes[name])
        else:
            image = None
        if 'COLOR_0' in attributes:
            vertex = [row if len(row) == 4 else row + (1,) for row in self.accessor(attributes['COLOR_0'])]
        flat = None
        if material is not None and image is None and vertex is None:
            if factor[3] < cutoff:
                return
            flat = tuple([_srgb(v) for v in factor[:3]])
        base = len(points)
        points.extend(own)
        for tri in triangles:
            i, j, k = tri
            paint = flat
            if image is not None or vertex is not None:
                paint = _painted(factor, image, uv and [uv[n] for n in tri],
                                 vertex and [vertex[n] for n in tri], cutoff)
            faces.append((base + i, base + j, base + k, paint))


def gltf(data, folder):
    return _Gltf(data, folder).mesh()


def stl(data, folder=None):
    points = []
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from('<I', data, 80)[0]:
        for n in range(struct.unpack_from('<I', data, 80)[0]):
            values = struct.unpack_from('<9f', data, 84 + 50 * n + 12)
            points.extend([values[0:3], values[3:6], values[6:9]])
    else:
        for line in data.decode('utf-8', 'replace').splitlines():
            part = line.split()
            if part and part[0] == 'vertex':
                points.append(tuple([float(v) for v in part[1:4]]))
    return points, [(n, n + 1, n + 2, None) for n in range(0, len(points) - 2, 3)]


def _fan(ids, colors, flat, faces):
    for n in range(1, len(ids) - 1):
        tri = (ids[0], ids[n], ids[n + 1])
        paint = flat
        if paint is None and colors:
            corner = [tuple([_DECODE[c] for c in colors[i]]) + (1,) for i in tri]
            paint = _painted((1, 1, 1, 1), None, None, corner, 0.0)
        faces.append(tri + (paint,))


def _byte(value, kind):
    scale = 255 if kind in 'fd' else 255 / 65535 if kind == 'H' else 1
    return max(0, min(255, int(value * scale + 0.5)))


def ply(data, folder=None):
    end = data.index(b'end_header')
    body = data[data.index(b'\n', end) + 1:]
    form = None
    elements = []
    for line in data[:end].decode('ascii', 'replace').splitlines():
        part = line.split()
        if not part:
            continue
        if part[0] == 'format':
            form = part[1]
        elif part[0] == 'element':
            elements.append((part[1], int(part[2]), []))
        elif part[0] == 'property':
            if part[1] == 'list':
                elements[-1][2].append((part[4], _PLY_TYPES[part[3]], _PLY_TYPES[part[2]]))
            else:
                elements[-1][2].append((part[2], _PLY_TYPES[part[1]], None))
    if form not in ('ascii', 'binary_little_endian', 'binary_big_endian'):
        raise ValueError('unknown PLY format')
    order = '>' if form == 'binary_big_endian' else '<'
    words = iter(body.split()) if form == 'ascii' else None
    at = 0

    def read(kind, count=1):
        nonlocal at
        if words is not None:
            return [float(next(words)) if kind in 'fd' else int(next(words)) for _ in range(count)]
        values = struct.unpack_from('%s%d%s' % (order, count, kind), body, at)
        at += struct.calcsize(order + kind) * count
        return values

    points, colors, faces = [], [], []
    for name, count, properties in elements:
        for _ in range(count):
            row, kinds = {}, {}
            for key, kind, length in properties:
                row[key] = read(kind)[0] if length is None else read(kind, read(length)[0])
                kinds[key] = kind
            rgb = None
            for keys in (('red', 'green', 'blue'), ('diffuse_red', 'diffuse_green', 'diffuse_blue')):
                if all([key in row for key in keys]):
                    rgb = tuple([_byte(row[key], kinds[key]) for key in keys])
            if name == 'vertex':
                points.append((float(row['x']), float(row['y']), float(row['z'])))
                if rgb is not None:
                    colors.append(rgb)
            elif name == 'face':
                ids = row.get('vertex_indices', row.get('vertex_index'))
                _fan(list(ids), colors, rgb, faces)
    return points, faces


def off(data, folder=None):
    lines = [line.split('#')[0].split() for line in data.decode('utf-8', 'replace').splitlines()]
    lines = [line for line in lines if line]
    head = lines[0]
    if head[0] not in ('OFF', 'COFF'):
        raise ValueError('not an OFF model')
    rest = [head[1:]] + lines[1:] if len(head) > 1 else lines[1:]
    vertices, count = int(rest[0][0]), int(rest[0][1])

    def rgb(values):
        if len(values) < 3:
            return None
        scale = 255 if any(['.' in v for v in values[:3]]) else 1
        return tuple([max(0, min(255, int(float(v) * scale + 0.5))) for v in values[:3]])

    points = [tuple([float(v) for v in line[:3]]) for line in rest[1:vertices + 1]]
    colors = [rgb(line[3:]) for line in rest[1:vertices + 1]]
    colors = colors if all(colors) else []
    faces = []
    for line in rest[vertices + 1:vertices + 1 + count]:
        size = int(line[0])
        _fan([int(v) for v in line[1:size + 1]], colors, rgb(line[size + 1:]), faces)
    return points, faces


READERS = {'glb': gltf, 'gltf': gltf, 'stl': stl, 'ply': ply, 'off': off}


def sniff(data):
    head = data[:512].lstrip()
    if head.startswith(b'glTF') or head.startswith(b'{'):
        return 'gltf'
    if head.startswith(b'ply'):
        return 'ply'
    if head.startswith((b'OFF', b'COFF')):
        return 'off'
    if head.startswith(b'solid') and b'facet' in data[:2048]:
        return 'stl'
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from('<I', data, 80)[0]:
        return 'stl'
    return 'obj'

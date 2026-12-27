import os
import re
import sys
import math
import time
import shutil
import subprocess
from itertools import groupby
from operator import itemgetter, ne
from . import ansi
from . import surface as _surface
from . import cells as _cells
from . import fog as _fog
from . import projection as _projection
from . import spatial as _spatial
from .ascii_styler import alphamark, alphaparse, bgrecomp, fgrecomp

COVER = {' ': 0.0, '█': 1.0, '▓': 0.75, '▒': 0.5, '░': 0.25, '▀': 0.5, '▄': 0.5, '▌': 0.5, '▐': 0.5}
_ESCAPE = re.compile('\x1b\\[[0-9;:]*[A-Za-z]')
_kinds = {}


def scene_of(item):
    return getattr(item, 'scene', item)


def kind(active):
    found = _kinds.get(active)
    if found is None:
        if len(_kinds) > 4096:
            _kinds.clear()
        fa, back, ba = alphaparse(active)
        if fa is None and ba is None:
            found = 0
        else:
            own = bgrecomp.search(active) is not None
            found = 2 if (ba is not None and own) or (fa is not None and (back or not own)) else 1
        _kinds[active] = found
    return found


_parsers = []


def _parser():
    if not _parsers:
        _parsers.append(_nat.Parser())
    return _parsers[0]


def _styler(active):
    shape = kind(active)
    return shape, (alphamark.sub('', active) if shape else active)


def clamp(color):
    return tuple(max(0, min(255, int(round(v)))) for v in color)


MIN_REFRESH = 24.0
MAX_REFRESH = 1000.0
FALLBACK_REFRESH = 60.0
SPIN = 0.016 if sys.platform == 'win32' and sys.version_info < (3, 11) else 0.002
MAX_SPIN = 0.02
_detected = []


def valid_refresh(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if MIN_REFRESH <= value <= MAX_REFRESH else None


def _windows_refresh():
    import ctypes
    dc = ctypes.windll.user32.GetDC(0)
    try:
        return ctypes.windll.gdi32.GetDeviceCaps(dc, 116)
    finally:
        ctypes.windll.user32.ReleaseDC(0, dc)


def _macos_refresh():
    import ctypes
    lib = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    lib.CGMainDisplayID.restype = ctypes.c_uint32
    lib.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
    lib.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
    lib.CGDisplayModeGetRefreshRate.argtypes = [ctypes.c_void_p]
    lib.CGDisplayModeGetRefreshRate.restype = ctypes.c_double
    lib.CGDisplayModeRelease.argtypes = [ctypes.c_void_p]
    mode = lib.CGDisplayCopyDisplayMode(lib.CGMainDisplayID())
    if not mode:
        return None
    try:
        return lib.CGDisplayModeGetRefreshRate(mode)
    finally:
        lib.CGDisplayModeRelease(mode)


def _xrandr_refresh():
    exe = shutil.which('xrandr')
    if not exe:
        return None
    out = subprocess.run([exe, '--current'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, timeout=5).stdout.decode('utf-8', 'replace')
    primary = first = None
    current = None
    for line in out.splitlines():
        if line[:1] and not line[:1].isspace():
            current = (' primary ' in line) if ' connected' in line else None
            continue
        if current is None:
            continue
        found = re.search(r'(\d+(?:\.\d+)?)\*', line)
        if found:
            rate = float(found.group(1))
            first = first or rate
            if current:
                primary = primary or rate
            current = None
    return primary or first


def detect_refresh():
    rate = valid_refresh(os.environ.get('TTYENGINE_REFRESH'))
    if rate:
        return rate
    if not _detected:
        if sys.platform == 'win32':
            finders = (_windows_refresh,)
        elif sys.platform == 'darwin':
            finders = (_macos_refresh,)
        else:
            finders = (_xrandr_refresh,)
        found = None
        for finder in finders:
            try:
                found = valid_refresh(finder())
            except Exception:
                found = None
            if found:
                break
        _detected.append(found or FALLBACK_REFRESH)
    return _detected[0]


try:
    from . import _native as _nat
except ImportError:
    _nat = None
if os.environ.get('TTYENGINE_PURE'):
    _nat = None

class _Mirror:
    __slots__ = ('wid', 'key', 'tfs', 'bg', 'lights', 'lit')

    def __init__(self, wid, key, tfs, bg):
        self.lights = ()
        self.lit = False
        self.wid = wid
        self.key = key
        self.tfs = tfs
        self.bg = bg


class Compositor:
    runs = re.compile(b'\x01(?:\x00{0,3}\x01)*')
    sgr = ansi.SGR
    native = True
    GRID_LIMIT = 64

    def __init__(self, no_color=None, vsync=False, refresh=None):
        self.no_color = no_color
        self.vsync = vsync
        self._refresh = None
        self.refresh = refresh
        self._phase = None
        self._spin = SPIN
        self._flush = None
        self._front_list = None
        self._canvas = None
        self._grids = {}
        self._grid_room = 0
        self._front_native = False
        self._mirrors = {}
        self._wids = 0
        self._cool = {}
        self._backoff = {}
        self.width = 0
        self.height = 0
        self.known = {}
        self._extents = {}
        self._culled = set()
        self.envs = {}
        self.layered = {}
        self.glows = {}
        self.styles = {}
        self.bgfound = {}
        self.palettes = {}
        self.glasses = {}
        self.grounds = {}
        self._grounded = 0
        self.emitted = {}
        self.stepped = {}
        self.coloring = {}
        self.region = None
        self.rotated = {}
        self.projected = {}
        self._monochrome = None

    def invalidate(self):
        self._unmirror_all()
        self._front_list = None
        self._front_native = False
        if self._canvas is not None:
            self._canvas.clear_cache()

    @property
    def refresh(self):
        return self._refresh

    @refresh.setter
    def refresh(self, value):
        if value is not None and valid_refresh(value) is None:
            raise ValueError(f'refresh must be between {MIN_REFRESH:g} and {MAX_REFRESH:g} Hz, got {value!r}')
        self._refresh = None if value is None else float(value)

    def refreshrate(self):
        return self._refresh or detect_refresh()

    def _dwm_flush(self):
        if self._flush is None:
            try:
                import ctypes
                self._flush = ctypes.windll.dwmapi.DwmFlush
                self._flush.restype = ctypes.c_long
            except Exception:
                self._flush = False
        if not self._flush:
            return False
        try:
            return self._flush() == 0
        except Exception:
            self._flush = False
            return False

    def vblank(self):
        if not self.vsync:
            return False
        if self._refresh is None and sys.platform == 'win32' and self._dwm_flush():
            return True
        period = 1.0 / self.refreshrate()
        now = time.perf_counter()
        if self._phase is None:
            self._phase = now
            return True
        wait = self._phase + (math.floor((now - self._phase) / period) + 1) * period - now
        if wait > 0:
            deadline = now + wait
            if wait > self._spin:
                asked = wait - self._spin
                time.sleep(asked)
                late = time.perf_counter() - now - asked
                self._spin = max(SPIN, min(MAX_SPIN, max(late * 1.5, self._spin * 0.95)))
            while time.perf_counter() < deadline:
                pass
        return True

    @staticmethod
    def vacate(old, new, bounds):
        ox, oy, ow, oh = old
        nx, ny, nw, nh = new
        tw, th = bounds
        out = [ansi.wrap(ansi.RESET)]
        for y in range(max(0, oy), min(oy + oh, th)):
            a, b = max(0, ox), min(ox + ow, tw)
            if ny <= y < ny + nh:
                segs = ((a, min(b, nx)), (max(a, nx + nw), b))
            else:
                segs = ((a, b),)
            for s, e in segs:
                if s < e:
                    out.append(ansi.wrap(ansi.move(y + 1, s + 1)) + ' ' * (e - s))
        return ''.join(out) if len(out) > 1 else ''

    def stale(self, width, height):
        return self._front_list is None or self.width != width or self.height != height

    @staticmethod
    def bgstyle(color):
        return ansi.bg(int(color[0]), int(color[1]), int(color[2]))

    @staticmethod
    def parse(scene, text, spaces):
        if _nat is not None and type(text) is str and scene.recomp is ansi.SEQUENCE and not ansi.wrapped() and scene.compositor.native:
            made = _parser().parse(text, Compositor.bgstyle(scene.bgcolor), bool(spaces), ansi.RESETS[0], ansi.RESETS[1], ansi.CSI, _styler)
            if made is not None:
                return made
        bg = Compositor.bgstyle(scene.bgcolor)
        rows = []
        for row in text.split('\n'):
            cells = []
            active = ''
            for part in scene.recomp.split(row):
                if not part:
                    continue
                if scene.recomp.match(part):
                    if part in ansi.RESETS:
                        active = ''
                    elif part.startswith(ansi.CSI) and part.endswith('m'):
                        active += part
                    continue
                shape = kind(active)
                if shape == 2:
                    for char in part:
                        cells.append((char, active, True) if spaces or char != ' ' else None)
                    continue
                style = bg + (alphamark.sub('', active) if shape else active)
                for char in part:
                    cells.append((char, style) if spaces or char != ' ' else None)
            runs = []
            glass = []
            at = 0
            for width, group in groupby(cells, key=lambda cell: 0 if cell is None else len(cell)):
                items = list(group)
                if width == 2:
                    runs.append((at, items))
                elif width == 3:
                    glass.append((at, [(cell[0], cell[1]) for cell in items]))
                at += len(items)
            rows.append((len(cells), runs, glass))
        return rows

    def palette(self, style, base, front):
        key = (style, base, front)
        found = self.palettes.get(key)
        if found is None:
            if len(self.palettes) > 4096:
                self.palettes.clear()
            backs = bgrecomp.findall(style)
            fronts = fgrecomp.findall(style)
            found = self.palettes[key] = (
                tuple(int(v) for v in backs[-1]) if backs else base,
                tuple(int(v) for v in fronts[-1]) if fronts else front,
            )
        return found

    def see(self, scene, under, char, active):
        base = tuple(scene.bgcolor)
        front = tuple(scene.fgcolor)
        fa, back, ba = alphaparse(active)
        backs = bgrecomp.findall(active)
        fronts = fgrecomp.findall(active)
        own = bool(backs)
        if char == ' ' and not own:
            return None, None
        if (char == ' ' or (fa is not None and fa <= 0)) and (not own or (ba is not None and ba <= 0)):
            return None, None
        ubg, ufg = self.palette(under[1], base, front)
        cover = COVER.get(under[0], 0.0)
        seen = tuple(ubg[k] + (ufg[k] - ubg[k]) * cover for k in range(3))
        reach = COVER.get(under[0], 0.5)
        glyph = tuple(ubg[k] + (ufg[k] - ubg[k]) * reach for k in range(3))
        if fa is not None and not own and under[0] != ' ' and under[0] not in COVER:
            if char == under[0]:
                glyph = ufg
            elif fa < 0.5:
                tone = tuple(ubg[k] + (ufg[k] - ubg[k]) * (1 - fa) for k in range(3))
                kept = fgrecomp.sub('', bgrecomp.sub('', under[1]))
                return (under[0], self.bgstyle(ubg) + kept + ansi.fg(*clamp(tone))), None
            else:
                glyph = ubg
        if own:
            baked = tuple(int(v) for v in backs[-1])
            ground = baked if ba is None else tuple(baked[k] + (seen[k] - base[k]) * (1 - ba) for k in range(3))
        else:
            baked = None
            ground = seen
        style = self.bgstyle(clamp(ground)) + alphamark.sub('', fgrecomp.sub('', bgrecomp.sub('', active)))
        share = None
        if fronts:
            paint = tuple(int(v) for v in fronts[-1])
            if fa is not None:
                old, new = (base, glyph) if back or not own else (baked, ground)
                paint = tuple(paint[k] + (new[k] - old[k]) * (1 - fa) for k in range(3))
                if back or not own:
                    share = (1 - fa) * (1 - reach)
                    if share <= 0:
                        share = None
            style += ansi.fg(*clamp(paint))
        return (char, style), share

    def glass(self, scene, under, char, active):
        key = (under, char, active, tuple(scene.bgcolor), tuple(scene.fgcolor))
        found = self.glasses.get(key)
        if found is None:
            if len(self.glasses) > 20000:
                self.glasses.clear()
            found = self.glasses[key] = self.see(scene, under, char, active)
        return found

    def seep(self, glow, rest, base, share):
        match = bgrecomp.search(glow)
        if match is None:
            return rest
        goal = [int(v) for v in match.groups()]

        def shift(found):
            old = [int(v) for v in found.groups()]
            return ansi.fg(*clamp(old[k] + (goal[k] - base[k]) * share for k in range(3)))
        return fgrecomp.sub(shift, rest)

    @staticmethod
    def clip(canvas, box, width, height):
        return (
            max(0, box[0]),
            max(0, box[1]),
            min(width, canvas[0], box[0] + box[2]),
            min(height, canvas[1], box[1] + box[3]),
        )

    def tint(self, base, red, green, blue, level):
        key = (base, red, green, blue, level)
        style = self.styles.get(key)
        if style is None:
            if len(self.styles) > 50000:
                self.styles.clear()
            amount = level / 256
            style = self.styles[key] = self.bgstyle((
                max(0, min(255, int(round(base[0] + (red - base[0]) * amount)))),
                max(0, min(255, int(round(base[1] + (green - base[1]) * amount)))),
                max(0, min(255, int(round(base[2] + (blue - base[2]) * amount)))),
            ))
        return style

    def hasbg(self, style):
        found = self.bgfound.get(style)
        if found is None:
            if len(self.bgfound) > 4096:
                self.bgfound.clear()
            found = False
            for match in self.sgr.finditer(style):
                params = match.group(1).split(';')
                i = 0
                while i < len(params):
                    code = int(params[i]) if params[i] else 0
                    if code == 48 or 40 <= code <= 47 or 100 <= code <= 107:
                        found = True
                        break
                    if code == 38:
                        i += 3 if i + 1 < len(params) and params[i + 1] == '5' else 5
                    else:
                        i += 1
                if found:
                    break
            self.bgfound[style] = found
        return found

    def shine(self, scene, back, spans, lit, plain, warm=None):
        bg = self.bgstyle(scene.bgcolor)
        base = tuple(scene.bgcolor)
        groups = {}
        for light, rows in lit:
            gkey = (light._color, light._mix)
            grows = groups.get(gkey)
            if grows is None:
                grows = groups[gkey] = {}
            for y, x, amounts in rows:
                span = spans.get(y)
                if span is None:
                    continue
                lo = max(span[0] - x, 0)
                hi = min(span[1] - x, len(amounts))
                if lo >= hi:
                    continue
                if lo or hi < len(amounts):
                    amounts = amounts[lo:hi]
                start = x + lo
                stop = start + len(amounts)
                entry = grows.get(y)
                if entry is None:
                    entry = grows[y] = [[0.0] * len(back[y]), start, stop]
                else:
                    if start < entry[1]:
                        entry[1] = start
                    if stop > entry[2]:
                        entry[2] = stop
                row = entry[0]
                for xx, amount in enumerate(amounts, start):
                    row[xx] += amount
        ys = set()
        for grows in groups.values():
            ys.update(grows)
        for y in ys:
            line = back[y]
            entries = [(color, mix, grows[y]) for (color, mix), grows in groups.items() if y in grows]
            if len(entries) == 1:
                color, mix, (row, first, last) = entries[0]
                lut = self.styles.get((base, color))
                if lut is None:
                    lut = self.styles[(base, color)] = [None] * 257
                for x in range(first, last):
                    total = row[x]
                    if total <= 0:
                        continue
                    level = int(mix * (total if total < 1.0 else 1.0) * 256 + 0.5)
                    glow = lut[level]
                    if glow is None:
                        glow = lut[level] = self.tint(base, color[0], color[1], color[2], level)
                    char, style = line[x]
                    if style == bg:
                        line[x] = (char, glow)
                    elif style.startswith(bg):
                        rest = style[len(bg):]
                        if not self.hasbg(rest):
                            if warm:
                                entry = warm.get((y, x))
                                if entry is not None and entry[1] == line[x]:
                                    rest = self.seep(glow, rest, base, entry[0])
                            line[x] = (char, glow + rest)
                    elif style == '' or style == plain:
                        line[x] = (char, glow)
                continue
            first = min(e[2][1] for e in entries)
            last = max(e[2][2] for e in entries)
            for x in range(first, last):
                total = mixsum = red = green = blue = 0.0
                for color, mix, (row, a, b) in entries:
                    if a <= x < b:
                        amount = row[x]
                        if amount > 0:
                            total += amount
                            mixsum += amount * mix
                            red += amount * color[0]
                            green += amount * color[1]
                            blue += amount * color[2]
                if total <= 0:
                    continue
                glow = self.tint(base, int(round(red / total)), int(round(green / total)), int(round(blue / total)),
                                 int(mixsum / total * min(1.0, total) * 256 + 0.5))
                char, style = line[x]
                if style == bg:
                    line[x] = (char, glow)
                elif style.startswith(bg):
                    rest = style[len(bg):]
                    if not self.hasbg(rest):
                        if warm:
                            entry = warm.get((y, x))
                            if entry is not None and entry[1] == line[x]:
                                rest = self.seep(glow, rest, base, entry[0])
                        line[x] = (char, glow + rest)
                elif style == '' or style == plain:
                    line[x] = (char, glow)

    def _outside(self, t, camx, camy, xoff, yoff, bounds):
        from .components.transform import transform
        if type(t).state is not transform.state or not t.show:
            return None
        t._stylecheck()
        text = t.vtext
        held = self._extents.get(t)
        if held is None or held[0] is not text:
            lines = _ESCAPE.sub('', text).split('\n')
            held = self._extents[t] = (text, 2 * max(map(len, lines)) + 2, len(lines))
        if t._fixed:
            camx = camy = 0
        p = t._p
        x = int((p[0] + t.vx - camx + 0.5) // 1)
        y = -int((p[1] + t.vy - camy + 0.5) // 1)
        left = x + xoff
        top = y - yoff
        if left < bounds[2] and left + held[1] > bounds[0] and top < bounds[3] and top + held[2] > bounds[1]:
            return None
        return (x, y, '', xoff, yoff)

    def sync(self, items, active, width, height):
        rects = []
        seen = set()
        glowing = set()
        known = self.known
        layered = self.layered
        for w in items:
            sc = scene_of(w)
            live = w in active
            same = False
            if live:
                ir = sc.iround
                camx = ir(sc.camera.transform.x)
                camy = ir(sc.camera.transform.y)
                xoff = sc.view.x
                yoff = (-sc.view.y)
                bgcolor = sc.bgcolor
                lights = sc.lights
                env = (camx, camy, xoff, yoff, bgcolor, sc.fgcolor, sc.ambient,
                       tuple([(id(l), l._version, l.on) for l in lights]) if lights else (),
                       self.clip(sc.canvas, sc.view.region, width, height))
                before = self.envs.get(sc)
                same = before == env
                self.envs[sc] = env
                if not same:
                    layered.pop(sc, None)
                    if before is not None and before[4] != bgcolor:
                        rects.append(self.clip(sc.canvas, sc.view.region, width, height))
            roster = sc._roster()
            tfs = roster[5]
            seen.update(tfs)
            proj = live and sc.projected()
            if not live and sc in self._mirrors:
                self._unmirror(sc)
            if live:
                if proj:
                    sig = self.signature(sc, tfs, env, self.clip(sc.canvas, sc.view.region, width, height))
                    held = self.projected.get(sc)
                    if held is None:
                        for t in tfs:
                            if t.projected:
                                known.pop(t, None)
                        layered.pop(sc, None)
                    if held is None or held[0] != sig:
                        rects.append(self.clip(sc.canvas, sc.view.region, width, height))
                        self.projected[sc] = (sig, None)
                elif sc in self.projected:
                    del self.projected[sc]
                    rects.append(self.clip(sc.canvas, sc.view.region, width, height))
                    layered.pop(sc, None)
            fast = False
            if live:
                mirror = self._mirrors.get(sc)
                if mirror is not None:
                    if (self._store_eligible(sc, live, proj) and mirror.bg == bgcolor
                            and before is not None and before[4:7] == env[4:7]
                            and (mirror.key == roster[0] or self._remap_store(mirror, roster, rects))):
                        mirror.tfs = tfs
                        fast = self._sync_store(sc, mirror, same, camx, camy, xoff, yoff, bgcolor, rects)
                    if fast:
                        self._backoff.pop(sc, None)
                    else:
                        self._unmirror(sc)
                        delay = self._backoff.get(sc, 8)
                        self._cool[sc] = delay
                        self._backoff[sc] = min(delay * 2, 256)
                elif self._cool.get(sc):
                    self._cool[sc] -= 1
            if live:
                bounds = None
                if not fast and not proj and not sc._pinned and not self.roll(sc):
                    if not self._store_eligible(sc, live, proj):
                        bounds = env[-1]
                if bounds is not None:
                    self._culled.add(sc)
                elif sc in self._culled:
                    self._culled.discard(sc)
                    same = False
                for t in (() if fast else tfs):
                    if proj and t.projected:
                        continue
                    state = known.get(t)
                    if state is not None and same and state[4] == t._rev:
                        continue
                    if not t.rtext and (state is None or not state[0][2]):
                        continue
                    if state is None:
                        state = known[t] = [(0, 0, '', 0, 0), None, [], 0, -1, 0]
                        layered.pop(sc, None)
                    current = None
                    if bounds is not None:
                        current = self._outside(t, camx, camy, xoff, yoff, bounds)
                    if current is None:
                        current = t.state(camx, camy, xoff, yoff)
                    else:
                        state[1] = None
                    state[4] = t._rev
                    previous = state[0]
                    z = t.z
                    if z != state[5]:
                        state[5] = z
                        layered.pop(sc, None)
                        if previous[2]:
                            x, y, _, xo, yo = previous
                            rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
                    if previous == current:
                        if state[1] is not None and state[1] != (current[2], t.spaces, bgcolor):
                            layered.pop(sc, None)
                        continue
                    if previous[2]:
                        x, y, _, xo, yo = previous
                        rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
                    if current[2]:
                        key = (current[2], t.spaces, bgcolor)
                        if state[1] != key:
                            state[1] = key
                            state[2] = self.parse(sc, current[2], t.spaces)
                            state[3] = max(row[0] for row in state[2])
                        x, y, _, xo, yo = current
                        rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
                    state[0] = current
                    cache = layered.get(sc)
                    if cache is not None:
                        if bool(previous[2]) != bool(current[2]):
                            del layered[sc]
                        elif current[2]:
                            slot = cache[2].get(t)
                            if slot is None:
                                del layered[sc]
                            else:
                                cache[1][slot] = (x + xo, y - yo, state[2])
            if live:
                view = self.clip(sc.canvas, sc.view.region, width, height)
                cam = _projection.Projector(sc, view) if proj else None
                for light in sc.lights:
                    if not light.glowing():
                        continue
                    if proj:
                        found, rows = light.halo(cam, view)
                        if found is None:
                            continue
                        key = (found, bgcolor)
                    else:
                        key = (light.glowkey(camx, camy, xoff, yoff, view), bgcolor)
                    glowing.add(light)
                    previous = self.glows.get(light)
                    if previous is None or previous[0] != key:
                        if previous is not None:
                            rects.append(previous[1])
                        if proj:
                            box = (min([x for _, x, _ in rows]), min([y for y, _, _ in rows]),
                                   max([x + len(a) for _, x, a in rows]), max([y for y, _, _ in rows]) + 1) if rows else (view[0], view[1], view[0], view[1])
                        else:
                            box = light.glowbox(camx, camy, xoff, yoff, view)
                        rects.append(box)
                        self.glows[light] = (key, box)
            else:
                glowing.update(light for light in sc.lights if light in self.glows)
        for light in [light for light in self.glows if light not in glowing]:
            rects.append(self.glows.pop(light)[1])
        if not seen.issuperset(known):
            for t in [t for t in known if t not in seen]:
                state = known.pop(t)
                self._extents.pop(t, None)
                if state[0][2]:
                    x, y, _, xo, yo = state[0]
                    rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
            layered.clear()
        return rects

    def layers(self, items, width, height, autobg):
        layers = []
        for w in items:
            sc = scene_of(w)
            view = self.clip(sc.canvas, sc.view.region, width, height)
            ext = self.extent(sc, view) if self.roll(sc) else view
            bg = self.bgstyle(sc.bgcolor) if autobg and getattr(w, 'autobg', True) else None
            roster = sc._roster()
            mirror = self._mirrors.get(sc)
            lit = []
            if view[0] < view[2] and view[1] < view[3]:
                if sc.projected():
                    cam = _projection.Projector(sc, view)
                    for light in sc.lights:
                        if light.glowing():
                            rows = light.halo(cam, view)[1]
                            if rows:
                                lit.append((light, rows))
                else:
                    camx = sc.iround(sc.camera.transform.x)
                    camy = sc.iround(sc.camera.transform.y)
                    for light in sc.lights:
                        if light.glowing():
                            rows = light.glowrows(camx, camy, sc.view.x, (-sc.view.y), ext)
                            if rows:
                                lit.append((light, rows))
            if mirror is not None:
                layers.append((view, ext, bg, mirror, sc, lit))
                continue
            cache = self.layered.get(sc)
            if cache is None or cache[0] != roster[0] or cache[3] != sc.bgcolor:
                sprites = []
                slot = {}
                for t in sorted(roster[5], key=lambda t: t.z):
                    state = self.known.get(t)
                    if state is None or not state[0][2]:
                        continue
                    key = (state[0][2], t.spaces, sc.bgcolor)
                    if state[1] != key:
                        state[1] = key
                        state[2] = self.parse(sc, state[0][2], t.spaces)
                        state[3] = max(row[0] for row in state[2])
                    x, y, _, xo, yo = state[0]
                    slot[t] = len(sprites)
                    sprites.append((x + xo, y - yo, state[2]))
                    state[5] = t.z
                cache = self.layered[sc] = (roster[0], sprites, slot, sc.bgcolor)
            sprites = cache[1]
            if sc.projected():
                held = self.projected.get(sc)
                if held is None or held[1] is None:
                    sig = held[0] if held is not None else None
                    held = self.projected[sc] = (sig, self.raster(sc, roster[5], view, bg))
                sprites = held[1] + sprites
            layers.append((view, ext, bg, sprites, sc, lit))
        return layers

    def paint(self, back, spans, view, bg, sprites, sc, lit, plain, top, bottom, right):
        vx0, vy0, vx1, vy1 = view
        warm = {}
        if bg is not None:
            cell = (' ', bg)
            for y in range(vy0 if vy0 > top else top, vy1 if vy1 < bottom else bottom):
                span = spans.get(y)
                if span is None:
                    continue
                a = span[0]
                if vx0 > a:
                    a = vx0
                b = span[1]
                if vx1 < b:
                    b = vx1
                if a < b:
                    back[y][a:b] = [cell] * (b - a)
        if lit and any(row[2] for _, _, grid in sprites for row in grid):
            self.shine(sc, back, spans, lit, plain)
        for x, y, grid in sprites:
            if y >= bottom or y + len(grid) <= top or x >= right:
                continue
            for i, (rowwidth, runs, glass) in enumerate(grid):
                ry = y + i
                if ry < vy0 or ry >= vy1:
                    continue
                span = spans.get(ry)
                if span is None:
                    continue
                a = span[0]
                if vx0 > a:
                    a = vx0
                if x > a:
                    a = x
                b = span[1]
                if vx1 < b:
                    b = vx1
                edge = x + rowwidth
                if edge < b:
                    b = edge
                if a >= b:
                    continue
                line = back[ry]
                for offset, cells in runs:
                    start = x + offset
                    s = start if start > a else a
                    end = start + len(cells)
                    e = end if end < b else b
                    if s < e:
                        line[s:e] = cells[s - start:e - start]
                for offset, cells in glass:
                    start = x + offset
                    s = start if start > a else a
                    end = start + len(cells)
                    e = end if end < b else b
                    for xx in range(s, e):
                        char, active = cells[xx - x - offset]
                        cell, share = self.glass(sc, line[xx], char, active)
                        if cell is not None:
                            line[xx] = cell
                            if share is not None:
                                warm[(ry, xx)] = (share, cell)
        if lit:
            self.shine(sc, back, spans, lit, plain, warm)

    @staticmethod
    def roll(sc):
        return 0.0 if sc.projected() else sc.camera.transform.rotation % 360.0

    @staticmethod
    def signature(sc, tfs, env, view):
        return (env, view, sc.camera.transform.rotation, tuple(sorted(sc.camera.transform._turns.items())), sc.camera.lens.perspective, sc.camera.lens.zoom, tuple(sc.camera.transform._p[2:]), sc.aspect,
                sc.camera.lens.far, sc.camera.lens.near, sc.fog.distance, sc.fog.start, sc.fog.color,
                tuple([(t, t._rev, tuple(t._p)) for t in tfs if t.projected]))

    def raster(self, sc, tfs, view, bg):
        if view[0] >= view[2] or view[1] >= view[3]:
            return []
        cam = _projection.Projector(sc, view)
        buf = _projection.depthbuffer(cam)
        shaded = bool(sc.lights) or sc.ambient < 1
        faced = any(l.on and l.faces for l in sc.lights)
        for t in sorted(tfs, key=lambda t: t.z):
            if not t.projected or not t.show:
                continue
            self.drawn(sc, t, cam, buf, shaded, faced)
        found = buf.text(_fog.fader(sc) if cam.fog else None)
        if not found:
            return []
        grid = self.parse(sc, found, False)
        return [(view[0], view[1], grid)]

    def drawn(self, sc, t, cam, buf, shaded, faced=False):
        fr = _spatial.frame(cam, t)
        if not fr.layers:
            return
        step = fr.steps[0] if fr.steps else 1
        axis = fr.axes[0] if fr.axes else None
        if len(fr.axes) < 2:
            self.meshed(sc, t, cam, buf, fr, fr.layers, axis, step, fr.base, shaded, faced)
            return
        groups = {}
        for offset, plane in fr.layers:
            rest = tuple([offset[ax] if ax < len(offset) else 0 for ax in fr.axes[1:]])
            groups.setdefault(rest, []).append((offset, plane))
        for rest, layers in sorted(groups.items()):
            base = list(fr.base)
            for value, vec in zip(rest, fr.q[1:]):
                base = [b + value * v for b, v in zip(base, vec)]
            self.meshed(sc, t, cam, buf, fr, layers, axis, step, base, shaded, faced)

    def meshed(self, sc, t, cam, buf, fr, layers, axis, step, base, shaded, faced):
        found = _spatial.mesh(layers, axis, step)
        held = fr.base
        fr.base = base
        try:
            if not _spatial.visible(cam, fr, found):
                return
            faces = _spatial.quads(cam, fr, found)
        finally:
            fr.base = held
        native = self.native and getattr(_nat, 'raster_voxels', None)
        draw = native or _spatial.raster
        hits = draw(faces, cam.cx, cam.cy, cam.a, cam.zoom, cam.f, cam.near, cam.far, cam.view)
        if not hits:
            return
        planes = [plane for _, plane in layers]
        restyle = (t._sprite is not None or bool(fr.spun)) and any(v is not None for v in (t._fg, t._bg, t._alpha, t._bgalpha))
        if restyle:
            t._stylecheck()
            planes = [{spot: (char, t._styled(style)) for spot, (char, style) in plane.items()} for plane in planes]
        styled = list(planes)
        if shaded:
            flat = faced and not fr.spun and not t.rotation % 360 and t._flip is None
            pivot = fr.pivot if fr.spun else (t.parts()[1] if flat else None)
            for number, (offset, plane) in enumerate(layers):
                origin = list(t._p)
                if not fr.spun:
                    origin[0] += t.vx
                    origin[1] += t.vy
                for k, value in enumerate(offset):
                    origin[k] += value
                place = None
                if fr.spun:
                    place = self.placer(sc, t, origin, offset, pivot, fr.spun, faced)
                elif flat and t._sprite is not None:
                    place = self.placer(sc, t, origin, offset, pivot, [], True)
                if t._sprite is not None or fr.spun:
                    planes[number] = self.shade(sc, t, styled[number], origin, place)
        keys = found.keys
        cells = {}
        for hit in hits:
            index = hit[3]
            if index not in cells:
                number, spot = keys[index]
                cells[index] = planes[number].get(spot) or styled[number][spot]
        buf.put(hits, cells)

    @staticmethod
    def placer(sc, t, origin, offset, pivot, spun, faced):
        a = sc.aspect or 0.5
        n = len(t._p)
        pc, pr, mid = pivot
        held = t._sprite
        centre = [origin[0] + pc, origin[1] - pr] + [0] * (n - 2)
        local = [(0.5 - pc) * a, pr - 0.5] + [0.0] * (n - 2)
        for k in range(2, n):
            centre[k] = mid[k - 2] if k - 2 < len(mid) else 0
            local[k] = (origin[k] if k < len(origin) else 0) - centre[k]
        moved = _projection.spin(local, spun)
        base = [centre[0] * a + moved[0]] + [centre[k] + moved[k] for k in range(1, n)]
        dc = _projection.spin([a] + [0.0] * (n - 1), spun)
        dr = _projection.spin([0.0, -1.0] + [0.0] * (n - 2), spun)
        found = None
        path = ()
        axis = 2
        if faced and held is not None:
            found = _surface.normals(held, a)
            axis = held.axes[0]
            path = tuple([int(round((offset[ax] if ax < len(offset) else 0) / step))
                          for ax, step in zip(held.axes, held.steps)])
        turned = {}

        def place(ci, ri):
            x = (base[0] + ci * dc[0] + ri * dr[0]) / a
            y = base[1] + ci * dc[1] + ri * dr[1]
            extra = tuple([base[k] + ci * dc[k] + ri * dr[k] for k in range(2, n)])
            normal = None
            if found is not None:
                v = found.get((ci, ri) + path)
                if v is not None:
                    normal = turned.get(v)
                    if normal is None:
                        vec = [0.0] * n
                        vec[0] = v[0]
                        vec[1] = v[1]
                        vec[axis] = v[2]
                        vec = _projection.spin(vec, spun)
                        normal = turned[v] = (vec[0], vec[1], vec[2] if n > 2 else 0.0, v[3])
            return x, y, extra, normal
        return place

    @staticmethod
    def shade(sc, t, plane, origin, place=None):
        from .components.light import light
        if not plane:
            return plane
        width = max(c for c, _ in plane) + 1
        rows = [[None] * width for _ in range(max(r for _, r in plane) + 1)]
        for (c, r), cell in plane.items():
            rows[r][c] = cell
        text = _cells.build(rows)
        found = light.shade(sc, t.obj, text, tuple(origin[2:]), place)
        if found is text:
            return plane
        lit = {}
        for r, row in enumerate(_cells.parse(found)):
            for c, cell in enumerate(row):
                if (c, r) in plane:
                    lit[c, r] = cell
        return lit

    @staticmethod
    def extent(sc, view):
        aspect = sc.aspect or 0.5
        cx = (view[0] + view[2]) / 2
        cy = (view[1] + view[3]) / 2
        radius = math.hypot((view[2] - view[0]) / 2 * aspect, (view[3] - view[1]) / 2)
        rx = int(math.ceil(radius / aspect))
        ry = int(math.ceil(radius))
        return (int(math.floor(cx)) - rx, int(math.floor(cy)) - ry, int(math.ceil(cx)) + rx, int(math.ceil(cy)) + ry)

    @staticmethod
    def turn(back, local, spans, view, ext, sc, angle, clear):
        vx0, vy0, vx1, vy1 = view
        ex0, ey0, ex1, ey1 = ext
        aspect = sc.aspect or 0.5
        rad = math.radians(angle)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        cx = (vx0 + vx1) / 2
        cy = (vy0 + vy1) / 2
        ew = ex1 - ex0
        eh = ey1 - ey0
        floor = math.floor
        dxs = [(x + 0.5 - cx) * aspect for x in range(vx0, vx1)]
        dxc = [d * cos_a for d in dxs]
        dxn = [d * sin_a for d in dxs]
        for y, (lo, hi) in spans.items():
            if y < vy0 or y >= vy1:
                continue
            a = max(lo, vx0)
            b = min(hi, vx1)
            if a >= b:
                continue
            line = back[y]
            dy = y + 0.5 - cy
            ys = dy * sin_a
            yc = dy * cos_a
            for x in range(a, b):
                i = x - vx0
                sx = floor((dxc[i] - ys) / aspect + cx) - ex0
                sy = floor(dxn[i] + yc + cy) - ey0
                if sx < 0 or sx >= ew or sy < 0 or sy >= eh:
                    continue
                cell = local[sy][sx]
                if cell is not clear:
                    line[x] = cell

    def emit(self, style, plain):
        key = (style, plain)
        found = self.emitted.get(key)
        if found is None:
            if len(self.emitted) > 50000:
                self.emitted.clear()
            found = self.emitted[key] = ansi.wrap(ansi.RESET) + ansi.wrap_all(ansi.strip_color(style) if plain else ansi.collapse_color(style))
        return found

    def colors(self, style, plain):
        key = (style, plain)
        found = self.coloring.get(key, False)
        if found is False:
            if len(self.coloring) > 50000:
                self.coloring.clear()
            text = ansi.strip_color(style) if plain else ansi.collapse_color(style)
            found = self.coloring[key] = ansi.color_state(text)
        return found

    def step(self, old, style, plain):
        if len(self.stepped) > 50000:
            self.stepped.clear()
        before = self.colors(old, plain)
        after = self.colors(style, plain)
        found = self.emit(style, plain)
        if before is not None and after is not None:
            short = ansi.color_step(before, after)
            if len(short) < len(found):
                found = short
        self.stepped[(old, style, plain)] = found
        return found

    @property
    def front(self):
        if self._front_native:
            self._leave_native()
        return self._front_list

    @front.setter
    def front(self, value):
        self._front_list = value
        self._front_native = False

    def _ensure_canvas(self):
        if self._canvas is None:
            self._canvas = _nat.Canvas(self._stepper, self._ground, self._veil, self._halo, ansi.CSI, ansi.RESET)
        return self._canvas

    def _grid_handle(self, grid):
        entry = self._grids.get(id(grid))
        if entry is None or entry[0] is not grid:
            entry = self._grids[id(grid)] = (grid, self._canvas.compile(grid))
        return entry[1]

    def _sweep_grids(self, layers):
        live = {id(state[2]) for state in self.known.values()}
        for layer in layers:
            if not isinstance(layer[3], _Mirror):
                live.update([id(sprite[2]) for sprite in layer[3]])
        grids = self._grids
        for key in [k for k in grids if k not in live]:
            self._canvas.drop_grid(grids.pop(key)[1])
        self._grid_room = 2 * len(grids)

    def _unmirror(self, sc):
        mirror = self._mirrors.pop(sc, None)
        if mirror is None:
            return
        canvas = self._canvas
        known = self.known
        for t, (px, py, xo, yo) in zip(mirror.tfs, canvas.store_dump(mirror.wid)):
            state = known.get(t)
            if state is not None:
                state[0] = (px, py, state[0][2], xo, yo)
        canvas.store_drop(mirror.wid)
        self.layered.pop(sc, None)

    def _unmirror_all(self):
        for sc in list(self._mirrors):
            self._unmirror(sc)

    def _mirror_rec(self, mirror, t, state):
        p = t._p
        text = state[0][2]
        handle = self._grid_handle(state[2]) if text else None
        return (p[0] + t.vx, p[1] + t.vy, state[3], len(state[2]), state[0][3], state[0][4],
                state[5], handle, state[4], state[0][0], state[0][1], self._lit_extent(t) if mirror.lit else (-1, 0))

    @staticmethod
    def _lit_extent(t):
        text = t.vtext if t.show else ''
        if not text:
            return -1, 0
        cached = t._litsize
        if cached is not None and cached[0] is text:
            return cached[1], cached[2]
        lines = text.split('\n')
        return 2 * max(map(len, lines)), len(lines)

    @staticmethod
    def _light_boxes(sc):
        found = []
        for light in sc.lights:
            if not light.on:
                continue
            if light._occ is None:
                light._prepare()
            lx, ly = light._origin
            span = light._radius + light._length / 2
            reach = span / light.t.aspect + 1
            found.append((id(light), light._version, (lx - reach, lx + reach, ly - span - 1, ly + span + 1)))
        return tuple(found)

    @staticmethod
    def _light_damage(before, after):
        old = {entry[0]: entry for entry in before}
        new = {entry[0]: entry for entry in after}
        if [entry[0] for entry in before if entry[0] in new] != [entry[0] for entry in after if entry[0] in old]:
            return None
        return ([entry[2] for entry in before if new.get(entry[0]) != entry]
                + [entry[2] for entry in after if old.get(entry[0]) != entry])

    def _mirror_build(self, sc, roster):
        known = self.known
        tfs = roster[5]
        if len(tfs) < 32:
            return
        self._wids += 1
        mirror = _Mirror(self._wids, roster[0], tfs, sc.bgcolor)
        mirror.lit = bool(sc.lights)
        recs = []
        for t in tfs:
            state = known.get(t)
            if state is None or not state[0][2]:
                recs.append((0.0, 0.0, 0, 0, 0, 0, state[5] if state is not None else 0, None, t._rev, 0, 0, (-1, 0)))
            elif state[4] != t._rev:
                self._canvas.store_drop(mirror.wid)
                return
            else:
                recs.append(self._mirror_rec(mirror, t, state))
        mirror.lights = self._light_boxes(sc)
        self._canvas.store_build(mirror.wid, recs)
        self._mirrors[sc] = mirror

    def _store_eligible(self, sc, live, proj):
        return (_nat is not None and self.native and live and not proj
                and all(not l.on or l._affect is None or hasattr(l._affect, 'transform') for l in sc.lights)
                and not self.roll(sc) and not ansi.wrapped() and not sc._pinned)

    def _remap_store(self, mirror, roster, rects):
        tfs = roster[5]
        held = {t: i for i, t in enumerate(mirror.tfs)}
        sources = [held.get(t, -1) for t in tfs]
        dropped = self._canvas.store_remap(mirror.wid, sources)
        if dropped is None:
            return False
        for t, source in zip(tfs, sources):
            if source < 0:
                self.known.pop(t, None)
        rects.extend(dropped)
        mirror.key = roster[0]
        mirror.tfs = tfs
        return True

    def _sync_store(self, sc, mirror, same, camx, camy, xoff, yoff, bgcolor, rects):
        canvas = self._canvas
        tfs = mirror.tfs
        changed = canvas.store_poll(mirror.wid, tfs)
        if changed is None or len(changed) * 4 > len(tfs):
            return False
        if not same:
            lights = self._light_boxes(sc)
            if lights and not mirror.lit:
                return False
            if lights != mirror.lights:
                damage = self._light_damage(mirror.lights, lights)
                if damage is None:
                    return False
                mirror.lights = lights
                if damage:
                    changed = sorted(set(changed).union(canvas.store_lit(mirror.wid, damage)))
                    if len(changed) * 2 > len(tfs):
                        return False
            rects.extend(canvas.store_shift(mirror.wid, camx, camy, xoff, yoff))
        known = self.known
        wid = mirror.wid
        move = canvas.store_move if not mirror.lit and not sc.lights and sc.ambient >= 1 else None
        for idx in changed:
            t = tfs[idx]
            state = known.get(t)
            if move is not None and state is not None:
                found = move(wid, idx, t, state, camx, camy, xoff, yoff, bgcolor)
                if found is not None:
                    rects.extend(found)
                    continue
            if state is None:
                if not t.rtext:
                    canvas.store_update(wid, idx, 0.0, 0.0, 0, 0, 0, 0, 0, None, t._rev, 0, 0, -1, 0)
                    continue
                state = known[t] = [(0, 0, '', 0, 0), None, [], 0, -1, 0]
            else:
                px, py, pxo, pyo = canvas.store_get(wid, idx)
                state[0] = (px, py, state[0][2], pxo, pyo)
                if not t.rtext and not state[0][2]:
                    canvas.store_update(wid, idx, 0.0, 0.0, 0, 0, 0, 0, state[5], None, t._rev, 0, 0, -1, 0)
                    continue
            current = t.state(camx, camy, xoff, yoff)
            state[4] = t._rev
            previous = state[0]
            z = t.z
            if z != state[5]:
                state[5] = z
                if previous[2]:
                    x, y, _, xo, yo = previous
                    rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
            if previous != current:
                if previous[2]:
                    x, y, _, xo, yo = previous
                    rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
                if current[2]:
                    key = (current[2], t.spaces, bgcolor)
                    if state[1] != key:
                        state[1] = key
                        state[2] = self.parse(sc, current[2], t.spaces)
                        state[3] = max(row[0] for row in state[2])
                    x, y, _, xo, yo = current
                    rects.append((x + xo, y - yo, x + xo + state[3], y - yo + len(state[2])))
                state[0] = current
            elif current[2] and state[1] != (current[2], t.spaces, bgcolor):
                key = (current[2], t.spaces, bgcolor)
                state[1] = key
                state[2] = self.parse(sc, current[2], t.spaces)
                state[3] = max(row[0] for row in state[2])
            rec = self._mirror_rec(mirror, t, state)
            canvas.store_update(wid, idx, *rec[:-1], *rec[-1])
        return True

    def _stepper(self, old, style, plain):
        if old is None:
            return self.emit(style, plain)
        found = self.stepped.get((old, style, plain))
        return found if found is not None else self.step(old, style, plain)

    def _ground(self, scene):
        key = (tuple(scene.bgcolor), tuple(scene.fgcolor))
        found = self.grounds.get(key)
        if found is None:
            if len(self.grounds) > 4096:
                self.grounds.clear()
            self._grounded += 1
            found = self.grounds[key] = self._grounded
        return found

    def _veil(self, scene, under, style, char, active):
        return self.glass(scene, (under, style), char, active)

    def _halo(self, scene, style, red, green, blue, level, share):
        base = tuple(scene.bgcolor)
        bg = self.bgstyle(scene.bgcolor)
        glow = self.tint(base, red, green, blue, level)
        if style == bg:
            return glow
        if style.startswith(bg):
            rest = style[len(bg):]
            if self.hasbg(rest):
                return None
            if share is not None:
                rest = self.seep(glow, rest, base, share)
            return glow + rest
        if style == '':
            return glow
        return None

    def _leave_native(self):
        if self._front_native:
            self._front_list = self._canvas.dump_front()
            self._front_native = False

    def _pack(self, layers):
        canvas = self._canvas
        grids = self._grids
        packed = []
        for view, ext, bg, sprites, sc, lit in layers:
            if self.roll(sc):
                return None
            halo = []
            for light, rows in lit:
                color = light._color
                mix = light._mix
                if (len(color) != 3 or any(type(v) is not int for v in color) or type(mix) not in (int, float)
                        or not 0 <= mix <= 1):
                    return None
                halo.append((color[0], color[1], color[2], float(mix), rows))
            if isinstance(sprites, _Mirror):
                packed.append((view, bg, [], sprites.wid, sc, halo))
                continue
            packed.append((view, bg, [(x, y, self._grid_handle(grid)) for x, y, grid in sprites], None, sc, halo))
        return packed

    def _native_frame(self, items, rects, width, height, regx, regy, outer, autobg, plain):
        if _nat is None or not self.native or ansi.wrapped():
            if self._front_native:
                self._leave_native()
            return None, None
        if not any(x0 < x1 and y0 < y1 and x0 < width and x1 > 0 and y0 < height and y1 > 0 for x0, y0, x1, y1 in rects):
            return '', None
        self._ensure_canvas()
        layers = list(self.layers(items, width, height, autobg))
        packed = self._pack(layers)
        if packed is None:
            self._leave_native()
            if self._mirrors:
                self._unmirror_all()
                layers = list(self.layers(items, width, height, autobg))
            return None, layers
        for view, ext, bg, sprites, sc, lit in layers:
            if (sc not in self._mirrors and not self._cool.get(sc) and not isinstance(sprites, _Mirror)
                    and sc in self.envs and self._store_eligible(sc, True, sc.projected())):
                self._mirror_build(sc, sc._roster())
        if not self._front_native:
            self._canvas.load_front(self._front_list, width, height)
            self._front_native = True
        if len(self._grids) > max(self.GRID_LIMIT, self._grid_room):
            self._sweep_grids(layers)
        base = self.bgstyle(outer) if outer is not None else ''
        return self._canvas.compose(rects, packed, regx, regy, base, plain), None

    def compose(self, items, active, region, bounds, outer, autobg):
        regx, regy, width, height = region
        plain = ansi.monochrome(self.no_color)
        if plain != self._monochrome:
            self._monochrome = plain
            self.invalidate()
        rects = self.sync(items, active, width, height)
        prefix = ''
        moved = self.region is not None and self.region != region
        if moved:
            prefix = self.vacate(self.region, region, bounds)
        self.region = region
        if moved or self.stale(width, height):
            self._front_list = [[None] * width for _ in range(height)]
            self._front_native = False
            self.width = width
            self.height = height
            rects = [(0, 0, width, height)]
        dirty = bool(rects)
        for w in items:
            sc = scene_of(w)
            if w not in active:
                continue
            angle = self.roll(sc)
            previous = self.rotated.get(sc)
            if not angle and previous is None:
                continue
            view = self.clip(sc.canvas, sc.view.region, width, height)
            key = (angle, sc.aspect, view)
            if key != previous or dirty:
                rects.append(view)
            if angle:
                self.rotated[sc] = key
            else:
                del self.rotated[sc]
        done, layers_now = self._native_frame(items, rects, width, height, regx, regy, outer, autobg, plain)
        if done is not None:
            return prefix + done
        spans = {}
        for x0, y0, x1, y1 in rects:
            if x0 < 0:
                x0 = 0
            if y0 < 0:
                y0 = 0
            if x1 > width:
                x1 = width
            if y1 > height:
                y1 = height
            if x0 >= x1 or y0 >= y1:
                continue
            for y in range(y0, y1):
                span = spans.get(y)
                if span is None:
                    spans[y] = [x0, x1]
                else:
                    if x0 < span[0]: span[0] = x0
                    if x1 > span[1]: span[1] = x1
        if not spans:
            return prefix
        top = min(spans)
        bottom = max(spans) + 1
        right = max(s[1] for s in spans.values())
        base = (' ', self.bgstyle(outer) if outer is not None else '')
        back = {y: [base] * width for y in spans}
        clear = (' ', base[1])
        for view, ext, bg, sprites, sc, lit in (layers_now if layers_now is not None else self.layers(items, width, height, autobg)):
            angle = self.roll(sc)
            if angle and view[0] < view[2] and view[1] < view[3]:
                ex0, ey0, ex1, ey1 = ext
                ew = ex1 - ex0
                eh = ey1 - ey0
                local = {y: [clear] * ew for y in range(eh)}
                full = {y: [0, ew] for y in range(eh)}
                moved_sprites = [(x - ex0, y - ey0, grid) for x, y, grid in sprites]
                moved_lit = [(light, [(y - ey0, x - ex0, amounts) for y, x, amounts in rows]) for light, rows in lit]
                self.paint(local, full, (0, 0, ew, eh), bg, moved_sprites, sc, moved_lit, base[1], 0, eh, ew)
                self.turn(back, local, spans, view, ext, sc, angle, clear)
            else:
                self.paint(back, spans, view, bg, sprites, sc, lit, base[1], top, bottom, right)
        front = self.front
        out = []
        style = None
        wrap = ansi.wrap
        stepped = None if ansi.wrapped() else self.stepped
        for y in sorted(spans):
            lo, hi = spans[y]
            new = back[y][lo:hi]
            old = front[y][lo:hi]
            if new == old:
                continue
            mask = bytes(map(ne, new, old))
            for run in self.runs.finditer(mask):
                start, end = run.span()
                out.append(wrap(ansi.move(regy + y + 1, regx + lo + start + 1)))
                for cellstyle, group in groupby(new[start:end], key=itemgetter(1)):
                    if cellstyle != style:
                        if stepped is None or style is None:
                            out.append(self.emit(cellstyle, plain))
                        else:
                            found = stepped.get((style, cellstyle, plain))
                            out.append(found if found is not None else self.step(style, cellstyle, plain))
                        style = cellstyle
                    out.append(''.join([cell[0] for cell in group]))
                front[y][lo + start:lo + end] = new[start:end]
        if not out:
            return prefix
        out.append(wrap(ansi.RESET))
        return prefix + ''.join(out)

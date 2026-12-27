import math
import os
import random
import re
import socket
import struct
import time

from . import ansi
from . import cells as _cells
from . import loading as _loading
from . import sprite as _sprite
from . import mouselock

SOURCES = ('auto', 'terminal', 'gpm', 'evdev', 'keys')
EFFECTS = ('pulse', 'blink', 'flicker', 'rainbow')
SHAPES = {
    'block': ('█', (0, 0)),
    'arrow': ('▲', (0, 0)),
    'cross': (' │ \n─┼─\n │ ', (1, 1)),
    'pointer': ('█▄\n██▀\n▀ ▀', (0, 0)),
}
KEYS = {
    'up': ('up',), 'down': ('down',), 'left': ('left',), 'right': ('right',),
    'click': ('space',), 'rightclick': (), 'middleclick': (), 'wheelup': (), 'wheeldown': (),
}
_DIRECTIONS = {'up': (0, -1), 'down': (0, 1), 'left': (-1, 0), 'right': (1, 0)}
_BUTTONKEYS = {'click': 0, 'middleclick': 1, 'rightclick': 2}
_GPM_EVENT = struct.Struct('=BBHhhhhiiihh')
_GPM_MOVE, _GPM_DRAG, _GPM_DOWN, _GPM_UP = 1, 2, 4, 8
_GPM_BUTTONS = ((4, 0), (2, 1), (1, 2))


def _console():
    try:
        found = re.match(r'/dev/tty(\d+)$', os.ttyname(0))
    except (OSError, AttributeError):
        return None
    return int(found.group(1)) if found else None


def ttyactive():
    console = _console()
    if console is None:
        return False
    try:
        with open('/sys/class/tty/tty0/active') as found:
            return found.read().strip() == 'tty%d' % console
    except OSError:
        return False


class _Gpm:
    def __init__(self, path='/dev/gpmctl', console=None):
        console = _console() if console is None else console
        if console is None or not hasattr(socket, 'AF_UNIX'):
            raise OSError('gpm needs a Linux virtual console')
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.sock.connect(path)
            self.sock.sendall(struct.pack('=HHHHii', 0xFFFF, 0, 0, 0xFFFF, os.getpid(), console))
            self.sock.setblocking(False)
        except OSError:
            self.sock.close()
            raise
        self.data = b''
        self.closed = False

    def poll(self):
        while not self.closed:
            try:
                chunk = self.sock.recv(4096)
            except BlockingIOError:
                break
            except OSError:
                chunk = b''
            if not chunk:
                self.close()
                break
            self.data += chunk
        events = []
        size = _GPM_EVENT.size
        while len(self.data) >= size:
            buttons, _, _, dx, dy, x, y, kind, _, _, _, wdy = _GPM_EVENT.unpack(self.data[:size])
            self.data = self.data[size:]
            if wdy:
                events.append(('wheel', 1 if wdy > 0 else -1))
            if kind & (_GPM_MOVE | _GPM_DRAG):
                events.append(('motion', (dx, dy, x - 1, y - 1)))
            if kind & (_GPM_DOWN | _GPM_UP):
                for bit, button in _GPM_BUTTONS:
                    if buttons & bit:
                        events.append(('click' if kind & _GPM_DOWN else 'release', button))
        return events

    def close(self):
        if not self.closed:
            self.closed = True
            self.sock.close()


class _Mice:
    def __init__(self):
        self.driver = mouselock._Evdev()

    def poll(self):
        dx, dy = self.driver.poll()
        events = []
        if dx or dy:
            width, height = mouselock.cellsize()
            events.append(('motion', (dx / width, dy / height, None, None)))
        events += self.driver.events
        del self.driver.events[:]
        return events

    def close(self):
        for fd in self.driver.fds:
            os.close(fd)
        del self.driver.fds[:]


def _open(source):
    if source not in SOURCES:
        raise ValueError('source must be one of: ' + ', '.join(SOURCES))
    if source in ('terminal', 'keys'):
        return source, None
    if source == 'auto' and _console() is None:
        return 'terminal', None
    for name, kind in (('gpm', _Gpm), ('evdev', _Mice)):
        if source not in ('auto', name):
            continue
        try:
            return name, kind()
        except (OSError, AttributeError, ValueError):
            if source == name:
                raise RuntimeError('cursor source %r is unavailable' % name)
    return 'terminal', None


class Cursor:
    def __init__(self, inp, shape='block', anchor=None, color=(255, 255, 0), background=None,
                 effects=('pulse',), rate=1.5, size=1, sensitivity=1.0, position=None,
                 visible=True, hidelocked=False, keys=None, keyspeed=20.0, keyaccel=2.0, keydelay=0.2, source='auto'):
        self._inp = inp
        self._bounds = self._screen()
        self._x = self._y = 0.0
        self.shape, self.anchor = shape, anchor
        self.color, self.background = color, background
        self.effects, self.rate = effects, rate
        self.size = size
        self.sensitivity = sensitivity
        self.visible = visible
        self.hidelocked = hidelocked
        self.keyspeed, self.keyaccel, self.keydelay = keyspeed, keyaccel, keydelay
        self.keys = dict(KEYS)
        if keys is False:
            self.keys = {}
        elif keys:
            self.bind(**keys)
        self._pressed = {}
        self._clicking = {}
        self._clock = None
        self._report_last = None
        self._drawn = {}
        self._region = None
        left, top, width, height = self._bounds
        self._place(*(position or (left + width // 2, top + height // 2)))
        self._detached = position is not None
        self.source, self._device = _open(source)

    def _screen(self):
        term = self._inp.term
        return (0, 0, getattr(term, 'width', 80), getattr(term, 'height', 24))

    @property
    def x(self):
        return int(self._x)

    @x.setter
    def x(self, value):
        self.moveto(value, self._y)

    @property
    def y(self):
        return int(self._y)

    @y.setter
    def y(self, value):
        self.moveto(self._x, value)

    @property
    def position(self):
        return (self.x, self.y)

    @position.setter
    def position(self, value):
        self.moveto(*value)

    @property
    def locked(self):
        return self._inp._lock is not None

    @property
    def effects(self):
        return self._effects

    @effects.setter
    def effects(self, value):
        value = () if not value else (value,) if isinstance(value, str) else tuple(value)
        unknown = [e for e in value if e not in EFFECTS]
        if unknown:
            raise ValueError('effects must be among: ' + ', '.join(EFFECTS))
        self._effects = value

    def bind(self, **actions):
        for action, names in actions.items():
            if action not in KEYS:
                raise ValueError('unknown cursor action %r' % action)
            self.keys[action] = () if not names else (names,) if isinstance(names, str) else tuple(names)

    def unbind(self, *actions):
        for action in actions or list(self.keys):
            self.keys.pop(action, None)

    def moveto(self, x, y):
        self._detached = True
        self._place(x, y)

    def _place(self, x, y):
        left, top, width, height = self._bounds
        self._x = float(min(max(x, left), left + max(width, 1) - 1))
        self._y = float(min(max(y, top), top + max(height, 1) - 1))

    def move(self, dx, dy):
        self.moveto(self._x + dx, self._y + dy)

    def _sync(self):
        if self.locked:
            return
        self._inp._mouse_x, self._inp._mouse_y = self.position
        self._inp._mouse_seen = True

    def _fire(self, event, data):
        self._sync()
        self._inp._fire_mouse(event, self.x, self.y, data)

    def _moved(self, before):
        if self.locked:
            return
        if self.position != before:
            held = self._inp._mouse_held
            self._fire('move', min(held) if held else 3)
        else:
            self._sync()

    def _button(self, button, down):
        if down:
            self._inp._mouse_held.add(button)
        else:
            self._inp._mouse_held.discard(button)
        self._fire('click' if down else 'release', button)

    def _wheel(self, step):
        self._inp._mouse_wheel += step
        self._fire('wheel', self._inp._mouse_wheel)

    def _report(self, x, y, motion):
        if self.source in ('gpm', 'evdev'):
            return None
        if self.locked:
            self._report_last = None
            return x, y
        last, self._report_last = self._report_last, (x, y)
        if last == (x, y) or last is None and self._detached and not motion:
            return self.position
        self._detached = False
        if self.sensitivity == 1 or last is None:
            self._place(x, y)
        else:
            self._place(self._x + (x - last[0]) * self.sensitivity, self._y + (y - last[1]) * self.sensitivity)
        return self.position

    def _key(self, name, down):
        for action, names in self.keys.items():
            if name not in names:
                continue
            if action in _DIRECTIONS:
                if not down:
                    self._pressed.pop((action, name), None)
                    continue
                if self.locked:
                    continue
                self._pressed.setdefault((action, name), time.monotonic())
                before = self.position
                self.move(*_DIRECTIONS[action])
                self._moved(before)
            elif action in _BUTTONKEYS:
                button = _BUTTONKEYS[action]
                if down and button not in self._clicking:
                    self._clicking[button] = name
                    self._button(button, True)
                elif not down and self._clicking.get(button) == name:
                    del self._clicking[button]
                    self._button(button, False)
            elif down:
                self._wheel(1 if action == 'wheelup' else -1)

    def _letgo(self):
        self._pressed.clear()
        for button in list(self._clicking):
            del self._clicking[button]
            self._button(button, False)

    def _update(self, now):
        dt = 0.0 if self._clock is None else min(now - self._clock, 0.1)
        self._clock = now
        if not self._inp.focused:
            self._letgo()
        if self.locked:
            self._pressed.clear()
        if self._pressed:
            before = self.position
            for (action, name), since in list(self._pressed.items()):
                if not self._inp.held(name):
                    del self._pressed[(action, name)]
                    continue
                age = now - since - self.keydelay
                if age > 0:
                    step = self.keyspeed * dt * (1 + self.keyaccel * min(age, 1.0))
                    dx, dy = _DIRECTIONS[action]
                    self.move(dx * step, dy * step)
            if self.position != before:
                self._moved(before)
        if self._device is None:
            return
        for kind, data in self._device.poll():
            if not self._inp.focused:
                continue
            if kind == 'motion':
                dx, dy, x, y = data
                if self.locked:
                    if self._inp._lock.mode == 'terminal':
                        self._inp._moved[0] += dx
                        self._inp._moved[1] += dy
                        held = self._inp._mouse_held
                        self._fire('move', min(held) if held else 3)
                    continue
                if not dx and not dy:
                    continue
                before = self.position
                if x is not None and self.sensitivity == 1:
                    self._place(x, y)
                else:
                    self._place(self._x + dx * self.sensitivity, self._y + dy * self.sensitivity)
                self._detached = False
                self._moved(before)
            elif kind == 'wheel':
                self._wheel(data)
            else:
                self._button(data, kind == 'click')

    def _art(self):
        art, anchor = self.shape, (0, 0)
        if isinstance(art, _loading.Loading):
            if not art.done:
                art._step(time.perf_counter() + _loading.BUDGET)
            art = art.value
        if isinstance(art, _sprite.sprite):
            art = art.footprint()
        else:
            art, anchor = SHAPES.get(art, (art, anchor))
        return _cells.parse(art), self.anchor or anchor

    def _cells(self, now):
        if not self.visible or self.hidelocked and self.locked:
            return {}
        phase = (now * self.rate) % 1.0
        if 'blink' in self._effects and phase >= 0.5:
            return {}
        if 'flicker' in self._effects and random.random() < 0.25:
            return {}
        color = self.color
        if 'rainbow' in self._effects:
            color = tuple(int(127.5 + 127.5 * math.sin(2 * math.pi * (phase + k / 3))) for k in range(3))
        if 'pulse' in self._effects:
            level = 0.65 + 0.35 * math.sin(2 * math.pi * phase)
            color = tuple(int(c * level) for c in color)
        plain = ansi.fg(*color)
        ground = ansi.bg(*self.background) if self.background else ''
        rows, (ax, ay) = self._art()
        size = max(1, int(self.size))
        left, top, width, height = self._bounds
        cells = {}
        for row, line in enumerate(rows):
            for column, cell in enumerate(line):
                if _cells.blank(cell):
                    continue
                char, own = cell
                style = ground + (own or plain)
                for j in range(size):
                    for i in range(size):
                        x = self.x + (column - ax) * size + i
                        y = self.y + (row - ay) * size + j
                        if left <= x < left + width and top <= y < top + height:
                            cells[(x, y)] = (style, char)
        return cells

    def _paint(self, compositor, frame):
        region = compositor.region
        if region is None:
            return frame
        region = tuple(region)
        moved, self._region = region != self._region, region
        self._bounds = region
        self._place(self._x, self._y)
        cells = self._cells(time.monotonic())
        if not frame and not moved and cells == self._drawn:
            return frame
        left, top = region[0], region[1]
        plain = ansi.monochrome(compositor.no_color)
        out = []
        stale = [] if moved else [p for p in self._drawn if p not in cells]
        if stale:
            front = compositor.front
            for x, y in sorted(stale, key=lambda p: (p[1], p[0])):
                row = y - top
                if not (0 <= row < len(front) and 0 <= x - left < len(front[row])):
                    continue
                char, style = front[row][x - left] or (' ', '')
                out.append(ansi.wrap(ansi.move(y + 1, x + 1)) + compositor.emit(style, plain) + char)
        for (x, y), (style, char) in cells.items():
            out.append(ansi.wrap(ansi.move(y + 1, x + 1)) + ansi.wrap(ansi.RESET)
                       + ansi.wrap_all(ansi.strip_color(style) if plain else ansi.collapse_color(style)) + char)
        self._drawn = cells
        if out:
            out.append(ansi.wrap(ansi.RESET))
        return frame + ''.join(out)

    def close(self):
        if self._device is not None:
            self._device.close()
            self._device = None

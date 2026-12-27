import ctypes, glob, os, shutil, struct, sys, threading, time

_WINDOWS = sys.platform == 'win32'
_DARWIN = sys.platform == 'darwin'
_LINUX = sys.platform.startswith('linux')

if not _WINDOWS:
    import fcntl, termios

CELL = (10.0, 20.0)
EDGE_SPEED = (40.0, 20.0)
BACKENDS = ('win32', 'macos', 'x11', 'evdev', 'terminal')

_EVENT = 'llHHi'
_EVENT_SIZE = struct.calcsize(_EVENT)
_GRAB = 0x40044590
_EV_KEY, _EV_REL = 1, 2
_REL_X, _REL_Y, _REL_WHEEL = 0, 1, 8
_BUTTONS = {0x110: 0, 0x112: 1, 0x111: 2}
_UINPUT = ('/dev/uinput', '/dev/input/uinput', '/dev/misc/uinput')
_SET_EVBIT, _SET_KEYBIT, _SET_ABSBIT = 0x40045564, 0x40045565, 0x40045567
_DEV_SETUP, _ABS_SETUP, _DEV_CREATE, _DEV_DESTROY = 0x405C5503, 0x401C5504, 0x5501, 0x5502
_EV_SYN, _EV_ABS = 0, 3
RANGE = 65536


def cellsize():
    if not _WINDOWS:
        try:
            rows, columns, width, height = struct.unpack('HHHH', fcntl.ioctl(sys.__stdout__.fileno(), termios.TIOCGWINSZ, bytes(8)))
            if rows and columns and width and height:
                return width / columns, height / rows
        except (OSError, ValueError, AttributeError):
            pass
    return CELL


class _Warp:
    anchor = origin = None

    def start(self):
        self.origin = self.get()
        self.anchor = self.center() or self.origin
        self.set(*self.anchor)

    def center(self):
        return None

    def poll(self):
        x, y = self.get()
        dx, dy = x - self.anchor[0], y - self.anchor[1]
        if dx or dy:
            self.set(*self.anchor)
        return dx, dy

    def stop(self):
        if self.origin is not None:
            self.set(*self.origin)
            self.origin = None

    def close(self):
        pass


class _Win32(_Warp):
    def __init__(self):
        from ctypes import wintypes
        self.types = wintypes
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]

    def get(self):
        point = self.types.POINT()
        if not self.user.GetCursorPos(ctypes.byref(point)):
            return self.anchor or (0, 0)
        return point.x, point.y

    def set(self, x, y):
        self.user.SetCursorPos(int(x), int(y))

    def rect(self):
        rect = self.types.RECT()
        window = self.user.GetForegroundWindow()
        if not window or not self.user.GetWindowRect(window, ctypes.byref(rect)):
            return None
        return rect

    def center(self):
        rect = self.rect()
        return None if rect is None else ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)

    def start(self):
        super().start()
        rect = self.rect()
        if rect is not None:
            self.user.ClipCursor(ctypes.byref(rect))

    def stop(self):
        self.user.ClipCursor(None)
        super().stop()


class _Point(ctypes.Structure):
    _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]


class _MacOS(_Warp):
    def __init__(self):
        self.cg = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
        self.cf = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        self.cg.CGEventCreate.restype = ctypes.c_void_p
        self.cg.CGEventCreate.argtypes = [ctypes.c_void_p]
        self.cg.CGEventGetLocation.restype = _Point
        self.cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
        self.cg.CGWarpMouseCursorPosition.argtypes = [_Point]
        self.cg.CGAssociateMouseAndMouseCursorPosition.argtypes = [ctypes.c_int]
        self.cf.CFRelease.argtypes = [ctypes.c_void_p]

    def get(self):
        event = self.cg.CGEventCreate(None)
        point = self.cg.CGEventGetLocation(event)
        self.cf.CFRelease(event)
        return point.x, point.y

    def set(self, x, y):
        self.cg.CGWarpMouseCursorPosition(_Point(x, y))
        self.cg.CGAssociateMouseAndMouseCursorPosition(1)


class _X11(_Warp):
    def __init__(self):
        if not os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
            raise OSError('no X11 display')
        x = ctypes.CDLL('libX11.so.6')
        window = ctypes.c_ulong
        display = ctypes.c_void_p
        integer = ctypes.POINTER(ctypes.c_int)
        unsigned = ctypes.POINTER(ctypes.c_uint)
        x.XOpenDisplay.restype = display
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XDefaultRootWindow.restype = window
        x.XDefaultRootWindow.argtypes = [display]
        x.XQueryPointer.argtypes = [display, window, ctypes.POINTER(window), ctypes.POINTER(window),
                                    integer, integer, integer, integer, unsigned]
        x.XWarpPointer.argtypes = [display, window, window, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                   ctypes.c_uint, ctypes.c_int, ctypes.c_int]
        x.XGetInputFocus.argtypes = [display, ctypes.POINTER(window), integer]
        x.XGetGeometry.argtypes = [display, window, ctypes.POINTER(window), integer, integer, unsigned, unsigned,
                                   unsigned, unsigned]
        x.XTranslateCoordinates.argtypes = [display, window, window, ctypes.c_int, ctypes.c_int, integer, integer,
                                            ctypes.POINTER(window)]
        x.XFlush.argtypes = [display]
        x.XSync.argtypes = [display, ctypes.c_int]
        x.XCloseDisplay.argtypes = [display]
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        self.ignore = handler(lambda *args: 0)
        x.XSetErrorHandler.argtypes = [handler]
        x.XSetErrorHandler.restype = ctypes.c_void_p
        self.x = x
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise OSError('cannot open the X11 display')
        self.root = x.XDefaultRootWindow(self.display)

    def get(self):
        window = ctypes.c_ulong()
        values = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        self.x.XQueryPointer(self.display, self.root, ctypes.byref(window), ctypes.byref(window),
                             *[ctypes.byref(v) for v in values], ctypes.byref(mask))
        return values[0].value, values[1].value

    def set(self, x, y):
        self.x.XWarpPointer(self.display, 0, self.root, 0, 0, 0, 0, int(x), int(y))
        self.x.XSync(self.display, 0)

    def center(self):
        focus, root, child = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong()
        state = ctypes.c_int()
        x, y, ax, ay = [ctypes.c_int() for _ in range(4)]
        width, height, border, depth = [ctypes.c_uint() for _ in range(4)]
        previous = self.x.XSetErrorHandler(self.ignore)
        try:
            self.x.XGetInputFocus(self.display, ctypes.byref(focus), ctypes.byref(state))
            if focus.value <= 1:
                return None
            ok = self.x.XGetGeometry(self.display, focus.value, ctypes.byref(root), ctypes.byref(x), ctypes.byref(y),
                                     ctypes.byref(width), ctypes.byref(height), ctypes.byref(border), ctypes.byref(depth))
            if not ok or width.value < 50 or height.value < 50:
                return None
            self.x.XTranslateCoordinates(self.display, focus.value, self.root, width.value // 2, height.value // 2,
                                         ctypes.byref(ax), ctypes.byref(ay), ctypes.byref(child))
            self.x.XSync(self.display, 0)
            return ax.value, ay.value
        finally:
            self.x.XSetErrorHandler(ctypes.cast(previous, type(self.ignore)))

    def close(self):
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None


class _Evdev:
    def __init__(self, directory='/dev/input'):
        if not _LINUX:
            raise OSError('evdev needs Linux')
        self.directory = directory
        self.fds = []
        self.events = []
        self.probe()
        if not self.fds:
            raise OSError('no readable mouse in ' + directory)

    @staticmethod
    def bits(fd, kind, size):
        buf = bytearray(size)
        fcntl.ioctl(fd, (2 << 30) | (size << 16) | (ord('E') << 8) | (0x20 + kind), buf, True)
        return buf

    @staticmethod
    def may_be_mouse(path):
        base = '/sys/class/input/%s/device/capabilities/' % os.path.basename(path)
        try:
            with open(base + 'rel') as file:
                return int(file.read().split()[-1], 16) & 3 == 3
        except (OSError, ValueError, IndexError):
            return True

    def probe(self):
        for path in sorted(glob.glob(self.directory + '/event*')):
            if not self.may_be_mouse(path):
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            try:
                relative = self.bits(fd, _EV_REL, 2)
                keys = self.bits(fd, _EV_KEY, 96)
                if relative[0] & 3 == 3 and keys[0x110 >> 3] & 1:
                    self.fds.append(fd)
                    continue
            except OSError:
                pass
            os.close(fd)

    def start(self):
        if not self.fds:
            self.probe()
        for fd in list(self.fds):
            try:
                fcntl.ioctl(fd, _GRAB, 1)
            except OSError:
                self.fds.remove(fd)
                os.close(fd)
        if not self.fds:
            raise OSError('the mouse is grabbed by another program')

    def poll(self):
        dx = dy = 0
        for fd in list(self.fds):
            while True:
                try:
                    data = os.read(fd, _EVENT_SIZE * 64)
                except BlockingIOError:
                    break
                except OSError:
                    data = b''
                if not data:
                    self.fds.remove(fd)
                    os.close(fd)
                    break
                for offset in range(0, len(data) - _EVENT_SIZE + 1, _EVENT_SIZE):
                    _, _, kind, code, value = struct.unpack_from(_EVENT, data, offset)
                    if kind == _EV_REL and code == _REL_X:
                        dx += value
                    elif kind == _EV_REL and code == _REL_Y:
                        dy += value
                    elif kind == _EV_REL and code == _REL_WHEEL:
                        self.events.append(('wheel', 1 if value > 0 else -1))
                    elif kind == _EV_KEY and code in _BUTTONS and value < 2:
                        self.events.append(('click' if value else 'release', _BUTTONS[code]))
        return dx, dy

    def stop(self):
        held, self.fds = self.fds, []
        if held:
            threading.Thread(target=lambda: [os.close(fd) for fd in held], daemon=True).start()

    close = stop


_DRIVERS = {'win32': _Win32, 'macos': _MacOS, 'x11': _X11, 'evdev': _Evdev}


def _remote():
    return bool(os.environ.get('SSH_CONNECTION') or os.environ.get('SSH_TTY'))


def _available():
    if _remote():
        return ['terminal']
    if _WINDOWS:
        return ['win32', 'terminal']
    if _DARWIN:
        return ['macos', 'terminal']
    return ['x11', 'evdev', 'terminal']


def warper():
    for name in _available():
        if name in ('win32', 'macos', 'x11'):
            try:
                return _DRIVERS[name]()
            except (OSError, AttributeError, ValueError):
                pass
    return None


class _Pointer:
    def __init__(self):
        for path in _UINPUT:
            try:
                self.fd = os.open(path, os.O_WRONLY)
                break
            except OSError:
                pass
        else:
            raise OSError('uinput is not writable')
        try:
            fcntl.ioctl(self.fd, _SET_EVBIT, _EV_KEY)
            fcntl.ioctl(self.fd, _SET_EVBIT, _EV_ABS)
            fcntl.ioctl(self.fd, _SET_KEYBIT, 0x110)
            for axis in (0, 1):
                fcntl.ioctl(self.fd, _SET_ABSBIT, axis)
                fcntl.ioctl(self.fd, _ABS_SETUP, struct.pack('H2x6i', axis, 0, 0, RANGE - 1, 0, 0, 0))
            fcntl.ioctl(self.fd, _DEV_SETUP, struct.pack('HHHH80sI', 0x03, 0x1234, 0x5679, 1, b'ttyengine pointer', 0))
            fcntl.ioctl(self.fd, _DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise
        self.last = None

    def emit(self, events):
        os.write(self.fd, b''.join([struct.pack(_EVENT, 0, 0, *event) for event in events]))

    def move(self, x, y):
        if (x, y) == self.last:
            self.emit([(_EV_ABS, 0, x + 1 if x < RANGE - 1 else x - 1), (_EV_SYN, 0, 0)])
        self.emit([(_EV_ABS, 0, x), (_EV_ABS, 1, y), (_EV_SYN, 0, 0)])
        self.last = (x, y)

    def close(self):
        if self.fd is not None:
            try:
                fcntl.ioctl(self.fd, _DEV_DESTROY)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = None


class Seek:
    PROBE = (6000, 9000)
    SIGNS = ((1, 1), (-1, -1), (-1, 1), (1, -1))
    SPOTS = tuple(sorted(((x, y) for x in (1, 3, 5, 7, 9) for y in (1, 3, 5, 7, 9)),
                         key=lambda spot: abs(spot[0] - 5) + abs(spot[1] - 5)))
    SETTLE, TIMEOUT, SWEEP, CREATED, TRIES = 0.08, 0.4, 0.2, 0.5, 5

    def __init__(self, device):
        self.device = device
        self.ready = time.monotonic() + self.CREATED
        self.origin = self.size = self.target = self.phase = None

    def start(self, target):
        self.target, self.phase, self.tries, self.searched = target, 'begin', 0, False

    def move(self, point, now, reports):
        self.at = tuple([min(max(int(v), 0), RANGE - 1) for v in point])
        self.device.move(*self.at)
        self.moved, self.seen = now, reports

    def search(self, now, reports):
        self.origin, self.searched, self.tries = None, True, 0
        self.spots = [tuple([RANGE * v // 10 for v in spot]) for spot in self.SPOTS]
        self.device.move(0, 0)
        self.phase = 'first'
        self.move(self.spots.pop(0), now, reports)

    def probe(self, now, reports):
        sign = self.signs.pop(0)
        self.offset = [self.PROBE[i] * sign[i] for i in (0, 1)]
        self.move([self.base[i] + self.offset[i] for i in (0, 1)], now, reports)

    def aim(self, now, reports, beside=0):
        self.phase = 'beside' if beside else 'aim'
        cell = (self.target[0] + beside, self.target[1])
        self.move([self.origin[i] + (cell[i] + 0.5) * self.size[i] for i in (0, 1)], now, reports)

    def learn(self, position):
        self.origin = [self.at[i] - (position[i] + 0.5) * self.size[i] for i in (0, 1)]

    def finish(self, found):
        self.phase = None
        return found

    def step(self, position, reports, now):
        if self.phase == 'begin':
            if now < self.ready:
                return None
            if self.origin is None:
                self.search(now, reports)
            else:
                self.aim(now, reports, 1 if self.target[0] == 0 else -1)
            return None
        waited = now - self.moved
        if waited < self.SETTLE:
            return None
        if self.phase == 'beside':
            self.aim(now, self.seen)
            return None
        if reports == self.seen:
            if waited < (self.SWEEP if self.phase == 'first' else self.TIMEOUT):
                return None
            if self.phase == 'first' and self.spots:
                self.move(self.spots.pop(0), now, reports)
            elif self.phase == 'second' and self.signs:
                self.probe(now, reports)
            elif self.phase == 'aim' and not self.searched:
                self.search(now, reports)
            else:
                return self.finish(False)
            return None
        if self.phase == 'first':
            self.first, self.base = position, self.at
            self.phase, self.signs = 'second', list(self.SIGNS)
            self.probe(now, reports)
        elif self.phase == 'second':
            size = [self.offset[i] / (position[i] - self.first[i]) if position[i] != self.first[i] else 0
                    for i in (0, 1)]
            if min(size) <= 0:
                if not self.signs:
                    return self.finish(False)
                self.probe(now, reports)
                return None
            self.size = size
            self.learn(position)
            self.aim(now, reports)
        else:
            if tuple(position) == self.target:
                return self.finish(True)
            self.tries += 1
            if self.tries >= self.TRIES:
                return self.finish(False)
            self.learn(position)
            self.aim(now, reports)
        return None


def seeker():
    if not _LINUX or _remote() or not os.environ.get('WAYLAND_DISPLAY'):
        return None
    try:
        return Seek(_Pointer())
    except (OSError, ValueError):
        return None


def shift(point, cells, size):
    return point[0] + round(cells[0] * size[0]), point[1] + round(cells[1] * size[1])


class MouseLock:
    def __init__(self, backend=None):
        if backend is not None and backend not in BACKENDS:
            raise ValueError('backend must be None or one of: ' + ', '.join(BACKENDS))
        self.driver = None
        self.mode = 'terminal'
        for name in _available() if backend is None else [backend]:
            if name == 'terminal':
                self.mode = name
                break
            try:
                driver = _DRIVERS[name]()
                driver.start()
            except (OSError, AttributeError, ValueError):
                if backend is not None:
                    raise RuntimeError('mouse lock backend %r is unavailable' % name)
                continue
            self.driver, self.mode = driver, name
            break
        self.active = True
        self.seen = self.last = None
        self.moved = False
        self.clock = time.monotonic()
        self.cell = cellsize()

    def move(self, cells):
        origin = getattr(self.driver, 'origin', None)
        if origin is None:
            return False
        self.driver.origin = shift(origin, cells, self.cell)
        return True

    def suspend(self):
        if self.active:
            self.active = False
            self.seen = self.last = None
            self.moved = False
            if self.driver is not None:
                self.driver.stop()

    def resume(self):
        if not self.active:
            self.active = True
            self.cell = cellsize()
            if self.driver is not None:
                try:
                    self.driver.start()
                except OSError:
                    self.driver, self.mode = None, 'terminal'

    def poll(self, position, reports):
        now = time.monotonic()
        dt, self.clock = min(now - self.clock, 0.1), now
        if not self.active:
            return 0.0, 0.0, []
        x = y = 0.0
        events = []
        if self.driver is not None:
            dx, dy = self.driver.poll()
            x, y = dx / self.cell[0], dy / self.cell[1]
            events = getattr(self.driver, 'events', [])[:]
            del getattr(self.driver, 'events', [])[:]
        if self.mode in ('terminal', 'evdev'):
            if self.seen is None:
                self.seen, self.last = reports, position if reports else None
            if reports != self.seen:
                self.seen, self.moved = reports, True
                if self.last is not None:
                    x, y = x + position[0] - self.last[0], y + position[1] - self.last[1]
                self.last = position
            if self.moved:
                size = shutil.get_terminal_size()
                pushes = [EDGE_SPEED[i] * dt * (-1 if position[i] <= 0 else 1 if position[i] >= limit - 1 else 0)
                          for i, limit in enumerate((size.columns, size.lines))]
                x, y = x + pushes[0], y + pushes[1]
        return x, y, events

    def close(self):
        if self.driver is not None:
            self.driver.stop()
            self.driver.close()
            self.driver = None
        self.active = False

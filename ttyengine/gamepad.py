import ctypes, glob, math, os, struct, sys, time

from . import mouselock

_WINDOWS = sys.platform == 'win32'
_LINUX = sys.platform.startswith('linux')

if _LINUX:
    import fcntl

BUTTONS = ('a', 'b', 'x', 'y', 'lb', 'rb', 'lt', 'rt', 'back', 'start', 'guide', 'ls', 'rs',
           'up', 'down', 'left', 'right')
SCAN = 2.0

_EVENT = 'llHHi'
_EVENT_SIZE = struct.calcsize(_EVENT)
_EV_SYN, _EV_KEY, _EV_ABS, _EV_FF = 0, 1, 3, 0x15
_SYN_DROPPED = 3
_FF_RUMBLE = 0x50
_ABS_X, _ABS_Y, _ABS_Z, _ABS_RX, _ABS_RY, _ABS_RZ = range(6)
_ABS_GAS, _ABS_BRAKE, _HATX, _HATY = 9, 10, 16, 17
_KEYS = {0x130: 'a', 0x131: 'b', 0x133: 'x', 0x134: 'y', 0x136: 'lb', 0x137: 'rb', 0x138: 'lt', 0x139: 'rt',
         0x13a: 'back', 0x13b: 'start', 0x13c: 'guide', 0x13d: 'ls', 0x13e: 'rs',
         0x220: 'up', 0x221: 'down', 0x222: 'left', 0x223: 'right'}
_SWAPPED = (0x054c, 0x057e)


class _Replay(ctypes.Structure):
    _fields_ = [('length', ctypes.c_uint16), ('delay', ctypes.c_uint16)]


class _Rumble(ctypes.Structure):
    _fields_ = [('strong', ctypes.c_uint16), ('weak', ctypes.c_uint16)]


class _Periodic(ctypes.Structure):
    _fields_ = [('waveform', ctypes.c_uint16), ('period', ctypes.c_uint16), ('magnitude', ctypes.c_int16),
                ('offset', ctypes.c_int16), ('phase', ctypes.c_uint16), ('envelope', ctypes.c_uint16 * 4),
                ('custom_len', ctypes.c_uint32), ('custom_data', ctypes.c_void_p)]


class _Effects(ctypes.Union):
    _fields_ = [('periodic', _Periodic), ('rumble', _Rumble)]


class _Effect(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint16), ('id', ctypes.c_int16), ('direction', ctypes.c_uint16),
                ('trigger', _Replay), ('replay', _Replay), ('u', _Effects)]


def _ior(number, size):
    return (2 << 30) | (size << 16) | (ord('E') << 8) | number


def _iow(number, size):
    return (1 << 30) | (size << 16) | (ord('E') << 8) | number


def _bits(fd, number, size):
    buf = bytearray(size)
    fcntl.ioctl(fd, _ior(number, size), buf, True)
    return buf


def _has(bits, code):
    return bool(bits[code >> 3] & (1 << (code & 7)))


class _Evdev:
    def __init__(self, fd, path, writable):
        self.fd, self.path = fd, path
        keys = _bits(fd, 0x20 + _EV_KEY, 96)
        axes = _bits(fd, 0x20 + _EV_ABS, 8)
        if not (_has(keys, 0x130) or _has(keys, 0x120)) or not (_has(axes, _ABS_X) and _has(axes, _ABS_Y)):
            raise ValueError('not a gamepad')
        self.name = _bits(fd, 0x06, 256).split(b'\0')[0].decode('utf-8', 'replace')
        vendor = struct.unpack('HHHH', _bits(fd, 0x02, 8))[1]
        self.keys = dict(_KEYS)
        if vendor in _SWAPPED:
            self.keys[0x133], self.keys[0x134] = 'y', 'x'
        if _has(axes, _ABS_GAS) and _has(axes, _ABS_BRAKE):
            self.sticks, self.triggers = (_ABS_Z, _ABS_RZ), (_ABS_BRAKE, _ABS_GAS)
        elif _has(axes, _ABS_RX) and _has(axes, _ABS_RY):
            self.sticks, self.triggers = (_ABS_RX, _ABS_RY), (_ABS_Z, _ABS_RZ)
        else:
            self.sticks, self.triggers = (_ABS_Z, _ABS_RZ), (None, None)
        self.triggers = tuple(code if code is not None and _has(axes, code) else None for code in self.triggers)
        wanted = (_ABS_X, _ABS_Y, *self.sticks, *self.triggers, _HATX, _HATY)
        self.ranges, self.values = {}, {}
        for code in wanted:
            if code is not None and _has(axes, code):
                value, low, high = self._absinfo(code)
                self.ranges[code] = (low, high)
                self.values[code] = value
        self.effect = -1
        self.can_rumble = writable and _has(_bits(fd, 0x20 + _EV_FF, 16), _FF_RUMBLE)
        self.down = set()
        self.dropped = False

    def _absinfo(self, code):
        return struct.unpack('6i', _bits(self.fd, 0x40 + code, 24))[:3]

    def _resync(self, events):
        keys = _bits(self.fd, 0x18, 96)
        for code, name in self.keys.items():
            self._key(name, _has(keys, code), events)
        for code in list(self.values):
            self._axis(code, self._absinfo(code)[0], events)

    def _key(self, name, pressed, events):
        if name in ('lt', 'rt') and self.triggers[name == 'rt'] is not None:
            return
        if pressed != (name in self.down):
            (self.down.add if pressed else self.down.discard)(name)
            events.append((name, pressed))

    def _axis(self, code, value, events):
        self.values[code] = value
        if code in (_HATX, _HATY):
            low, high = ('left', 'right') if code == _HATX else ('up', 'down')
            self._key(low, value < 0, events)
            self._key(high, value > 0, events)
        elif code in self.triggers:
            events.append(('lt' if code == self.triggers[0] else 'rt', self._unit(code)))

    def _unit(self, code):
        if code not in self.ranges:
            return 0.0
        low, high = self.ranges[code]
        return min(1.0, max(0.0, (self.values[code] - low) / ((high - low) or 1)))

    def initial(self):
        events = []
        self._resync(events)
        return events

    def read(self):
        events = []
        while True:
            try:
                data = os.read(self.fd, _EVENT_SIZE * 64)
            except BlockingIOError:
                return events
            except OSError:
                return None
            if not data:
                return None
            for offset in range(0, len(data) - _EVENT_SIZE + 1, _EVENT_SIZE):
                _, _, kind, code, value = struct.unpack_from(_EVENT, data, offset)
                if kind == _EV_SYN:
                    if code == _SYN_DROPPED:
                        self.dropped = True
                    elif self.dropped:
                        self.dropped = False
                        try:
                            self._resync(events)
                        except OSError:
                            return None
                elif self.dropped:
                    continue
                elif kind == _EV_KEY and code in self.keys and value < 2:
                    self._key(self.keys[code], bool(value), events)
                elif kind == _EV_ABS and code in self.values:
                    self._axis(code, value, events)

    def analog(self):
        def signed(code):
            return self._unit(code) * 2 - 1 if code in self.ranges else 0.0
        right = self.sticks
        return ((signed(_ABS_X), -signed(_ABS_Y)), (signed(right[0]), -signed(right[1])))

    def _play(self, value):
        os.write(self.fd, struct.pack(_EVENT, 0, 0, _EV_FF, self.effect, value))

    def rumble(self, strong, weak, duration):
        if not self.can_rumble:
            return False
        effect = _Effect(type=_FF_RUMBLE, id=self.effect)
        effect.replay.length = max(1, min(int(duration * 1000), 0x7fff))
        effect.u.rumble.strong = int(strong * 0xffff)
        effect.u.rumble.weak = int(weak * 0xffff)
        try:
            fcntl.ioctl(self.fd, _iow(0x80, ctypes.sizeof(_Effect)), effect, True)
            self.effect = effect.id
            self._play(1)
        except OSError:
            return False
        return True

    def stop(self):
        if self.effect >= 0:
            try:
                self._play(0)
            except OSError:
                pass

    def close(self):
        if self.fd is None:
            return
        self.stop()
        if self.effect >= 0:
            try:
                fcntl.ioctl(self.fd, _iow(0x81, 4), self.effect)
            except OSError:
                pass
        os.close(self.fd)
        self.fd = None


class _EvdevSource:
    def __init__(self, directory='/dev/input'):
        self.directory = directory
        self.ignored = set()

    def scan(self, taken):
        paths = set(glob.glob(self.directory + '/event*'))
        self.ignored &= paths
        for path in sorted(paths - self.ignored - taken):
            writable = True
            try:
                fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            except OSError:
                writable = False
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    continue
            try:
                driver = _Evdev(fd, path, writable)
            except (OSError, ValueError):
                os.close(fd)
                self.ignored.add(path)
                continue
            yield driver


class _XState(ctypes.Structure):
    _fields_ = [('packet', ctypes.c_uint32), ('buttons', ctypes.c_uint16), ('lt', ctypes.c_ubyte),
                ('rt', ctypes.c_ubyte), ('lx', ctypes.c_int16), ('ly', ctypes.c_int16),
                ('rx', ctypes.c_int16), ('ry', ctypes.c_int16)]


_XBUTTONS = (('up', 0x1), ('down', 0x2), ('left', 0x4), ('right', 0x8), ('start', 0x10), ('back', 0x20),
             ('ls', 0x40), ('rs', 0x80), ('lb', 0x100), ('rb', 0x200), ('a', 0x1000), ('b', 0x2000),
             ('x', 0x4000), ('y', 0x8000))


class _XInput:
    def __init__(self, dll, slot):
        self.dll, self.slot, self.path = dll, slot, slot
        self.name = 'XInput controller %d' % (slot + 1)
        self.state = _XState()
        self.down = set()
        self.until = 0.0

    def initial(self):
        return self.read() or []

    def read(self):
        if self.dll.XInputGetState(self.slot, ctypes.byref(self.state)):
            return None
        if self.until and time.monotonic() >= self.until:
            self.stop()
        events = []
        for name, mask in _XBUTTONS:
            pressed = bool(self.state.buttons & mask)
            if pressed != (name in self.down):
                (self.down.add if pressed else self.down.discard)(name)
                events.append((name, pressed))
        events.append(('lt', self.state.lt / 255))
        events.append(('rt', self.state.rt / 255))
        return events

    def analog(self):
        s = self.state
        return ((max(-1.0, s.lx / 32767), max(-1.0, s.ly / 32767)),
                (max(-1.0, s.rx / 32767), max(-1.0, s.ry / 32767)))

    def _vibrate(self, strong, weak):
        motors = _Rumble(int(strong * 0xffff), int(weak * 0xffff))
        return not self.dll.XInputSetState(self.slot, ctypes.byref(motors))

    def rumble(self, strong, weak, duration):
        if not self._vibrate(strong, weak):
            return False
        self.until = time.monotonic() + duration
        return True

    def stop(self):
        if self.until:
            self.until = 0.0
            self._vibrate(0, 0)

    close = stop


class _XInputSource:
    def __init__(self):
        for name in ('xinput1_4', 'xinput1_3', 'xinput9_1_0'):
            try:
                self.dll = ctypes.WinDLL(name)
                return
            except OSError:
                pass
        raise OSError('XInput is unavailable')

    def scan(self, taken):
        state = _XState()
        for slot in range(4):
            if slot not in taken and not self.dll.XInputGetState(slot, ctypes.byref(state)):
                yield _XInput(self.dll, slot)


def _source():
    if mouselock._remote():
        return None
    try:
        if _WINDOWS:
            return _XInputSource()
        if _LINUX:
            return _EvdevSource()
    except OSError:
        pass
    return None


def _stick(x, y, deadzone):
    length = math.hypot(x, y)
    if length <= deadzone:
        return (0.0, 0.0)
    scale = min(1.0, (length - deadzone) / (1 - deadzone)) / length
    return (x * scale, y * scale)


class Gamepad:
    def __init__(self, index):
        self.index = index
        self.deadzone = 0.15
        self.threshold = 0.5
        self._driver = None
        self._held = set()
        self._left = self._right = (0.0, 0.0)
        self._lt = self._rt = 0.0
        self._cbs = []

    @property
    def connected(self):
        return self._driver is not None

    @property
    def name(self):
        return self._driver.name if self._driver else None

    @property
    def left(self):
        return self._left

    @property
    def right(self):
        return self._right

    @property
    def lt(self):
        return self._lt

    @property
    def rt(self):
        return self._rt

    @staticmethod
    def _known(button):
        if button not in BUTTONS:
            raise ValueError('button must be one of: ' + ', '.join(BUTTONS))

    def held(self, button=None):
        if button is None:
            return set(self._held)
        self._known(button)
        return button in self._held

    def _on(self, button, callback, down, once):
        if button is not None:
            self._known(button)
        from .input_handler import _accepts_arg
        handle = (button, callback, down, once, _accepts_arg(callback))
        self._cbs.append(handle)
        return handle

    def onpress(self, button, callback, once=False):
        return self._on(button, callback, True, once)

    def onrelease(self, button, callback, once=False):
        return self._on(button, callback, False, once)

    def off(self, handle):
        kept = [h for h in self._cbs if h is not handle]
        found, self._cbs = len(kept) != len(self._cbs), kept
        return found

    def rumble(self, strong=1.0, weak=None, duration=0.2):
        if self._driver is None:
            return False
        weak = strong if weak is None else weak
        strong, weak = (min(1.0, max(0.0, v)) for v in (strong, weak))
        if duration <= 0 or not (strong or weak):
            self._driver.stop()
            return True
        return self._driver.rumble(strong, weak, duration)

    def stoprumble(self):
        if self._driver is not None:
            self._driver.stop()

    def _set(self, button, down):
        if down == (button in self._held):
            return
        (self._held.add if down else self._held.discard)(button)
        for handle in list(self._cbs):
            name, callback, when, once, accepts = handle
            if when != down or name not in (None, button) or handle not in self._cbs:
                continue
            if once:
                self.off(handle)
            callback(button) if accepts else callback()

    def _idle(self):
        self._left = self._right = (0.0, 0.0)
        self._lt = self._rt = 0.0
        for button in list(self._held):
            self._set(button, False)

    def _detach(self):
        driver, self._driver = self._driver, None
        if driver is not None:
            driver.close()
        self._idle()

    def _apply(self, events):
        for name, value in events:
            if isinstance(value, bool):
                self._set(name, value)
                if name in ('lt', 'rt'):
                    setattr(self, '_' + name, float(value))
            else:
                setattr(self, '_' + name, value)
                self._set(name, value >= self.threshold)
        left, right = self._driver.analog()
        self._left = _stick(*left, self.deadzone)
        self._right = _stick(*right, self.deadzone)

    def _update(self, active):
        if self._driver is None:
            return
        events = self._driver.read()
        if events is None:
            self._detach()
        elif not active:
            self._driver.stop()
            self._idle()
        else:
            self._apply(events)


class Gamepads:
    def __init__(self, source=None):
        self.source = _source() if source is None else source
        self.pads = []
        self._due = 0.0

    def get(self, index):
        if index < 0:
            raise ValueError('index must be 0 or more')
        while len(self.pads) <= index:
            self.pads.append(Gamepad(len(self.pads)))
        return self.pads[index]

    def connected(self):
        return [pad for pad in self.pads if pad.connected]

    def scan(self):
        if self.source is None:
            return
        taken = {pad._driver.path for pad in self.pads if pad._driver}
        for driver in self.source.scan(taken):
            index = next((pad.index for pad in self.pads if not pad.connected), len(self.pads))
            pad = self.get(index)
            pad._driver = driver
            try:
                pad._apply(driver.initial())
            except OSError:
                pad._detach()

    def update(self, now, active=True):
        if now >= self._due:
            self._due = now + SCAN
            self.scan()
        for pad in list(self.pads):
            pad._update(active)

    def close(self):
        for pad in self.pads:
            pad._cbs = []
            pad._detach()

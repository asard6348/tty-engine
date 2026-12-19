import os, sys, time, gc, threading, traceback, contextlib, inspect, ctypes, socket, subprocess, tempfile, shlex
from types import SimpleNamespace
from . import ansi
from .errors import attempt, highlight_traceback, capture, pending, raise_pending

DEBUG_HOLD = ansi.osc('777;hold')
DEBUG_RECEIVER = r"""
import sys, socket, codecs
if sys.platform == "win32":
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    if __BACK__:
        hwnd = kernel32.GetConsoleWindow()
        if hwnd: ctypes.windll.user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 19)
out = sys.stdout
out.write(__OPEN__)
out.flush()
sock = socket.socket()
sock.connect(("127.0.0.1", __PORT__))
decode = codecs.getincrementaldecoder("utf-8")("replace").decode
hold = False
marker = __HOLD__
while True:
    data = sock.recv(65536)
    if not data:
        break
    text = decode(data)
    if marker in text:
        text = text.replace(marker, "")
        hold = True
    out.write(text)
    out.flush()
out.write(__CLOSE__)
out.flush()
if hold:
    try: input()
    except Exception: pass
"""

def spawn_console(script):
    if sys.platform == "win32":
        for cmd in (['conhost.exe', sys.executable, '-c', script], [sys.executable, '-c', script]):
            try:
                return subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
            except FileNotFoundError:
                continue
        return None
    if sys.platform == "darwin":
        fd, path = tempfile.mkstemp(prefix='ttyengine_debug_', suffix='.py')
        with os.fdopen(fd, 'w') as f:
            f.write(script)
        command = f'{shlex.quote(sys.executable)} {shlex.quote(path)}; rm -f {shlex.quote(path)}; exit'
        command = command.replace('\\', '\\\\').replace('"', '\\"')
        return subprocess.Popen(['osascript', '-e', f'tell application "Terminal" to do script "{command}"'],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for term in ['x-terminal-emulator', 'gnome-terminal', 'xterm', 'konsole']:
        try:
            return subprocess.Popen([term, '--' if term == 'gnome-terminal' else '-e', sys.executable, '-c', script],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, close_fds=True)
        except FileNotFoundError:
            continue
    return None

def format_dinfo(value):
    if value is None:
        lines = []
    elif isinstance(value, str):
        lines = value.split('\n')
    elif isinstance(value, dict):
        lines = [line for k, v in value.items() for line in f'{k}: {v}'.split('\n')]
    elif isinstance(value, (list, tuple, set, frozenset)):
        lines = [line for v in value for line in str(v).split('\n')]
    else:
        lines = str(value).split('\n')
    return ansi.HOME + (ansi.ERASE_LINE + '\n').join(lines) + ansi.ERASE_LINE + ansi.ERASE_BELOW

def getargs(func, args):
    if not callable(func): return {}
    sig = inspect.signature(func)
    par = sig.parameters
    if any(p.kind == p.VAR_KEYWORD for p in par.values()):
        return args
    resargs = {k: v for k, v in args.items() if k in par}
    return resargs

def latency(samples=1000):
    latencies = []
    for _ in range(samples):
        start = time.perf_counter()
        time.sleep(0)
        end = time.perf_counter()
        latencies.append(end - start)
    return latencies

def measure_latency(samples=200, percentile=0.95):
    values = sorted(latency(samples))
    return values[min(len(values) - 1, int(len(values) * percentile))]


#MODULES
from . import scene
from . import region as regions
from .compositor import Compositor
from .terminal import Terminal, MODE_SYNC
from .input_handler import inp
from .sound import Mixer, set_ffmpeg

#WINDOWS INTIALIZATION
def universal_init():
    if os.name == 'nt':
        hOut = ctypes.windll.kernel32.GetStdHandle(-11)
        dwMode = ctypes.c_uint32()
        ctypes.windll.kernel32.GetConsoleMode(hOut, ctypes.byref(dwMode))
        ctypes.windll.kernel32.SetConsoleMode(hOut, dwMode.value | 0x0004)
try:
    universal_init()
except Exception:
    pass

HANDLE_STATES = ('start', 'update', 'final')

_SPIN_MARGIN = 0.016 if sys.platform == 'win32' and sys.version_info < (3, 11) else 0.002

def handle_state(state):
    if isinstance(state, str):
        name = state.strip().lower()
        if name in HANDLE_STATES:
            return name
    elif isinstance(state, int) and not isinstance(state, bool) and 0 <= state < len(HANDLE_STATES):
        return HANDLE_STATES[state]
    raise ValueError(f"invalid handle state {state!r}: use 'start'/0, 'update'/1 or 'final'/2")

def is_handle(obj):
    return obj is not None and any(callable(getattr(obj, n, None)) for n in HANDLE_STATES)

def handle_class(handle, state='start'):
    if inspect.isclass(handle):
        return handle
    if not callable(handle):
        raise TypeError(f"launch() expects a class or a function, got {type(handle).__name__}")
    name = handle_state(state)
    base = getattr(handle, '__name__', None) or type(handle).__name__
    return type(base, (), {
        name: staticmethod(handle),
        '_factory': name == 'start',
        '__doc__': getattr(handle, '__doc__', None),
        '__module__': getattr(handle, '__module__', __name__),
    })

class _Cancelled(BaseException):
    pass

_local = threading.local()

_WAITERS = frozenset(('wait', 'until'))

def _uses_wait(fu):
    code = getattr(getattr(fu, '__func__', fu), '__code__', None)
    return code is None or not _WAITERS.isdisjoint(code.co_names)

def _flag(name):
    private = '_' + name
    def get(self):
        return getattr(self, private)
    def set(self, value):
        setattr(self, private, bool(value))
    return property(get, set)

class Task:
    def __init__(self, handle, fn, delay=0.0, interval=None, frames=False, kwargs=None, key=None):
        self.handle = handle
        self.fn = fn
        self.kwargs = getargs(fn, handle.handleargs) if kwargs is None else kwargs
        self.interval = interval
        self.frames = frames
        self.key = key
        self.result = None
        self.flag = None
        self.done = False
        self.cancelled = False
        self._thread = None
        self._finished = False
        self._error = None
        self._outcome = None
        self._resume = threading.Event()
        self._yielded = threading.Event()
        self._due = handle._now(frames) + delay
        self._wake = self._reached
        handle._tasks.append(self)

    def _reached(self):
        return self.handle._now(self.frames) >= self._due

    def _ready(self):
        return self._wake is None or self._wake()

    def _suspend(self, ready):
        self._wake = ready
        self._yielded.set()
        self._resume.wait()
        self._resume.clear()
        if self.cancelled:
            raise _Cancelled()

    def _target(self):
        _local.task = self
        try:
            self._outcome = self.fn(**self.kwargs)
        except _Cancelled:
            pass
        except BaseException as e:
            self._error = e
        finally:
            self._finished = True
            self._yielded.set()

    def _advance(self):
        self._wake = None
        if self._thread is None:
            if not _uses_wait(self.fn):
                try:
                    outcome = self.fn(**self.kwargs)
                except BaseException:
                    self.handle._drop(self)
                    raise
                return self._complete(outcome)
            self._thread = threading.Thread(target=self._target, daemon=True)
            self._thread.start()
        else:
            self._yielded.clear()
            self._resume.set()
        self._yielded.wait()
        if not self._finished:
            return None
        error, outcome = self._error, self._outcome
        self._thread = None
        self._finished = False
        self._error = self._outcome = None
        if error is not None:
            self.handle._drop(self)
            raise error
        return self._complete(outcome)

    def _complete(self, outcome):
        self.result = outcome
        if self.interval is not None and not self.cancelled:
            now = self.handle._now(self.frames)
            self._due = max(self._due + self.interval, now)
            self._wake = self._reached
            return outcome
        self.done = True
        self.handle._drop(self)
        return outcome

    def cancel(self):
        if self.cancelled or self.done:
            return
        self.cancelled = True
        if self._thread is not None:
            self._resume.set()
        self.handle._drop(self)

#WORLD CLASS
class World():
    def __init__(self, session=None, autoreg=True, front=True, **kwargs):
        self.session = session
        self.handles = []
        self.scene = scene.Scene()
        self._layer = 0
        self.last_tick = time.perf_counter()
        self.catchup = 0
        self.substep = False
        self._owed = 0.0
        self._due = 0.0
        self._frame_t = None
        self._step_cost = 0.0
        self._sim_spent = 0.0
        self._typical = 0.0
        self._pause = False
        self.pausephysics = False
        self.pauserendering = False
        self.autoterm = True
        self.autodim = True
        self.autobg = True
        self.autofps = True
        self._region = None
        self._placed = False
        for setting, val in kwargs.items():
            if val is not None: setattr(self, setting, val)
        if self.session is not None:
            self.session._fit(self.scene, self)
        if autoreg: attempt(lambda: self.register(front))

    @property
    def region(self):
        return self._region
    @region.setter
    def region(self, value):
        self._region = None if value is None else regions.parse(value)
        if value is not None:
            self._placed = True

    @property
    def layer(self):
        return self._layer
    @layer.setter
    def layer(self, value):
        self._layer = value
        self.sort()

    @property
    def pause(self):
        return self._pause
    @pause.setter
    def pause(self, value):
        value = bool(value)
        if value != self._pause:
            self._pause = value
            for handle in list(self.handles):
                handle._hold(value)

    pausephysics = _flag('pausephysics')
    pauserendering = _flag('pauserendering')

    def sort(self, layer=None):
        if self.session is not None:
            self.session.worlds = sorted(list(self.session.worlds), key=lambda w: getattr(w, '_layer', 0) if w is not self or layer is None else layer)

    class Handle():
        def __init__(self, handle, world):
            self.world = world
            self._pause = False
            self._holds = 0
            self._hold_start = 0.0
            self._lost = 0.0
            self._frames = 0
            self._tasks = []
            self._runs = {}
            if getattr(world, 'pause', False): self._hold(True)
            self.handleargs = {
                'scene': self.world.scene,
                'handle': self,
                'world': self.world,
                'session': self.world.session,
                'sound': getattr(self.world.session, 'sound', None),
                'simulation': getattr(self.world.session, 'simulation', None),
            }
            self.handle = handle(**getargs(handle, self.handleargs))
            if not hasattr(self.handle, 'priority'):
                self.priority = 0
            start = getattr(self.handle, 'start', None)
            self.startargs = getargs(start, self.handleargs)
            self.world.handles.append(self)
            self._started(self._run('start', start, self.startargs) if start else None)
        def _started(self, result):
            if getattr(self.handle, '_factory', False) and is_handle(result):
                self.handle = result
                start = getattr(result, 'start', None)
                self.startargs = getargs(start, self.handleargs)
                if start: self._run('start', start, self.startargs)
        @property
        def priority(self):
            return getattr(self.handle, 'priority', 0)
        @priority.setter
        def priority(self, value):
            self.handle.priority = value
        @property
        def pause(self):
            return self._pause
        @pause.setter
        def pause(self, value):
            value = bool(value)
            if value != self._pause:
                self._pause = value
                self._hold(value)
        @property
        def tasks(self):
            return list(self._tasks)
        def _hold(self, on):
            if on:
                if self._holds == 0: self._hold_start = time.perf_counter()
                self._holds += 1
            elif self._holds:
                self._holds -= 1
                if self._holds == 0: self._lost += time.perf_counter() - self._hold_start
        def _now(self, frames=False):
            if frames: return self._frames
            now = time.perf_counter()
            return now - self._lost - ((now - self._hold_start) if self._holds else 0.0)
        def _drop(self, task):
            if task in self._tasks: self._tasks.remove(task)
            if task.key is not None and self._runs.get(task.key) is task: del self._runs[task.key]
        def step(self):
            self._frames += 1
            for task in list(self._tasks):
                if task.key is None and not task.cancelled and task._ready():
                    task._advance()
        def func(self, key: str):
            if key != 'start' and 'start' in self._runs:
                self._started(self._run('start', None, None))
            fu = getattr(self.handle, key, None)
            method_cache_attr = f"_{key}_method"
            args_cache_attr = f"{key}args"
            if fu != getattr(self, method_cache_attr, None):
                setattr(self, method_cache_attr, fu)
                if fu is not None:
                    ar = getargs(fu, self.handleargs)
                    setattr(self, args_cache_attr, ar)
                else:
                    if hasattr(self, args_cache_attr):
                        delattr(self, args_cache_attr)
            if fu:
                return lambda: self._run(key, fu, getattr(self, args_cache_attr))
            return None
        def cancel(self):
            for task in list(self._tasks):
                task.cancel()
            self.world.handles = [h for h in self.world.handles if h is not self]

        def _run(self, key, fu, kwargs):
            task = self._runs.get(key)
            if task is None:
                if not _uses_wait(fu):
                    return fu(**kwargs)
                task = self._runs[key] = Task(self, fu, kwargs=kwargs, key=key)
            elif not task._ready():
                return None
            return task._advance()

        def after(self, delay, fn, frames=False):
            return Task(self, fn, delay, None, frames)

        def every(self, interval, fn, frames=False, delay=None):
            return Task(self, fn, interval if delay is None else delay, interval, frames)

        def wait(self, duration, frames=False):
            task = getattr(_local, 'task', None)
            if task is None:
                time.sleep(duration / self.world.scene.framerate if frames else duration)
                return
            owner = task.handle
            due = owner._now(frames) + duration
            task._suspend(lambda: owner._now(frames) >= due)

        def until(self, condition, timeout=None, frames=False):
            task = getattr(_local, 'task', None)
            if task is None:
                raise RuntimeError("until() must be called directly inside start, update, final or a task callback")
            owner = task.handle
            due = None if timeout is None else owner._now(frames) + timeout
            def ready():
                if condition():
                    task.flag = True
                    return True
                if due is not None and owner._now(frames) >= due:
                    task.flag = False
                    return True
                return False
            task._suspend(ready)
            return task.flag

    def ordered_handles(self):
        return sorted(self.handles, key=lambda h: -h.priority)

    def launch(self, handle=None, safe=True, state='start'):
        if handle is None:
            return lambda h: self.launch(h, safe=safe, state=state)
        cls = handle_class(handle, state)
        return (attempt(lambda: self.Handle(cls, self))
                if safe else self.Handle(cls, self))

    def cancel(self, handle):
        if isinstance(handle, (Task, World.Handle)):
            handle.cancel()
        else:
            self.handles = [h for h in self.handles if h is not handle]

    def register(self, front=True):
        if self.session is not None:
            if self not in self.session.worlds:
                self.session.worlds.append(self)
                self.sync_colors()
                if front: self.front()
                else: self.back()
                self.sort()
                self.session.latency = self.session.latency
                with self.session._resume:
                    self.session._resume.notify_all()

    def sync_colors(self):
        if self.session is not None:
            self.scene.bgcolor = self.session.bgcolor
            self.scene.fgcolor = self.session.fgcolor

    def unregister(self):
        if self.session is not None:
            self.session.worlds = [w for w in self.session.worlds if w is not self]

    def front(self):
        if self.session is not None:
            ll = None
            l = 0
            for w in self.session.worlds:
                if ll is None:
                    ll = w._layer
                    l = w._layer
                    continue
                if w._layer > ll: l = w._layer
            self.layer = l + 1

    def back(self):
        if self.session is not None:
            ll = None
            l = 0
            for w in self.session.worlds:
                if ll is None:
                    ll = w._layer
                    l = w._layer
                    continue
                if w._layer < ll: l = w._layer
            self.layer = l - 1

    def tick_ready(self):
        now = time.perf_counter()
        interval = 1.0 / self.scene.framerate
        if now - self.last_tick >= interval:
            due = self.last_tick + interval
            if self.catchup > 0 and now - due > interval * 0.25:
                self.last_tick = now
            else:
                self.last_tick = max(due, now - interval)
            return True
        return False

    def note_cost(self, seconds):
        cost = self._step_cost
        if cost <= 0.0:
            self._step_cost = seconds
        elif seconds > cost:
            self._step_cost = cost + (min(seconds, cost * 3.0) - cost) * 0.05
        else:
            self._step_cost = cost + (seconds - cost) * 0.3

    def catchup_steps(self):
        now = time.perf_counter()
        last = self._frame_t
        self._frame_t = now
        if self.catchup <= 0 or last is None:
            self._owed = 0.0
            self._step_cost = 0.0
            self._typical = 0.0
            self._due = 0.0
            return 0
        interval = 1.0 / self.scene.framerate
        delta = now - last
        typical = self._typical
        if typical <= 0.0:
            typical = interval
        if delta > (5.0 if typical <= interval * 1.25 else 0.5):
            self._owed = 0.0
            return 0
        self._typical = typical + (min(delta, typical * 1.5) - typical) * 0.1
        self._owed = min(max(self._owed + delta / interval - 1.0, 0.0), float(self.catchup))
        cost = self._step_cost
        if self._owed < 0.25 or (cost > 0.0 and cost > interval * 0.8):
            self._owed = min(self._owed, 1.0)
            self._due = 0.0
            return 0
        self._due += min(0.33, self._owed * 0.15)
        steps = int(self._due)
        self._due -= steps
        self._owed = max(self._owed - steps, 0.0)
        return steps

#SESSION CLASS
class Session():
    APIS = {'inp': True, 'style': True, 'sound': True}
    LEGACY = ('termxoffset', 'termyoffset', 'termwidth', 'termheight')
    SETTINGS = {'pausephysics': False, 'pauserendering': False, 'optimize': True, 'mouse': True, 'vsync': True, 'refresh': None,
                'autoterm': True, 'autodim': True, 'autobg': True, 'outerbg': True, 'clearonstop': True, 'autofps': True,
                'region': None,
                'fullscreen': None, 'hidecursor': None, 'no_color': None}

    def __init__(self, watchfocus=True, trackmotion=True, ffmpeg=None, backend=None, repeatdelay=None, repeatrate=None, **kwargs):
        unknown = [k for k in kwargs if k not in self.APIS and k not in self.SETTINGS and k not in self.LEGACY]
        if unknown:
            raise TypeError(f"Session() got unexpected keyword argument(s): {', '.join(unknown)}")
        self.worlds = []
        self.simulation = None
        self.World = lambda front=True, **kwargs: World(session=self, autoreg=True, front=front, **kwargs)
        self.term = Terminal()
        self.apis = {name: kwargs.get(name, default) for name, default in self.APIS.items()}
        keyopts = {k: v for k, v in (('backend', backend), ('repeatdelay', repeatdelay), ('repeatrate', repeatrate)) if v is not None}
        self.inp = inp(term=self.term, watchfocus=watchfocus, trackmotion=trackmotion, **keyopts) if self.apis['inp'] else None
        if ffmpeg:
            set_ffmpeg(ffmpeg)
        self.sound = Mixer(listener=self._listener) if self.apis['sound'] else None
        self._compositor = Compositor()
        self.running = False
        self._pause = False
        self._dinfo = None
        self._debug = None
        self._sync_available = None
        self._latency = measure_latency()
        self._idle_scene = scene.Scene() if self.apis['style'] else None
        bg = self.term.get_bgcolor(bits=8)
        self._bgcolor = bg if bg != (-1, -1, -1) else (0, 0, 0)
        fg = self.term.get_fgcolor(bits=8)
        self._fgcolor = fg if fg != (-1, -1, -1) else (204, 204, 204)
        self._sync_colors()
        self._resume = threading.Condition()
        self._region = regions.Region(0, 0, None, None)
        self._anchor_row = None
        for name, default in self.SETTINGS.items():
            setattr(self, name, kwargs.get(name, default))
        for name in self.LEGACY:
            if name in kwargs:
                setattr(self, name, kwargs[name])
        if self._idle_scene is not None:
            self._fit(self._idle_scene)

    def _layout(self, sc, world, w, h):
        termx, termy = (w, h) if self.autoterm and (world is None or world.autoterm) else (sc.termx, sc.termy)
        dimx, dimy, dimxoffset, dimyoffset = sc.dimx, sc.dimy, sc.dimxoffset, sc.dimyoffset
        if self.autodim and (world is None or world.autodim):
            spec = None if world is None else world.region
            if spec is None:
                dimx, dimy = termx, termy
                if world is not None and world._placed:
                    dimxoffset = dimyoffset = 0
            else:
                x, y, dimx, dimy = regions.resolve(spec, termx, termy)
                dimxoffset, dimyoffset = x, -y
        return termx, termy, dimx, dimy, dimxoffset, dimyoffset

    def _fit(self, sc, world=None, region=None):
        if region is None:
            region = self._resolve_region()
        sc.termx, sc.termy, sc.dimx, sc.dimy, sc.dimxoffset, sc.dimyoffset = self._layout(sc, world, region[2], region[3])
        if world is not None and world.region is None:
            world._placed = False

    @property
    def bgcolor(self):
        return self._bgcolor
    @bgcolor.setter
    def bgcolor(self, value):
        self._bgcolor = value
        self._sync_colors()

    @property
    def fgcolor(self):
        return self._fgcolor
    @fgcolor.setter
    def fgcolor(self, value):
        self._fgcolor = value
        self._sync_colors()

    def _sync_colors(self):
        for w in self.worlds:
            w.sync_colors()
        if self._idle_scene is not None:
            self._idle_scene.bgcolor = self._bgcolor
            self._idle_scene.fgcolor = self._fgcolor

    @property
    def dinfo(self):
        return self._dinfo
    @dinfo.setter
    def dinfo(self, value):
        self._dinfo = value
        self._debug_push()

    def debug(self, title=None, back=False):
        if self._debug is not None:
            return True
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            server.bind(('127.0.0.1', 0))
            server.listen(1)
            opening = ((ansi.osc('0;' + title) if title is not None else '')
                       + ansi.mode(1049, False) + ansi.mode(1049, True) + ansi.mode(25, False) + ansi.CLEAR + ansi.HOME)
            script = (DEBUG_RECEIVER
                      .replace('__OPEN__', repr(opening))
                      .replace('__HOLD__', repr(DEBUG_HOLD))
                      .replace('__CLOSE__', repr(ansi.mode(25, True)))
                      .replace('__PORT__', str(server.getsockname()[1]))
                      .replace('__BACK__', repr(bool(back))))
            proc = spawn_console(script)
            if proc is None:
                return False
            server.settimeout(5)
            try:
                conn, _ = server.accept()
            except socket.timeout:
                try: proc.kill()
                except Exception: pass
                return False
        finally:
            server.close()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(1.0)
        try: sys.stdout.reconfigure(encoding='utf-8')
        except Exception: pass
        self._debug = {'proc': proc, 'conn': conn, 'last': None, 'hold': False}
        if self.inp and self.inp.wf:
            self.inp.focused = False
        self._debug_push()
        return True

    def undebug(self):
        d, self._debug = self._debug, None
        if d is None:
            return
        try: d['conn'].close()
        except OSError: pass
        if sys.platform != 'darwin' and not d['hold']:
            try: d['proc'].kill()
            except Exception: pass
        if self.inp and self.inp.wf:
            self.inp.focused = True

    def _debug_send(self, frame):
        try:
            self._debug['conn'].sendall(frame.encode('utf-8'))
            return True
        except (OSError, ValueError):
            self.undebug()
            return False

    def _debug_push(self):
        d = self._debug
        if d is None:
            return
        frame = format_dinfo(self._dinfo)
        if frame != d['last'] and self._debug_send(frame):
            d['last'] = frame

    def _debug_trace(self):
        d = self._debug
        if d is None:
            return
        d['hold'] = True
        self._debug_send(ansi.CLEAR_ALL + highlight_traceback(traceback.format_exc()) + DEBUG_HOLD)

    def _listener(self):
        if not self.worlds:
            return None
        sc = self.worlds[-1].scene
        return (sc.camx + sc.dimx / 2.0, sc.camy - sc.dimy / 2.0)

    @property
    def styler(self):
        if not self.apis['style']:
            return None
        return (self.worlds[-1].scene if self.worlds else self._idle_scene).styler

    @property
    def pause(self):
        return self._pause
    @pause.setter
    def pause(self, value):
        value = bool(value)
        if value != self._pause:
            for world in self.worlds:
                for handle in world.handles:
                    handle._hold(value)
        self._pause = value
        if not value:
            with self._resume:
                self._resume.notify_all()

    pausephysics = _flag('pausephysics')
    pauserendering = _flag('pauserendering')

    @property
    def latency(self):
        return self._latency
    @latency.setter
    def latency(self, value):
        self._latency = value
        if self.autofps:
            for w in self.worlds:
                if w.autofps: w.scene.maxframerate = 1 / max(value, 1e-6)

    @property
    def region(self):
        return self._region
    @region.setter
    def region(self, value):
        self._region = regions.parse(value)
        if not self.running:
            self._anchor_row = None

    def _legacy_region(index):
        def get(self):
            return self._region[index]
        def set(self, value):
            parts = list(self._region)
            parts[index] = value
            self.region = parts
        return property(get, set)

    termxoffset = _legacy_region(0)
    termyoffset = _legacy_region(1)
    termwidth = _legacy_region(2)
    termheight = _legacy_region(3)
    del _legacy_region

    @property
    def resolved_region(self):
        return self._resolve_region()

    def _resolve_region(self):
        return regions.resolve(self._region, self.term.width, self.term.height, self._anchor_row or 0)

    def _anchor(self):
        self._anchor_row = None
        if not regions.uses_cursor(self._region):
            return
        tw, th = self.term.width, self.term.height
        want = 1 if self._region.height is None else max(1, regions.resolve(self._region._replace(y=0), tw, th).height)
        want = min(want, th)
        here = self.term.get_cursor()
        if here is not None and here[1] > 0:
            sys.stdout.write('\r\n')
        sys.stdout.write('\n' * want)
        sys.stdout.flush()
        here = self.term.get_cursor()
        self._anchor_row = max(0, th - want if here is None else here[0] - want)

    def _release(self):
        row = self._anchor_row
        if row is None:
            return
        x, y, w, h = self._resolve_region()
        last = max(row, min(self.term.height - 1, y + max(h, 1) - 1))
        if self.clearonstop:
            sys.stdout.write(ansi.move(row + 1, 1))
        else:
            sys.stdout.write(ansi.move(last + 1, 1) + '\r\n')
        sys.stdout.flush()
        self._anchor_row = None

    def _footprint(self, region):
        x, y, w, h = region
        if not self.worlds:
            return region
        right = bottom = 0
        for world in self.worlds:
            sc = world.scene
            termx, termy, dimx, dimy, dimxoffset, dimyoffset = self._layout(sc, world, w, h)
            view = Compositor.view(SimpleNamespace(
                termx=termx, termy=termy, dimx=dimx, dimy=dimy,
                dimxoffset=dimxoffset, dimyoffset=dimyoffset,
            ), w, h)
            right = max(right, view[2])
            bottom = max(bottom, view[3])
        return (x, y, right, bottom)

    def _vsync_available(self):
        if self._sync_available is None:
            self._sync_available = self.term.get_dec_mode(MODE_SYNC) in (1, 2)
        return self._sync_available

    def _partial(self):
        if not regions.is_default(self._region):
            return True
        full = self._resolve_region()
        return self._footprint(full) != full

    def style(self, *args, **kwargs):
        if not self.apis['style']:
            raise RuntimeError("the style API is disabled for this Session (Session(style=False))")
        return self.styler.style(*args, **kwargs)

    def _substeps(self, world, steps):
        world.substep = True
        try:
            for _ in range(steps):
                for handle in world.ordered_handles():
                    if handle.pause: continue
                    handle.step()
                    update = handle.func('update')
                    if update:
                        update()
                world.scene.tick(not (world.pausephysics or self.pausephysics))
        finally:
            world.substep = False

    def run_attempt(self, **kwargs):
        if(not self.running):
            self.running = True
            for setting, val in kwargs.items():
                if val is not None: setattr(self, setting, val)
            self._anchor()
            if self._idle_scene is not None:
                self._fit(self._idle_scene)
            for world in self.worlds:
                self._fit(world.scene, world)
            with contextlib.ExitStack() as main_stack:
                thresholds = gc.get_threshold()
                if thresholds == (700, 10, 10):
                    gc.set_threshold(20000, 20, 20)
                    main_stack.callback(gc.set_threshold, *thresholds)
                main_stack.enter_context(capture(self._wake))
                opt_stack = main_stack.enter_context(contextlib.ExitStack())
                is_optimized = False
                changed_optimized = False
                optt_stack = main_stack.enter_context(contextlib.ExitStack())
                is_mouse = False

                fs = hc = not self._partial()
                while self.running:
                    raise_pending()
                    itworlds = []
                    if changed_optimized: changed_optimized = False
                    if self.optimize and not is_optimized:
                        fs = self.fullscreen if self.fullscreen is not None else not self._partial()
                        hc = self.hidecursor if self.hidecursor is not None else True
                        if fs: opt_stack.enter_context(self.term.fullscreen())
                        opt_stack.enter_context(self.term.cbreak())
                        if hc: opt_stack.enter_context(self.term.hidden_cursor())
                        opt_stack.enter_context(self.term.no_line_wrap())
                        opt_stack.enter_context(self.term.synchronized_output())
                        is_optimized = True
                        changed_optimized = True
                        if is_mouse:
                            optt_stack.close()
                            optt_stack = main_stack.enter_context(contextlib.ExitStack())
                            optt_stack.enter_context(
                                self.term.mouse_enabled(report_drag=True, report_motion=True)
                            )
                    elif not self.optimize and is_optimized:
                        opt_stack.close()
                        opt_stack = main_stack.enter_context(contextlib.ExitStack())
                        is_optimized = False
                    if self.mouse and not is_mouse:
                        optt_stack.enter_context(self.term.mouse_enabled(report_drag=True, report_motion=True))
                        is_mouse = True
                    elif not self.mouse and is_mouse:
                        optt_stack.close()
                        optt_stack = main_stack.enter_context(contextlib.ExitStack())
                        is_mouse = False

                    if(not self._pause):
                        if self.inp: self.inp.update()
                        framerate_groups = {}
                        for w in self.worlds:
                            if w.pause: continue
                            fps = w.scene.framerate
                            if fps not in framerate_groups:
                                framerate_groups[fps] = []
                            framerate_groups[fps].append(w)
                        ready_fps = set()
                        for fps, group in framerate_groups.items():
                            now = time.perf_counter()
                            if any(now - w.last_tick >= 1.0 / fps for w in group):
                                ready_fps.add(fps)

                        itworlds = [w for w in self.worlds if not w.pause and w.scene.framerate in ready_fps and w.tick_ready()]

                        region = self._resolve_region()
                        for idx, world in enumerate(itworlds):
                            self._fit(world.scene, world, region)

                            steps = world.catchup_steps()
                            if steps:
                                self._substeps(world, steps)

                            sim_start = time.perf_counter()
                            for handle in world.ordered_handles():
                                if handle.pause: continue
                                handle.step()
                                update = handle.func('update')
                                if update:
                                    update()
                            world._sim_spent = time.perf_counter() - sim_start

                        dim_changed = any([w.scene.checkres() for w in self.worlds if not w.pause]) or changed_optimized
                        if dim_changed:
                            self._compositor.invalidate()

                        for idx, world in enumerate(itworlds):
                            tick_start = time.perf_counter()
                            world.scene.tick(not (world.pausephysics or self.pausephysics))
                            world.note_cost(world._sim_spent + time.perf_counter() - tick_start)

                            for handle in world.ordered_handles():
                                if handle.pause: continue
                                final = handle.func('final')
                                if final:
                                    final()

                            world.scene.flush()

                        region = self._footprint(self._resolve_region())
                        bounds = (self.term.width, self.term.height)
                        active = [] if self.pauserendering else [w for w in itworlds if not w.pauserendering]
                        self._compositor.no_color = self.no_color
                        self._compositor.vsync = self.vsync
                        self._compositor.refresh = self.refresh
                        frame = self._compositor.compose(
                            self.worlds, active, region, bounds,
                            self.bgcolor if self.outerbg else None,
                            self.autobg,
                        )
                        if frame:
                            if not (hc and fs): frame = ansi.wrap(ansi.SAVE_CURSOR) + frame + ansi.wrap(ansi.RESTORE_CURSOR)
                            if self.vsync and self._vsync_available(): frame = ansi.wrap(ansi.SYNC_BEGIN) + frame + ansi.wrap(ansi.SYNC_END)
                            self._compositor.vblank()
                            sys.stdout.write(frame)
                            sys.stdout.flush()

                    now = time.perf_counter()
                    next_tick = min(
                        (min(w.last_tick for w in group) + 1.0 / fps
                         for fps, group in framerate_groups.items()),
                        default=now + (1.0 / 60 if self.worlds else 0)
                    )
                    sleep = next_tick - now
                    if sleep > self._latency and not self._pause:
                        tar = time.perf_counter() + sleep
                        coarse = sleep - _SPIN_MARGIN
                        if coarse > 0: time.sleep(coarse)
                        while time.perf_counter() < tar: pass
                    elif self._pause or len(self.worlds) == 0:
                        with self._resume:
                            self._resume.wait_for(lambda: (not self._pause and len(self.worlds) > 0) or pending())

                if self.inp:
                    self.inp.stop_all()
                    self.inp.cleanup()
                if self.sound: self.sound.close()
                if self.clearonstop:
                    if self._partial():
                        sys.stdout.write(ansi.wrap(ansi.SAVE_CURSOR) + Compositor.vacate(self._compositor.region, (-1, -1, 0, 0), (self.term.width, self.term.height)) + ansi.wrap(ansi.RESET) + ansi.wrap(ansi.RESTORE_CURSOR)
                                         if self._compositor.region else '')
                    else:
                        sys.stdout.write(ansi.wrap_all(ansi.CLEAR_ALL))
                    sys.stdout.flush()
                self._release()
                self.undebug()

    def run(self, **kwargs):
        attempt(lambda: self.run_attempt(**kwargs), self._debug_trace)

    def _wake(self):
        with self._resume:
            self._resume.notify_all()

    def stop(self):
        self.running = False
        with self._resume:
            self._resume.notify_all()

class Simulation():
    def __init__(self, *sessions):
        self.sessions = []
        for session in sessions:
            self.add(session)

    @property
    def worlds(self):
        return [w for s in self.sessions for w in s.worlds]

    @property
    def handles(self):
        return [h for w in self.worlds for h in w.handles]

    @property
    def scenes(self):
        return [w.scene for w in self.worlds]

    def __getitem__(self, index):
        return self.sessions[index]

    def __len__(self):
        return len(self.sessions)

    def __iter__(self):
        return iter(self.sessions)

    def add(self, session):
        session.simulation = self
        if session not in self.sessions:
            self.sessions.append(session)
        return session

    def session(self, **kwargs):
        return self.add(Session(**kwargs))

    def _session(self, ref=None):
        if ref is None:
            return self.sessions[-1] if self.sessions else self.session()
        if isinstance(ref, Session):
            return self.add(ref)
        return self.sessions[ref]

    def world(self, session=None, front=True, **kwargs):
        return self._session(session).World(front=front, **kwargs)

    def _world(self, ref=None, session=None):
        if isinstance(ref, World):
            return ref
        target = self._session(session)
        if ref is None:
            return target.worlds[-1] if target.worlds else target.World()
        return target.worlds[ref]

    def launch(self, *handles, world=None, session=None, safe=True, state='start'):
        target = self._world(world, session)
        return [target.launch(handle, safe=safe, state=state) for handle in handles]

    def run(self, session=None, **settings):
        self._session(session).run(**settings)
        return self

    def stop(self):
        for session in self.sessions:
            session.running = False

def start(*launch, **settings):
    simulation = Simulation()
    simulation.session()
    if launch:
        simulation.world()
        simulation.launch(*launch)
    simulation.run(**settings)
    return simulation

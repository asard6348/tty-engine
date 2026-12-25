import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import traceback
import weakref

from . import ansi
from . import purity
from .errors import highlight_traceback

DEBUG_HOLD = ansi.osc('777;hold')
STATUS_PREFIX = '777;status;'
KEYS = {'p': 'toggle', 'n': 'over', 's': 'into', 'o': 'out', 'q': 'close'}
MENU = '[p] pause/resume  [n] step over  [s] step into  [o] step out  [q] close'

DEBUG_RECEIVER = r"""
import sys, os, re, socket, codecs, shutil, threading, time
sys.path.insert(0, __ROOT__)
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
menu = __MENU__
marker = re.compile("\x1b\\]777;(hold|status;([^\x07]*))\x07")
head = "\x1b]777;"
hold = False
status = ""
shown = ""
lock = threading.Lock()
def size():
    try:
        cols, rows = os.get_terminal_size(out.fileno())
    except (OSError, ValueError):
        cols, rows = shutil.get_terminal_size()
    return cols or 80, rows or 24
def bar():
    cols, rows = size()
    text = (" " + status + "  |  " + menu) if status else (" " + menu)
    out.write("\x1b7\x1b[1;%dr\x1b[%d;1H\x1b[7m%s\x1b[0m\x1b8" % (max(rows - 1, 2), rows, text[:cols].ljust(cols)))
    out.flush()
def watch():
    seen = size()
    while True:
        time.sleep(0.1)
        now = size()
        if now == seen:
            continue
        seen = now
        with lock:
            out.write("\x1b[r\x1b[2J\x1b[1;%dr\x1b[H" % max(now[1] - 1, 2))
            out.write(shown)
            bar()
def keys():
    try:
        from ttyengine.input_handler import inp
        from ttyengine.terminal import Terminal
        term = Terminal()
        reader = inp(term=term, watchfocus=False, backend="terminal")
    except Exception:
        return
    def send(name):
        def fire():
            try: sock.sendall(name.encode())
            except OSError: pass
        return fire
    for name in __KEYS__:
        reader.onpress(name, send(name), caps=True)
    with term.cbreak():
        while True:
            try: reader.update()
            except Exception: pass
            time.sleep(0.01)
threading.Thread(target=keys, daemon=True).start()
bar()
threading.Thread(target=watch, daemon=True).start()
buf = ""
while True:
    data = sock.recv(65536)
    if not data:
        break
    buf += decode(data)
    parts = []
    last = 0
    for m in marker.finditer(buf):
        parts.append(buf[last:m.start()])
        last = m.end()
        if m.group(1) == "hold":
            hold = True
        else:
            status = m.group(2)
    rest = buf[last:]
    cut = rest.rfind("\x1b")
    keep = ""
    if cut >= 0 and "\x07" not in rest[cut:] and (head.startswith(rest[cut:]) or rest[cut:].startswith(head)):
        keep = rest[cut:]
        rest = rest[:cut]
    parts.append(rest)
    buf = keep
    text = "".join(parts)
    with lock:
        start = max(text.rfind("\x1b[H"), text.rfind("\x1b[2J"))
        shown = text[start:] if start >= 0 else (shown + text)[-200000:]
        out.write(text)
        bar()
out.write("\x1b[r")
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


def format_dinfo(value, note=None):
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
    if note:
        lines = [note] + lines
    return ansi.HOME + (ansi.ERASE_LINE + '\n').join(lines) + ansi.ERASE_LINE + ansi.ERASE_BELOW


def receiver_script(port, title=None, back=False):
    opening = ((ansi.osc('0;' + title) if title is not None else '')
               + ansi.mode(1049, False) + ansi.mode(1049, True) + ansi.mode(25, False) + ansi.CLEAR + ansi.HOME)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return (DEBUG_RECEIVER
            .replace('__ROOT__', repr(root))
            .replace('__OPEN__', repr(opening))
            .replace('__CLOSE__', repr(ansi.mode(25, True)))
            .replace('__PORT__', str(port))
            .replace('__BACK__', repr(bool(back)))
            .replace('__MENU__', repr(MENU))
            .replace('__KEYS__', repr(tuple(KEYS))))


class Debugger:
    def __init__(self, scene=None):
        self.scene = scene
        self._info = None
        self.paused = False
        self.gating = False
        self.hold = False
        self.where = None
        self._command = None
        self._cv = threading.Condition()
        self._conn = None
        self._proc = None
        self._last = None
        self._reader = None
        self._pause_listeners = []

    @property
    def info(self):
        return self._info
    @info.setter
    def info(self, value):
        self._info = value
        self.push()

    @property
    def isopen(self):
        return self._conn is not None

    def open(self, title=None, back=False):
        if self._conn is not None:
            return True
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            server.bind(('127.0.0.1', 0))
            server.listen(1)
            script = receiver_script(server.getsockname()[1], title, back)
            proc = spawn_console(script)
            if proc is None:
                return False
            server.settimeout(5)
            try:
                conn, _ = server.accept()
            except socket.timeout:
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
        finally:
            server.close()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(0.5)
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
        self._conn = conn
        self._proc = proc
        self._last = None
        self.hold = False
        purity.onswitch(self._on_purity)
        self._reader = threading.Thread(target=self._listen, args=(conn,), name='ttyengine-debug', daemon=True)
        self._reader.start()
        self.push()
        return True

    def onpause(self, callback):
        try:
            ref = weakref.WeakMethod(callback)
        except TypeError:
            ref = lambda: callback
        if ref not in self._pause_listeners:
            self._pause_listeners.append(ref)

    def _notify_pause(self, paused):
        for ref in list(self._pause_listeners):
            callback = ref()
            if callback is None:
                self._pause_listeners.remove(ref)
                continue
            try:
                callback(paused)
            except Exception:
                pass

    def close(self):
        conn, self._conn = self._conn, None
        was = self.paused
        with self._cv:
            self.gating = False
            self.paused = False
            self._command = None
            self._cv.notify_all()
        if was:
            self._notify_pause(False)
        if conn is None:
            return
        try:
            conn.close()
        except OSError:
            pass
        if sys.platform != 'darwin' and not self.hold:
            try:
                self._proc.kill()
            except Exception:
                pass

    def _listen(self, conn):
        while self._conn is conn:
            try:
                data = conn.recv(64)
            except socket.timeout:
                continue
            except (OSError, ValueError):
                break
            if not data:
                break
            for byte in data.decode('ascii', 'ignore'):
                action = KEYS.get(byte.lower())
                if action is not None:
                    self.command(action)

    def command(self, action):
        if action == 'close':
            self.close()
            return
        toggled = False
        with self._cv:
            if action == 'toggle':
                self.paused = not self.paused
                self.gating = False
                self._command = None
                toggled = True
            elif self.paused or self.gating:
                self._command = action
            else:
                return
            self._cv.notify_all()
        if toggled:
            self._notify_pause(self.paused)
        self.push()

    def frame(self):
        with self._cv:
            if not self.paused:
                return True
            action, self._command = self._command, None
            if action is None:
                return False
            if action == 'into':
                self.gating = True
            return True

    def gate(self, label):
        if not self.gating:
            return
        self.where = label
        self.push()
        with self._cv:
            while self.gating and self._command is None and self._conn is not None:
                self._cv.wait(0.05)
            action, self._command = self._command, None
            if action == 'out':
                self.gating = False

    def endframe(self):
        if not self.gating and self.where is None:
            return
        with self._cv:
            self.gating = False
            self.where = None
        self.push()

    def status(self):
        scene = self.scene
        ticks = getattr(scene, '_ticks', None)
        if self.gating and self.where:
            text = 'STOPPED AT ' + self.where
        elif self.paused:
            text = 'PAUSED'
        else:
            return 'RUNNING'
        if ticks is not None:
            text += '  (tick %d)' % ticks
        return text

    def push(self):
        if self._conn is None:
            return
        note = 'pure Python: %s' % purity.cause() if purity.is_active() else None
        frame = format_dinfo(self.info, note) + ansi.osc(STATUS_PREFIX + self.status())
        if frame != self._last and self._send(frame):
            self._last = frame

    def trace(self, text=None):
        if self._conn is None:
            return
        self.hold = True
        if text is None:
            text = traceback.format_exc()
        self._send(ansi.CLEAR_ALL + highlight_traceback(text) + DEBUG_HOLD)

    def _on_purity(self, cause=None):
        self.push()

    def _send(self, frame):
        conn = self._conn
        if conn is None:
            return False
        try:
            conn.sendall(frame.encode('utf-8'))
            return True
        except (OSError, ValueError):
            self.close()
            return False

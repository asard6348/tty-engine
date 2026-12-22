import ast
import os
import sys
import sysconfig
import tokenize
import warnings
import weakref

from . import exact as _exact

forced = [False]
reason = [None]
_allowed = {'_ghosts'}
_seen = [0]
_listeners = []
_pending = [None]
_done = set()
_MUTATORS = frozenset(('append', 'extend', 'insert', 'remove', 'pop', 'clear', 'update', 'add',
                       'discard', 'sort', 'reverse', 'setdefault', 'popitem', 'appendleft', 'popleft'))
_SKIP = frozenset(('self', 'cls'))
_OK = 'ttyengine: native-ok'
_FORCE = 'ttyengine: pure'


def is_active():
    return forced[0]


def cause():
    return reason[0]


def on_switch(callback):
    try:
        ref = weakref.WeakMethod(callback)
    except TypeError:
        ref = lambda: callback
    if ref not in _listeners:
        _listeners.append(ref)
    if forced[0]:
        callback(reason[0])


def force(cause=None):
    if forced[0]:
        return
    forced[0] = True
    reason[0] = cause
    package = __name__.rpartition('.')[0]
    for name, attr in _exact._MODULES:
        module = sys.modules.get(package + '.' + name)
        if module is not None:
            setattr(module, attr, None)
    compositor = sys.modules.get(package + '.compositor')
    if compositor is not None:
        compositor.Compositor.native = False
    for ref in list(_listeners):
        callback = ref()
        if callback is None:
            _listeners.remove(ref)
            continue
        try:
            callback(cause)
        except Exception:
            pass


def _screen_owned():
    try:
        return bool(sys.stderr.isatty() and sys.stdout.isatty())
    except (AttributeError, ValueError):
        return False


def _announce(text):
    if _screen_owned():
        _pending[0] = text
    else:
        warnings.warn(text, RuntimeWarning, stacklevel=4)


def flush_notice():
    text, _pending[0] = _pending[0], None
    if text:
        try:
            sys.stderr.write(text + '\n')
            sys.stderr.flush()
        except (AttributeError, ValueError, OSError):
            pass


def allow_internal(*names):
    _allowed.update(names)


def _internal_names():
    from ._internal_names import NAMES
    return NAMES


def _base_ok(node):
    return isinstance(node, ast.Name) and node.id in _SKIP


def _private(node, names):
    return isinstance(node, ast.Attribute) and node.attr in names and node.attr not in _allowed and not _base_ok(node.value)


def scan(source, names=None):
    names = _internal_names() if names is None else names
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return [], False
    lines = source.splitlines()
    hits = []
    for node in ast.walk(tree):
        found = None
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)) and _private(node, names):
            found = node.attr
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del)) and _private(node.value, names):
            found = node.value.attr
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATORS
              and _private(node.func.value, names)):
            found = node.func.value.attr
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ('setattr', 'delattr')
              and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and node.args[1].value in names
              and node.args[1].value not in _allowed):
            found = node.args[1].value
        if found is None:
            continue
        line = getattr(node, 'lineno', 0)
        if 0 < line <= len(lines) and _OK in lines[line - 1]:
            continue
        hits.append((line, found))
    return hits, any(_FORCE in text for text in lines)


def _skip_dirs():
    dirs = []
    for key in ('stdlib', 'platstdlib', 'purelib', 'platlib'):
        path = sysconfig.get_paths().get(key)
        if path:
            dirs.append(os.path.normcase(os.path.realpath(path)) + os.sep)
    dirs.append(os.path.normcase(os.path.realpath(os.path.dirname(os.path.abspath(__file__)))) + os.sep)
    return dirs


def check():
    _seen[0] = len(sys.modules)
    if forced[0] or os.environ.get('TTYENGINE_AUTOPURE') == '0':
        return
    skip = _skip_dirs()
    for module in list(sys.modules.values()):
        path = getattr(module, '__file__', None)
        if not path or not path.endswith('.py') or path in _done:
            continue
        if 'unittest' in vars(module) or 'pytest' in vars(module):
            _done.add(path)
            continue
        real = os.path.normcase(os.path.realpath(path))
        if any(real.startswith(d) for d in skip):
            _done.add(path)
            continue
        _done.add(path)
        try:
            with tokenize.open(path) as f:
                source = f.read()
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        hits, pragma = scan(source)
        if hits or pragma:
            if pragma and not hits:
                why = '%s asks for pure Python' % path
            else:
                line, name = hits[0]
                why = '%s:%d writes to the engine internal %s' % (path, line, name)
            _announce('ttyengine: running pure Python because %s. Mark intended lines with "# ttyengine: native-ok", '
                      'call ttyengine.purity.allow_internal(%r) or set TTYENGINE_AUTOPURE=0 to keep the native core.'
                      % (why, hits[0][1] if hits else '_name'))
            force(why)
            return

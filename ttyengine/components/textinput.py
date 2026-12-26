import base64, os

from .. import ansi
from .inherit import _keyed
from .transform import transform

_GUTTER = (120, 120, 120)


def _visible(ch):
    return ch == '\n' or ch.isprintable()


def _setting(name):
    def get(self):
        return getattr(self, '_' + name)

    def put(self, value):
        setattr(self, '_' + name, value)
        self._shown = None
        self.render()

    return property(get, put)


class textinput(_keyed):
    _settings = ('value', 'prompt', 'width', 'height', 'wrap', 'numbers', 'tabsize', 'mask', 'multiline', 'entersubmits',
                 'active', 'inp', 'completer', 'submit', 'cancel', 'eof', 'history', 'capture', 'cursorchar',
                 'cursorcolor', 'selectioncolor')
    _aliases = {name: 'input' + {'inp': 'source', 'cursorcolor': 'cursor'}.get(name, name) for name in _settings}
    _owned = list(_aliases.values())
    _required = [transform]

    prompt = _setting('prompt')
    width = _setting('width')
    height = _setting('height')
    wrap = _setting('wrap')
    numbers = _setting('numbers')
    mask = _setting('mask')
    cursorchar = _setting('cursorchar')
    cursorcolor = _setting('cursorcolor')
    selectioncolor = _setting('selectioncolor')

    def __init__(self, obj, **kwargs):
        self.obj = obj
        self.scene = obj.scene
        given = {name: kwargs[flat] for name, flat in self._aliases.items() if flat in kwargs}
        self._prompt = str(given.get('prompt', ''))
        self._width = given.get('width', 0)
        self._height = given.get('height', 0)
        self._wrap = given.get('wrap', True)
        self._numbers = given.get('numbers', False)
        self._mask = given.get('mask')
        self._cursorchar = given.get('cursorchar')
        self._cursorcolor = given.get('cursorcolor', (220, 220, 220))
        self._selectioncolor = given.get('selectioncolor', (60, 100, 180))
        self.tabsize = given.get('tabsize', 4)
        self.multiline = given.get('multiline', False)
        self.entersubmits = given.get('entersubmits', False)
        self.completer = given.get('completer')
        self.submit = given.get('submit')
        self.cancel = given.get('cancel')
        self.eof = given.get('eof')
        self.history = list(given.get('history', ()))
        self.capture = given.get('capture', True)
        self.overwrite = False
        self.choices = []
        self.killed = ''
        self.anchor = None
        self.top = self.left = 0
        self._shown = None
        self._goal = None
        self._drag = False
        self._undo, self._redo = [], []
        self._last = None
        self._search = None
        self._index = None
        self._draft = ''
        self._value = self._clean(given.get('value', ''))
        self.cursor = len(self._value)
        self._active = bool(given.get('active', True))
        self._source = None
        self._handles = []
        obj.transform.spaces = True
        self.inp = given.get('inp')
        self.render()

    @property
    def editor(self):
        return bool(self.multiline) and not self.entersubmits

    def _clean(self, text):
        tab = ' ' * getattr(self, 'tabsize', 4)
        return ''.join([c for c in str(text).replace('\r\n', '\n').replace('\t', tab) if _visible(c)])

    @property
    def value(self):
        return self._value
    @value.setter
    def value(self, text):
        self._value = self._clean(text)
        self.cursor = len(self._value)
        self.anchor, self._search, self._index, self._last, self._goal = None, None, None, None, None
        self._undo, self._redo = [], []
        self.top = self.left = 0
        self._shown = None
        self.render()

    @property
    def selection(self):
        if self.anchor is None or self.anchor == self.cursor:
            return ''
        low, high = sorted((self.anchor, self.cursor))
        return self._value[low:high]

    @property
    def active(self):
        return self._active
    @active.setter
    def active(self, value):
        self._active = bool(value)
        if self._active:
            self._alone()
        self.render()

    @property
    def inp(self):
        return self._source
    @inp.setter
    def inp(self, source):
        if source is self._source:
            return
        for handle in self._handles:
            self._source.off(handle)
        self._source, self._handles = source, []
        if source is not None:
            self._handles = [source.ontext(self.feed, lambda: self._active, lambda: self.capture),
                             source.onmouse('click', self._click), source.onmouse('move', self._dragged),
                             source.onmouse('release', self._released), source.onmouse('wheel', self._wheel)]
            if self._active:
                self._alone()

    def _alone(self):
        if self._source is None:
            return
        for callback, _, _ in list(self._source._text_cbs):
            other = getattr(callback, '__self__', None)
            if isinstance(other, textinput) and other is not self and other._active:
                other._active = False
                other.render()

    def _ondiscard(self):
        self.inp = None

    def _layout(self):
        head = str(self._prompt) if self._search is None else "(reverse-i-search)`%s': " % self._search[0]
        shown = self._value
        if self._mask is not None:
            shown = ''.join([c if c == '\n' else str(self._mask)[:1] for c in shown])
        width = self._width if self._wrap or not self.multiline else 0
        rows, places, numbers = [[]], [], [1]
        line = 1
        for ch in head + shown:
            if width and len(rows[-1]) >= width and ch != '\n':
                rows.append([])
                numbers.append(None)
            places.append((len(rows[-1]), len(rows) - 1))
            if ch == '\n':
                line += 1
                rows.append([])
                numbers.append(line)
            else:
                rows[-1].append(ch)
        if width and len(rows[-1]) >= width:
            rows.append([])
            numbers.append(None)
        places.append((len(rows[-1]), len(rows) - 1))
        return len(head), rows, places, numbers

    def _gutter(self, numbers):
        if not self._numbers:
            return 0
        return len(str(max([n for n in numbers if n is not None]))) + 1

    def _scroll(self, rows, column, row):
        state = (self.cursor, self._value)
        if state != self._shown:
            self._shown = state
            if self._height:
                self.top = min(max(self.top, row - self._height + 1), row)
            if self._width:
                self.left = min(max(self.left, column - self._width + 1), column)
        self.top = max(0, min(self.top, len(rows) - self._height)) if self._height else 0
        if not self._width or self._wrap or not self.multiline:
            self.left = 0

    def _paint(self, color, ch, text=(0, 0, 0)):
        rgb = self.scene.styler.rgb
        return ansi.sgr(38, 2, *text, 48, 2, *rgb(color)) + ('\xa0' if ch == ' ' else ch) + ansi.RESET

    def _mark(self, ch):
        if self._cursorchar is None:
            return self._paint(self._cursorcolor, ch)
        symbol = str(self._cursorchar)[:1]
        symbol = '\xa0' if symbol in ('', ' ') else symbol
        return ansi.sgr(38, 2, *self.scene.styler.rgb(self._cursorcolor)) + symbol + ansi.RESET

    def render(self):
        start, rows, places, numbers = self._layout()
        column, row = places[start + self.cursor]
        self._scroll(rows, column, row)
        chosen = {}
        if self.anchor is not None:
            for i in range(*sorted((self.anchor, self.cursor))):
                c, r = places[start + i]
                chosen.setdefault(r, set()).add(c)
        gutter = self._gutter(numbers)
        last = min(len(rows), self.top + self._height) if self._height else len(rows)
        out = []
        for r in range(self.top, last):
            cells = list(rows[r])
            marked = set(chosen.get(r, ()))
            if self._active and r == row:
                marked.add(column)
            if marked and max(marked) >= len(cells):
                cells.extend([' '] * (max(marked) + 1 - len(cells)))
            for c in chosen.get(r, ()):
                cells[c] = self._paint(self._selectioncolor, cells[c], (255, 255, 255))
            if self._active and r == row:
                cells[column] = self._mark(rows[r][column] if column < len(rows[r]) else ' ')
            if self.left or self.multiline and self._width and not self._wrap:
                cells = cells[self.left:self.left + self._width]
            line = ''.join(cells) or '\xa0'
            if gutter:
                label = '' if numbers[r] is None else str(numbers[r])
                line = ansi.sgr(38, 2, *_GUTTER) + label.rjust(gutter - 1) + '\xa0' + ansi.RESET + line
            out.append(line)
        if self._height:
            out.extend(['\xa0'] * (self._height - len(out)))
        if self.choices:
            out.append('  '.join(self.choices))
        self.obj.transform.text = '\n'.join(out) or ' '

    def clear(self):
        self.value = ''

    def insert(self, text):
        text = self._clean(text)
        if not self.multiline:
            text = text.replace('\n', ' ')
        if text:
            self._replace(text)
            self.render()

    def _edit(self, start, end, text, kind=None):
        if not (kind == 'type' and self._last == 'type'):
            self._undo.append((self._value, self.cursor))
            del self._undo[:-200]
        self._redo = []
        self._last = kind
        self._value = self._value[:start] + text + self._value[end:]
        self.cursor = start + len(text)
        self.anchor = None

    def _replace(self, text, kind=None):
        if self.selection:
            start, end = sorted((self.anchor, self.cursor))
        else:
            start = self.cursor
            end = start + len(text) if self.overwrite else start
            if self.overwrite:
                stop = self._bounds()[1]
                end = min(end, stop)
        self._edit(start, end, text, kind)

    def _move(self, target, select=False):
        if not select:
            self.anchor = None
        elif self.anchor is None:
            self.anchor = self.cursor
        self.cursor = max(0, min(len(self._value), target))
        self._last = None

    def _history(self, back):
        source, target = (self._undo, self._redo) if back else (self._redo, self._undo)
        if source:
            target.append((self._value, self.cursor))
            self._value, self.cursor = source.pop()
            self.anchor, self._last = None, None

    def _copy(self, cut=False):
        if not self.selection:
            return
        self.killed = self.selection
        source = self._source
        if self._mask is None and source is not None and source.term:
            source._write(ansi.osc('52;c;' + base64.b64encode(self.killed.encode()).decode()))
        if cut:
            self._edit(*sorted((self.anchor, self.cursor)), '')

    def _kill(self, start, end, forward=True):
        if start >= end:
            return
        text = self._value[start:end]
        if self._last == 'kill':
            self.killed = self.killed + text if forward else text + self.killed
        else:
            self.killed = text
        self._edit(start, end, '', 'kill')

    def _word(self, step, inside=str.isalnum):
        i, text = self.cursor, self._value
        edge, at = (len(text), 0) if step > 0 else (0, -1)
        while i != edge and not inside(text[i + at]):
            i += step
        while i != edge and inside(text[i + at]):
            i += step
        return i

    def _bounds(self, at=None):
        at = self.cursor if at is None else at
        start = self._value.rfind('\n', 0, at) + 1
        end = self._value.find('\n', at)
        return start, len(self._value) if end < 0 else end

    def _vertical(self, step, select=False):
        if not self.multiline:
            return False
        start, rows, places, _ = self._layout()
        column, row = places[start + self.cursor]
        goal = column if self._goal is None else self._goal
        target = max(0, min(len(rows) - 1, row + step))
        found = [(abs(c - goal), i) for i, (c, r) in enumerate(places) if r == target and i >= start]
        if target == row or not found:
            return False
        self._move(min(found)[1] - start, select)
        self._goal = goal
        return True

    def _indent(self, back):
        low, high = sorted((self.cursor if self.anchor is None else self.anchor, self.cursor))
        first = self._bounds(low)[0]
        last = self._bounds(high - 1 if high > low and self._value[high - 1] == '\n' else high)[1]
        lines = self._value[first:last].split('\n')
        step = ' ' * self.tabsize
        if back:
            changed = [line[min(self.tabsize, len(line) - len(line.lstrip(' '))):] for line in lines]
        else:
            changed = [step + line if line else line for line in lines]
        text = '\n'.join(changed)
        if text == self._value[first:last]:
            return
        selected, column = self.anchor is not None, self.cursor - first
        self._edit(first, last, text)
        if selected:
            self.anchor = first
        else:
            self.cursor = first + max(0, column + len(changed[0]) - len(lines[0]))

    def _recall(self, step):
        index = len(self.history) if self._index is None else self._index
        target = index + step
        if self.editor or not 0 <= target <= len(self.history):
            return
        if self._index is None:
            self._draft = self._value
        self._index = None if target == len(self.history) else target
        self._value = self._draft if self._index is None else self.history[target]
        self.cursor, self.anchor = len(self._value), None

    def _find(self, start):
        query = self._search[0]
        for i in range(min(start, len(self.history) - 1), -1, -1):
            if query in self.history[i]:
                self._search[1] = i
                self._value = self.history[i]
                self.cursor = self._value.find(query)
                return

    def _complete(self):
        start = self.cursor
        while start and not self._value[start - 1].isspace():
            start -= 1
        word = self._value[start:self.cursor]
        found = []
        if self.completer is not None and (word or not self.multiline):
            found = sorted({str(c) for c in self.completer(self._value, self.cursor) if str(c).startswith(word)})
        elif self.multiline:
            column = self.cursor - self._bounds()[0]
            self._replace(' ' * (self.tabsize - column % self.tabsize))
        if len(found) == 1:
            self._edit(start, self.cursor, found[0] + ' ')
        elif found:
            common = os.path.commonprefix(found)
            if len(common) > len(word):
                self._edit(start, self.cursor, common)
            else:
                self.choices = found

    def _send(self):
        value = self._value
        if not self.editor:
            if value.strip() and (not self.history or self.history[-1] != value):
                self.history.append(value)
            self.value = ''
        if self.submit is not None:
            self.submit(value)

    def _searching(self, kind, value, ctrl):
        if kind != 'key':
            self._search[0] += self._clean(value).replace('\n', ' ')
            self._find(self._search[1])
        elif ctrl and value == 'r':
            self._find(self._search[1] - 1)
        elif value == 'backspace':
            self._search[0] = self._search[0][:-1]
            self._find(len(self.history) - 1)
        elif value == 'esc' or ctrl and value == 'g':
            self._value = self._search[2]
            self.cursor = len(self._value)
            self._search = None
        else:
            self._search = None
            return False
        return True

    def feed(self, kind, value, ctrl=False, alt=False, shift=False):
        self.choices = []
        goal, self._goal = self._goal, None
        if self._search is None or not self._searching(kind, value, ctrl):
            if kind == 'key':
                if value in ('up', 'down', 'page up', 'page down'):
                    self._goal = goal
                self._key(value, ctrl, alt, shift)
            elif kind == 'paste':
                self._last = None
                self.insert(value)
            else:
                self._replace(self._clean(value), None if value.isspace() or self.selection else 'type')
        self.render()

    def _key(self, name, ctrl, alt, shift):
        here, size = self.cursor, len(self._value)
        start, end = self._bounds()
        key = ('ctrl ' if ctrl else 'alt ' if alt else '') + name
        if name == 'enter':
            if self.multiline and (self.editor != (alt or ctrl) or shift):
                before = self._value[start:here]
                indent = before[:len(before) - len(before.lstrip(' '))] if self.editor else ''
                self._replace('\n' + indent)
            else:
                self._send()
        elif key == 'ctrl s' and self.multiline:
            self._send()
        elif key in ('left', 'ctrl b'):
            self._move(min(here, self.anchor) if self.selection and not shift else here - 1, shift)
        elif key in ('right', 'ctrl f'):
            self._move(max(here, self.anchor) if self.selection and not shift else here + 1, shift)
        elif key in ('ctrl left', 'alt left', 'alt b'):
            self._move(self._word(-1), shift and name == 'left')
        elif key in ('ctrl right', 'alt right', 'alt f'):
            self._move(self._word(1), shift and name == 'right')
        elif key == 'ctrl a' and self.editor:
            self.anchor, self.cursor = 0, size
        elif key in ('home', 'ctrl a'):
            first = start + len(self._value[start:end]) - len(self._value[start:end].lstrip(' '))
            self._move(first if self.editor and here != first else start, shift)
        elif key in ('end', 'ctrl e'):
            self._move(end, shift)
        elif key in ('ctrl home', 'ctrl end'):
            self._move(0 if name == 'home' else size, shift)
        elif key in ('up', 'ctrl p'):
            if not self._vertical(-1, shift):
                if self.editor:
                    self._move(0, shift)
                self._recall(-1)
        elif key in ('down', 'ctrl n'):
            if not self._vertical(1, shift):
                if self.editor:
                    self._move(size, shift)
                self._recall(1)
        elif name in ('page up', 'page down'):
            page = self._height or 10
            self._vertical(-page if name == 'page up' else page, shift)
        elif key == 'ctrl x':
            self._copy(True)
        elif key == 'alt w' or name == 'insert' and ctrl:
            self._copy()
        elif key == 'ctrl v' or name == 'insert' and shift:
            self._replace(self.killed)
        elif name in ('backspace', 'delete') and self.selection:
            self._edit(*sorted((here, self.anchor)), '')
        elif key in ('backspace', 'ctrl h'):
            if here:
                self._edit(here - 1, here, '')
        elif key in ('ctrl backspace', 'alt backspace'):
            self._kill(self._word(-1), here, False)
        elif key in ('ctrl delete', 'alt delete', 'alt d'):
            self._kill(here, self._word(1))
        elif key in ('delete', 'ctrl d'):
            if here < size:
                self._edit(here, here + 1, '')
            elif not size and key == 'ctrl d' and self.eof is not None:
                self.eof()
        elif key == 'ctrl w':
            self._kill(self._word(-1, lambda c: not c.isspace()), here, False)
        elif key == 'ctrl u':
            self._kill(start, here, False)
        elif key == 'ctrl k':
            self._kill(here, end + 1 if here == end and end < size else end)
        elif key == 'ctrl y' and self.editor:
            self._history(False)
        elif key == 'ctrl y':
            self._replace(self.killed)
        elif key == 'ctrl t':
            if size > 1 and here:
                i = min(here, size - 1)
                self._edit(i - 1, i + 1, self._value[i] + self._value[i - 1])
        elif key in ('alt u', 'alt l', 'alt c'):
            stop = self._word(1)
            change = {'u': str.upper, 'l': str.lower, 'c': str.title}[name]
            self._edit(here, stop, change(self._value[here:stop]))
        elif key == 'alt .':
            words = self.history[-1].split() if self.history else []
            if words:
                self._replace(words[-1])
        elif key in ('ctrl _', 'ctrl z', 'ctrl /'):
            self._history(True)
        elif key == 'ctrl r' and not self.editor:
            self._search = ['', len(self.history) - 1, self._value]
        elif key == 'insert':
            self.overwrite = not self.overwrite
        elif name == 'tab' and self.multiline and (shift or '\n' in self.selection):
            self._indent(shift)
        elif name == 'tab':
            self._complete()
        elif name == 'esc':
            if self.anchor is not None:
                self.anchor = None
            elif self.cancel is not None:
                self.cancel()

    def _locate(self, column, row):
        t = self.obj.transform
        if t.fixed:
            return column - round(t.x), row - round(-t.y)
        hit = self.scene.pick(column, row)
        if hit is None or hit.obj is not self.obj:
            return None
        return hit.coord[0], hit.coord[1]

    def _index_at(self, spot, clamp=False):
        start, rows, places, numbers = self._layout()
        gutter = self._gutter(numbers)
        column, row = spot
        shown = self._height or len(rows)
        widest = max([len(r) for r in rows] + [self._width or 0]) + gutter
        if not clamp and not (0 <= row < shown and 0 <= column <= widest):
            return None
        row = max(0, min(len(rows) - 1, row + self.top))
        column = column - gutter + self.left
        found = [(abs(c - column), i) for i, (c, r) in enumerate(places) if r == row]
        return max(0, min(found)[1] - start) if found else None

    def _click(self, column, row, button):
        if button != 0:
            return
        spot = self._locate(column, row)
        index = None if spot is None else self._index_at(spot)
        if index is None:
            return
        if not self._active:
            self.active = True
        self._search, self._goal = None, None
        self._move(index)
        self.anchor, self._drag = self.cursor, True
        self.render()

    def _dragged(self, column, row, button):
        if not self._drag or button != 0:
            return
        spot = self._locate(column, row)
        index = None if spot is None else self._index_at(spot, True)
        if index is not None:
            self.cursor = index
            self.render()

    def _released(self):
        if self._drag:
            self._drag = False
            if self.anchor == self.cursor:
                self.anchor = None

    def _wheel(self, column, row, amount):
        if not self._height or not amount:
            return
        spot = self._locate(column, row)
        if spot is not None and self._index_at(spot) is not None:
            self.top -= 3 if amount > 0 else -3
            self.render()

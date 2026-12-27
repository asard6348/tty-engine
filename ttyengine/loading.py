import os
import threading
import time
import weakref

try:
    from . import _native as _nat
except ImportError:
    _nat = None
if os.environ.get('TTYENGINE_PURE'):
    _nat = None

BUDGET = 0.004
EVERY = 0.05


class Loading:
    def __init__(self, kind, size, blank, steps):
        self.kind = kind
        self.size = size
        self._latest = (0, blank)
        self._steps = steps
        self._done = False
        self._error = None
        self._due = time.perf_counter() + EVERY
        self._targets = []
        self._thread = None
        if _nat is not None:
            self._thread = threading.Thread(target=self._run, name='ttyengine-loading', daemon=True)
            self._thread.start()

    @property
    def value(self):
        return self._latest[1]

    @property
    def done(self):
        return self._done

    def _publish(self, value):
        self._latest = (self._latest[0] + 1, value)

    def _run(self, deadline=None):
        try:
            while not self._done:
                try:
                    snapshot = next(self._steps)
                except StopIteration as stop:
                    self._publish(stop.value)
                    self._done = True
                    break
                now = time.perf_counter()
                if now >= self._due:
                    self._publish(snapshot())
                    spent = time.perf_counter() - now
                    self._due = now + max(EVERY, spent * 5)
                if deadline is not None and time.perf_counter() >= deadline:
                    break
        except BaseException as error:
            self._error = error
            self._done = True

    def attach(self, obj):
        transform = obj.transform
        target = [weakref.ref(transform), None, -1]
        self._targets.append(target)
        self._assign(target)
        scene = transform.scene
        if not self._done and self not in scene._loads:
            scene._loads.append(self)
        return obj

    def _assign(self, target):
        transform = target[0]()
        if transform is None or (target[1] is not None and transform._text is not target[1]):
            return False
        version, value = self._latest
        if version != target[2]:
            if self.kind == 'sprite':
                transform.sprite = value
            else:
                transform.text = value
            target[1] = transform._text
            target[2] = version
        return True

    def _apply(self):
        if self._error is not None:
            raise self._error
        self._targets = [target for target in self._targets if self._assign(target)]

    def _step(self, deadline):
        if self._thread is None and not self._done:
            self._run(deadline)
        finished = self._done
        self._apply()
        return finished

    def wait(self):
        if self._thread is not None:
            self._thread.join()
        else:
            self._run()
        self._apply()
        return self.value


def advance(scene):
    deadline = time.perf_counter() + BUDGET
    for load in list(scene._loads):
        finished = True
        try:
            finished = load._step(deadline)
        finally:
            if finished:
                scene._loads.remove(load)


def drain(steps):
    while True:
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value
